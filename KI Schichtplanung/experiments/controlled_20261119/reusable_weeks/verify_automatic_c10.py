"""Independent export audit and actual scheduled-person illness experiment."""
import sys,json,pickle,copy,html,hashlib
from collections import Counter
from pathlib import Path
from datetime import timedelta
HERE=Path(__file__).resolve().parent;OUT=HERE/('targeted_c10' if 'targeted' in sys.argv else 'automatic_c10_final' if 'final' in sys.argv else 'automatic_c10_test')
sys.path.insert(0,str(HERE.parents[2]/'src'))
from restaurant_planning.optimization.reporting32 import read_assignments
from restaurant_planning.optimization.c10_audit import errors,coverage,verify_rows
from restaurant_planning.optimization.c10_rules import footprint
from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan,solve_replan
from restaurant_planning.optimization.replan_audit import audit_replan
def write(name,data):(OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf8')
def main():
 with (OUT/'solver_output.pkl').open('rb') as f:p,result=pickle.load(f)
 with (HERE/'contract_consistency_test/search_inputs.pkl').open('rb') as f:source_problem=pickle.load(f)
 assert p['employees']==source_problem['employees'] and p['policy']==source_problem['policy']
 assert p['context']==source_problem['context'] and p['slots']==source_problem['slots']
 saved=json.loads((OUT/'solver_plan.json').read_text(encoding='utf8'))
 from restaurant_planning.optimization.c10_contract_start import complete_time_grid
 p,grid=complete_time_grid(p)
 existing_keys={a.key for a in p['assignments']}
 p=dict(p,assignments=p['assignments']+[a for a in p['context'].locked if a.key not in existing_keys])
 chosen=read_assignments(saved);issues=errors(p,chosen,check_contract=True)
 assert not issues and not verify_rows(p,chosen,saved['coverage'])
 allowed={a.key:a for a in p['assignments']+p['context'].locked}
 assert all(allowed.get(a.key)==a for a in chosen)
 rows=coverage(p,chosen)
 gaps=dict(person_hours=sum(r['shortage']*.25 for r in rows),minimum_hours=sum(r['minimum_shortage']*.25 for r in rows),cash_hours=sum(max(0,s.roles['KASSE']-r['role_KASSE'])*.25 for s,r in zip(p['slots'],rows)),kitchen_hours=sum(max(0,s.roles['KUECHE']-r['role_KUECHE'])*.25 for s,r in zip(p['slots'],rows)))
 assert len(rows)==2184 and sum(s.demand*.25 for s in p['slots'])==4214
 # Direct quarter sweep, independent of all solver coverage variables.
 for s,row in zip(p['slots'],rows):
  active=[a for a in chosen if a.shift.branch==s.branch and any(lo<=s.start and hi>=s.end for lo,hi in a.shift.work)]
  assert row['assigned']==len(active)
  assert all(row['role_'+r]==sum(a.role==r for a in active) for r in s.roles)
 validation=dict(status='COMPLETE_VALIDATED' if not any(gaps.values()) else 'VALID_CONTRACTS_PARTIAL_COVERAGE',coverage_ratio=saved['metrics']['coverage_ratio'],gaps=gaps,personnel_errors=issues,reference_plan_used=False,quarter_sweep=True,shifts=len(chosen))
 accounted=Counter(p['context'].leave_credits)
 for a in {a.key:a for a in chosen+p['context'].reserve+p['context'].locked}.values():
  accounted[a.employee]+=sum(n for d,n in footprint(a).items() if p['start'].date()<=d<p['end'].date())
 ledger=[]
 for k,e in p['employees'].items():
  assert accounted[k]>=round(float(e.attributes.get('flex_untergrenze_stunden',0))*60)
  topup=max(0,e.target-accounted[k])
  ledger.append(dict(employee=k,accounted_work_hours=accounted[k]/60,hard_minimum_hours=e.attributes.get('flex_untergrenze_stunden',0),guaranteed_paid_hours=e.target/60,pay_only_topup_hours_equivalent=topup/60,paid_hours_equivalent=(accounted[k]+topup)/60))
 validation['pay_guarantee_violations']=0
 run=json.loads((OUT/'run_result.json').read_text(encoding='utf8'))
 source=HERE/'contract_consistency_test/search_inputs.pkl'
 assert hashlib.sha256(source.read_bytes()).hexdigest()==run['input_sha256']
 validation['input_sha256_unchanged']=True
 windows=[];current=None
 for s,row in sorted(zip(p['slots'],rows),key=lambda pair:(pair[0].branch,pair[0].start)):
  values=(row['shortage'],row['minimum_shortage'],max(0,s.roles['KASSE']-row['role_KASSE']),max(0,s.roles['KUECHE']-row['role_KUECHE']))
  if not any(values):current=None;continue
  if current and current['branch']==s.branch and current['end']==s.start.isoformat() and current['gaps']==list(values):
   current['end']=s.end.isoformat();current['person_hours']+=values[0]*.25
  else:
   current=dict(branch=s.branch,start=s.start.isoformat(),end=s.end.isoformat(),gaps=list(values),person_hours=values[0]*.25);windows.append(current)
 write('remaining_gap_windows.json',windows)
 write('payroll_ledger.json',ledger)
 write('independent_validation.json',validation);print(json.dumps(validation),flush=True)
 # API takes incoming commitments as boundary, not twice in the roster.
 locked={a.key for a in p['context'].locked};roster=[a for a in chosen if a.key not in locked]
 usable=[a for a in roster if p['start']+timedelta(days=1)<=a.shift.start<p['end']-timedelta(days=1)]
 def importance(a):
  return sum(int(row['assigned']<=s.demand)+int(a.role in s.roles and row.get('role_'+a.role,0)<=s.roles[a.role]) for s,row in zip(p['slots'],rows) if a.shift.branch==s.branch and a.shift.covers(s))
 sick=max(usable,key=importance);notice=sick.shift.start-timedelta(minutes=15)
 absence={sick.employee:[(sick.shift.start,sick.shift.end)]}
 # A deliberately unavailable replacement pool tests truthful residual gaps.
 limited=dict(p,assignments=list(chosen))
 state=prepare_replan(limited,roster,absence,notice)
 state['candidate_by_key']={k:a for k,a in state['candidate_by_key'].items() if k in state['original_by_key']}
 no_spare=greedy_replan(state);assert not audit_replan(state,no_spare)['errors']
 # Real admissible pool for the same scheduled employee/absence.
 if 'targeted' in sys.argv:
  # Load only generated input columns, never a reference roster. Keep only
  # outage-overlapping candidates, matching prepare_replan's own search scope.
  import gc
  with (HERE/'automatic_c10_test/generated_input_candidates.pkl').open('rb') as f:cache_hash,input_columns=pickle.load(f)
  assert cache_hash==run['input_sha256']
  relevant=[a for a in input_columns if a.shift.branch==sick.shift.branch and a.shift.start<sick.shift.end and sick.shift.start<a.shift.end]
  p=dict(p,assignments=list({a.key:a for a in chosen+relevant}.values()))
  del input_columns,relevant;gc.collect()
 state=prepare_replan(p,roster,absence,notice)
 greedy=greedy_replan(state)
 repaired=solve_replan(state,warm=greedy);assert not audit_replan(state,repaired)['errors']
 def summary(v):return dict(status=v['status'],solver_status=v.get('solver_status','NOT_USED'),stage_diagnostics=v.get('stage_diagnostics'),metrics=v['metrics'],personnel_errors=v['audit']['errors'],missing_hours=sum(r['shortage']*r['slot_hours'] for r in v['coverage']),missing_cash_hours=sum(max(0,s.roles['KASSE']-r['role_KASSE'])*r['slot_hours'] for s,r in zip(p['slots'],v['coverage'])),missing_kitchen_hours=sum(max(0,s.roles['KUECHE']-r['role_KUECHE'])*r['slot_hours'] for s,r in zip(p['slots'],v['coverage'])))
 write('sickness_test.json',dict(employee=sick.employee,branch=sick.shift.branch,scheduled_start=sick.shift.start,scheduled_end=sick.shift.end,notice=notice,baseline_missing_hours=gaps['person_hours'],without_spare=summary(no_spare),actual_pool=summary(repaired)))
 write('sickness_coverage.json',repaired['coverage'])
 from restaurant_planning.optimization.service import week_rows
 def table(data):
  if not data:return '<p>Keine Einträge</p>'
  fields=list(data[0]);return '<table><tr>'+''.join('<th>'+html.escape(str(k))+'</th>' for k in fields)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(row.get(k,''))).replace('\n','<br>')+'</td>' for k in fields)+'</tr>' for row in data)+'</table>'
 illness=json.loads((OUT/'sickness_test.json').read_text(encoding='utf8'))
 document='<!doctype html><html lang="de"><meta charset="utf-8"><title>Automatischer C10-Solverplan</title><style>body{font:15px system-ui;margin:30px;color:#193c42}table{border-collapse:collapse;width:100%;font-size:12px;margin:20px 0}td,th{border:1px solid #cbd7da;padding:6px;text-align:left;vertical-align:top}th{background:#165c62;color:white}tr:nth-child(even){background:#f2f6f6}</style><h1>Neu berechneter automatischer C10-Plan</h1><p>23.–29.11.2026. Ausschließlich Szenarioeingaben, keine Referenzlösung als Startplan. Vertragsbedingungen und Schutzregeln bleiben aktiv; synthetische Vereinbarungen und Quellenannahmen des Eingabeszenarios gelten weiterhin.</p>'
 document+='<h2>Unabhängiger Export-Audit</h2>'+table([dict(Kennzahl=k,Wert=v) for k,v in validation.items()])
 document+='<h2>Verbleibende Engpässe</h2><p>gaps: Personal, Mindestbesetzung, Kasse, Küche (jeweils fehlende Personen). Keine Mindestlücke behauptet; gefundene Lösung aus zeitlich und mengenmäßig begrenzter Suche.</p>'+table(windows)
 document+='<h2>Krankheits-Neuplanung</h2>'+table([dict(Kennzahl=k,Wert=v) for k,v in illness.items()])
 document+='<h2>Wochenplan</h2>'+table(week_rows(p,result))+'<h2>Einzelschichten</h2>'+table(saved['plan'])+'<h2>Viertelstunden-Nachweis</h2>'+table(saved['coverage'])+'<h2>Vertrags- und Vergütungsnachweis</h2>'+table(ledger)+'</html>'
 (OUT/'Automatischer_Wochenplan.html').write_text(document,encoding='utf8')
 print('Sickness test completed',flush=True)
if __name__=='__main__':main()
