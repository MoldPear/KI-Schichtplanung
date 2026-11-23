"""Create one C10 workbook, preserve original OOXML features, test native import.

The Artifact Tool authors the values in temporary storage. Only those authored
cell values are transferred to the original package, retaining every unrelated
part verbatim. The two existing table ranges expand for the appended rows.
No production DB, planner, model, app or original workbook is modified.
"""
from pathlib import Path
from collections import Counter
from copy import deepcopy, copy
from datetime import datetime, timezone
import csv
import hashlib
import json
import os
import posixpath
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from xml.sax.saxutils import escape, quoteattr

HERE = Path(__file__).resolve().parent
RUN = HERE.parent
EXP = RUN.parents[1]
ROOT = EXP.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(RUN/'audit_20261121'))
import verify_only as audit_tools  # Installs a guard against planner imports.
from openpyxl import load_workbook
from openpyxl.utils import coordinate_to_tuple, get_column_letter
from restaurant_planning.pipeline import Importer
from restaurant_planning.storage import SCHEMA
from restaurant_planning.importers.excel import read_workbook, records
from restaurant_planning.models.time import interval

RUNTIME = Path('C:/Users/Leon Kamin/.cache/codex-runtimes/codex-primary-runtime/dependencies')
NODE = RUNTIME/'node/bin/node.exe'
PROPOSAL = RUN/'audit_20261121/C10_ALLE_EXPORTE_ANPASSUNGEN.json'
SOURCE = ROOT/'data/raw/Personaldaten/Personalstammdaten_für_vier_Restaurants.xlsx'
FINAL = HERE/'Personalstammdaten_für_vier_Restaurants_C10_203_954.xlsx'
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}

