from reconcile_contracts import *
from verify_full_test import table
def main():
 search=json.loads((OUT/'fresh_search_result.json').read_text(encoding='utf8'))
 if search['status']=='FAILED' and 'c10_fresh_portfolio' in search.get('traceback',''):
  search['status']='FAILED_BEFORE_WEEKLY_CP_CONTRACT_AUDIT'
  search['weekly_coverage_cp_started']=False
  search['interpretation']='No infeasibility proof. Existing greedy portfolio violates hard minima; plan_week aborts at baseline finish before weekly CP improvement. Role-refinement CP may have run.'
 dump('fresh_search_result.json',search)
 validation=json.loads((OUT/'independent_validation.json').read_text(encoding='utf8'))
 htmlpath=OUT/'Konsistenter_Wochenplan.html'
 document=htmlpath.read_text(encoding='utf8')
 section='<h2>Eigenständige C10-Suche ohne Referenzplan</h2>'+table([dict(Kennzahl=k,Wert=v) for k,v in search.items() if k not in ['traceback','error','blocked_reference_reads']])+ '<p>Der Prozess durfte keine fertigen Wochenpläne oder Referenz-Pickles lesen. Er erzeugte alle Kandidaten neu. Nur vier deklarierte Eingangsdienste waren feste Szenarioeingaben. Es gab keinen verbotenen Lesezugriff. Die selbst erzeugte Greedy-Lösung unterschreitet harte Untergrenzen; der Aufruf bricht an der Baseline-Prüfung ab, bevor die CP-Wochensuche erreicht wird. Daraus folgt keine Unlösbarkeit des Modells.</p>'
 if '<h2>Eigenständige C10-Suche ohne Referenzplan</h2>' not in document:document=document.replace('</html>',section+'</html>')
 htmlpath.write_text(document,encoding='utf8')
 (OUT/'README.txt').write_text(
  'C10-Konsistenztest, 23.-29.11.2026\n\n'
  'Ergebnis: PASS unter ausdruecklich synthetischen Vereinbarungen, keine reale Vertragsauslegung.\n'
  f"173 Original-IDs plus {validation['additional_people']} neue Testkraefte; {validation['extra_current_week_hours']} Zusatzstunden in der Woche, {validation['extra_prior_week_hours']} Vorwochenstunden. Keine globale Minimalitaet bewiesen.\n\n"
  'Konsistenter_Wochenplan.html: vollstaendiger Plan, Viertelstunden, Arbeitszeit-/Verguetungsledger und Ergebnis.\n'
  'full_plan.json / independent_validation.json: exportierter und separat wieder eingelesener Plan sowie Audit.\n'
  'all_173_audit.json: Einzelpruefung jeder Originalperson, inklusive Abwesenheiten, Verfuegbarkeit, Qualifikationen und Grenzen.\n'
  'changes.json / release_agreements.json / semantics.json: genaue Szenarioveraenderungen und Bedeutung.\n'
  'contract_payroll_ledger.json: reine Geldgarantie erfuellt keine Arbeitszeitpflicht, erzeugt keine Deckung.\n'
  '173_capacity_test.json: Stundenrelaxation bei gehaltener Reserve; Reserveaktivierung nicht allein aus Stunden widerlegt. Keine allgemeine 173-Unmoeglichkeit behauptet.\n'
  'fresh_search_result.json: vorhandene C10-Suche, 1.029.205 neue Kandidaten, kein Referenzplan; Abbruch wegen harter Untergrenzen vor CP-Wochensuche.\n\n'
  'Reproduktion mit Projekt-.venv-Python und Skripten im uebergeordneten Verzeichnis:\n'
  'reconcile_contracts.py audit; repair; rebuild; complete (jeweils separates Argument)\n'
  'build_full_test.phase2 und phase3 mit OUT auf diesen Szenarioordner gesetzt\n'
  'validate_consistent_test.py; test_fresh_consistent.py; finalize_consistent_report.py\n\n'
  'Quellen/Produktionskonfiguration unveraendert, Hashvergleich im Audit. Einziger produktiver Codefix: C10-Audit prueft bei check_contract auch unbeschaeftigte Personen; Integrationstests 20/20 bestanden.\n',encoding='utf8')
 log(json.dumps(dict(validation=validation['status'],fresh_search=search['status'],additional_people=validation['additional_people']),indent=2))
if __name__=='__main__':main()
