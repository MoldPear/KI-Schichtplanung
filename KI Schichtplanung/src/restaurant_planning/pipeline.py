"""Reproduzierbarer Import: Rohdaten -> Staging -> geprüfte Fachdaten + Bericht."""
import argparse
import hashlib
import json
import logging
import re
import sqlite3
from collections import Counter
from datetime import datetime, date
from pathlib import Path

from .importers.excel import read_workbook, records, json_text
from .models.time import interval, clock, timezone_status
from .storage import connect, SCHEMA

ROOT = Path(__file__).resolve().parents[2]
DETAILS = {"Qualifikationen", "Verfügbarkeit", "Schulzeiten", "Standortwechsel",
           "Abwesenheiten", "Schulungen", "Abrufvereinbarungen", "Abruf-Referenzfenster"}


class Importer:
    def __init__(self, db):
        self.db = db
        self.counts = Counter()

    def issue(self, code, message, source=None, location="", payload=None, severity="warning"):
        self.db.execute("INSERT INTO issues(severity,code,source_id,location,message,payload) VALUES(?,?,?,?,?,?)",
                        (severity, code, source, location, message, json_text(payload)))

    def reject(self, source, location, payload, error):
        self.db.execute("INSERT INTO quarantine(source_id,location,reason,payload) VALUES(?,?,?,?)",
                        (source, location, str(error), json_text(payload)))
        self.issue("REJECTED_ROW", str(error), source, location, payload, "error")

    def source(self, path, kind):
        cursor = self.db.execute("INSERT INTO sources(path,sha256,kind) VALUES(?,?,?)",
                                 (str(path.resolve()), hashlib.sha256(path.read_bytes()).hexdigest(), kind))
        return cursor.lastrowid

    def workbook(self, path, kind):
        source = self.source(path, kind)
        sheets = read_workbook(path)
        for sheet, rows in sheets.items():
            self.db.executemany("INSERT INTO raw_rows(source_id,sheet,row_number,payload) VALUES(?,?,?,?)",
                                [(source, sheet, n, json_text(v)) for n, v in rows])
        return source, sheets

    def insert(self, table, data, source, location, raw):
        try:
            fields = ','.join(data)
            self.db.execute(f"INSERT INTO {table}({fields}) VALUES({','.join('?' for _ in data)})", tuple(data.values()))
            self.counts[table] += 1
            return True
        except sqlite3.IntegrityError as error:
            self.reject(source, location, raw, error)
            return False

    def master(self, path):
        source, sheets = self.workbook(path, "master")
        for required in ("Filialen", "Mitarbeitende", *sorted(DETAILS)):
            if required not in sheets:
                self.issue("MISSING_SHEET", f"Tabellenblatt fehlt: {required}", source, severity="error")
        for n, r in records(sheets.get("Filialen", [(0, [])])):
            self.insert("branches", dict(filiale_id=r.get('filiale_id'), filialname=r.get('filialname'),
                                         attributes=json_text(r), source_id=source), source, f"Filialen:{n}", r)
        for n, r in records(sheets.get("Mitarbeitende", [(0, [])])):
            try:
                if not all(r.get(k) for k in ('mitarbeiter_id', 'vorname', 'nachname', 'stammfiliale_id')):
                    raise ValueError("Pflichtfelder der Mitarbeitenden fehlen")
                hours = float(r['vertragsstunden_woche'])
                if hours < 0 or not hours < float('inf'):
                    raise ValueError("Ungültige Vertragsstunden")
                for key in ('geburtsdatum','vertrag_seit','vertrag_befristet_bis'):
                    if r.get(key): date.fromisoformat(str(r[key])[:10])
                if r.get('vertrag_befristet_bis') and r['vertrag_befristet_bis'] < r['vertrag_seit']:
                    raise ValueError("Vertragsende vor Vertragsbeginn")
                self.insert("employees", dict(mitarbeiter_id=r['mitarbeiter_id'], vorname=r['vorname'],
                    nachname=r['nachname'], stammfiliale_id=r['stammfiliale_id'], vertragsstunden_woche=hours,
                    vertrag_seit=r.get('vertrag_seit'), vertrag_befristet_bis=r.get('vertrag_befristet_bis'),
                    attributes=json_text(r), source_id=source), source, f"Mitarbeitende:{n}", r)
            except (ValueError, TypeError, KeyError) as e:
                self.reject(source, f"Mitarbeitende:{n}", r, e)
        for sheet, rows in sheets.items():
            if sheet in ('Filialen', 'Mitarbeitende'): continue
            if sheet not in DETAILS:
                for n, r in records(rows):
                    self.insert('reference_data', dict(category=sheet, attributes=json_text(r), source_id=source,
                                source_row=n), source, f"{sheet}:{n}", r)
                continue
            seen = set()
            for n, r in records(rows):
                location = f"{sheet}:{n}"
                try:
                    signature = json_text(r)
                    if signature in seen: raise ValueError("Doppelter Stammdateneintrag")
                    seen.add(signature)
                    start = end = None
                    for a, b in [('verfuegbar_ab','verfuegbar_bis'), ('unterricht_von','unterricht_bis'),
                                 ('referenzzeit_von','referenzzeit_bis')]:
                        if a in r:
                            start, end = r[a], r[b]
                            flag = r.get('bis_folgetag', 'Nein')
                            if flag not in ('Ja','Nein'): raise ValueError("Unbekanntes Folgetagkennzeichen")
                            interval('2000-01-03', start, end, next_day=flag == 'Ja')
                            if r.get('wochentag') not in ('Mo','Di','Mi','Do','Fr','Sa','So'):
                                raise ValueError("Ungültiger Wochentag")
                    if sheet == 'Abwesenheiten':
                        start, end = r['von'], r['bis']
                        if date.fromisoformat(end[:10]) < date.fromisoformat(start[:10]):
                            raise ValueError("Abwesenheitsende vor Beginn")
                    branch = r.get('ziel_filiale_id', r.get('stammfiliale_id'))
                    self.insert('employee_details', dict(category=sheet, mitarbeiter_id=r.get('mitarbeiter_id'),
                        reference_id=r.get('abrufvereinbarung_id', r.get('eintrag_id')), filiale_id=branch,
                        start_value=start, end_value=end, attributes=json_text(r), source_id=source, source_row=n),
                        source, location, r)
                except (ValueError, KeyError, TypeError) as e:
                    self.reject(source, location, r, e)
        self.issue('MASTER_SNAPSHOT', 'Stammdaten-Stichtag 01.11.2026: keine rückwirkende Gültigkeit von Verträgen, Qualifikationen oder Wochenmustern belegt.', source)
        self.issue('SYNTHETIC_MASTER', 'Stammdaten sind laut START-Blatt zu 100 % synthetisch.', source, severity='info')

    def historical(self, source, location, employee, branch, day, value, origin='synthetic', name=None):
        raw = dict(employee=employee, branch=branch, date=day, value=value, name=name)
        try:
            emp = self.db.execute('SELECT * FROM employees WHERE mitarbeiter_id=?', (employee,)).fetchone()
            if emp is None: raise ValueError(f"Unbekannte Mitarbeiter-ID: {employee}")
            if name and name != f"{emp['nachname']}, {emp['vorname']}":
                self.issue('NAME_MISMATCH', 'Name passt nicht zur expliziten ID; ID-Verknüpfung beibehalten.', source, location, raw)
            begin = finish = None
            kind = 'simulated_leave' if value == 'U' else 'shift'
            status = 'not_applicable'
            if kind == 'shift':
                times = re.fullmatch(r'\s*(\d{1,2}:\d{2})\s*(?:\n|[-–])\s*(\d{1,2}:\d{2})\s*', str(value))
                if not times: raise ValueError(f"Unbekannter Schichteintrag: {value!r}")
                begin, finish = interval(day, *times.groups())
                status = timezone_status(begin, finish)
                if status != 'valid' and self.db.execute('SELECT kind FROM sources WHERE id=?',(source,)).fetchone()[0] != 'historical_pdf':
                    self.issue('DST_UNRESOLVED', 'Lokale Uhrzeit bei Zeitumstellung nicht eindeutig; keine UTC-Dauer abgeleitet.', source, location, raw)
            data = dict(employee_id=employee, branch_id=branch, date=day, kind=kind,
                start_local=begin.isoformat() if begin else None, end_local=finish.isoformat() if finish else None,
                time_status=status, data_origin=origin, source_id=source, location=location, raw_value=str(value))
            source_kind = self.db.execute('SELECT kind FROM sources WHERE id=?',(source,)).fetchone()[0]
            if not self.db.execute('SELECT 1 FROM branches WHERE filiale_id=?',(branch,)).fetchone():
                raise ValueError(f'Unbekannte Filial-ID: {branch}')
            existing = self.db.execute("""SELECT id FROM historical_entries WHERE employee_id=? AND branch_id=?
                AND date=? AND kind=? AND start_local IS ? AND end_local IS ?""",
                (employee,branch,day,kind,data['start_local'],data['end_local'])).fetchone()
            if source_kind == 'historical_pdf' and self.db.execute("SELECT 1 FROM sources WHERE kind='historical_excel'").fetchone():
                canonical = existing[0] if existing else None
            else:
                if not self.insert('historical_entries', data, source, location, raw): return
                canonical = self.db.execute('SELECT last_insert_rowid()').fetchone()[0]
            self.db.execute('''INSERT INTO historical_observations(source_id,location,source_kind,employee_id,
                branch_id,date,kind,start_local,end_local,raw_value,canonical_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                (source,location,source_kind,employee,branch,day,kind,data['start_local'],data['end_local'],str(value),canonical))
        except (ValueError, TypeError) as e:
            self.reject(source, location, raw, e)

    def schedule_excel(self, path):
        source, sheets = self.workbook(path, 'historical_excel')
        for sheet, rows in sheets.items():
            match = re.fullmatch(r'(\d{4})-(\d{2})_(F\d{2})', sheet)
            if not match: continue
            year, month, branch = match.groups()
            dates = {col: date(int(year), int(month), int(v.split('.')[0])).isoformat()
                     for n, values in rows if n == 6 for col, v in enumerate(values)
                     if isinstance(v, str) and re.fullmatch(r'\d{2}\.\d{2}\.', v)}
            if not dates:
                self.issue('UNSUPPORTED_LAYOUT', 'Keine Datumsspalten gefunden', source, sheet, severity='error')
            for n, values in rows:
                if n <= 6: continue
                employee = values[1] if len(values) > 1 else None
                if not employee:
                    if any(re.search(r'\d{1,2}:\d{2}', str(v)) for v in values):
                        self.reject(source, f'{sheet}:{n}', values, 'Mitarbeiter-ID fehlt')
                    continue
                for col, day in dates.items():
                    if col < len(values) and values[col] is not None:
                        self.historical(source, f'{sheet}:R{n}C{col+1}', employee, branch, day, values[col], name=values[0])
        self.issue('SYNTHETIC_HISTORY', 'Rückblickend synthetisch generierte Beispielschichten und U-Tage; keine realen Arbeits- oder Fehlzeiten.', source, severity='info')

    def demand_excel(self, path):
        source, sheets = self.workbook(path, 'synthetic_demand')
        if 'BESTELLUNGEN_STUNDE' not in sheets:
            self.issue('MISSING_SHEET', 'BESTELLUNGEN_STUNDE fehlt', source, severity='error')
        for sheet, rows in sheets.items():
            if sheet != 'BESTELLUNGEN_STUNDE':
                for n, r in records(rows):
                    self.insert('reference_data', dict(category=sheet, attributes=json_text(r), source_id=source,
                                source_row=n), source, f'{sheet}:{n}', r)
                continue
            for n, r in records(rows):
                try:
                    parts = re.split('[-–—]', r['zeitfenster_4h'])
                    if len(parts) != 2: raise ValueError('Ungültiges Nachfragezeitfenster')
                    begin, finish = interval(r['datum'], *parts)
                    orders = r['bestellungen_synthetisch']
                    if isinstance(orders, bool) or not isinstance(orders, (int, float)) or orders < 0 or int(orders) != orders:
                        raise ValueError('Bestellzahl muss eine nichtnegative ganze Zahl sein')
                    hours = float(r['geoeffnete_stunden_im_fenster'])
                    if not 0 <= hours <= (finish-begin).total_seconds()/3600:
                        raise ValueError('Ungültige geöffnete Stunden')
                    if hours == 0 and orders > 0:
                        self.issue('ORDERS_WHILE_CLOSED', 'Bestellungen trotz null Öffnungsstunden', source, str(n), r)
                    self.insert('demand', dict(branch_id=r['filiale_id'], date=r['datum'], start_local=begin.isoformat(),
                        end_local=finish.isoformat(), orders=int(orders), open_hours=hours, data_origin='synthetic',
                        source_id=source, source_row=n, attributes=json_text(r)), source, f'{sheet}:{n}', r)
                except (ValueError, TypeError, KeyError) as e:
                    self.reject(source, f'{sheet}:{n}', r, e)

    def pdf_zip(self, path, interim):
        from .importers.pdf import extract_zip, parse_page, parse_original_matrix
        import pymupdf as fitz
        source = self.source(path, 'historical_pdf_zip')
        try:
            files = extract_zip(path, interim / hashlib.sha256(path.read_bytes()).hexdigest()[:16])
        except (ValueError, OSError) as e:
            self.reject(source, str(path), {}, e)
            return
        if len(files) != 12:
            self.issue('PDF_COUNT', f'{len(files)} PDFs statt erwarteter 12 gefunden.', source)
        for file in files:
            try:
                pdf_source = self.source(file, 'historical_pdf')
                with fitz.open(file) as doc:
                    for index, page in enumerate(doc):
                        matrix = parse_original_matrix(page)
                        candidates, unresolved, text = matrix if matrix is not None else parse_page(page)
                        loc = f'{file.name}:Seite{index+1}'
                        self.db.execute('INSERT INTO raw_rows(source_id,sheet,row_number,payload) VALUES(?,?,?,?)',
                                        (pdf_source, file.name, index+1, json_text(text)))
                        if not candidates or unresolved:
                            self.issue('PDF_REVIEW_REQUIRED', 'PDF-Layout/Text unvollständig erkannt; manuelle Prüfung erforderlich, ggf. OCR.', pdf_source, loc, unresolved or text, 'error')
                        self.db.execute('INSERT INTO pdf_pages(source_id,page_number,entries,shifts,leaves,unresolved) VALUES(?,?,?,?,?,?)',
                            (pdf_source,index+1,len(candidates),sum(r.get('value')!='U' for r in candidates),sum(r.get('value')=='U' for r in candidates),len(unresolved)))
                        for r in candidates:
                            day = r['date']
                            if '.' in day: day = datetime.strptime(day, '%d.%m.%Y').date().isoformat()
                            employee = r.get('employee')
                            if matrix is not None:
                                matches = self.db.execute("SELECT mitarbeiter_id FROM employees WHERE nachname || ', ' || vorname=?",(r['name'],)).fetchall()
                                if len(matches)!=1:
                                    self.reject(pdf_source,loc,r,'PDF-Name nicht eindeutig exakt zuordenbar'); continue
                                employee=matches[0][0]
                            self.historical(pdf_source, loc+':'+r.get('cell',str(employee)), employee, r['branch'], day,
                                            r.get('value') if matrix is not None else r['start']+'\n'+r['end'],
                                            origin='synthetic' if 'SYNTHETISCHE' in text else 'unknown', name=r.get('name'))
            except (RuntimeError, ValueError, OSError) as e:
                self.reject(source, str(file), {}, e)


def run(raw=None, database=None, reports=None):
    from .validation import validate, report
    raw = Path(raw or ROOT/'data/raw')
    database = Path(database or ROOT/'data/processed/planning.sqlite')
    reports = Path(reports or ROOT/'reports')
    database.parent.mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)
    tmp = database.with_suffix('.tmp')
    if tmp.exists(): tmp.unlink()
    db = connect(tmp)
    try:
        db.executescript(SCHEMA)
        importer = Importer(db)
        paths = sorted(raw.rglob('*.xlsx'))
        groups = [('master', [p for p in paths if p.name.startswith('Personalstammdaten')], importer.master),
                  ('demand', [p for p in paths if p.name.startswith('Synthetische_Bestellzahlen')], importer.demand_excel),
                  ('history', [p for p in paths if p.name.startswith('Schichtplaene')], importer.schedule_excel)]
        for kind, files, method in groups:
            if not files and kind != 'history':
                importer.issue('MISSING_SOURCE', f'Quelle fehlt: {kind}', severity='error')
            for file in files:
                logging.info('Importiere %s', file.name)
                method(file)
        archives = sorted(raw.rglob('*.zip'))
        if not archives:
            importer.issue('PDF_ZIP_MISSING', 'Angekündigte PDF-ZIP fehlt; vorhandene historische Excel-Pläne importiert, sofern verfügbar.')
        for archive in archives: importer.pdf_zip(archive, database.parent.parent/'interim/pdf')
        if not groups[-1][1] and not archives:
            importer.issue('MISSING_SOURCE', 'Keine historischen Dienstpläne vorhanden', severity='error')
        from .reconciliation import reconcile, investigate
        reconcile(importer,reports)
        validate(importer)
        investigate(importer,reports)
        for table in ('branches','employees','employee_details','reference_data','historical_entries','historical_observations','pdf_pages','demand','raw_rows','quarantine','issues'):
            count = db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
            db.execute('INSERT INTO import_summary VALUES(?,?)', (table, str(count)))
        db.execute('INSERT INTO import_summary VALUES(?,?)', ('imported_at_utc', datetime.now(__import__('datetime').timezone.utc).isoformat()))
        db.commit()
        summary = report(db, reports)
        # Input bytes must still match the source manifest before promotion.
        for row in db.execute('SELECT path,sha256 FROM sources'):
            if hashlib.sha256(Path(row['path']).read_bytes()).hexdigest() != row['sha256']:
                raise RuntimeError('Rohdaten wurden während des Imports verändert')
    finally:
        db.close()
    tmp.replace(database)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw', type=Path)
    parser.add_argument('--database', type=Path)
    parser.add_argument('--reports', type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    try:
        print(json_text(run(args.raw, args.database, args.reports)))
    except Exception:
        logging.exception('Import fehlgeschlagen; bisherige Datenbank bleibt erhalten.')
        raise SystemExit(1)


if __name__ == '__main__': main()
