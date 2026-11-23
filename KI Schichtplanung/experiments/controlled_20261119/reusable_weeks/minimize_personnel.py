"""Fresh weekly-pattern CP headcount experiment. No reference roster import."""
import sys,json,pickle,hashlib,random,logging,gc,math
from pathlib import Path
from datetime import timedelta,datetime
from collections import defaultdict,Counter
from time import perf_counter
HERE=Path(__file__).resolve().parent;OUT=HERE/'personnel_minimization';OUT.mkdir(exist_ok=True)
sys.path.insert(0,str(HERE.parents[2]/'src'))
from ortools.sat.python import cp_model
from restaurant_planning.optimization.domain import Shift,Assignment
from restaurant_planning.optimization.eligibility import eligibility,weekly_intervals,merge_intervals,week_cap
from restaurant_planning.optimization.problem import is_open
from restaurant_planning.optimization.week_context import boundary_conflict
from restaurant_planning.optimization.c10_rules import add_constraints,hint_week,footprint
from restaurant_planning.optimization.c10_audit import errors,coverage
from restaurant_planning.optimization.partial import finish
from restaurant_planning.optimization.service import plan_rows
logging.basicConfig(level=logging.INFO,stream=sys.stdout,format='%(asctime)s %(message)s')
def guard(event,args):
 if event=='open' and any(k in str(args[0]).replace('\\','/').lower() for k in ['full_plan.json','solver_plan.json','solver_output.pkl','final.pkl','phase1.pkl','phase2.pkl','repair.pkl','rebuild.pkl','result_23.json','reference_plan']):
  raise RuntimeError('Solved roster/reference access prohibited: '+str(args[0]))
