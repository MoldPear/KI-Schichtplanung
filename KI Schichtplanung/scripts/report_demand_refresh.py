"""Consolidate the demand-refresh evidence without changing input assumptions."""
import csv
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pandas as pd

from restaurant_planning.pipeline import ROOT
from refresh_demand import logical_digest, digest


def table(frame):
    return '\n'.join(['| '+' | '.join(frame.columns)+' |',
                      '|'+'|'.join(['---']*len(frame.columns))+'|',
                      *['| '+' | '.join(f'{x:.3f}' if isinstance(x, float) else str(x) for x in row)+' |'
                        for row in frame.itertuples(index=False, name=None)]])


def main():
    out = ROOT/'reports/demand_refresh'
    manifest = json.loads((out/'manifest.json').read_text(encoding='utf-8'))
    archive = Path(manifest['archive'])
    validation = json.loads((out/'input_validation.json').read_text(encoding='utf-8'))
    protected = {p: digest(Path(p)) == h for p, h in manifest['protected_sha256'].items()}
    logical = {t: logical_digest(ROOT/'data/processed/planning.sqlite', t) == h
               for t, h in manifest['personnel_table_sha256'].items()}
    if not all(protected.values()) or not all(logical.values()):
        raise RuntimeError('Protected raw inputs, scenarios, original tests or personnel tables changed')
    junit = ET.parse(out/'tests.xml').getroot()
    suites = list(junit.iter('testsuite'))
    tests = {k: sum(int(s.get(k, 0)) for s in suites) for k in ['tests', 'failures', 'errors', 'skipped']}
    tests['passed'] = tests['tests'] - tests['failures'] - tests['errors'] - tests['skipped']
    first = ET.parse(out/'first_tests.xml').getroot().find('testsuite').attrib
    failures = []
    for case in junit.iter('testcase'):
        fault = case.find('failure')
        if fault is None:
            fault = case.find('error')
        if fault is not None:
            failures.append(dict(test=f"{case.get('classname')}.{case.get('name')}",
                                 message=fault.get('message', ''), detail=fault.text or ''))
    (out/'test_failures.json').write_text(json.dumps(failures, ensure_ascii=False, indent=2), encoding='utf-8')
    metrics = pd.read_csv(ROOT/'reports/phase2/metrics.csv')
    overall = metrics[(metrics.branch_id == 'All') & metrics.model.isin(['random_forest', 'historical_mean'])]
    predictions = pd.read_csv(ROOT/'reports/phase2/evaluation_predictions.csv')
    monthly_forecast = predictions[predictions.split == 'test'].groupby('model').agg(
        actual_orders=('orders', 'sum'), predicted_orders=('predicted_orders', 'sum')).reset_index()
    monthly_forecast['signed_bias_pct'] = 100*(monthly_forecast.predicted_orders/monthly_forecast.actual_orders-1)
    future = pd.read_csv(ROOT/'reports/capacity_sensitivity/future_week_comparison.csv')
    sensitivity = future.pivot(index='rate', columns='branch_id', values='scenario_hours')
    sensitivity['Gesamt'] = sensitivity.sum(axis=1)
    sensitivity = sensitivity.reset_index()
    monthly = pd.read_csv(ROOT/'reports/capacity_sensitivity/monthly_comparison.csv')
    history = monthly[monthly.rate == 6].groupby('month')[['orders', 'scenario_hours', 'historical_open_net_hours']].sum().reset_index()
    comparison = pd.read_csv(ROOT/'reports/phase3_2/restaurant_comparison.csv')
    plan = json.loads((ROOT/'reports/phase3_2/cp_sat/result.json').read_text(encoding='utf-8'))
    reference = json.loads((ROOT/'reports/phase3_3/summary.json').read_text(encoding='utf-8'))
    legacy_hours = json.loads((ROOT/'reports/staffing_review/summary.json').read_text(encoding='utf-8'))['target_forecast20_hours']
    descriptions = {
        'test_no_branch_specific_fit_selection_or_production_changes':
            f"Alter k9-Wochenbedarf 2.246h; neu {sensitivity[sensitivity.rate==9].Gesamt.iloc[0]:.0f}h.",
        'test_sources_and_productive_configuration_remain_unchanged':
            'Das frühere Phase-3-Diagnosemanifest erwartet noch die alte Bestell-Excel-Prüfsumme. Die absichtlich ausgetauschte Datei und das passende alte Backup sind separat geprüft.',
        'test_actual_saved_week_is_consistent_and_never_claims_release':
            f"Alter Wochenbedarf 3.149h; neu {plan['metrics']['required_staff_hours']:.0f}h.",
        'test_original_diagnostics_separate_missing_availability_from_qualifications':
            f"Alte Unterdeckung 564h; neu {plan['metrics']['uncovered_staff_hours']:.1f}h.",
        'test_complete_weeks_and_same_period_comparison':
            f"Alter k20-Vergleichsbedarf 1.283h; neu {legacy_hours:.0f}h.",
        'test_capacity_sensitivity_same_forecast_and_monotonic_hours':
            f"Erwartet alte k20/k6/k8/k5-Ergebnisse; neu k20={legacy_hours:.0f}h, k6={sensitivity[sensitivity.rate==6].Gesamt.iloc[0]:.0f}h, k8={sensitivity[sensitivity.rate==8].Gesamt.iloc[0]:.0f}h, k5={sensitivity[sensitivity.rate==5].Gesamt.iloc[0]:.0f}h. Die Monotonieprüfungen bestehen.",
    }
    old_meta = json.loads((archive/'reports/phase2/metadata.json').read_text(encoding='utf-8'))
    new_meta = json.loads((ROOT/'reports/phase2/metadata.json').read_text(encoding='utf-8'))
    annual_hours = float(history.scenario_hours.sum())
    inventory = []
    for relative, old_hash in manifest['archive_sha256'].items():
        relative = relative.replace('\\', '/')
        if not relative.startswith(('reports/', 'models/')) or '/node_modules/' in relative:
            continue
        current = ROOT/relative
        if not current.is_file():
            state = 'ARCHIVED_RETIRED_NOT_CURRENT'
        elif relative.startswith('reports/phase3/'):
            state = 'STALE_ARCHIVED_REFERENCE_ONLY'
        elif relative.endswith('.mjs'):
            state = 'CURRENT_SUPPORT_SCRIPT_UNCHANGED'
        elif current.is_file() and digest(current) != old_hash:
            state = 'REGENERATED_PREVIOUS_VERSION_ARCHIVED'
        elif relative.startswith(('reports/reconciliation', 'reports/investigation', 'reports/pdf_pages')):
            state = 'HISTORY_ONLY_UNCHANGED_INPUTS'
        else:
            # Eligibility, source-hour accounting, unchanged scenario deltas,
            # validation CSV and several preview ranges were regenerated but
            # have identical content because their relevant inputs did not change.
            state = 'CURRENT_REGENERATED_UNCHANGED_CONTENT'
        inventory.append(dict(path=relative, status=state, archive=str(archive/relative), previous_sha256=old_hash))
    pd.DataFrame(inventory).to_csv(out/'artifact_inventory.csv', index=False)
    summary = dict(input_validation=validation, tests=tests, protected_inputs_unchanged=all(protected.values()),
                   personnel_tables_unchanged=logical, original_tests_unchanged=True,
                   archive=str(archive), old_fingerprint=old_meta['data_fingerprint'],
                   new_fingerprint=new_meta['data_fingerprint'],
                   metrics=overall.to_dict('records'), historical_annual_staff_hours_k6=annual_hours,
                   target_week_sensitivity=sensitivity.to_dict('records'),
                   cp_sat_status=plan['status'], cp_sat_metrics=plan['metrics'],
                   reference_status=reference['status'], reference_metrics=reference['metrics'],
                   synthetic_growth_assumption=True)
    (out/'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    lines = ['# Austausch der synthetischen Bestellzahlen am 13.11.2026', '',
             'Die angepasste Datei lag bereits im Raw-Verzeichnis und wurde unverändert verwendet. Das Nachfragewachstum bleibt ausdrücklich eine synthetische Annahme.', '',
             '## Sicherung und Eingaben', '',
             f'Backup außerhalb von data/raw: `{archive.relative_to(ROOT).as_posix()}`. Die alte Excel-Datei wurde binär aus Git wiederhergestellt. Ihr SHA-256 stimmt mit dem bisherigen Import überein. Modelle, Datenbank, Berichte, Code und README wurden vor Regeneration archiviert.', '',
             f"Alte Excel-SHA-256: `{manifest['previous_source_sha256']}`. Neue Excel-SHA-256: `{manifest['new_source_sha256']}`.", '',
             'Die bereits vorhandene neue Datei wurde im Raw-Verzeichnis unverändert verwendet; eine zusätzliche Kopie dient nur der Sicherung. Es liegt genau eine aktive Bestellquelle im Raw-Verzeichnis. Backups werden vom rekursiven Import nicht erfasst.', '',
             'Validierung: 8.760 Datensätze, vier Filialen mit je 2.190 Fenstern, vollständiges 4h-Raster über 365 Tage, null fehlende Pflichtwerte, null Dubletten, null Öffnungsabweichungen und null Bestellungen bei geschlossener Filiale. Alle 48 Filial-Monatssummen entsprechen der Excel-Übersicht. 8.496 leere optionale Ereignisfelder sind zulässig.', '',
             f"Jahressumme: {validation['annual_orders']:,} Bestellungen. November 2025: 76.506; Oktober 2026: 103.021. Die Filial-/Öffnungsannahmen und alle übrigen Spalten der Detaildaten sind identisch zur bisherigen Excel-Version; nur 7.546 Bestellwerte änderten sich.", '',
             table(pd.DataFrame(validation['monthly_totals'].items(), columns=['Monat', 'Bestellungen'])), '',
             'Personalstammdaten, historische Excel-/PDF-Schichtpläne, sämtliche Konfigurationen einschließlich der gesetzlichen Regelparameter und Phase-3.3-Szenarioannahmen sind bytegleich. Personal-, Detail- und Historientabellen sind nach dem Import auch inhaltlich identisch. Alle bisherigen Testdateien sind unverändert. Nachweis: personnel_integrity.json und manifest.json.', '',
             '## Nachfrageprognose', '',
             'MAE/RMSE in Bestellungen pro Filiale und 4h-Fenster:', '', table(overall[['split', 'model', 'windows', 'mae', 'rmse']]), '',
             'Ergänzende Oktober-Monatssummen (keine Fehlerkennzahlen je Zeitfenster):', '', table(monthly_forecast), '',
             'Unveränderte Aufteilung: November 2025 bis August 2026 Training (7.296 Fenster, 6.624 nach 28 Tagen Aufwärmphase), September Validierung (720), Oktober Test (744). Seed 42; dieselben zwei RF-Kandidaten, Auswahl nur nach September-MAE. Modellgewichte der Evaluation bleiben auf Ende August. Für die Oktoberprognose sind abgeschlossene Septemberwerte als Lags bekannt. Innerhalb des jeweils prognostizierten Monats werden ausschließlich rekursive Prognosen als neue Lags verwendet. Kalender und vorab angenommene Öffnung sind weitere Merkmale. Historische Besetzung ist kein Trainingsmerkmal.', '',
             'Nach der Evaluation wurde ein getrenntes Betriebsmodell bis 31.10.2026 trainiert (8.088 Featurezeilen). Prognosestichtag 01.11.2026, höchstens 31 Tage; Tage bis zu einem späteren Ausschnitt werden rekursiv überbrückt. Der RF-Vorteil gilt für dieses synthetische Wachstumsszenario, keine Bestätigung realer Nachfrage-/Produktivitätsgüte.', '',
             '## Personalbedarf und Sensitivität', '',
             'Unveränderter Standard: 6 Bestellungen je Mitarbeiterstunde, Mindestbesetzung 2. Formel je Fenster: max(2, ceil(Prognose / (Kapazität × offene Stunden))); geschlossen 0. Netto-Bedarfsstunden = Besetzung × offene Stunden. Die Kapazität wurde nicht an historische Pläne angepasst.', '',
             'Zielwoche 16.–22.11.2026, Netto-Personalstunden:', '', table(sensitivity), '',
             f'Über alle 365 historischen Tage ergibt sich retrospektiv bei k=6 ein Szenariobedarf von {annual_hours:,.0f} Stunden. Dieser Wert verwendet beobachtete synthetische Nachfrage und ist keine Prognosekennzahl. Monatswerte:', '', table(history), '',
             'Die vollständige Sensitivität enthält k=5/6/7/8 sowie 9/10 als optimistische Stresstests, die Zerlegung in Bestellmenge, Aufrundung und Mindestbesetzung, alternative Mindestbesetzungen, Tageszeit-/Wochentagsprofile, Teilöffnungen und einen DST-Ausschlussvergleich.', '',
             '## Planung und mögliche Besetzungslücken', '', table(comparison), '',
             f"CP-SAT: {plan['status']}; {plan['metrics']['required_staff_hours']:.0f} Bedarfsstunden, {plan['metrics']['covered_staff_hours']:.2f} gedeckt, {plan['metrics']['uncovered_staff_hours']:.2f} offen, Deckung {plan['metrics']['coverage_ratio']:.2%}, {plan['metrics']['employees_scheduled']} eingesetzte Personen. Geplante Nettozeit {plan['metrics']['staff_hours']:.2f} Stunden; Überschüsse zählen nicht als Bedarfsdeckung. Geprüfte Personalregelverstöße: {plan['metrics']['personnel_rule_violations']}.", '',
             'Mindest- und Pflichtrollenlücken überschneiden sich mit Nachfrageunterdeckung und dürfen nicht addiert werden. Die vollständigen Zeitintervalle stehen in ../phase3_2/uncovered_intervals.csv. Unbestätigte Nachtverfügbarkeit, Qualifikations-/Rollenlücken und begrenzte zulässige Wochenkapazität bleiben sichtbar. Vertragssoll allein belegt keine zeitlich passende Besetzung. Kein Plan wird rechtlich freigegeben.', '',
             f"Phase 3.3 wurde mit exakt derselben Konfiguration erneut ausgeführt: {reference['status']}, Deckung {reference['metrics']['coverage_ratio']:.2%}, {reference['metrics']['uncovered_staff_hours']:.2f} offene Stunden. Das separate synthetische Tagesbetriebsszenario ergänzt weiterhin nur die bereits definierten hypothetischen Verfügbarkeiten im Speicher. Es ist kein Beleg für Deckung unter den ursprünglichen Betriebsannahmen.", '',
             '## Veraltete Artefakte', '',
             'artifact_inventory.csv ordnet frühere Modelle, Prognosen, Planungsergebnisse und Berichte ihren Archivkopien zu. Phase 2, Personal-/Sensitivitätsanalyse sowie Phase 3.2/3.3 wurden mit den neuen Daten regeneriert. Die älteren Phase-3-Ergebnisse bleiben ausdrücklich historische, veraltete Referenzen; ihre Rohdaten-Prüfsummen und bisherigen Testergebnisse sind keine aktuellen Nachweise. Beide aktuellen CP-SAT-Exporte wurden neu gerendert. Gleiche Inhalte einzelner Vorschaubereiche, Personalstundenprüfungen und unveränderter Szenarioergänzungen sind als neu erzeugte, inhaltlich unveränderte Nachweise gekennzeichnet.', '',
             'Feste alte Ergebnisformulierungen in Modellbericht, UI, Stundenanalyse und Planungsbericht wurden durch aus den aktuellen Daten berechnete Werte ersetzt. Die alte 1.283h-Ausgabeprüfung im Analyseprogramm wurde entfernt, da sie kein fachliches Invariant ist. Kein vorhandener Testerwartungswert wurde geändert.', '',
             'Bereits geöffnete UI-Sitzungen prüfen außerdem SHA-256 von Datenbank, Betriebsmodell und Konfiguration. Eine Änderung verwirft einen im Sitzungsspeicher gehaltenen Plan auch bei identischen Formularparametern. Alte Pläne werden damit nicht still weiter angezeigt oder heruntergeladen. Der gezielte AppTest-Nachweis steht in cache_invalidation_check.json.', '',
             '## Tests und offene Probleme', '',
             f"Vollständiger pytest-Lauf: {tests['tests']} Tests; {tests['passed']} bestanden, {tests['failures']} fehlgeschlagen, {tests['errors']} Ausführungsfehler, {tests['skipped']} übersprungen. JUnit: tests.xml; vollständiges Protokoll: test_run.log; Details: test_failures.json.", '',
             f"Der erste Gesamtlauf hatte {first['failures']} Fehlschläge (first_tests.xml). Ein dabei entdeckter technischer JSON-Pfadfehler wurde durch ASCII-Escapes für Umlaute korrigiert, ohne Pfade oder Hashwerte inhaltlich zu ändern. Der bestehende Integritätstest bestand danach einzeln (manifest_fix_test.xml). Anschließend wurden sämtliche Tests erneut ausgeführt; die obigen Zahlen beziehen sich auf diesen zweiten vollständigen Lauf.", '',
             'Danach wurde die zusätzliche Invalidierung alter UI-Sitzungspläne ergänzt. Die beiden betroffenen bestehenden UI-Tests bestanden erneut (final_ui_tests.xml); ein gezielter AppTest mit identischen Parametern und veralteter Eingaberevision bestätigt das Entfernen des alten Plans. Die unveränderte Optimierung wurde hierfür nicht erneut ausgeführt.', '',
             *[f"- `{f['test']}`: {descriptions.get(f['test'].rsplit('.',1)[-1], f['message'].splitlines()[0])}" for f in failures], '',
             'Die alten datenabhängigen Snapshot-Erwartungen werden als offene Regressionen ausgewiesen. Sie wurden weder ersetzt noch übersprungen, um einen grünen Lauf zu erhalten. Bei einer späteren fachlich begründeten Überarbeitung sollten feste Ergebniszahlen von dauerhaft gültigen Struktur-/Regelinvarianten getrennt werden.', '',
             'Exportprüfung: Die sechs Register des neuen Phase-3.2-Excel-Plans wurden gerendert, Tabellen-/Statusfelder geprüft und ein Fehlerwertscan ausgeführt. Die native XLSX wurde zusätzlich direkt gelesen. Der Vorschau-Importer stellt einzelne ISO-Startzeittexte mit 00:00 statt der enthaltenen Uhrzeit dar; die nativen Excel-Zellen und CSV-/JSON-Exporte enthalten die korrekten Startzeiten. Vorschau-PNGs sind daher für genaue Zeitangaben kein maßgeblicher Nachweis.', '',
             'Bereits bekannte Quellprobleme bleiben unverändert: 15 historische Schicht/U-Überschneidungen, 19 nicht eindeutig in UTC auflösbare DST-Schichten und drei überlappende Abwesenheitseinträge. Der Import enthält null Quarantänezeilen. Historische Pausenpositionen, reale Produktivität und optimale Personalbedarfslabels fehlen. Die neue Nachfrage behebt diese Grenzen nicht. Phase 4 bleibt offen.', '',
             '## Reproduktion', '',
             '`python -m restaurant_planning.pipeline` → `python -m restaurant_planning.forecasting.training` → `python -m restaurant_planning.analysis.staffing` → `python -m restaurant_planning.analysis.capacity_sensitivity` → `python scripts/run_phase32.py` → `python -m restaurant_planning.optimization.reference33` → `python -m pytest -q --junitxml=reports/demand_refresh/tests.xml`.', '',
             'Vor einem weiteren Austausch müssen der aktuelle Datenstand und alle davon abhängigen Ergebnisse erneut gesichert werden. scripts/refresh_demand.py dient diesem einmaligen, vorab kontrollierten Wechsel und verweigert eine bestehende Berichtsablage.']
    (out/'refresh_report.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    (ROOT/'reports/test_results.md').write_text('# Testergebnis nach Bestelldaten-Austausch\n\n'+
        f"{tests['tests']} Tests: {tests['passed']} bestanden, {tests['failures']} fehlgeschlagen, {tests['errors']} Fehler, {tests['skipped']} übersprungen.\n\n"+
        'Vollständiger Nachweis: [Austauschbericht](demand_refresh/refresh_report.md), [JUnit](demand_refresh/tests.xml). Die bisherigen Testdateien und Erwartungswerte bleiben unverändert.\n', encoding='utf-8')
    readme = ['# KI-gestützte Personal- und Schichtplanung', '',
              'Aktualisiert am 13.11.2026 mit den angepassten synthetischen Bestellzahlen für November 2025 bis Oktober 2026. Das Nachfragewachstum ist ausdrücklich eine synthetische Annahme.', '',
              '[Vollständiger Austauschbericht](reports/demand_refresh/refresh_report.md) · [Tests](reports/test_results.md) · [Datei-/Archivinventar](reports/demand_refresh/artifact_inventory.csv)', '',
              '## Aktueller Datenstand', '',
              '- 8.760 Bestellfenster, vier Filialen, 1.004.627 synthetische Bestellungen; November 2025: 76.506, Oktober 2026: 103.021.',
              '- Personalstammdaten, 173 Personen, historische Schichtpläne und alle Konfigurationen einschließlich Phase 3.3 unverändert.',
              '- SQLite-Import und beide RF-Modelle erneuert. Die gesicherte alte Excel-Version entspricht exakt dem früheren Importhash.',
              '- Standardbedarf: 6 Bestellungen pro Mitarbeiterstunde und Mindestbesetzung 2. Hauptband 5–8, zusätzliche Sensitivität 9/10. Keine empirisch validierte Produktivität.', '',
              '## Modell und Bedarf', '', table(overall[['split', 'model', 'mae', 'rmse']]), '',
              'MAE/RMSE in Bestellungen pro Filiale und 4h-Fenster. Training bis August, Validierung September, Test Oktober 2026. Innerhalb eines Prognosehorizonts werden keine später beobachteten Zielwerte nachgeladen. Das separate Betriebsmodell verwendet bekannte Daten bis 31.10.2026; Prognosestichtag 01.11.2026, höchstens 31 Tage.', '',
              f"Zielwoche 16.–22.11.2026: {plan['metrics']['required_staff_hours']:.0f} Netto-Bedarfsstunden. CP-SAT deckt {plan['metrics']['coverage_ratio']:.2%}; {plan['metrics']['uncovered_staff_hours']:.2f} Stunden bleiben offen. Status {plan['status']}; keine rechtliche Freigabe. [Planungsbericht](reports/phase3_2/planning_report.md), [Wochenplan](reports/phase3_2/cp_sat/plan.xlsx), [Lücken](reports/phase3_2/uncovered_intervals.csv).", '',
              f"Phase 3.3 verwendet dieselben zusätzlichen synthetischen Tagesöffnungs-/Verfügbarkeitsannahmen wie zuvor: {reference['status']}, Deckung {reference['metrics']['coverage_ratio']:.2%}. [Referenzbericht](reports/phase3_3/planning_report.md). Dieser separate Test belegt keine Deckung unter ursprünglichen Betriebsannahmen.", '',
              f"Vollständiger Testlauf: {tests['passed']} bestanden, {tests['failures']} fehlgeschlagen, {tests['errors']} Fehler, {tests['skipped']} übersprungen. Bisherige Testerwartungswerte sind unverändert; fehlgeschlagene alte Ergebnis-Snapshots stehen im Austauschbericht.", '',
              '## Start und Reproduktion', '', 'Im Verzeichnis `KI Schichtplanung` mit der bestehenden virtuellen Umgebung:', '',
              '```powershell', r'.\.venv\Scripts\python.exe -m restaurant_planning.pipeline',
              r'.\.venv\Scripts\python.exe -m restaurant_planning.forecasting.training',
              r'.\.venv\Scripts\python.exe -m restaurant_planning.analysis.staffing',
              r'.\.venv\Scripts\python.exe -m restaurant_planning.analysis.capacity_sensitivity',
              r'.\.venv\Scripts\python.exe scripts/run_phase32.py',
              r'.\.venv\Scripts\python.exe -m restaurant_planning.optimization.reference33',
              r'.\.venv\Scripts\python.exe -m pytest -q',
              r'.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1', '```', '',
              'Vor einer weiteren Regeneration die aktiven Daten und abhängigen Artefakte erneut sichern. Der einmalige vorbereitende Austauschlauf ist in scripts/refresh_demand.py dokumentiert; er überschreibt keine vorhandene Austausch-Berichtsablage.', '',
              '## Quellen, Struktur und Grenzen', '',
              '`data/raw` enthält ausschließlich aktive Quellen: synthetische Bestellzahlen, Personalstammdaten sowie historische Excel-/PDF-Schichtpläne. Excel bleibt die maßgebliche historische Planquelle; PDF-Nachweise werden nicht als zusätzliche Schichten gezählt. Backups liegen außerhalb des Raw-Verzeichnisses. `data/processed/planning.sqlite`, `models`, `reports`, `src/restaurant_planning`, `tests` und `config` bilden Datenbank, Modelle, Ergebnisse, Implementierung, Prüfungen und Konfiguration ab. [Architektur](docs/architecture.md).', '',
              'Historische Planbesetzung ist kein optimales Personalbedarfslabel. 15 Schicht/U-Überschneidungen, 19 DST-Fälle und drei überlappende Abwesenheitseinträge bleiben unverändert dokumentiert. Pausenpositionen, reale Produktivität und individuelle rechtliche Betriebsfreigaben fehlen weiterhin. Phase 4 bleibt offen.', '',
              '## Frühere Ergebnisse', '',
              f"Die frühere README und sämtliche bisherigen Ergebnisse liegen unter `{archive.relative_to(ROOT).as_posix()}`. Alte Phase-3-Berichte sind historische, veraltete Referenzen und tragen einen entsprechenden Hinweis. Die früheren Modellkennzahlen, 3.149 Bedarfsstunden und 82,09 % Deckung gelten nicht für die neue Nachfragebasis."]
    (ROOT/'README.md').write_text('\n'.join(readme)+'\n', encoding='utf-8')
    print(json.dumps(dict(tests=tests, protected=all(protected.values()), personnel=logical), ensure_ascii=False))


if __name__ == '__main__':
    main()
