"""Isolated additive C10 experiment. Never writes source database or policy."""
import sys,json,copy,pickle,heapq,html,hashlib
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from time import perf_counter
import numpy as np
from ortools.sat.python import cp_model
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'src'))
from restaurant_planning.optimization.domain import Employee,Shift,Assignment,load_policy
from restaurant_planning.optimization.service import prepare,plan_rows,week_rows
from restaurant_planning.optimization.problem import build_problem,is_open
from restaurant_planning.optimization.c10_rules import profile,add_constraints
from restaurant_planning.optimization.c10_audit import errors,coverage,verify_rows
from restaurant_planning.optimization.partial import layouts,finish
from restaurant_planning.optimization.reporting32 import read_assignments
from restaurant_planning.optimization.eligibility import eligibility,incompatible,week_cap
from restaurant_planning.optimization.week_context import boundary_conflict
HERE=Path(__file__).resolve().parent
OUT=HERE/'full_coverage_test';OUT.mkdir(exist_ok=True)
DB=HERE.parent/'integration_20261121/run_final_30s/c10_test.sqlite'
def write(name,data):
 (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf8')
def log(s):print(s,flush=True)
def phase1():
 start=datetime(2026,11,23)
 p=prepare(start,['F01','F02','F03','F04'],policy=profile(load_policy()),database=DB,
  week_document=json.loads((HERE/'context_23.json').read_text(encoding='utf8')),
  now=datetime(2026,11,18,12,tzinfo=ZoneInfo('Europe/Berlin')))
 original=copy.deepcopy(p['employees'])
 old=read_assignments({'plan':json.loads((HERE/'result_23.json').read_text(encoding='utf8'))['plan']})
 assert not errors(p,old,check_contract=True)
 log('Original candidates '+str(len(p['assignments'])))
 policy=copy.deepcopy(p['policy']);policy['start_step_minutes']=15
 policy['shift_net_minutes']=list(range(180,481,15))
 expanded=build_problem(p['demand_frame'],p['schedule'],p['employees'],policy,p['start'],p['end'],p['now'],p['context'])
 expanded['assignments']=[a for a in expanded['assignments'] if not boundary_conflict(p,a)]
 # Only candidate controls change; operational requirements and hard rules are identical.
 assert expanded['slots']==p['slots']
 p['assignments']=list({a.key:a for a in p['assignments']+expanded['assignments']}.values())
 log('Expanded candidates '+str(len(p['assignments'])))
 cover,byemployee,reverse=layouts(p)
 relaxed=[]
 for j,s in enumerate(p['slots']):
  ids={p['assignments'][i].employee for i in cover[j]}
  roles={r:len({p['assignments'][i].employee for i in cover[j] if p['assignments'][i].role==r}) for r in s.roles}
  if len(ids)<max(s.demand,s.minimum) or any(roles[r]<n for r,n in s.roles.items()):
   relaxed.append(dict(branch=s.branch,start=s.start,end=s.end,required=s.demand,eligible_people=len(ids),role_required=s.roles,eligible_roles=roles))
 rows=coverage(p,old);staff=np.array([r['assigned'] for r in rows]); req=np.array([s.demand for s in p['slots']])
 rc={r:np.array([q.get('role_'+r,0) for q in rows]) for r in ('KASSE','KUECHE')}
 rr={r:np.array([s.roles.get(r,0) for s in p['slots']]) for r in rc}
 chosen=list(old);selected={a.key for a in chosen};per=defaultdict(list)
 for a in chosen:per[a.employee].append(a)
 used=Counter()
 committed={a.key:a for a in chosen+p['context'].reserve+p['context'].locked}
 for a in committed.values():used[a.employee]+=a.shift.minutes
 for e,n in p['context'].leave_credits.items():used[e]+=n
 def gain(i):
  ids=reverse[i];a=p['assignments'][i]
  return int((staff[ids]<req[ids]).sum())+2*int((rc[a.role][ids]<rr[a.role][ids]).sum()) if a.role in rc else int((staff[ids]<req[ids]).sum())
 heap=[]
 for i,a in enumerate(p['assignments']):
  if a.key not in selected:
   g=gain(i)
   if g:heap.append((-g,a.shift.minutes,i))
 heapq.heapify(heap)
 while heap:
  neg,_,i=heapq.heappop(heap);a=p['assignments'][i];e=p['employees'][a.employee]
  if used[a.employee]+a.shift.minutes>week_cap(e,p['policy'],p['start'].date()):continue
  if any(incompatible(a,b,e,p['policy']) for b in per[a.employee]):continue
  g=gain(i)
  if not g:continue
  if g<-neg:heapq.heappush(heap,(-g,a.shift.minutes,i));continue
  if errors(p,per[a.employee]+[a]):continue
  chosen.append(a);per[a.employee].append(a);staff[reverse[i]]+=1;used[a.employee]+=a.shift.minutes
  if a.role in rc:rc[a.role][reverse[i]]+=1
 log('Existing staff after extra shifts: '+str(sum(max(0,r['required']-r['assigned'])*.25 for r in coverage(p,chosen))))
 assert p['employees']==original
 assert not errors(p,chosen,check_contract=True)
 write('expanded_candidates.json',dict(original_candidates=142468,expanded_candidates=len(p['assignments']),
  controls=dict(start_step_minutes=15,net_minutes=list(range(180,481,15)),break_offsets_minutes=[120,180,240],note='Existing template break variants; not exhaustive over all legal geometries'),
  relaxed_necessary_condition_status='INFEASIBLE' if relaxed else 'NOT_DISPROVED',impossible_slots=relaxed,
  rejected=expanded['rejected'],baseline_metrics=finish(p,old,'reference',0)['metrics'],expanded_metrics=finish(p,chosen,'expanded_additive_greedy',0)['metrics']))
 # Persist only the small selected candidate set plus problem context for synthesis.
 p['assignments']=chosen
 with (OUT/'phase1.pkl').open('wb') as f:pickle.dump((p,old,chosen,original),f)
 write('original_employees.json',{k:dict(attributes=e.attributes,details=e.details) for k,e in original.items()})

def synthetic(identifier,branch):
 return Employee(identifier,dict(mitarbeiter_id=identifier,vorname='SYNTHETISCH',nachname=identifier,
  stammfiliale_id=branch,bruttostundenlohn_eur=17.0,vertragsstunden_woche=48,
  flex_untergrenze_stunden=0,flex_obergrenze_stunden=48,geburtsdatum='1990-01-01',
  status='Aktiv',vertrag_seit='2026-11-22',vertrag_befristet_bis='2026-11-29',
  arbeit_auf_abruf='Nein',filialwechsel_grundsaetzlich='Nein',
  wochenendverfuegbar_grundsaetzlich='Ja',bereitschaft_nachtschicht='Ja',
  scenario_only=True,contract_note='Synthetic voluntary variable-hours supplementary employment; 0h guaranteed, 48h cap; no on-call contract'),
  {'Qualifikationen':[dict(qualifikation_code=r,status='Aktiv',niveau=3,experiment_valid_from='2026-11-22') for r in ['KASSE','KUECHE']],
   'Verfügbarkeit':[dict(wochentag=d,verfuegbar_ab='00:00',verfuegbar_bis='00:00',bis_folgetag='Ja') for d in ['Mo','Di','Mi','Do','Fr','Sa','So']]})

def phase2():
 with (OUT/'phase1.pkl').open('rb') as f:p,old,chosen,original=pickle.load(f)
 # Explicit incoming duties solve the 1h/2h opening fragments at the week edge.
 # They remain >=3h duties; only synthetic people/context are added.
 p['context']=copy.deepcopy(p['context'])
 for branch,endhour in [('F02',2),('F04',1)]:
  for role in ['KASSE','KUECHE']:
   identifier=f'SYN_{branch}_EDGE_{role}'
   e=synthetic(identifier,branch);e.attributes.update(vertragsstunden_woche=endhour,flex_untergrenze_stunden=endhour)
   p['employees'][identifier]=e
   end=p['start']+timedelta(hours=endhour);begin=end-timedelta(hours=3)
   a=Assignment(identifier,Shift(f'{branch}|explicit_incoming|{role}',branch,begin,end),role)
   p['context'].locked.append(a);chosen.append(a)
 p['assignments']=chosen
 assert not errors(p,chosen,check_contract=True)
 rows=coverage(p,chosen); duties=[];stages=[]
 for branch in ['F01','F02','F03','F04']:
  slots=[s for s in p['slots'] if s.branch==branch]
  base=[r for r in rows if r['branch_id']==branch]
  targets=np.array([max(r['shortage'],r['minimum_shortage']) for r in base])
  rtargets={r:np.array([max(0,s.roles[r]-row.get('role_'+r,0)) for s,row in zip(slots,base)]) for r in ['KASSE','KUECHE']}
  employee=synthetic('TEMPLATE',branch);options=[];idx=[]
  t=p['start']
  while t<p['end']:
   for net in [180,240,300,360,420,480]:
    for pause,at in ([(0,0)] if net<=360 else [(30,180),(30,240)]):
     end=t+timedelta(minutes=net+pause)
     if end>p['end'] or not all(is_open(t+timedelta(minutes=m),branch,p['schedule']) for m in range(0,net+pause,15)):continue
     shift=Shift(f'{branch}|synthetic|{t.isoformat()}|{net}|{at}',branch,t,end,((t+timedelta(minutes=at),t+timedelta(minutes=at+pause)),) if pause else ())
     ids=np.array([j for j,s in enumerate(slots) if shift.covers(s)],dtype=int)
     if not len(ids):continue
     for role in ['KASSE','KUECHE']:
      if not (np.any(targets[ids]) or np.any(rtargets[role][ids])):continue
      assert eligibility(employee,shift,role,p['policy'],p['now'],p['context']) is None
      options.append((shift,role));idx.append(ids)
   t+=timedelta(minutes=15)
  # Construct an explicit feasible covering hint, independently of solver search.
  need=targets.copy(); rn={r:v.copy() for r,v in rtargets.items()};hint=Counter()
  while np.any(need) or any(np.any(v) for v in rn.values()):
   best=None
   for i,((s,r),ids) in enumerate(zip(options,idx)):
    gain=int((need[ids]>0).sum())+int((rn[r][ids]>0).sum())
    score=(gain/s.minutes,gain,-s.minutes,-i)
    if best is None or score>best[0]:best=(score,i)
   assert best and best[0][1]>0,'No legal shift can cover remaining gap'
   i=best[1];hint[i]+=1;ids=idx[i];r=options[i][1]
   need[ids]=np.maximum(0,need[ids]-1);rn[r][ids]=np.maximum(0,rn[r][ids]-1)
  model=cp_model.CpModel();x=[model.NewIntVar(0,max(int(targets.max()),int(rtargets[r].max()),1),f'd{i}') for i,(_,r) in enumerate(options)]
  covers=defaultdict(list);roles=defaultdict(list)
  for i,ids in enumerate(idx):
   for j in ids:covers[j].append(x[i]);roles[j,options[i][1]].append(x[i])
  for j in range(len(slots)):
   model.Add(sum(covers[j])>=int(targets[j]))
   for r in rtargets:model.Add(sum(roles[j,r])>=int(rtargets[r][j]))
  model.Minimize(sum((s.minutes*1000+1)*x[i] for i,(s,r) in enumerate(options)))
  for i,v in enumerate(x):model.AddHint(v,hint[i])
  solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=25;solver.parameters.num_search_workers=4;solver.parameters.random_seed=53
  status=solver.Solve(model);counts={i:solver.Value(v) for i,v in enumerate(x)} if status in (cp_model.OPTIMAL,cp_model.FEASIBLE) else hint
  selected=[options[i] for i,n in counts.items() for _ in range(n)]
  duties.extend((Shift(s.key+f'|duty{k}',s.branch,s.start,s.end,s.breaks),r) for k,(s,r) in enumerate(selected))
  stages.append(dict(stage='residual_shift_cover',branch=branch,status=solver.StatusName(status),seconds=solver.WallTime(),objective=solver.ObjectiveValue() if status in (cp_model.OPTIMAL,cp_model.FEASIBLE) else None,bound=solver.BestObjectiveBound(),duties=len(selected),hours=sum(s.minutes for s,r in selected)/60,used_greedy_fallback=status not in (cp_model.OPTIMAL,cp_model.FEASIBLE)))
  log(str(stages[-1]))
 write('cover_stages.json',stages)
 with (OUT/'phase2.pkl').open('wb') as f:pickle.dump((p,old,chosen,original,duties,stages),f)

def phase3():
 with (OUT/'phase2.pkl').open('rb') as f:p,old,chosen,original,duties,stages=pickle.load(f)
 additions=[a for a in chosen if a.employee not in original]
 chosen=[a for a in chosen if a.employee in original]
 newpeople={k:e for k,e in p['employees'].items() if k not in original}
 for branch in ['F01','F02','F03','F04']:
  local=sorted([(s,r) for s,r in duties if s.branch==branch],key=lambda z:z[0].start)
  # Safe first-fit coloring provides a full feasible incumbent and finite headcount.
  groups=[];emps=[]
  for s,r in local:
   found=False
   for n,group in enumerate(groups):
    a=Assignment(emps[n].id,s,r)
    q={**p,'employees':{emps[n].id:emps[n]}}
    if not errors(q,group+[a],check_contract=True):group.append(a);found=True;break
   if not found:
    e=synthetic(f'SYN_{branch}_{len(groups)+1:02}',branch);emps.append(e);groups.append([Assignment(e.id,s,r)])
  q={**p,'employees':{e.id:e for e in emps}}
  candidates=[Assignment(e.id,s,r) for e in emps for s,r in local]
  q['assignments']=candidates
  by=defaultdict(list)
  model=cp_model.CpModel();x=[model.NewBoolVar(f'x{i}') for i in range(len(candidates))]
  n=len(local)
  for i,a in enumerate(candidates):by[a.employee].append(i)
  for j in range(n):model.AddExactlyOne(x[k*n+j] for k in range(len(emps)))
  used=[model.NewBoolVar(f'used{k}') for k in range(len(emps))]
  for k in range(len(emps)):
   model.AddMaxEquality(used[k],x[k*n:(k+1)*n])
   if k:model.Add(used[k]<=used[k-1])
  add_constraints(model,x,q,by)
  model.Minimize(sum(used))
  keys={a.key for g in groups for a in g}
  for i,a in enumerate(candidates):model.AddHint(x[i],int(a.key in keys))
  solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=30;solver.parameters.num_search_workers=4;solver.parameters.random_seed=53
  status=solver.Solve(model)
  picked=[a for i,a in enumerate(candidates) if solver.Value(x[i])] if status in (cp_model.FEASIBLE,cp_model.OPTIMAL) else [a for g in groups for a in g]
  ids={a.employee for a in picked}
  for e in emps:
   if e.id not in ids:continue
   hours=sum(a.shift.minutes for a in picked if a.employee==e.id)/60
   e.attributes.update(vertragsstunden_woche=hours,flex_untergrenze_stunden=hours,
    contract_note='Synthetic voluntary fixed part-time week: guaranteed hours equal exported planned hours; no on-call contract; 48h hard upper cap')
   newpeople[e.id]=e
  additions.extend(picked)
  stages.append(dict(stage='fixed_duties_headcount',branch=branch,status=solver.StatusName(status),seconds=solver.WallTime(),headcount=len(ids),bound=solver.BestObjectiveBound(),scope='Only selected residual duties; not global hiring optimality'))
  log(str(stages[-1]))
 p['employees'].update(newpeople)
 # Reuse a packed supplementary employee for an incoming boundary duty where
 # the complete output-side audit permits it; never shorten the boundary duty.
 for edge in list(additions):
  if '_EDGE_' not in edge.employee:continue
  for identifier,e in list(newpeople.items()):
   if '_EDGE_' in identifier or e.home!=edge.shift.branch:continue
   incoming=Assignment(identifier,edge.shift,edge.role)
   q={**p,'employees':{identifier:e},'context':copy.deepcopy(p['context'])}
   q['context'].locked=[incoming if a.key==edge.key else a for a in q['context'].locked]
   items=[a for a in additions if a.employee==identifier]+[incoming]
   if errors(q,items,check_contract=True):continue
   additions.remove(edge);additions.append(incoming)
   p['context']=q['context'];p['employees'].pop(edge.employee);newpeople.pop(edge.employee)
   # Guaranteed hours refer to the current week; pre-week paid work is separate.
   from restaurant_planning.optimization.c10_rules import footprint
   hours=sum(sum(v for d,v in footprint(a).items() if p['start'].date()<=d<p['end'].date()) for a in items)/60
   e.attributes.update(vertragsstunden_woche=hours,flex_untergrenze_stunden=hours)
   break
 p['assignments']=chosen+additions
 assert {k:p['employees'][k] for k in original}==original
 assert not errors(p,chosen+additions,check_contract=True)
 result=finish(p,chosen+additions,'synthetic_additive_full_coverage_test',0)
 assert result['complete'] and not verify_rows(p,chosen+additions,result['coverage'])
 write('synthetic_employees.json',{k:dict(attributes=e.attributes,details=e.details,synthetic=True,assumptions=['voluntary night and weekend availability','no adjacent-week duties or external employment','qualification level 3 assumed for test','17 EUR/h assumed, excludes employer costs and premiums']) for k,e in newpeople.items()})
 write('solver_stages.json',stages)
 write('full_plan.json',{k:v for k,v in result.items() if k!='assignments'}|{'plan':plan_rows(p,result)})
 write('full_problem_snapshot.json',dict(policy=p['policy'],schedule=p['schedule'],slots=[dict(branch=s.branch,start=s.start,end=s.end,demand=s.demand,minimum=s.minimum,roles=s.roles) for s in p['slots']]))
 with (OUT/'final.pkl').open('wb') as f:pickle.dump((p,old,chosen,additions,result),f)
 log('FULL '+str(result['metrics']))

if __name__=='__main__':
 {'phase1':phase1,'phase2':phase2,'phase3':phase3}[sys.argv[1] if len(sys.argv)>1 else 'phase1']()
