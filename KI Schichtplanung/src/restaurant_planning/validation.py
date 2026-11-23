"""Strukturelle Prüfungen, fachliche Konflikte und lesbarer Prüfbericht."""
import csv
import json
from collections import Counter, defaultdict
from datetime import date, timedelta


def validate(importer):
    db = importer.db
    issue = importer.issue
    for row in db.execute('PRAGMA foreign_key_check').fetchall():
        issue('INVALID_LINK', str(tuple(row)), severity='error')
    branches = [r[0] for r in db.execute('SELECT filiale_id FROM branches')]
    if len(branches) != 4:
        issue('BRANCH_COUNT', f'{len(branches)} statt vier Restaurants', severity='error')
    employees = db.execute('SELECT COUNT(*) FROM employees').fetchone()[0]
    if employees != 173:
        issue('EMPLOYEE_COUNT', f'{employees} statt angekündigter 173 Mitarbeitenden')
    for row in db.execute('SELECT mitarbeiter_id,vorname,nachname FROM employees'):
        for category in ('Qualifikationen','Verfügbarkeit','Standortwechsel','Schulungen'):
            if not db.execute('SELECT 1 FROM employee_details WHERE mitarbeiter_id=? AND category=?',
                              (row[0], category)).fetchone():
                issue('MISSING_EMPLOYEE_DETAIL', f'{row[0]}: keine {category}', location=row[0])
    for row in db.execute('SELECT vorname,nachname,COUNT(*) n FROM employees GROUP BY vorname,nachname HAVING n>1'):
        issue('DUPLICATE_NAME', 'Gleicher Name mit verschiedenen IDs; keine automatische Zusammenführung.', payload=dict(row))
    for r in db.execute("""SELECT e.mitarbeiter_id,e.vertrag_seit,MIN(h.date) first_date,COUNT(*) entries
                            FROM employees e JOIN historical_entries h ON h.employee_id=e.mitarbeiter_id
                            WHERE h.date<substr(e.vertrag_seit,1,10) AND h.kind='shift'
                            GROUP BY e.mitarbeiter_id"""):
        issue('HISTORY_BEFORE_CONTRACT', 'Historische Schichten liegen vor dem angegebenen Vertragsbeginn. Frühere Verträge oder rückwirkende Gültigkeit sind nicht belegt.',
              location=r['mitarbeiter_id'], payload=dict(r))
    contracts = {r['reference_id']: r['mitarbeiter_id'] for r in db.execute(
        "SELECT * FROM employee_details WHERE category='Abrufvereinbarungen'")}
    for r in db.execute("SELECT * FROM employee_details WHERE category='Abruf-Referenzfenster'").fetchall():
        if contracts.get(r['reference_id']) != r['mitarbeiter_id']:
            issue('INVALID_ON_CALL_LINK', 'Referenzfenster passt nicht zur Abrufvereinbarung', r['source_id'],
                  str(r['source_row']), dict(r), 'error')
    for r in db.execute('SELECT * FROM employees'):
        attributes = json.loads(r['attributes'])
        ref = attributes.get('abrufvereinbarung_id')
        if ref and contracts.get(ref) != r['mitarbeiter_id']:
            issue('INVALID_ON_CALL_LINK', 'Mitarbeitende und Abrufvereinbarung widersprechen sich.',
                  r['source_id'], r['mitarbeiter_id'], attributes, 'error')
    grouped = defaultdict(list)
    for r in db.execute("SELECT * FROM historical_entries WHERE kind='shift' ORDER BY start_local"):
        for old in grouped[r['employee_id']]:
            if old['end_local'] > r['start_local']:
                issue('OVERLAPPING_SHIFTS', 'Zeitlich überlappende historische Schichten', r['source_id'],
                      r['location'], dict(previous=old['id'], current=r['id']), 'error')
        grouped[r['employee_id']] = [old for old in grouped[r['employee_id']] if old['end_local'] > r['start_local']] + [r]
    leave = defaultdict(set)
    for r in db.execute("SELECT * FROM historical_entries WHERE kind='simulated_leave'"):
        leave[r['employee_id']].add(r['date'])
    for r in db.execute("SELECT * FROM historical_entries WHERE kind='shift'"):
        days = {r['date']}
        if r['end_local'][11:16] != '00:00': days.add(r['end_local'][:10])
        if days & leave[r['employee_id']]:
            issue('SHIFT_ON_LEAVE', 'Historische Schicht überschneidet modellierten U-Tag.',
                  r['source_id'], r['location'], dict(r), 'error')
    # Abwesenheiten dürfen beantragt sein; Überschneidung ist ein Prüfhinweis, keine automatische Löschung.
    absences = defaultdict(list)
    for r in db.execute("SELECT * FROM employee_details WHERE category='Abwesenheiten' ORDER BY start_value"):
        for old in absences[r['mitarbeiter_id']]:
            if old['end_value'] >= r['start_value']:
                issue('OVERLAPPING_ABSENCE', 'Überlappende Abwesenheitseinträge; Status und Typ manuell prüfen.',
                      r['source_id'], f"Abwesenheiten:{r['source_row']}", dict(previous=old['reference_id'], current=r['reference_id']))
        absences[r['mitarbeiter_id']].append(r)
    for r in db.execute("SELECT * FROM employee_details WHERE category='Schulungen'"):
        a = json.loads(r['attributes'])
        try:
            previous = date.fromisoformat(a['letzte_unterweisung'][:10])
            upcoming = date.fromisoformat(a['naechste_interne_pruefung'][:10])
            if upcoming < previous: raise ValueError('Prüfung liegt vor Unterweisung')
        except (ValueError, KeyError, TypeError) as error:
            issue('INVALID_TRAINING_DATE', str(error), r['source_id'], str(r['source_row']), a, 'error')
    # Vollständigkeit der erwarteten zwölf Monate und sechs Nachfragefenster pro Tag/Filiale.
    start, end = date(2025,11,1), date(2026,10,31)
    observed = {(r[0], r[1]): r[2] for r in db.execute('SELECT branch_id,date,COUNT(*) FROM demand GROUP BY branch_id,date')}
    missing = []
    for branch in branches:
        day = start
        while day <= end:
            if observed.get((branch, day.isoformat()), 0) != 6:
                missing.append((branch, day.isoformat(), observed.get((branch, day.isoformat()), 0)))
            day += timedelta(days=1)
    if missing: issue('DEMAND_COVERAGE', f'{len(missing)} Filialtage ohne genau sechs Nachfragefenster.', payload=missing, severity='error')
    for r in db.execute('SELECT * FROM demand'):
        start_hour = int(r['start_local'][11:13])
        if start_hour not in (0,4,8,12,16,20) or r['start_local'][14:19] != '00:00' or r['end_local'][14:19] != '00:00':
            issue('INVALID_DEMAND_GRID', 'Nachfragefenster liegt nicht auf dem 4-Stunden-Raster.', r['source_id'], str(r['source_row']), dict(r), 'error')
        from datetime import datetime
        if (datetime.fromisoformat(r['end_local'])-datetime.fromisoformat(r['start_local'])).total_seconds()!=14400:
            issue('INVALID_DEMAND_DURATION', 'Nachfragefenster dauert nicht vier lokale Stunden.', r['source_id'], str(r['source_row']), dict(r), 'error')
    for branch in branches:
        months = {r[0] for r in db.execute('SELECT DISTINCT substr(date,1,7) FROM historical_entries WHERE branch_id=?', (branch,))}
        if len(months) != 12: issue('HISTORY_COVERAGE', f'{branch}: {len(months)} statt zwölf Monate mit Einträgen.', severity='error')
    # Vergleich archivierter Monatssummen mit tatsächlichem importierten Detailbestand.
    totals = {(r[0],r[1]):r[2] for r in db.execute('SELECT substr(date,1,7),branch_id,SUM(orders) FROM demand GROUP BY 1,2')}
    for row in db.execute("SELECT * FROM reference_data WHERE category='MONATSUEBERSICHT'"):
        a = json.loads(row['attributes'])
        if totals.get((a.get('monat'),a.get('filiale_id'))) != a.get('bestellungen_synthetisch_summe'):
            issue('MONTHLY_TOTAL_MISMATCH','Archivierte Monatssumme widerspricht Detaildaten.',row['source_id'],str(row['source_row']),a,'error')
    issue('NO_DEMAND_TARGET', 'Historische Planbesetzung ist kein bestätigter optimaler Personalbedarf. Ein fachlich validiertes Ziel für die Personalbedarfsprognose fehlt.', severity='warning')
    issue('RULES_UNVERIFIED', 'Regeltexte und Parameter wurden als Quelldaten importiert. Rechtliche Grenzwerte sind nicht validiert und werden nicht ausgeführt.', severity='info')


