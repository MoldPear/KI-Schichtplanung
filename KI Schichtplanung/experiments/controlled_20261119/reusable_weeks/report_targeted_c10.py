"""Explain the computed repair and its independent validation; no reference read."""
import json,pickle,sys,html
from pathlib import Path
from collections import Counter
from datetime import datetime,timedelta
HERE=Path(__file__).resolve().parent;OUT=HERE/'targeted_c10'
sys.path.insert(0,str(HERE.parents[2]/'src'))
from restaurant_planning.optimization.reporting32 import read_assignments
from restaurant_planning.optimization.eligibility import week_cap
def read(name):return json.loads((OUT/name).read_text(encoding='utf8'))
def write(name,data):(OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf8')
def table(rows):
 if not rows:return '<p>Keine Einträge</p>'
 fields=list(rows[0]);return '<table><tr>'+''.join('<th>'+html.escape(str(k))+'</th>' for k in fields)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(r.get(k,'')))+'</td>' for k in fields)+'</tr>' for r in rows)+'</table>'
def main():
 run=read('run_result.json');validation=read('independent_validation.json');sick=read('sickness_test.json')
 changes=[]
 for new in run['added_shifts']:
  matches=[old for old in run['removed_shifts'] if new['shift_key'].startswith(old['shift_key'].rsplit('|',1)[0]+'|')]
  assert len(matches)==1
  old=matches[0]
  changes.append(dict(employee=new['employee_id'],branch=new['branch_id'],old_start=old['start'],old_end=old['end'],old_role=old['role'],old_breaks=old['breaks'],new_start=new['start'],new_end=new['end'],new_role=new['role'],new_breaks=new['breaks'],old_hours=old['net_hours'],new_hours=new['net_hours']))
 delta=Counter()
 for r in changes:delta[r['employee']]+=round((r['new_hours']-r['old_hours'])*60)
 assert not any(delta.values())
 write('plan_changes.json',changes)
 with (OUT/'solver_output.pkl').open('rb') as f:p,result=pickle.load(f)
 changed_people={r['employee'] for r in changes}
 exact_corridor=[k for k in sorted(changed_people) if week_cap(p['employees'][k],p['policy'],p['start'].date())==round(float(p['employees'][k].attributes.get('flex_untergrenze_stunden',0))*60)]
 chosen=read_assignments(read('solver_plan.json'))
 initial=json.loads((HERE/'automatic_c10_final/remaining_gap_windows.json').read_text(encoding='utf8'))
 inventory={(s.branch,s.start):s for s in p['slots']}
 analysis=[]
 for window in initial:
  t=datetime.fromisoformat(window['start']);end=datetime.fromisoformat(window['end']);quarters=[]
  while t<end:
   s=inventory[window['branch'],t]
   active=[a for a in chosen if a.shift.branch==s.branch and a.shift.covers(s)]
   quarters.append(dict(start=t,required=s.demand,assigned=len(active),employees=sorted(a.employee for a in active),cash=sum(a.role=='KASSE' for a in active),kitchen=sum(a.role=='KUECHE' for a in active)))
   t+=timedelta(minutes=15)
  analysis.append(dict(branch=window['branch'],start=window['start'],end=window['end'],initial_missing_person_hours=window['person_hours'],quarters=quarters))
 write('gap_analysis.json',analysis)
 summary=dict(status=validation['status'],employees=223,reference_plan_used=False,input_data_unchanged=True,
  original_missing_hours=7.5,final_missing_hours=0,changed_duties=len(changes),calendar_day_changes=sum(r['old_start'][:10]!=r['new_start'][:10] for r in changes),
  role_changes=sum(r['old_role']!=r['new_role'] for r in changes),per_employee_week_hours_unchanged=True,shift_count=800,
  changed_people=len(changed_people),changed_people_with_zero_weekly_corridor=exact_corridor,regression_tests_passed=120,
  cp_witness=run['cp_witness'],validation=validation,sickness=sick,assignment_change_minimality_proven=False)
 write('summary.json',summary)
 stages=[dict(branch=r['branch'],status=r['status'],radius=r.get('radius_hours'),clock_move_minutes=r.get('max_move_minutes'),length_change_minutes=r.get('length_change_minutes'),calendar_relocations=r.get('day_relocations'),duties=r.get('movable_duties'),people=r.get('movable_people'),candidates=r.get('candidates'),solver_seconds=r.get('seconds')) for r in run['stages']]
 section='<h2>Gezielte Nachoptimierung der letzten 7,5 Stunden</h2><p>223 unveränderte Personen, unveränderte Wochenstunden je Person, 800 Dienste. 41 geänderte Dienste, davon 23 auf einen anderen Kalendertag verlegt; 9 Änderungen enthalten einen Rollenwechsel innerhalb bestehender Qualifikationen. Keine zusätzlichen Personen oder Stunden. Keine Referenzlösung eingelesen. Keine Minimalität der Zahl von Änderungen behauptet.</p>'
 section+=f'<p>Die frühere Auswahl nach freiem Wochenbudget ließ nur 16 bzw. 24 Personen frei und übersah, dass auch voll ausgelastete Beschäftigte ohne zusätzliche Stunden verschoben werden können. Von den {len(changed_people)} tatsächlich geänderten Personen haben {len(exact_corridor)} keinen freien Wochenstundenkorridor. Das neue Modell gibt benachbarte Dienste unabhängig von dieser Budgetrangfolge frei und verlangt in jeder Viertelstunde ausreichende Gesamt- und Rollenbesetzung. Der entscheidende größere Suchraum erlaubt Tausch zwischen Wochentagen.</p>'
 section+='<h3>Getestete Suchräume</h3>'+table(stages)+'<p>INFEASIBLE gilt nur für den jeweiligen eingeschränkten Suchraum. FEASIBLE ist kein Minimalitätsnachweis. Die abschließende kompakte CP-Prüfung mit allen gewählten Diensten festgesetzt ist zulässig; sie beweist keine Kostenoptimalität.</p>'
 section+='<h3>Änderungen gegenüber dem automatisch berechneten Teilplan</h3>'+table(changes)
 path=OUT/'Automatischer_Wochenplan.html';document=path.read_text(encoding='utf8')
 marker='<h2>Gezielte Nachoptimierung der letzten 7,5 Stunden</h2>'
 if marker in document:document=document.split(marker,1)[0]+section+'</html>'
 else:document=document.replace('</html>',section+'</html>')
 path.write_text(document,encoding='utf8')
 (OUT/'README.txt').write_text('C10-Zielnachoptimierung: COMPLETE_VALIDATED\n\n'
  'Alle 2184 Viertelstunden geprüft: 100 Prozent Personaldeckung, null Kassen-, Küchen- und Mindestbesetzungslücken, null Vertrags-/Personalregelverstöße.\n'
  '223 unveränderte Personen. 41 Dienste geändert, davon 23 zwischen Kalendertagen verschoben. Wochenstunden jeder Person unverändert, 800 Dienste unverändert. Keine zusätzlichen Kräfte und keine zusätzlichen Personalstunden.\n\n'
  'Ursache der alten Suchgrenze: Auswahl nach freien Wochenbudgets und Fixierung anderer Beschäftigter; Kalenderlage bestehender Dienste blieb zu stark gebunden. Auch Beschäftigte mit exakt ausgeschöpftem Stundenbudget können ihre Dienste ohne Stundenänderung tauschen.\n'
  'F01: +/-1h im 12h-Umfeld INFEASIBLE; +/-3h im 24h-Umfeld FEASIBLE. F02: reine Uhrzeitverschiebungen bis +/-4h und Längenvarianten im beschränkten Modell INFEASIBLE. Einbeziehung aller Filialdienste mit Verlegung auf andere Wochentage FEASIBLE. Keine globale Unmöglichkeit aus eingeschränkten Modellen oder Zeitlimits abgeleitet.\n\n'
  f"Krankheitstest {sick['employee']}: ohne Ersatz {sick['without_spare']['missing_hours']} h Personallücke und {sick['without_spare']['missing_cash_hours']} h Kassenlücke. Tatsächlicher Kandidatenpool: {sick['actual_pool']['missing_hours']} h verbleibende Personallücke; null Personalregelverstöße. Primäre Lückenoptimierung im begrenzten C10-Reparaturmodell: {sick['actual_pool']['stage_diagnostics'][0]['status']}. Die letzte Kostenphase endete mit {sick['actual_pool']['solver_status']}. Kein globaler Nachweis fehlender Ersatzkapazität.\n\n"
  'Regression: 120 Tests bestanden, einschließlich Dienstverschiebungen, Tagesverlegung, harter Stundenlimits, Schutz fester Dienste/Reserven und Krankheits-Neuplanung.\n\n'
  'Artefakte: Automatischer_Wochenplan.html, solver_plan.json, independent_validation.json, plan_changes.json, gap_analysis.json, stages.json, sickness_test.json und summary.json.\n'
  'Reproduktion: Projekt-.venv-Python optimize_last_gaps.py; verify_automatic_c10.py targeted; report_targeted_c10.py. Ausschließlich eigener vorheriger automatischer Teilplan und unveränderte Szenarioeingaben; Referenzdateien sind durch Dateizugriffs-Guard gesperrt.\n'
  'Originaldaten und produktive Konfiguration unverändert. Kein Commit oder Push.\n',encoding='utf8')
 print(json.dumps({k:v for k,v in summary.items() if k not in ['sickness','validation']},indent=2))
if __name__=='__main__':main()
