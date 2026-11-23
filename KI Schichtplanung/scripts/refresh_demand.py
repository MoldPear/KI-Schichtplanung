"""Validate the supplied demand workbook and archive the previous project state.

Run once before import/training. Backups live outside the recursively imported raw
directory. No workbook, personnel source, policy or test is modified here.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess

import pandas as pd

from restaurant_planning.pipeline import ROOT
from restaurant_planning.importers.excel import read_workbook, records
from restaurant_planning.models.time import clock, interval
from restaurant_planning.forecasting.data import scheduled_hours, validate_data


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def logical_digest(database, table):
    with sqlite3.connect(database) as db:
        rows = db.execute(f'SELECT * FROM {table} ORDER BY 1').fetchall()
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()


def validate_workbook(path):
    sheets = read_workbook(path)
    schedule = {}
    names = {}
    for _, row in records(sheets['FILIALEN_ANNAHMEN']):
        branch = row['filiale_id']
        if branch in schedule:
            raise ValueError('Duplicate branch assumption')
        schedule[branch] = (clock(row['oeffnet_annahme']), clock(row['schliesst_annahme'].split()[0]))
        names[branch] = row['filialname']
    if set(schedule) != {'F01', 'F02', 'F03', 'F04'}:
        raise ValueError('Expected four branches F01-F04')
    required = ['datum', 'zeitfenster_4h', 'filiale_id', 'filialname',
                'geoeffnete_stunden_im_fenster', 'bestellungen_synthetisch']
    rows = []
    missing = Counter()
    optional_blank = Counter()
    for number, row in records(sheets['BESTELLUNGEN_STUNDE']):
        for field in required:
            if row.get(field) is None or row.get(field) == '':
                missing[field] += 1
        if missing:
            raise ValueError(f'Missing required values at source row {number}: {missing}')
        optional_blank['ereignis_annahme'] += row.get('ereignis_annahme') in (None, '')
        # Source uses the typographic en dash, as does the existing importer.
        import re
        parts = re.split('[-–—]', row['zeitfenster_4h'])
        if len(parts) != 2:
            raise ValueError(f'Invalid window at row {number}')
        start, end = interval(row['datum'], *parts)
        branch = row['filiale_id']
        if branch not in schedule or row['filialname'] != names[branch]:
            raise ValueError(f'Invalid branch/name at row {number}')
        opened = row['geoeffnete_stunden_im_fenster']
        orders = row['bestellungen_synthetisch']
        if isinstance(orders, bool) or not isinstance(orders, (int, float)):
            raise ValueError(f'Non-numeric orders at row {number}')
        if opened != scheduled_hours(pd.Timestamp(start), branch, schedule):
            raise ValueError(f'Opening hours mismatch at row {number}')
        rows.append(dict(branch_id=branch, timestamp=pd.Timestamp(start), available_at=pd.Timestamp(end),
                         orders=orders, open_hours=opened, data_origin='synthetic'))
    data = pd.DataFrame(rows)
    validate_data(data)
    if len(data) != 8760 or data.timestamp.min() != pd.Timestamp('2025-11-01') or data.timestamp.max() != pd.Timestamp('2026-10-31 20:00'):
        raise ValueError('Expected exactly 8,760 windows, November 2025 through October 2026')
    grouped = data.assign(month=data.timestamp.dt.strftime('%Y-%m')).groupby(['month', 'branch_id']).orders.sum()
    summary_rows = list(records(sheets['MONATSUEBERSICHT']))
    summary_keys = [(r['monat'], r['filiale_id']) for _, r in summary_rows]
    if len(summary_keys) != 48 or len(set(summary_keys)) != 48 or set(summary_keys) != set(grouped.index):
        raise ValueError('Monthly summary must contain all 48 unique month/branch keys')
    monthly = []
    for number, row in summary_rows:
        actual = int(grouped.loc[row['monat'], row['filiale_id']])
        declared = row['bestellungen_synthetisch_summe']
        if actual != declared:
            raise ValueError(f'Monthly summary mismatch at row {number}: {actual} != {declared}')
        monthly.append(dict(month=row['monat'], branch_id=row['filiale_id'], orders=actual))
    totals = data.assign(month=data.timestamp.dt.strftime('%Y-%m')).groupby('month').orders.sum().astype(int).to_dict()
    if totals['2025-11'] != 76506 or totals['2026-10'] != 103021:
        raise ValueError(f'Endpoint monthly control totals differ: {totals}')
    return dict(status='PASS', rows=len(data), branches=sorted(schedule),
                rows_per_branch=data.groupby('branch_id').size().to_dict(),
                required_missing=dict(missing), optional_blank=dict(optional_blank),
                duplicate_keys=int(data.duplicated(['timestamp', 'branch_id']).sum()),
                opening_mismatches=0, orders_while_closed=0, monthly_summary_matches=48,
                monthly_totals=totals, monthly_branch_totals=monthly,
                opening_minutes=schedule, annual_orders=int(data.orders.sum()),
                synthetic_growth_assumption=True)


def main():
    source = ROOT/'data/raw/Bestelldaten/Synthetische_Bestellzahlen_4_Restaurants_12_Monate.xlsx'
    if not source.is_file():
        raise FileNotFoundError(source)
    candidates = list((ROOT/'data/raw').rglob('Synthetische_Bestellzahlen*.xlsx'))
    if candidates != [source]:
        raise ValueError(f'Ambiguous demand sources: {candidates}')
    database = ROOT/'data/processed/planning.sqlite'
    with sqlite3.connect(database) as db:
        old = db.execute("SELECT path,sha256 FROM sources WHERE kind='synthetic_demand'").fetchall()
    if len(old) != 1:
        raise ValueError('Expected exactly one previous demand source')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    archive = ROOT/'data/backups'/f'demand_refresh_{stamp}'
    archive.mkdir(parents=True, exist_ok=False)
    # git show is captured as bytes; PowerShell redirection would corrupt XLSX.
    relative = source.relative_to(ROOT.parent).as_posix()
    original = subprocess.run(['git', 'show', f'HEAD:{relative}'], cwd=ROOT.parent,
                              check=True, stdout=subprocess.PIPE).stdout
    if hashlib.sha256(original).hexdigest() != old[0][1]:
        raise ValueError('Git version does not match the previously imported workbook; do not proceed')
    old_copy = archive/'previous_raw'/source.name
    old_copy.parent.mkdir()
    old_copy.write_bytes(original)
    shutil.copy2(source, archive/f'new_input_{source.name}')
    protected = [p for p in (ROOT/'data/raw').rglob('*') if p.is_file()]
    protected += list((ROOT/'config').glob('*.json')) + list((ROOT/'tests').glob('*.py'))
    protected_hashes = {str(p): digest(p) for p in protected}
    # Archive all saved results before any regeneration, including code/docs
    # needed to interpret historical reports and their fixed expectations.
    for folder in ['reports', 'models', 'src', 'scripts']:
        shutil.copytree(ROOT/folder, archive/folder,
                        ignore=shutil.ignore_patterns('__pycache__', 'node_modules'))
    for path in [database, ROOT/'README.md']:
        target = archive/path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    for path in (archive/'reports').rglob('*'):
        if path.is_file() and digest(path) != digest(ROOT/path.relative_to(archive)):
            raise RuntimeError(f'Archive copy failed: {path}')
    for path in (archive/'models').glob('*'):
        if path.is_file() and digest(path) != digest(ROOT/path.relative_to(archive)):
            raise RuntimeError(f'Archive model copy failed: {path}')
    if digest(archive/'data/processed/planning.sqlite') != digest(database):
        raise RuntimeError('Database backup mismatch')
    manifest = dict(created_at_utc=stamp, archive=str(archive),
                    source_already_in_raw=True, previous_source_sha256=old[0][1],
                    new_source_sha256=digest(source),
                    protected_sha256=protected_hashes,
                    personnel_table_sha256={t: logical_digest(database, t) for t in
                        ['branches', 'employees', 'employee_details', 'historical_entries', 'historical_observations']},
                    outdated=['models/*', 'reports/phase2/*', 'reports/staffing_review/*',
                              'reports/capacity_sensitivity/*', 'reports/phase3/*',
                              'reports/phase3_2/*', 'reports/phase3_3/*', 'README.md', 'reports/test_results.md'],
                    archive_sha256={str(p.relative_to(archive)): digest(p) for p in archive.rglob('*') if p.is_file()})
    (archive/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    validation = validate_workbook(source)
    (archive/'new_input_validation.json').write_text(json.dumps(validation, ensure_ascii=False, indent=2), encoding='utf-8')
    output = ROOT/'reports/demand_refresh'
    output.mkdir(exist_ok=False)
    (output/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    (output/'input_validation.json').write_text(json.dumps(validation, ensure_ascii=False, indent=2), encoding='utf-8')
    pd.DataFrame(validation['monthly_branch_totals']).to_csv(output/'monthly_branch_totals.csv', index=False)
    print(json.dumps(dict(archive=str(archive), validation=validation), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
