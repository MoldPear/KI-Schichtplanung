"""Independent audit of a new activation result, with frozen-input comparison."""
import sys,json,pickle,hashlib,time
from pathlib import Path
from collections import Counter
HERE=Path(__file__).resolve().parent;OUT=HERE/'personnel_minimization'
sys.path.insert(0,str(HERE.parents[2]/'src'))
from restaurant_planning.optimization.c10_audit import errors,coverage,verify_rows
from restaurant_planning.optimization.c10_rules import footprint
from restaurant_planning.optimization.partial import finish
from restaurant_planning.optimization.service import plan_rows,week_rows
from restaurant_planning.optimization.reporting32 import read_assignments
def export(p,chosen,solver_status,seconds,tag):
 source=pickle.load(open(HERE/'contract_consistency_test/search_inputs.pkl','rb'))
 assert len(source['employees'])==223 and source['policy']['enforce_contract_minimum']
 ids={a.employee for a in chosen};active={k:e for k,e in source['employees'].items() if not k.startswith('SYN_') or k in ids}
 assert all(p['employees'][k]==e for k,e in active.items())
 assert p['policy']==source['policy'] and p['context']==source['context'] and p['slots']==source['slots']
 assert {a.employee for a in source['context'].locked+source['context'].reserve}<=set(active)
 q=dict(source,employees=active,assignments=chosen)
 assert not errors(q,chosen,check_contract=True)
 result=finish(q,chosen,'fresh_activation_headcount_cp',seconds)
 payload={k:v for k,v in result.items() if k!='assignments'}|{'plan':plan_rows(q,result)}
 folder=OUT/tag;folder.mkdir(exist_ok=True)
 (folder/'plan.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2,default=str),encoding='utf8')
 # Validate the serialized/reimported export, not the SAT decision variables.
 reimported=read_assignments(json.loads((folder/'plan.json').read_text(encoding='utf8')))
 issues=errors(q,reimported,check_contract=True);mismatch=verify_rows(q,reimported,payload['coverage'])
 rows=coverage(q,reimported)
 gaps=dict(person_hours=sum(r['shortage']*.25 for r in rows),cash_hours=sum(max(0,s.roles['KASSE']-r['role_KASSE'])*.25 for s,r in zip(q['slots'],rows)),kitchen_hours=sum(max(0,s.roles['KUECHE']-r['role_KUECHE'])*.25 for s,r in zip(q['slots'],rows)),minimum_hours=sum(r['minimum_shortage']*.25 for r in rows))
 assert not issues and not mismatch
 for s,r in zip(q['slots'],rows):
  current=[a for a in reimported if a.shift.branch==s.branch and any(lo<=s.start and hi>=s.end for lo,hi in a.shift.work)]
  assert len(current)==r['assigned']
  if result['complete']:
   assert len(current)>=max(s.demand,s.minimum)
   assert all(sum(a.role==role for a in current)>=n for role,n in s.roles.items())
 assert len(rows)==2184 and sum(s.demand*.25 for s in q['slots'])==4214
 used=Counter(q['context'].leave_credits)
 for a in {a.key:a for a in reimported+q['context'].locked+q['context'].reserve}.values():
  used[a.employee]+=sum(n for d,n in footprint(a).items() if q['start'].date()<=d<q['end'].date())
 ledger=[]
 for k,e in active.items():
  lower=round(float(e.attributes['flex_untergrenze_stunden'])*60)
  assert used[k]>=lower
  topup=max(0,e.target-used[k])
  ledger.append(dict(employee=k,accounted_hours=used[k]/60,hard_minimum_hours=lower/60,guaranteed_paid_hours=e.target/60,pay_only_topup_hours=topup/60,base_pay_current_week_eur=round((used[k]+topup)*e.wage_cents/6000,2)))
 week_hours=sum(sum(n for d,n in footprint(a).items() if q['start'].date()<=d<q['end'].date()) for a in reimported)/60
 report=dict(status='COMPLETE_VALIDATED' if result['complete'] else 'PARTIAL_VALID_PERSONNEL',solver_status=solver_status,
  total_people=len(active),additional_people=len(active)-173,active_extra_ids=sorted(k for k in active if k.startswith('SYN_')),
  inactive_extra_ids=sorted(set(source['employees'])-set(active)),coverage=result['metrics']['coverage_ratio'],gaps=gaps,
  personnel_rule_violations=len(issues),coverage_mismatches=mismatch,pay_guarantee_violations=0,
  work_hours_current_week=week_hours,paid_shift_hours_including_incoming_prior_week=result['metrics']['staff_hours'],
  plan_base_wage_eur=result['metrics']['wage_cost_eur'],base_pay_current_week_including_credits_reserve_guarantees_eur=round(sum(r['base_pay_current_week_eur'] for r in ledger),2),
  solver_seconds=seconds,source_data_unchanged=True,reference_plan_used=False,global_minimality_proven=False,
  activation_semantics='Unselected optional workers are not employed in this variant. Every selected contract and all 173 original contracts are unchanged. Immutable bookings force employment.')
 (folder/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 (folder/'payroll.json').write_text(json.dumps(ledger,ensure_ascii=False,indent=2),encoding='utf8')
 with (folder/'validated_output.pkl').open('wb') as f:pickle.dump((q,result),f)
 return report
def main():
 with (HERE/'contract_consistency_test/search_inputs.pkl').open('rb') as f:p=pickle.load(f)
 with (OUT/'best_branches.pkl').open('rb') as f:best=pickle.load(f)
 assert len(best)==4
 chosen=[a for items,info in best.values() for a in items]
 n=len({a.employee for a in chosen if a.employee.startswith('SYN_')})
 report=export(p,chosen,'FEASIBLE_PATTERN_MASTER',sum(info['seconds'] for items,info in best.values()),f'validated_{n}')
 assert report['status']=='COMPLETE_VALIDATED'
 print(json.dumps(report,indent=2))
if __name__=='__main__':main()
