"""Test actual lower-hour limits without changing original employee records."""
from build_full_test import *
def main():
 with (OUT/'phase1.pkl').open('rb') as f:p,old,chosen,original=pickle.load(f)
 p['policy']=copy.deepcopy(p['policy']);p['policy']['enforce_contract_minimum']=True
 bad=[];per=defaultdict(list)
 for a in chosen:per[a.employee].append(a)
 for k,e in original.items():
  q={**p,'employees':{k:e}}
  if errors(q,per[k],check_contract=True):bad.append(k)
 log('Strict contract employees needing repair '+str(len(bad)))
 policy=copy.deepcopy(p['policy']);policy['start_step_minutes']=15;policy['shift_net_minutes']=list(range(180,481,15))
 ep=build_problem(p['demand_frame'],p['schedule'],{k:original[k] for k in bad},policy,p['start'],p['end'],p['now'],p['context'])
 pool=defaultdict(list)
 for a in ep['assignments']:
  if not boundary_conflict(p,a):pool[a.employee].append(a)
 reports=[];repaired=[]
 for k,e in original.items():
  if k not in bad:repaired.extend(per[k]);continue
  oldkeys={a.key for a in per[k]}
  # Individual feasibility uses equivalent roles only once and a smaller grid.
  # An infeasible result here proves only this explicitly documented subset.
  reduced={}
  for a in pool[k]:
   if a.shift.start.minute==0 and a.shift.minutes%60==0:
    reduced.setdefault((a.shift.start,a.shift.end,a.shift.breaks),a)
  candidates=list({a.key:a for a in list(reduced.values())+per[k]}.values())
  q={**p,'employees':{k:e},'assignments':candidates}
  model=cp_model.CpModel();x=[model.NewBoolVar(f'x{i}') for i in range(len(candidates))]
  add_constraints(model,x,q,{k:list(range(len(candidates)))})
  keys={a.key for a in per[k]}
  model.Maximize(sum((100000*int(a.key in keys)+a.shift.minutes)*x[i] for i,a in enumerate(candidates)))
  for i,a in enumerate(candidates):model.AddHint(x[i],int(a.key in keys))
  solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=3;solver.parameters.num_search_workers=1;solver.parameters.random_seed=53
  solver.parameters.cp_model_probing_level=0;solver.parameters.symmetry_level=0;solver.parameters.linearization_level=0
  solver.parameters.stop_after_first_solution=True
  status=solver.Solve(model)
  selected=[a for i,a in enumerate(candidates) if solver.Value(x[i])] if status in (cp_model.OPTIMAL,cp_model.FEASIBLE) else per[k]
  issues=errors(q,selected,check_contract=True)
  reports.append(dict(employee=k,status=solver.StatusName(status),seconds=solver.WallTime(),candidates=len(candidates),minimum_hours=e.attributes.get('flex_untergrenze_stunden'),audit_errors=issues))
  repaired.extend(selected);log(str(reports[-1]))
  write('strict_contract_checks.json',reports)
 issues=errors(p,repaired,check_contract=True)
 write('strict_contract_result.json',dict(status='FEASIBLE' if not issues else 'NOT_ACHIEVED',errors=issues,individual_status_counts=dict(Counter(r['status'] for r in reports)),note='Separate strict test, hourly starts/whole-hour lengths plus prior shifts; equivalent roles collapsed. Infeasibility applies to this subset only. Productive defaults unchanged'))
 if not issues:
  p['assignments']=repaired
  with (OUT/'phase1_strict.pkl').open('wb') as f:pickle.dump((p,old,repaired,original),f)
if __name__=='__main__':main()