def report(db, directory):
    issues = [dict(r) for r in db.execute('SELECT * FROM issues ORDER BY severity,code,id')]
    counts = dict(db.execute('SELECT name,value FROM import_summary'))
    result = dict(counts=counts, issues_by_code=dict(Counter(r['code'] for r in issues)),
                  issues_by_severity=dict(Counter(r['severity'] for r in issues)), issues=issues,
                  sources=[dict(r) for r in db.execute('SELECT * FROM sources')])
    (directory/'validation.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    with (directory/'validation.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['id','severity','code','source_id','location','message','payload'])
        writer.writeheader()
        writer.writerows(issues)
    lines = ['# Validierungsbericht – Phase 1', '',
             'Alle vorhandenen Quellen sind als synthetisch gekennzeichnet. Historische Pläne sind keine Ist-Zeiten und kein optimales Bedarfslabel.', '',
             '## Importierte Datensätze', '', '| Tabelle | Anzahl |', '|---|---:|']
    lines += [f'| {k} | {v} |' for k,v in counts.items()]
    lines += ['', '## Auffälligkeiten', '', '| Code | Anzahl |', '|---|---:|']
    lines += [f'| {k} | {v} |' for k,v in result['issues_by_code'].items()]
    comparison_path=directory/'reconciliation.json'
    if comparison_path.exists():
        comparison=json.loads(comparison_path.read_text(encoding='utf-8'))
        lines += ['', '## Quellenabgleich und maßgebliche Historie', '',
                  f"{comparison['pdf_files']} PDFs, {comparison['pdf_pages']} Seiten; {comparison['pdf_unresolved']} ungeklärte Parserbefunde.",
                  f"Excel: {comparison['excel_shifts']} Schichten. PDF: {comparison['pdf_shifts']} Schichten. Exakt identisch: {comparison['matched_shifts']}; identische U-Einträge: {comparison['matched_leave']}.",
                  f"Nur Excel: {comparison['excel_only']}; nur PDF: {comparison['pdf_only']} (einschließlich U-Einträgen).",comparison['policy'],
                  'Vergleich auf Mitarbeiter-ID, Filial-ID, Datum, Eintragsart und vollständigem Beginn/Ende einschließlich Folgetag. PDF-Namen werden ausschließlich bei eindeutiger exakter Stammdatenübereinstimmung zugeordnet.',
                  'Die Monats-/Filialübersicht steht in reconciliation_monthly.csv; Abweichungen in reconciliation_differences.csv, Seitennachweise in pdf_pages.csv. Vollständiger Abgleich: reconciliation.json.',
                  '', '## Untersuchte Befunde und Trainingseignung', '',
                  'Siehe investigation.md sowie die Einzelbelege mit beiden Quellpositionen in investigation.csv und investigation.json.',
                  'Für Training des erforderlichen Personalbedarfs noch nicht freigegeben: bestätigte Bedarfslabels fehlen. Für einen rein synthetischen Nachfrage-Demonstrator bedingt geeignet, mit zeitlicher Validierung und Merkmalen, die beim Prognosezeitpunkt bekannt sind.']
    lines += ['', 'Vollständige Einzelbefunde inklusive Quellzeile stehen in validation.csv und validation.json.', '',
              '## Grenzen', '', 'Stammdaten gelten zum 01.11.2026. Historische Gültigkeiten sind nicht belegt. Keine rückwirkende Rechts-, Ruhezeit-, Vertrags- oder Verfügbarkeitsprüfung.',
              'Lokale Zeiten: Europe/Berlin. Schichtende vor Beginn bedeutet Folgetag; gleiche Zeiten werden ohne expliziten Tageswechsel abgewiesen. DST-Mehrdeutigkeiten bleiben markiert.',
              'PDF-Erkennung wurde am gelieferten Layout und mit isolierten Prüffällen geprüft. Unbekannte Layouts und Bild-PDFs erfordern weiterhin manuelle Prüfung/OCR.',
              'Regelparameter bleiben unbestätigte Quelldaten. Synthetische Nachfrage kann kein Produktionsmodell validieren.']
    (directory/'validation.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    return {k:v for k,v in result.items() if k not in ('issues','sources')}
