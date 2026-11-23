"""Reduce scheduled time at fixed 199 employees and unchanged C10 rules."""
import pickle,json,logging
from collections import defaultdict
from datetime import timedelta
from ortools.sat.python import cp_model
from validate_minimum_personnel import HERE,OUT,export
from restaurant_planning.optimization.domain import Shift,Assignment
from restaurant_planning.optimization.eligibility import eligibility
from restaurant_planning.optimization.week_context import boundary_conflict
from restaurant_planning.optimization.c10_rules import add_constraints
from restaurant_planning.optimization.c10_audit import errors

def solve(p,chosen,seconds=120):
  started=__import__('time').perf_counter();chosen=list(chosen); stages=[]
  for branch in sorted(p['schedule']):
    employees={k:e for k,e in p['employees'].items() if e.home==branch}
    old=[a for a in chosen if a.shift.branch==branch]
    fixed_keys={a.key for a in p['context'].locked+p['context'].reserve}
    fixed=[a for a in old if a.key in fixed_keys];movable=[a for a in old if a.key not in fixed_keys]
    cand=[];groups=[]
    for a in movable:
      options={a.key:a};e=employees[a.employee]
      for day in range(-6,7):
       for delta in (0,):
        start=a.shift.start+timedelta(days=day,minutes=delta)
        if start<p['start'] or start>=p['end']:continue
        for net in (a.shift.minutes, max(180,a.shift.minutes-60), max(180,a.shift.minutes-120)):
         pause=30 if net>360 else 0
         for at in ([180,240] if pause else [0]):
          end=start+timedelta(minutes=net+pause)
          if end>p['end']:continue
          breaks=((start+timedelta(minutes=at),start+timedelta(minutes=at+pause)),) if pause else ()
          sh=Shift(a.shift.key+f'|eco_{day}_{delta}_{net}_{at}',branch,start,end,breaks)
          for role in sorted(set(p['policy']['assignment_roles'])|{a.role}):
           aa=Assignment(a.employee,sh,role)
           if eligibility(e,sh,role,p['policy'],p['now'],p['context']) or boundary_conflict(p,aa):continue
           options[aa.key]=aa
      group=list(range(len(cand),len(cand)+len(options)));cand.extend(options.values());groups.append(group)
    model=cp_model.CpModel();x=[model.NewBoolVar(f'x{i}') for i in range(len(cand))]
    for g in groups:model.AddExactlyOne(x[i] for i in g)
    sub=dict(p,employees=employees,assignments=cand,slots=[s for s in p['slots'] if s.branch==branch])
    by=defaultdict(list)
    for i,a in enumerate(cand):by[a.employee].append(i)
    add_constraints(model,x,sub,by,fixed=fixed)
    refs=defaultdict(list);lookup={(s.branch,s.start):j for j,s in enumerate(sub['slots'])}
    for i,a in enumerate(cand):
     for lo,hi in a.shift.work:
      t=lo
      while t<hi:
       j=lookup.get((branch,t))
       if j is not None:refs[j].append(i)
       t+=timedelta(minutes=15)
    for j,s in enumerate(sub['slots']):
     model.Add(sum(x[i] for i in refs[j])>=max(s.demand,s.minimum))
     for role,n in s.roles.items():model.Add(sum(x[i] for i in refs[j] if cand[i].role==role)>=n)
    # Minimize paid work first, then direct wage; all coverage hard.
    model.Minimize(sum((a.shift.minutes*100000+employees[a.employee].wage_cents*a.shift.minutes)*x[i] for i,a in enumerate(cand)))
    for i,a in enumerate(cand):model.AddHint(x[i],int(any(a.employee==b.employee and a.shift.start==b.shift.start and a.shift.end==b.shift.end and a.role==b.role for b in movable)))
    solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=seconds;solver.parameters.num_search_workers=4;solver.parameters.random_seed=53;solver.parameters.cp_model_presolve=False
    status=solver.Solve(model);stages.append(dict(branch=branch,status=solver.StatusName(status),seconds=solver.WallTime(),candidates=len(cand),objective=solver.ObjectiveValue() if status in (cp_model.FEASIBLE,cp_model.OPTIMAL) else None,bound=solver.BestObjectiveBound()))
    if status not in (cp_model.FEASIBLE,cp_model.OPTIMAL):return None,stages
    chosen=[a for a in chosen if a.shift.branch!=branch]+fixed+[cand[i] for i in range(len(cand)) if solver.Value(x[i])]
    q=dict(p,assignments=chosen)
    issues=errors(q,[a for a in chosen if a.shift.branch==branch],check_contract=True)
    if issues:
      stages[-1]['audit_issues']=issues
      return None,stages
  return chosen,dict(stages=stages,total_seconds=__import__('time').perf_counter()-started)

def main():
 p,res=pickle.load(open(OUT/'duties_26/validated_output.pkl','rb'));chosen,info=solve(p,res['assignments'])
 if chosen:
  report=export(p,chosen,'FEASIBLE_FIXED_199_ECONOMIC',sum(s['seconds'] for s in info['stages']),'economic');assert report['status']=='COMPLETE_VALIDATED';info|=report
 (OUT/'economic_solver.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(info,indent=2))
if __name__=='__main__':main()
