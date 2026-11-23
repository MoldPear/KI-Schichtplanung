"""Minimize C10 coverage gaps with all existing resource and protection rules."""
import json,sys
from collections import Counter,defaultdict
from datetime import datetime,timedelta
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo
from ortools.sat.python import cp_model

ROOT=Path(__file__).resolve().parents[3]; sys.path.insert(0,str(ROOT/'src'))
from restaurant_planning.optimization.c10_rules import profile,add_constraints,hint_week
from restaurant_planning.optimization.domain import load_policy
from restaurant_planning.optimization.service import prepare,plan_rows
from restaurant_planning.optimization.partial import layouts,finish
from restaurant_planning.optimization.c10_audit import errors as audit,coverage,verify_rows
from restaurant_planning.optimization.reporting32 import read_assignments
HERE=Path(__file__).resolve().parent
DB=HERE.parent/'integration_20261121/run_final_30s/c10_test.sqlite'

def main():
 start=datetime(2026,11,23)
 doc=json.loads((HERE/'context_23.json').read_text(encoding='utf8'))
 p=prepare(start,['F01','F02','F03','F04'],policy=profile(load_policy()),database=DB,
  week_document=doc,now=(start-timedelta(days=5)+timedelta(hours=12)).replace(tzinfo=ZoneInfo('Europe/Berlin')))
 old=read_assignments({'plan':json.loads((HERE/'result_23.json').read_text(encoding='utf8'))['plan']})
 assert not audit(p,old,check_contract=True)
 cand=p['assignments']; byslot,byemployee,_=layouts(p); model=cp_model.CpModel()
 x=[model.NewBoolVar(f'x{i}') for i in range(len(cand))]
 oldkeys={a.key for a in old}
 for i,a in enumerate(cand): model.AddHint(x[i],int(a.key in oldkeys))
 staff=[]; mins=[]; roles=[]
 for j,s in enumerate(p['slots']):
  active=[x[i] for i in byslot[j]]
  g=model.NewIntVar(0,s.demand,f'staff_gap_{j}');model.Add(g>=s.demand-sum(active));staff.append(g)
  m=model.NewIntVar(0,s.minimum,f'min_gap_{j}');model.Add(m>=s.minimum-sum(active));mins.append(m)
  for r,n in s.roles.items():
   q=model.NewIntVar(0,n,f'role_gap_{j}_{r}')
   model.Add(q>=n-sum(x[i] for i in byslot[j] if cand[i].role==r));roles.append(q)
 add_constraints(model,x,p,byemployee)
 model.Minimize(sum(staff))
 hint_week(model,x,p,old)
 oldrows=coverage(p,old)
 for j,row in enumerate(oldrows):
  model.AddHint(staff[j],row['shortage']); model.AddHint(mins[j],row['minimum_shortage'])
 for var in roles:
  _,_,j,r=var.Name().split('_',3)
  model.AddHint(var,max(0,p['slots'][int(j)].roles[r]-oldrows[int(j)].get('role_'+r,0)))
 assert len(model.Proto().solution_hint.vars)==len(model.Proto().variables), 'Incomplete diagnostic hint'
 solver=cp_model.CpSolver(); solver.parameters.num_search_workers=1;solver.parameters.max_time_in_seconds=120;solver.parameters.random_seed=53
 solver.parameters.cp_model_presolve=False
 solver.parameters.log_search_progress=True
 t=perf_counter(); status=solver.Solve(model); elapsed=perf_counter()-t
 out={'status':solver.StatusName(status),'seconds':elapsed,'budget_seconds':120,'candidates':len(cand),'employees':len(p['employees']),'slots':len(p['slots']),'bound':solver.BestObjectiveBound(),'objective_units':'person_quarter_hours','objective':solver.ObjectiveValue() if status in (cp_model.OPTIMAL,cp_model.FEASIBLE) else None,'boundary_complete':p['personnel_basis']['boundary_complete']}
 if status in (cp_model.FEASIBLE,cp_model.OPTIMAL):
  chosen=[a for i,a in enumerate(cand) if solver.Value(x[i])]
  rows=coverage(p,chosen)
  result=finish(p,chosen,'c10_minimum_slack',elapsed)
  assert not audit(p,chosen,check_contract=True)
  assert not verify_rows(p,chosen,result['coverage'])
  hrs=lambda field:sum(r[field]*s.duration.total_seconds()/3600 for r,s in zip(rows,p['slots']))
  # slots are 15-minute slots, so use the canonical grid size.
  def gap(predicate):
   return sum(predicate(r,s)*0.25 for r,s in zip(rows,p['slots']))
  bybranch=Counter(); byday=Counter(); byslotdetail=[]
  for r,s in zip(rows,p['slots']):
   z=max(0,r['required']-r['assigned'])
   if z:
    bybranch[s.branch]+=z*.25;byday[s.start.date().isoformat()]+=z*.25
    byslotdetail.append({'branch':s.branch,'start':s.start.isoformat(),'required':s.demand,'assigned':r['assigned'],'gap':z,'roles':s.roles,'role_assigned':{k:r.get('role_'+k,0) for k in s.roles},'minimum':s.minimum,'minimum_gap':r['minimum_shortage']})
  out.update(metrics=result['metrics'],total_missing_person_hours=sum(r['shortage']*.25 for r in rows),
   missing_minimum_hours=sum(r['minimum_shortage']*.25 for r in rows),
   missing_cash_hours=sum(max(0,s.roles.get('KASSE',0)-r.get('role_KASSE',0))*.25 for r,s in zip(rows,p['slots'])),
   missing_kitchen_hours=sum(max(0,s.roles.get('KUECHE',0)-r.get('role_KUECHE',0))*.25 for r,s in zip(rows,p['slots'])),
   by_branch=dict(bybranch),by_day=dict(byday),worst_slots=sorted(byslotdetail,key=lambda q:(-q['gap'],q['start'])),
   personnel_errors=audit(p,chosen,check_contract=True),coverage_mismatches=verify_rows(p,chosen,result['coverage']))
  (HERE/'minimum_slack_plan.json').write_text(json.dumps({**result,'plan':plan_rows(p,result)},ensure_ascii=False,indent=2,default=str),encoding='utf8')
 (HERE/'minimum_slack_result.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(out,ensure_ascii=False,indent=2),flush=True)
if __name__=='__main__':main()
