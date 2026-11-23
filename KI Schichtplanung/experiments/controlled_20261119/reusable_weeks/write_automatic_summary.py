"""Summarize measured results without importing any reference weekly plan."""
import json
from pathlib import Path
HERE=Path(__file__).resolve().parent;OUT=HERE/'automatic_c10_final'
def main():
 read=lambda name:json.loads((OUT/name).read_text(encoding='utf-8-sig'))
 validation=read('independent_validation.json');run=read('run_result.json');sick=read('sickness_test.json')
 windows=read('remaining_gap_windows.json');memory=read('memory_observation.json')
 report=dict(status=run['status'],independent_validation=validation,source_input_sha256=run['input_sha256'],
  reference_plan_imported=run['reference_plan_imported'],blocked_reference_reads=run['blocked_reference_reads'],
  input_candidates=run['candidates'],employees=run['employees'],tests_passed=114,
  observed_peak_working_set_bytes=memory['PeakWorkingSet64'],remaining_windows=windows,
  full_coverage_neighborhood_checks=dict(statuses={'F01':'UNKNOWN','F02':'UNKNOWN'},time_limit_seconds_each=80,
   scope='Observed before final additive completion; bounded 24-person neighborhoods. No global infeasibility proof.'),
  sickness=sick,global_minimum_gap_proven=False,
  continuation='All continuation incumbents originated in this task from fresh scenario candidates. No reference roster was imported.')
 (OUT/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 body=f'''Automatische C10-Planung: Abschluss des Tests

Ergebnis: {run['status']}
Personalabdeckung: {validation['coverage_ratio']:.8%}
Personalstunden offen: {validation['gaps']['person_hours']}
Kasse / Kueche / Mindestbesetzung offen: {validation['gaps']['cash_hours']} / {validation['gaps']['kitchen_hours']} / {validation['gaps']['minimum_hours']}
Personalregelverletzungen: {len(validation['personnel_errors'])}
Eingaben unveraendert: {validation['input_sha256_unchanged']}
Keine 100-Prozent-Erfolgsmeldung: das Erfolgskriterium ist NICHT vollstaendig erreicht.

Behobene Ursachen:
- Unfertiger Greedy-Start wird nicht als ungueltiger Eingang behandelt.
- Greedy beruecksichtigt harte Stundenuntergrenzen; bounded CP repariert die verbleibenden Pflichtstunden.
- Ohne zulaessigen Seed wird trotzdem die CP-Wochensuche kalt versucht.
- 15-Minuten-Varianten schliessen nachgewiesene Vertrags-/Gutschrift-Rasterkonflikte ohne Datenaenderungen.
- Feste Eingangsdienste werden fuer Ressourcen und Coverage genau einmal beruecksichtigt.
- Harte Vertrags- und Schutzregeln bleiben in allen CP-Modellen aktiv.
- Kleine CP-Nachbarschaften und ein vollstaendiger Einfuegungsscan ersetzen kein globales Optimalitaetsversprechen.
- Krankheits-CP validiert auch separate feste Eingangsdienste in der Coverage.

Verbleibendes Hindernis:
Die beschraenkte CP-Suche hat keine Vollbesetzung gefunden. Die harten Vollbesetzungsversuche fuer F01 und F02 endeten nach je 80 Sekunden mit UNKNOWN, nicht mit einem globalen INFEASIBLE-Beweis.
Der abschliessende Scan durch 1.031.432 zulaessige Eingabekandidaten fand zwei weitere regelkonforme Einfuegungen. Bei festgehaltenen vorhandenen Diensten blieben danach keine getesteten zulaessigen Einfuegungen zur Schliessung der restlichen Luecken. Weitere Aenderungen/andere Nachbarschaften oder Suchbudgets koennten bessere Plaene ergeben.

Speicher: beobachteter Spitzen-Arbeitsspeicher {memory['PeakWorkingSet64']/1e9:.2f} GB. Maximal 512 Geometrien je Person im reduzierten CP-Pool; 16 bzw. 24 Personen pro Reparaturnachbarschaft. Keine millionengrosse Mehrworker-CP-Instanz.

Krankheitstest: tatsaechlich eingeplante Person {sick['employee']}, {sick['scheduled_start']} bis {sick['scheduled_end']}.
Ausgangsluecke {sick['baseline_missing_hours']} h. Ohne neue Ersatzkandidaten {sick['without_spare']['missing_hours']} h Personalluecke sowie {sick['without_spare']['missing_cash_hours']} h Kassenluecke.
Mit regulaerer C10-CP-Neuplanung: {sick['actual_pool']['missing_hours']} h Personalluecke, {sick['actual_pool']['missing_cash_hours']} h Kassenluecke, CP-Status {sick['actual_pool']['solver_status']}, keine neuen Personalregelverletzungen. Die bereits vorher vorhandenen Wochenluecken bleiben sichtbar.

Tests: 114 bestanden, einschliesslich bestehender Teilplan- und Neuplanungsregressionen.
Originaldaten und produktive Konfiguration wurden nicht geschrieben. Kein Commit oder Push.

Artefakte:
Automatischer_Wochenplan.html: lesbarer neuer Plan, Coverage, Vertragsledger und Krankheitsvergleich.
solver_plan.json: exportierter neuer Plan, als PARTIAL_NOT_RELEASABLE gekennzeichnet.
independent_validation.json: separater Reimport und Viertelstundenpruefung.
remaining_gap_windows.json: saemtliche verbliebenen Engpaesse.
sickness_test.json: Ausfallfenster und beide unabhaengig geprueften Reparaturvarianten.
summary.json / run_result.json: Messwerte, Status, Modelle und Grenzen.

Neuer unabhaengiger Lauf: run_automatic_c10.py final; danach verify_automatic_c10.py final.
Im protokollierten Test wurden ausschliesslich selbst erzeugte Incumbents mit continue_automatic_c10.py final hard 1 sowie final additive fortgesetzt. Guard verbietet Referenzplan-Dateien. Die Standardkonfiguration bleibt unveraendert; der Vertragsfallback greift nur bei aktivierten harten Untergrenzen.
'''
 (OUT/'README.txt').write_text(body,encoding='utf8')
 print(run['status'],validation['coverage_ratio'],validation['gaps'])
if __name__=='__main__':main()
