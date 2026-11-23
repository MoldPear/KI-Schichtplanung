"""Necessary-condition proofs, kept separate from search restrictions."""
import sys,pickle,json,copy,math
from pathlib import Path
from datetime import datetime,timedelta
from collections import Counter
HERE=Path(__file__).resolve().parent;OUT=HERE/'personnel_minimization';OUT.mkdir(exist_ok=True)
sys.path.insert(0,str(HERE.parents[2]/'src'))
from ortools.sat.python import cp_model
from restaurant_planning.optimization.problem import load_employees
from restaurant_planning.optimization.eligibility import week_cap,weekly_intervals,merge_intervals
def write(name,data):(OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf8')
def main():
 with (HERE/'contract_consistency_test/search_inputs.pkl').open('rb') as f:p=pickle.load(f)
 assert not p['policy']['confirmed_mobility'],'This bound assumes unchanged home-branch deployment'
 assert not any(e.minor(p['start'].date()) and not e.minor(p['end'].date()) for e in p['employees'].values()),'Recompute age-transition capacity explicitly'
 mandatory=sorted({a.employee for a in p['context'].locked+p['context'].reserve if a.employee.startswith('SYN_')})
 branches=[]
 for b in p['schedule']:
  orig=[(k,e) for k,e in p['employees'].items() if not k.startswith('SYN_') and e.home==b and not e.minor(p['start'].date())]
  maximum=sum(week_cap(e,p['policy'],p['start'].date())-p['context'].leave_credits.get(k,0) for k,e in orig)/60
  held=sum(a.shift.minutes for a in p['context'].reserve if a.shift.branch==b)/60
  need=sum(s.demand*.25 for s in p['slots'] if s.branch==b)
  branches.append(dict(branch=b,required_hours=need,original_capacity_if_reserve_activated=maximum,original_capacity_reserve_retained=maximum-held,
    mandatory_extra=sum(p['employees'][k].home==b for k in mandatory),hours_lower_bound_if_reserve_retained=math.ceil(max(0,need-(maximum-held))/48)))
 universal=sum(max(r['mandatory_extra'],math.ceil(max(0,r['required_hours']-r['original_capacity_if_reserve_activated'])/48)) for r in branches)
 retained=sum(max(r['mandatory_extra'],r['hours_lower_bound_if_reserve_retained']) for r in branches)
 write('global_bounds.json',dict(lower_bound_additional_people=universal,lower_bound_with_retained_inactive_reserve=retained,mandatory_extra=mandatory,branches=branches,scope='Optimistic hours relaxation plus immutable fixed incoming duties; does not establish attainability. Pattern-master bounds are not global bounds.'))
 # Original availability, retained scenario contracts/qualifications/paid releases.
 db=HERE.parent/'integration_20261121/run_final_30s/c10_test.sqlite'
 original=load_employees(db,as_of=p['start'].date())
 people={k:copy.deepcopy(e) for k,e in p['employees'].items() if not k.startswith('SYN_')}
 for k,e in people.items():e.details['Verfügbarkeit']=copy.deepcopy(original[k].details.get('Verfügbarkeit',[]))
 windows={k:merge_intervals(weekly_intervals(e,'Verfügbarkeit',p['start'],p['end'])) for k,e in people.items()}
 deficits=[]
 for s in p['slots']:
  eligible=[];roles=Counter()
  for k,e in people.items():
   a=e.attributes
   if e.home!=s.branch or a.get('status')!='Aktiv':continue
   if e.minor(s.start.date()) and (not p['policy']['include_minors'] or k not in p['policy']['confirmed_youth_eligibility']):continue
   if not any(lo<=s.start and s.end<=hi for lo,hi in windows[k]):continue
   if a.get('bereitschaft_nachtschicht')!='Ja' and (s.start.hour<6 or s.start.hour>=23):continue
   if s.start.weekday()>=5 and a.get('wochenendverfuegbar_grundsaetzlich')!='Ja':continue
   if any(r['status']=='Genehmigt' and datetime.fromisoformat(r['von'][:10])<=s.start<datetime.fromisoformat(r['bis'][:10])+timedelta(days=1) for r in e.details.get('Abwesenheiten',[])):continue
   qual=[q['qualifikation_code'] for q in e.details.get('Qualifikationen',[]) if q['status']=='Aktiv' and float(q['niveau'])>=2 and q['qualifikation_code'] in p['policy']['assignment_roles']]
   if not qual:continue
   eligible.append(k);roles.update(set(qual))
  if len(eligible)<max(s.demand,s.minimum) or any(roles[r]<n for r,n in s.roles.items()):
   deficits.append(dict(branch=s.branch,start=s.start,end=s.end,required=s.demand,optimistic_eligible_people=len(eligible),eligible_ids=eligible,required_roles=s.roles,optimistic_eligible_roles={r:roles[r] for r in s.roles}))
 model=cp_model.CpModel()
 for r in deficits:
  model.Add(r['optimistic_eligible_people']>=r['required'])
  for role,n in r['required_roles'].items():model.Add(r['optimistic_eligible_roles'][role]>=n)
 solver=cp_model.CpSolver();status=solver.Solve(model)
 write('173_original_availability.json',dict(status=solver.StatusName(status),seconds=solver.WallTime(),people=173,additional=0,
  assumptions='Original C10 availability restored only in separate in-memory copy. Validated scenario contract semantics/paid youth releases/qualifications retained. Synthetic incoming duties absent because their employees are not in this comparison. No source writes.',
  proof='Instantaneous eligible-person upper bound ignores rest, reserves and weekly limits, hence is optimistic. A shortage under this relaxation proves no full legal plan. No time limit used as proof.',
  impossible_quarters=deficits,global_infeasibility_proven=bool(deficits) and status==cp_model.INFEASIBLE))
 print('Bounds',universal,retained,'original availability',solver.StatusName(status),len(deficits))
if __name__=='__main__':main()