def jwrite(name, value):
    with (HERE/name).open('x', encoding='utf8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, default=str)

def sheet_paths(archive):
    workbook = ET.fromstring(archive.read('xl/workbook.xml'))
    rels = ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
    targets = {r.attrib['Id']: r.attrib['Target'] for r in rels}
    def resolve(target):
        return target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/'+target)
    return {s.attrib['name']: resolve(targets[s.attrib['{'+NS['r']+'}id']])
            for s in workbook.find('m:sheets', NS)}

def authored_cells(archive):
    sst = []
    if 'xl/sharedStrings.xml' in archive.namelist():
        sst = [''.join(t.text or '' for t in si.iter('{'+NS['m']+'}t'))
               for si in ET.fromstring(archive.read('xl/sharedStrings.xml'))]
    out = {}
    for name, path in sheet_paths(archive).items():
        for cell in ET.fromstring(archive.read(path)).findall('.//m:sheetData/m:row/m:c', NS):
            kind = cell.get('t')
            if kind == 'inlineStr':
                value = ''.join(t.text or '' for t in cell.iter('{'+NS['m']+'}t'))
            else:
                vv = cell.find('m:v', NS)
                raw = vv.text if vv is not None else None
                value = sst[int(raw)] if kind == 's' else raw if kind in {'str', 'e'} else (
                    bool(int(raw)) if kind == 'b' else float(raw) if raw is not None else None)
            out[name, cell.attrib['r']] = value
    return out

def cell_xml(address, value, attributes):
    attrs = {k: v for k, v in attributes.items() if k != 't'}
    attrs['r'] = address
    kind = 'inlineStr' if isinstance(value, str) else 'b' if isinstance(value, bool) else None
    if kind:
        attrs['t'] = kind
    start = '<c' + ''.join(' '+k+'='+quoteattr(str(v)) for k, v in attrs.items()) + '>'
    if isinstance(value, str):
        contents = '<is><t xml:space="preserve">'+escape(value)+'</t></is>'
    elif isinstance(value, bool):
        contents = '<v>'+str(int(value))+'</v>'
    elif isinstance(value, (int, float)):
        contents = '<v>'+str(value)+'</v>'
    elif value is None:
        contents = ''
    else:
        raise TypeError(type(value))
    return start+contents+'</c>'

def assemble(source, stage, target, proposal):
    with zipfile.ZipFile(source) as original_zip, zipfile.ZipFile(stage) as authored_zip:
        values = authored_cells(authored_zip)
        parts = {info.filename: original_zip.read(info.filename) for info in original_zip.infolist()}
        paths = sheet_paths(original_zip)
        changed_parts = []
        for sheet in sorted({c['sheet'] for c in proposal['cells']}):
            path = paths[sheet]
            xml = parts[path].decode('utf8')
            tree = ET.fromstring(parts[path])
            existing = {c.attrib['r']: c for c in tree.findall('.//m:sheetData/m:row/m:c', NS)}
            last = max(int(r.attrib['r']) for r in tree.findall('m:sheetData/m:row', NS))
            changes = [c for c in proposal['cells'] if c['sheet'] == sheet]
            appends = {}
            for change in changes:
                address = change['cell']
                value = values[sheet, address]
                assert value == change['new'], (sheet, address, value, change['new'])
                # Preserve integer values where the approved JSON specifies integers.
                value = change['new']
                row, col = coordinate_to_tuple(address)
                if row <= last:
                    old_cell = existing[address]
                    new_cell = cell_xml(address, value, old_cell.attrib)
                    pattern = r'<c\b[^>]*\br="'+re.escape(address)+r'"[^>]*(?:/>|>.*?</c>)'
                    xml, n = re.subn(pattern, lambda _: new_cell, xml, count=1, flags=re.S)
                    assert n == 1, address
                else:
                    # New rows retain the corresponding last source row's styles.
                    template = existing.get(f'{get_column_letter(col)}{last}')
                    attributes = template.attrib if template is not None else {}
                    appends.setdefault(row, []).append((col, cell_xml(address, value, attributes)))
            if appends:
                assert sorted(appends) == list(range(last+1, max(appends)+1))
                new_rows = ''.join('<row r="'+str(row)+'" spans="1:6">'+''.join(
                    xml_cell for _, xml_cell in sorted(appends[row]))+'</row>' for row in sorted(appends))
                assert xml.count('</sheetData>') == 1
                xml = xml.replace('</sheetData>', new_rows+'</sheetData>')
                old_dimension = tree.find('m:dimension', NS).attrib['ref']
                new_dimension = re.sub(r'\d+$', str(max(appends)), old_dimension)
                xml, n = re.subn(r'(<dimension\b[^>]*\bref=")'+re.escape(old_dimension)+r'(")',
                                 lambda m: m[1]+new_dimension+m[2], xml, count=1)
                assert n == 1
                # Extend only the existing table owned by this worksheet.
                table_name = 'T_Qualifikationen' if sheet == 'Qualifikationen' else 'T_Verfuegbarkeit'
                matched = []
                for part, payload in parts.items():
                    if part.startswith('xl/tables/') and part.endswith('.xml'):
                        table = ET.fromstring(payload)
                        if table.get('name') == table_name:
                            old_ref = table.attrib['ref']
                            new_ref = re.sub(r'\d+$', str(max(appends)), old_ref)
                            data = payload.decode('utf8')
                            data = data.replace('ref="'+old_ref+'"', 'ref="'+new_ref+'"')
                            parts[part] = data.encode('utf8')
                            matched.append(part)
                assert len(matched) == 1
                changed_parts.extend(matched)
            parts[path] = xml.encode('utf8')
            ET.fromstring(parts[path])
            changed_parts.append(path)
        assert len(changed_parts) == 5
        assert not target.exists()
        with zipfile.ZipFile(target, 'x') as out:
            for info in original_zip.infolist():
                out.writestr(copy(info), parts[info.filename])
        with zipfile.ZipFile(target) as out:
            assert out.testzip() is None
            assert out.namelist() == original_zip.namelist()
            actual_parts = [p for p in out.namelist() if out.read(p) != original_zip.read(p)]
            assert sorted(actual_parts) == sorted(changed_parts)
    return changed_parts

def verify_workbook(proposal):
    old = load_workbook(SOURCE, data_only=False)
    new = load_workbook(FINAL, data_only=False)
    expected = {(c['sheet'], c['cell']): c for c in proposal['cells']}
    assert len(expected) == 954
    assert old.sheetnames == new.sheetnames
    actual = set()
    for old_sheet, sheet in zip(old, new):
        source_last_row = old_sheet.max_row
        assert old_sheet.max_column == sheet.max_column
        for name in ['freeze_panes', 'sheet_state']:
            assert getattr(old_sheet, name) == getattr(sheet, name)
        assert list(map(str, old_sheet.merged_cells.ranges)) == list(map(str, sheet.merged_cells.ranges))
        assert list(old_sheet.tables) == list(sheet.tables)
        for row in sheet:
            for cell in row:
                previous = old_sheet[cell.coordinate]
                key = sheet.title, cell.coordinate
                if previous.value != cell.value:
                    actual.add(key)
                    assert key in expected, ('Unexpected change', key)
                    change = expected[key]
                    assert previous.value == change['old'] and cell.value == change['new']
                    if isinstance(change['new'], (int, float)):
                        assert cell.data_type == 'n' and isinstance(cell.value, (int, float))
                    elif isinstance(change['new'], str):
                        assert cell.data_type == 's' and isinstance(cell.value, str)
                if coordinate_to_tuple(cell.coordinate)[0] <= source_last_row:
                    assert previous.style_id == cell.style_id
                    assert previous.number_format == cell.number_format
        assert old_sheet.auto_filter == sheet.auto_filter
    assert actual == set(expected)
    people = list(new['Mitarbeitende'].values)
    ids = [r[0] for r in people[1:] if r[0] is not None]
    original_ids = [r[0] for r in list(old['Mitarbeitende'].values)[1:] if r[0] is not None]
    assert len(ids) == len(set(ids)) == 173 and ids == original_ids
    assert new['Qualifikationen'].max_row == new['Verfügbarkeit'].max_row == 929
    assert new['Qualifikationen'].tables['T_Qualifikationen'].ref == 'A1:F929'
    assert new['Verfügbarkeit'].tables['T_Verfuegbarkeit'].ref == 'A1:F929'
    formulas = [(s.title, c.coordinate, c.value) for s in new for row in s for c in row if c.data_type == 'f']
    assert formulas == [(s.title, c.coordinate, c.value) for s in old for row in s for c in row if c.data_type == 'f']
    old.close()
    new.close()
    # None of the changed input columns is referenced by the existing 18 formulas.
    cached_old = load_workbook(SOURCE, data_only=True)
    cached_new = load_workbook(FINAL, data_only=True)
    for s, address, _ in formulas:
        assert cached_old[s][address].value == cached_new[s][address].value
    assert cached_new['START']['B9'].value == 173
    cached_old.close()
    cached_new.close()
    return dict(employees=173, employee_ids_preserved=True, sheets_preserved=13,
                exactly_changed_cells=len(actual), formulas_preserved=len(formulas),
                original_styles_filters_views_and_package_parts_preserved=True,
                appended_qualifications=6, appended_availability=142,
                expanded_existing_tables=['T_Qualifikationen', 'T_Verfuegbarkeit'])

def native_import(proposal):
    database = HERE/'C10_native_import_test.sqlite'
    assert not database.exists()
    db = sqlite3.connect(database)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    imp = Importer(db)
    imp.master(FINAL)  # Real importer and native workbook reader; no adapter.
    db.commit()
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert not db.execute('PRAGMA foreign_key_check').fetchall()
    errors = [dict(r) for r in db.execute("SELECT * FROM issues WHERE severity='error'")]
    quarantine = [dict(r) for r in db.execute('SELECT * FROM quarantine')]
    assert not errors and not quarantine
    rows = read_workbook(FINAL)
    personnel = {r['mitarbeiter_id']: r for _, r in records(rows['Mitarbeitende'])}
    imported_people = {r['mitarbeiter_id']: json.loads(r['attributes']) for r in db.execute('SELECT * FROM employees')}
    assert personnel == imported_people and len(personnel) == 173
    categories = ['Qualifikationen', 'Verfügbarkeit', 'Schulzeiten', 'Standortwechsel',
                  'Abwesenheiten', 'Schulungen', 'Abrufvereinbarungen', 'Abruf-Referenzfenster']
    for category in categories:
        expected = Counter(audit_tools.rv.canonical(r) for _, r in records(rows[category]))
        actual = Counter(audit_tools.rv.canonical(json.loads(r[0])) for r in db.execute(
            'SELECT attributes FROM employee_details WHERE category=?', (category,)))
        assert expected == actual, category
    ref_categories = set(rows)-set(categories)-{'Mitarbeitende', 'Filialen'}
    for category in ref_categories:
        expected = Counter(audit_tools.rv.canonical(r) for _, r in records(rows[category]))
        actual = Counter(audit_tools.rv.canonical(json.loads(r[0])) for r in db.execute(
            'SELECT attributes FROM reference_data WHERE category=?', (category,)))
        assert expected == actual, category
    branches = [r[0] for r in db.execute('SELECT filiale_id FROM branches')]
    assert len(branches) == 4
    availability = [r for _, r in records(rows['Verfügbarkeit'])]
    for r in availability:
        interval('2026-11-16', r['verfuegbar_ab'], r['verfuegbar_bis'], r['bis_folgetag'] == 'Ja')
        assert r['wochentag'] in audit_tools.rv.sc.DAYS and r['bis_folgetag'] in {'Ja', 'Nein'}
        assert r['mitarbeiter_id'] in personnel
    qualifications = [r for _, r in records(rows['Qualifikationen'])]
    for r in qualifications:
        assert r['mitarbeiter_id'] in personnel and isinstance(r['niveau'], (int, float))
        assert 0 <= r['niveau'] <= 4 and r['status'] in {'Aktiv', 'Inaktiv'}
    for r in personnel.values():
        assert 0 <= r['flex_untergrenze_stunden'] <= r['vertragsstunden_woche'] <= r['flex_obergrenze_stunden'] <= 48
    expected_tables = audit_tools.rv.source_tables(FINAL)
    expected_people = audit_tools.rv.as_people(expected_tables)
    measured = audit_tools.read(RUN/'C10_reduced_confirmed/personnel.json')
    measured['M0018']['attributes']['flex_obergrenze_stunden'] = 35
    measured['M0079']['attributes']['flex_obergrenze_stunden'] = 22.5
    assert not audit_tools.rv.same_people(expected_people, measured, expected_tables)
    counts = {table: db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]
              for table in ['employees', 'branches', 'employee_details', 'reference_data', 'raw_rows', 'quarantine']}
    issues = [dict(r) for r in db.execute('SELECT severity,code,message FROM issues')]
    result = dict(test_database=str(database), native_importer='Importer.master', adapter_used=False,
        native_workbook_reader_used=True, all_personnel_attributes_and_detail_rows_exact=True,
        all_reference_rows_exact=True, counts=counts, error_count=len(errors), quarantine=quarantine,
        issues=issues, database_integrity='ok', foreign_key_violations=0,
        scope='Vollständiger nativer Stammdatenimport der neuen Excel. Keine Neuimporte von Historie/Bestellungen und keine Gesamtpipeline mit Modell-/Planungsschritten.')
    db.close()
    return result