sys.addaudithook(guard)
def write(name,data):(OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf8')

def candidates_for(p,e):
 if e.minor(p['start'].date()) and (not p['policy']['include_minors'] or e.id not in p['policy']['confirmed_youth_eligibility']):return []
 windows=merge_intervals(weekly_intervals(e,'Verfügbarkeit',p['start'],p['end']))
 roles=[r for r in p['policy']['assignment_roles'] if any(q['qualifikation_code']==r and q['status']=='Aktiv' and q['niveau']>=2 for q in e.details.get('Qualifikationen',[]))]
 roles=[r for r in roles if r in p['policy']['role_requirements']] or roles[:1]
 if not roles:return []
 fixed=[a for a in p['context'].locked+p['context'].reserve if a.employee==e.id]
 prior=p['context'].leave_credits.get(e.id,0)+sum(sum(n for d,n in footprint(a).items() if p['start'].date()<=d<p['end'].date()) for a in fixed)
 low=max(0,round(float(e.attributes['flex_untergrenze_stunden'])*60)-prior)
 high=week_cap(e,p['policy'],p['start'].date())-prior
 nets=list(p['policy']['shift_net_minutes'])
 if math.ceil(low/30)>math.floor(high/30):nets+=list(range(195,481,30))
 result=[];t=p['start']
 while t<p['end']:
  if not is_open(t,e.home,p['schedule']):t+=timedelta(minutes=15);continue
  for net in nets:
   for pause,at in ([(0,0)] if net<=360 else [(30,180),(30,240)]):
    end=t+timedelta(minutes=net+pause)
    if end>p['end']:continue
    if t.minute not in (0,30) and not any(t==lo or end==hi for lo,hi in windows):continue
    if not any(lo<=t and end<=hi for lo,hi in windows):continue
    if not all(is_open(t+timedelta(minutes=m),e.home,p['schedule']) for m in range(0,net+pause,15)):continue
    br=((t+timedelta(minutes=at),t+timedelta(minutes=at+pause)),) if pause else ()
    s=Shift(f'{e.home}|fresh_min|{t.isoformat()}|{net}|{pause}|{at}',e.home,t,end,br)
    for role in roles:
     a=Assignment(e.id,s,role)
     if not eligibility(e,s,role,p['policy'],p['now'],p['context']) and not boundary_conflict(p,a):
      result.append(a);break  # one geometry, roles selected later by master
  t+=timedelta(minutes=15)
 return result

def build_employee(p,k,seed_patterns=()):
 e=p['employees'][k];full=candidates_for(p,e)
 needed={a.key for items in seed_patterns for a in items};selected={a.key:a for a in full if a.key in needed}
 buckets=defaultdict(list);rng=random.Random(int(hashlib.sha256(k.encode()).hexdigest()[:8],16))
 for a in full:buckets[a.shift.start.weekday(),a.shift.minutes].append(a)
 for values in buckets.values():
  values.sort(key=lambda a:(a.shift.start,a.shift.end,a.shift.breaks));sample=[values[0],values[-1]]
  sample+=rng.sample(values,min(2,len(values)))
  selected.update({a.key:a for a in sample})
 cand=list(selected.values());q=dict(p,employees={k:e},assignments=cand)
 model=cp_model.CpModel();x=[model.NewBoolVar(f'x{i}') for i in range(len(cand))]
 add_constraints(model,x,q,{k:list(range(len(cand)))})
 locked=[a for a in p['context'].locked if a.employee==k]
 return dict(q=q,candidates=cand,model=model,x=x,locked=locked,last=None,patterns=[],seen=set())

def price_employee(p,k,data,weights,seed,seconds):
 cand=data['candidates'];model=data['model'];x=data['x'];rng=random.Random(seed)
 lookup={(s.branch,s.start):j for j,s in enumerate(p['slots'])}
 coeff=[]
 for a in cand:
  value=0
  for lo,hi in a.shift.work:
   t=lo
   while t<hi:
    j=lookup.get((a.shift.branch,t))
    if j is not None:value+=weights[j]
    t+=timedelta(minutes=15)
  coeff.append(value*100+rng.randrange(30))
 if data['last'] is None:model.ClearObjective()
 else:model.Maximize(sum(v*var for v,var in zip(coeff,x)))
 if data['last'] is not None:hint_week(model,x,data['q'],data['last'])
 solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=seconds
 solver.parameters.num_search_workers=4;solver.parameters.random_seed=seed
 if data['last'] is None:solver.parameters.stop_after_first_solution=True
 else:
  solver.parameters.cp_model_probing_level=0;solver.parameters.symmetry_level=0
  solver.parameters.cp_model_presolve=False
 status=solver.Solve(model)
 if status not in (cp_model.OPTIMAL,cp_model.FEASIBLE):return solver.StatusName(status),False
 chosen=[a for i,a in enumerate(cand) if solver.Value(x[i])]+data['locked']
 chosen=list({a.key:a for a in chosen}.values())
 assert not errors(data['q'],chosen,check_contract=True)
 data['last']=chosen;key=tuple(sorted(a.key for a in chosen))
 if key in data['seen']:return solver.StatusName(status),False
 data['seen'].add(key);data['patterns'].append(chosen)
 return solver.StatusName(status),True

def master(p,library,branch,seconds=30,headcount_cap=None):
 people={k:e for k,e in p['employees'].items() if e.home==branch}
 model=cp_model.CpModel();patterns={};active={};shift_patterns=defaultdict(list);shift_objects={}
 mandatory={a.employee for a in p['context'].locked+p['context'].reserve}
 for k,e in people.items():
  pv=[]
  for n,items in enumerate(library[k]['patterns']):
   y=model.NewBoolVar(f'pattern_{k}_{n}');patterns[k,n]=y;pv.append(y)
   for a in items:shift_patterns[a.key].append(y);shift_objects[a.key]=a
  if k.startswith('SYN_'):
   active[k]=model.NewBoolVar('active_'+k);model.Add(sum(pv)==active[k])
   if k in mandatory:model.Add(active[k]==1)
  else:model.Add(sum(pv)==1)
 shiftvars={};rolevars={};refs=defaultdict(list);rolerefs=defaultdict(list)
 lookup={(s.branch,s.start):j for j,s in enumerate(p['slots'])}
 protected={a.key for a in p['context'].locked}
 for key,items in shift_patterns.items():
  a=shift_objects[key];v=model.NewBoolVar('duty_'+str(len(shiftvars)));model.Add(v==sum(items));shiftvars[key]=v
  roles=[a.role] if key in protected else [r for r in p['policy']['assignment_roles'] if not eligibility(people[a.employee],a.shift,r,p['policy'],p['now'],p['context'])]
  rv={r:model.NewBoolVar('role_'+str(len(rolevars))+'_'+r) for r in roles};rolevars[key]=rv
  model.Add(sum(rv.values())==v)
  for lo,hi in a.shift.work:
   t=lo
   while t<hi:
    j=lookup.get((branch,t))
    if j is not None:
     refs[j].append(v)
     for r,var in rv.items():rolerefs[j,r].append(var)
    t+=timedelta(minutes=15)
 gaps=[]
 for j,s in enumerate(p['slots']):
  if s.branch!=branch:continue
  g=model.NewIntVar(0,s.demand,'gap_'+str(j));model.Add(g>=s.demand-sum(refs[j]));gaps.append(g)
  for r,n in s.roles.items():
   g=model.NewIntVar(0,n,'role_gap_'+str(j)+'_'+r);model.Add(g>=n-sum(rolerefs[j,r]));gaps.append(g)
 if headcount_cap is not None:model.Add(sum(active.values())<=headcount_cap)
 model.Minimize(sum(gaps)*10000000000+sum(active.values())*10000000+sum(shift_objects[k].shift.minutes*v for k,v in shiftvars.items()))
 solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=seconds;solver.parameters.num_search_workers=4;solver.parameters.random_seed=53
 status=solver.Solve(model);good=status in (cp_model.FEASIBLE,cp_model.OPTIMAL)
 chosen=[];selected=[];gap_values=None
 if good:
  selected=[k for k,v in active.items() if solver.Value(v)]
  for key,v in shiftvars.items():
   if solver.Value(v):
    a=shift_objects[key];role=next(r for r,var in rolevars[key].items() if solver.Value(var))
    chosen.append(Assignment(a.employee,a.shift,role))
  gap_values=sum(solver.Value(g) for g in gaps)
 return chosen,dict(branch=branch,status=solver.StatusName(status),seconds=solver.WallTime(),selected_extra=selected,extra_count=len(selected),gap_units=gap_values,objective=solver.ObjectiveValue() if good else None,bound=solver.BestObjectiveBound(),patterns=sum(len(library[k]['patterns']) for k in people),shifts=len(shiftvars),headcount_cap=headcount_cap,global_minimality_proven=False)

def main():
 start=perf_counter()
 with (HERE/'contract_consistency_test/search_inputs.pkl').open('rb') as f:p=pickle.load(f)
 assert len(p['employees'])==223 and not p['assignments'] and p['policy']['enforce_contract_minimum']
 write('input_manifest.json',dict(input_sha256=hashlib.sha256((HERE/'contract_consistency_test/search_inputs.pkl').read_bytes()).hexdigest(),people=223,original=173,optional=50,mandatory_extra=sorted({a.employee for a in p['context'].locked if a.employee.startswith('SYN_')}),semantics='Optional employment: full unchanged contract applies to each active extra; originals always retained. Locked duties force activation. If all 50 contracts are already binding, no deactivation is authorized.'))
 library={};allstats=[];best={};weights=[s.demand for s in p['slots']]
 checkpoint=OUT/'fresh_library_checkpoint.pkl'
 saved={}
 if checkpoint.exists():
  with checkpoint.open('rb') as f:saved=pickle.load(f)
 for k,e in p['employees'].items():
  data=build_employee(p,k,saved.get(k,()));library[k]=data
  if k in saved and saved[k]:
   data['patterns']=saved[k];data['seen']={tuple(sorted(a.key for a in items)) for items in saved[k]};data['last']=saved[k][-1]
  for n in range(max(0,4-len(data['patterns']))):
   rng=random.Random(53+n)
   w=[s.demand*(1+(n%2)*int(s.start.hour>=20 or s.start.hour<7)*4)+rng.randrange(10) for s in p['slots']]
   status,added=price_employee(p,k,data,w,53+n,10 if data['last'] is None else .35)
  logging.info('Fresh patterns %s: %s (%s columns)',k,len(data['patterns']),len(data['candidates']))
  saved[k]=data['patterns']
  with checkpoint.open('wb') as f:pickle.dump(saved,f)
  if not data['patterns'] and not k.startswith('SYN_'):raise RuntimeError('No fresh legal weekly pattern for '+k)
  # Pattern library needs candidates only while pricing; keep bounded resources.
 with (OUT/'fresh_library.pkl').open('wb') as f:pickle.dump((p,{k:v['patterns'] for k,v in library.items()}),f)
 for cycle in range(5):
  chosen=[];stats=[]
  for branch in sorted(p['schedule']):
   items,info=master(p,library,branch,seconds=40)
   allstats.append(dict(cycle=cycle,**info));stats.append(info);chosen.extend(items);logging.info('MASTER %s',info)
   if info['gap_units']==0:
    prev=best.get(branch)
    if prev is None or info['extra_count']<prev[1]['extra_count']:best[branch]=(items,info)
  write('master_runs.json',allstats)
  with (OUT/'best_branches.pkl').open('wb') as f:pickle.dump(best,f)
  if len(best)==4:
   total=sum(info['extra_count'] for items,info in best.values());logging.info('COMPLETE own solution with %s extra',total)
  rows=coverage(p,chosen)
  w=[1+100*r['shortage']+200*r['role_shortage'] for r in rows]
  for k,data in library.items():
   if data['last'] is None:continue
   branch=p['employees'][k].home
   if cycle==4:continue
   for n in range(2):price_employee(p,k,data,w,1000+cycle*7+n,.5)
  with (OUT/'fresh_library.pkl').open('wb') as f:pickle.dump((p,{k:v['patterns'] for k,v in library.items()}),f)
 if len(best)==4:
  chosen=[a for items,info in best.values() for a in items];ids={a.employee for a in chosen}
  active={k:e for k,e in p['employees'].items() if not k.startswith('SYN_') or k in ids}
  q=dict(p,employees=active,assignments=chosen)
  assert not errors(q,chosen,check_contract=True)
  result=finish(q,chosen,'fresh_pattern_activation_cp',perf_counter()-start);assert result['complete']
  write('best_plan.json',{k:v for k,v in result.items() if k!='assignments'}|{'plan':plan_rows(q,result)})
  with (OUT/'best_output.pkl').open('wb') as f:pickle.dump((q,result),f)
  write('best_result.json',dict(extra_count=len(active)-173,total_employees=len(active),seconds=perf_counter()-start,metrics=result['metrics'],global_minimality_proven=False))
 logging.info('Done in %.1f seconds',perf_counter()-start)
if __name__=='__main__':main()
