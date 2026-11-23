"""Versioned personnel snapshots in an explicitly isolated database.

The legacy employees/details tables remain unchanged. Date selection happens
before candidate generation; historic demand/history/model tables stay intact.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
import hashlib
import json
import sqlite3
import math
from .domain import Employee, Shift, Assignment, PlanningContext

VERSION_SCHEMA='''CREATE TABLE personnel_versions(
 name TEXT PRIMARY KEY, effective_from TEXT NOT NULL, employees_json TEXT NOT NULL,
 metadata_json TEXT NOT NULL, excel_sha256 TEXT NOT NULL, metadata_sha256 TEXT NOT NULL);'''


def from_export(row):
    begin=datetime.fromisoformat(row['start']); end=datetime.fromisoformat(row['end'])
    breaks=tuple((datetime.fromisoformat(a),datetime.fromisoformat(b)) for a,b in row['breaks'])
    key=f"{row['branch_id']}|{begin.isoformat()}|{end.isoformat()}|{breaks}"
    return Assignment(row['employee_id'],Shift(key,row['branch_id'],begin,end,breaks),row['role'])


def _read_only(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)


def selected_version(database, as_of):
    with _read_only(database) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='personnel_versions'").fetchone(): return None
        row=db.execute('SELECT name,effective_from,employees_json,metadata_json FROM personnel_versions WHERE effective_from<=? ORDER BY effective_from DESC LIMIT 1',
                       (str(as_of)[:10],)).fetchone()
    return dict(name=row[0],effective_from=row[1],people=json.loads(row[2]),metadata=json.loads(row[3])) if row else None


def load_version(database,as_of):
    version=selected_version(database,as_of)
    if version is None: return None
    return {i:Employee(i,p['attributes'],p['details']) for i,p in version['people'].items()}


def version_context(database,start,branches):
    version=selected_version(database,start.date())
    if version is None or version['name']!='C10': raise ValueError('Keine gültige C10-Personalbasis für diesen Wochenbeginn')
    metadata=version['metadata']; held=[from_export(r) for r in metadata['held_reserve'] if r['branch_id'] in branches]
    effective=date.fromisoformat(metadata['effective_from'])
    # The verified reserve/credit consent covers this exact week, not every future week.
    if start.date()!=effective:
        raise ValueError('Die bestätigte C10-Reserve und Urlaubsgutschrift gilt ausschließlich für die Woche ab '+str(effective))
    context=PlanningContext(reserve=held,leave_credits={i:v for i,v in metadata['leave_credits'].items()
                                                    if version['people'][i]['attributes']['stammfiliale_id'] in branches})
    return context,dict(name='C10',effective_from=str(effective),reserve_hours=sum(a.shift.minutes for a in held)/60,
                        database=str(Path(database).resolve()),personnel_count=len(version['people']),activated=False)


def import_c10(excel,metadata,destination,baseline_database):
    """Native XLSX import + baseline backup. Refuses overwrites or source targets."""
    from restaurant_planning.pipeline import Importer
    from restaurant_planning.storage import SCHEMA
    from restaurant_planning.pipeline import ROOT
    excel=Path(excel).resolve(); metadata=Path(metadata).resolve(); target=Path(destination).resolve()
    baseline=Path(baseline_database).resolve()
    if target==baseline or target==(ROOT/'data/processed/planning.sqlite').resolve() or target.exists():
        raise ValueError('C10-Import benötigt eine neue separate Testdatenbank')
    if not target.is_relative_to((ROOT/'experiments').resolve()) and 'pytest' not in str(target).lower():
        raise ValueError('C10 ist vor Aktivierung ausschließlich in einer isolierten Testumgebung erlaubt')
    meta=json.loads(metadata.read_text(encoding='utf8'))
    actual=hashlib.sha256(excel.read_bytes()).hexdigest()
    if actual!=meta['excel_sha256']: raise ValueError('C10-Excel und Metadaten-Hash stimmen nicht überein')
    if meta['effective_from']!='2026-11-16': raise ValueError('Unerwartete C10-Gültigkeit')
    if sum(r['net_hours'] for r in meta['held_reserve'])!=57: raise ValueError('C10 benötigt exakt 57h dokumentierte Reserve')
    if any(type(v) not in (int,float) or not math.isfinite(v) or v<0 or v%15 for v in meta['leave_credits'].values()):
        raise ValueError('Ungültige C10-Urlaubsgutschrift')
    temp=sqlite3.connect(':memory:'); temp.row_factory=sqlite3.Row; temp.executescript(SCHEMA)
    importer=Importer(temp); importer.master(excel)
    if temp.execute('SELECT COUNT(*) FROM quarantine').fetchone()[0] or temp.execute("SELECT COUNT(*) FROM issues WHERE severity='error'").fetchone()[0]:
        temp.close(); raise ValueError('C10-Stammdatenimport fehlerhaft')
    people={r['mitarbeiter_id']:dict(attributes=json.loads(r['attributes']),details={}) for r in temp.execute('SELECT * FROM employees')}
    for r in temp.execute('SELECT * FROM employee_details'):
        people[r['mitarbeiter_id']]['details'].setdefault(r['category'],[]).append(json.loads(r['attributes']))
    with _read_only(baseline) as db:
        original_ids={r[0] for r in db.execute('SELECT mitarbeiter_id FROM employees')}
    if len(people)!=173 or set(people)!=original_ids: raise ValueError('C10 muss dieselben 173 Mitarbeiter-IDs enthalten')
    if set(meta['leave_credits'])!=set(people): raise ValueError('Urlaubsgutschriften müssen alle 173 IDs abdecken')
    for person in people.values():
        a=person['attributes']; hours=[a[k] for k in ['flex_untergrenze_stunden','vertragsstunden_woche','flex_obergrenze_stunden']]
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in hours) or not 0<=hours[0]<=hours[1]<=hours[2]<=48:
            raise ValueError('Ungültige C10-Vertragsgrenzen')
    # Restore exactly the metadata that the unchanged Excel schema cannot encode.
    for item in meta['qualifications_and_availability_metadata']:
        row=item['full_scenario_row']; fields={k:v for k,v in row.items() if not k.startswith('experiment_')}
        matches=[r for r in people[item['employee_id']]['details'][item['sheet']] if r==fields]
        if len(matches)!=1: raise ValueError('Metadatenzeile nicht eindeutig in importierter Excel')
        matches[0].update({k:v for k,v in row.items() if k.startswith('experiment_')})
    held=[from_export(r) for r in meta['held_reserve']]
    if len({a.key for a in held})!=len(held) or any(a.employee not in people for a in held): raise ValueError('Ungültige Reserve-IDs/-Duplikate')
    if any(a.shift.minutes!=round(row['net_hours']*60) for a,row in zip(held,meta['held_reserve'])):
        raise ValueError('Reserve-Nettozeit stimmt nicht mit den Intervallen überein')
    target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('xb'): pass
    try:
        with _read_only(baseline) as source, sqlite3.connect(target) as db:
            source.backup(db)
            db.executescript(VERSION_SCHEMA)
            db.execute('INSERT INTO personnel_versions VALUES(?,?,?,?,?,?)',('C10',meta['effective_from'],
                json.dumps(people,ensure_ascii=False),json.dumps(meta,ensure_ascii=False),actual,hashlib.sha256(metadata.read_bytes()).hexdigest()))
        return dict(database=str(target),employees=173,effective_from=meta['effective_from'],reserve_hours=57,activated=False)
    finally:
        temp.close()