def main():
    resume = '--resume-existing' in sys.argv
    assert FINAL.exists() if resume else not FINAL.exists()
    proposal = audit_tools.read(PROPOSAL)
    assert len(proposal['changes']) == 203 and len(proposal['cells']) == 954
    assert audit_tools.sha(SOURCE) == proposal['source_excel_sha256']
    before = audit_tools.rv.sc.protected()
    exp_before = audit_tools.inventory(EXP, HERE)
    git_before = audit_tools.inventory(ROOT.parent/'.git')
    print('Schutzdateien erfasst; 203 Anpassungen/954 Zellen geprüft.', flush=True)
    if resume:
        # The first attempt wrote and CRC-checked the new output before a
        # comparison failed due to mutated in-memory ZipInfo objects. Reopen
        # both read-only and verify that output, without overwriting it.
        with zipfile.ZipFile(SOURCE) as source_zip, zipfile.ZipFile(FINAL) as final_zip:
            assert source_zip.testzip() is None and final_zip.testzip() is None
            assert source_zip.namelist() == final_zip.namelist()
            parts = [p for p in final_zip.namelist() if source_zip.read(p) != final_zip.read(p)]
            assert set(parts) == {'xl/worksheets/sheet2.xml', 'xl/worksheets/sheet3.xml',
                                 'xl/worksheets/sheet4.xml', 'xl/tables/table2.xml', 'xl/tables/table3.xml'}
        print('Vorhandene neue Ausgabedatei CRC-/Paketprüfung bestanden; keine Überschreibung.', flush=True)
    else:
        temporary = Path(tempfile.mkdtemp(prefix='c10_excel_'))
        junction = temporary/'node_modules'
        command = 'New-Item -ItemType Junction -Path '+quote_ps(str(junction))+' -Target '+quote_ps(str(RUNTIME/'node/node_modules'))+' | Out-Null'
        subprocess.run(['powershell.exe', '-NoProfile', '-Command', command], check=True)
        builder = temporary/'workbook_builder.mjs'
        shutil.copyfile(HERE/'workbook_builder.mjs', builder)
        config = dict(source=str(SOURCE), proposal=str(PROPOSAL), stage=str(temporary/'authored.xlsx'))
        (temporary/'config.json').write_text(json.dumps(config), encoding='utf8')
        subprocess.run([str(NODE), str(builder), str(temporary/'config.json')], check=True)
        parts = assemble(SOURCE, Path(config['stage']), FINAL, proposal)
    workbook_checks = verify_workbook(proposal)
    print('Neue Excel: exakt 954 Zelländerungen, 173 IDs, 13 Blätter erhalten.', flush=True)
    imported = native_import(proposal)
    print('Nativer Excel-Import in separater Testdatenbank bestanden.', flush=True)
    sidecar = dict(scenario='C10', excel_file=FINAL.name, excel_sha256=audit_tools.sha(FINAL),
        applicability='Synthetic scenario for week 2026-11-16 through 2026-11-22. Not retroactive.',
        effective_from='2026-11-16', effective_from_supported_by_current_import=False,
        qualifications_and_availability_metadata=[dict(employee_id=c['employee_id'], sheet=c['sheet'],
            action=c['action'], key=c['new'].get('qualifikation_code', c['new'].get('wochentag')),
            full_scenario_row=c['new']) for c in proposal['changes'] if isinstance(c['new'], dict)],
        held_reserve=audit_tools.read(RUN/'C10_reduced_confirmed/held_reserve.json'),
        leave_credits=audit_tools.read(RUN/'C10_reduced_confirmed/leave_credits.json'),
        reserve_supported_by_current_master_import=False,
        current_consumer_applies_qualification_or_availability_validity=False,
        note='Beigefügt zur vollständigen Dokumentation, wird vom bestehenden Excel-Stammdatenimport nicht automatisch übernommen. Keine neue Struktur in der Excel.')
    assert sum(r['net_hours'] for r in sidecar['held_reserve']) == 57
    jwrite('C10_ERFORDERLICHE_METADATEN.json', sidecar)
    integrity = dict(protected_file_count=len(before), protected_changed=audit_tools.diffs(before, audit_tools.rv.sc.protected()),
        preexisting_experiment_changed=audit_tools.diffs(exp_before, audit_tools.inventory(EXP, HERE)),
        git_changed=audit_tools.diffs(git_before, audit_tools.inventory(ROOT.parent/'.git')),
        original_excel_unchanged=audit_tools.sha(SOURCE) == proposal['source_excel_sha256'])
    assert not integrity['protected_changed'] and not integrity['preexisting_experiment_changed'] and not integrity['git_changed']
    checks = dict(created_at=datetime.now(timezone.utc).isoformat(), source=str(SOURCE),
        requested_source_path_absent=str(ROOT/'data/raw/Personalstammdaten_für_vier_Restaurants.xlsx'),
        source_sha256=audit_tools.sha(SOURCE), proposal_sha256=audit_tools.sha(PROPOSAL),
        excel=str(FINAL), excel_sha256=audit_tools.sha(FINAL), logical_changes=203,
        workbook_checks=workbook_checks, modified_OOXML_parts=parts, native_import=imported,
        metadata_support=dict(excel_headers_preserved=True, reserve_auto_import=False,
            per_row_qualification_availability_effective_from=False,
            call_contract_existing_gueltig_ab_unchanged=True,
            generic_json_storage_is_not_semantic_enforcement=True,
            sidecar='C10_ERFORDERLICHE_METADATEN.json'),
        integrity=integrity, no_planning_runs=True, no_production_write=True,
        visual_verification='Pending final Artifact Tool render of affected ranges')
    jwrite('EXCEL_UND_IMPORT_PRUEFUNG.json', checks)
    with (HERE/'ERGEBNIS.txt').open('x', encoding='utf8') as f:
        f.write('C10-PERSONALSTAMMDATEN: NEUE EXCEL UND NATIVER IMPORTTEST\n\n'
            +str(FINAL)+'\n\n'
            +'203 geprüfte Anpassungen mit exakt 954 veränderten Zellen umgesetzt.\n'
            +'173 Mitarbeitende und alle IDs unverändert. Alle 13 Originalblätter, Spalten, 18 Formeln, Formatierungen, Filter, Fenster und Tabellen erhalten.\n'
            +'Nur die bestehenden Qualifikations-/Verfügbarkeitstabellen wurden bis Zeile 929 erweitert. Keine neuen Protokollblätter oder Alt-/Neu-Spalten.\n'
            +'Nativer Stammdatenimport der tatsächlichen XLSX mit bestehendem Importer.master und Original-Excel-Reader erfolgreich.\n'
            +'Separate Testdatenbank: C10_native_import_test.sqlite. Keine Importfehler, keine Quarantäne, keine Fremdschlüsselverletzungen.\n'
            +'Alle Mitarbeiterattribute, Detail- und Referenzzeilen exakt mit der Excel abgeglichen. Kein Importadapter verwendet.\n'
            +'Die vorhandenen MASTER_SNAPSHOT-/SYNTHETIC_MASTER-Hinweise sind keine Importfehler.\n\n'
            +'HINDERNISSE FÜR EINE SPÄTERE ÜBERNAHME\n'
            +'Der aktuelle Stammdatenimport hat keine Semantik für die 57h gehaltene Reserve. Verfügbarkeit ist keine Reservebuchung.\n'
            +'Für Qualifikationen und Verfügbarkeiten fehlen zeilenbezogene Gültigkeitsfelder und ihre Auswertung.\n'
            +'Insbesondere Gültigkeit ab 16.11.2026 wird nicht automatisch übernommen; die bestehenden Abrufvertrags-Gültigkeiten lösen dieses Problem nicht.\n'
            +'Generische JSON-Felder könnten Zusatzinformationen speichern, erzwingen aber weder Reservierung noch zeitliche Gültigkeit.\n'
            +'C10_ERFORDERLICHE_METADATEN.json sichert die Szenariowerte, Reserve und Urlaubsgutschriften separat; der Import verarbeitet diese Datei derzeit nicht.\n'
            +'Die Excel ist technisch vollständig importierbar. Der vollständige C10-Planungskontext ist durch den bestehenden Excel-Import allein nicht reproduzierbar.\n'
            +'Vor Übernahme: Datenmodell/Import für Reserve und Gültigkeit ausdrücklich festlegen, Produktivprofil mit 1440-Minuten-Startabstand abgleichen, Nachbarwochen/Verträge/Zusagen/Qualifikationen prüfen.\n'
            +'C10-Grundplan besitzt weiterhin Mengen-/Rollen-/Mindestlücken und weiche Vertragsunterdeckungen. Keine Produktivfreigabe und keine Garantie neuer Suchergebnisse.\n\n'
            +'Originaldateien, Historie, Bestellungen, produktive Datenbank, Modelle, Solver, Streamlit und bestehende Experimentergebnisse unverändert.\n'
            +'Keine neuen Schichtplanberechnungen, kein Commit und kein Push.\n')
    jwrite('DATEIEN_SHA256.json', {p.name: audit_tools.sha(p) for p in HERE.iterdir() if p.is_file()})
    print('Datei:', FINAL, flush=True)
    print('Import: vollständig für Excel-Stammdaten; 173 Mitarbeitende, keine Fehler/Quarantäne.', flush=True)
    print('C10-Gesamtkontext: Reserve und neue Gültigkeitsangaben werden derzeit nicht automatisch importiert. Sidecar beigefügt.', flush=True)

def quote_ps(value):
    return "'"+value.replace("'", "''")+"'"

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    main()
