"""Explicit synthetic agreement overlays; original personnel and demand untouched."""
from build_full_test import *
from restaurant_planning.optimization.c10_rules import footprint
from restaurant_planning.optimization.eligibility import weekly_intervals,merge_intervals,week_cap
BASE=OUT
OUT=HERE/'contract_consistency_test';OUT.mkdir(exist_ok=True)
def dump(name,data):
 (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf8')
def used_minutes(p,items):
 used=Counter(p['context'].leave_credits)
 for a in {a.key:a for a in items+p['context'].locked+p['context'].reserve}.values():
  used[a.employee]+=sum(n for d,n in footprint(a).items() if p['start'].date()<=d<p['end'].date())
 return used
def audit_inputs():
 with (BASE/'phase1.pkl').open('rb') as f:p,old,chosen,orig=pickle.load(f)
 used=used_minutes(p,chosen);findings=[];capacity=[]
 for k,e in orig.items():
  a=e.attributes;flags=[];minor=e.minor(p['start'].date());lower=float(a['flex_untergrenze_stunden']);target=e.target/60;cap=week_cap(e,p['policy'],p['start'].date())/60
  quals=[q['qualifikation_code'] for q in e.details.get('Qualifikationen',[]) if q['status']=='Aktiv' and float(q['niveau'])>=2]
  absent=[r for r in e.details.get('Abwesenheiten',[]) if r['status']=='Genehmigt' and datetime.fromisoformat(r['von'][:10])<p['end'] and datetime.fromisoformat(r['bis'][:10])+timedelta(days=1)>p['start']]
  if not 0<=lower<=target<=float(a['flex_obergrenze_stunden'])<=48:flags.append('invalid_hour_corridor')
  if lower>cap:flags.append('lower_above_effective_weekly_cap')
  if minor and not p['policy']['include_minors']:flags.append('excluded_minor_with_positive_minimum' if lower else 'excluded_minor')
  if not quals:flags.append('no_independent_qualification')
  if used[k]<lower*60:flags.append('reference_below_work_minimum')
  if e.details.get('Schulzeiten'):flags.append('school_days_blocked_no_automatic_school_credit')
  if p['context'].leave_credits.get(k):flags.append('dated_credit_requires_individual_basis_not_present_in_credit_map')
  windows=list(merge_intervals(weekly_intervals(e,'Verfügbarkeit',p['start'],p['end'])))
  if a.get('arbeit_auf_abruf')=='Ja' and len(e.details.get('Abrufvereinbarungen',[]))!=1:flags.append('missing_or_ambiguous_on_call_contract')
  if a.get('arbeit_auf_abruf')=='Ja' and len(e.details.get('Abrufvereinbarungen',[]))==1:
   call=e.details['Abrufvereinbarungen'][0]
   if float(call.get('vereinbarte_mindeststunden_woche',0))>lower:flags.append('on_call_minimum_above_flex_lower')
   if call.get('wochenzeittyp')=='Mindestarbeitszeit' and float(call['max_abrufstunden_woche'])>float(call['vereinbarte_mindeststunden_woche'])*1.25:flags.append('on_call_upper_above_25_percent_band')
   if float(call.get('gesetzliche_ankundigungsfrist_tage',0))<4:flags.append('on_call_notice_below_four_days')
  overlap=[]
  for i,u in enumerate(absent):
   for v in absent[i+1:]:
    if max(u['von'][:10],v['von'][:10])<=min(u['bis'][:10],v['bis'][:10]):overlap.append([u.get('typ'),v.get('typ')])
  if overlap:flags.append('overlapping_approved_absence_categories_no_double_credit')
  # Optimistic positive-list time capacity: ignores rest and pauses, hence only
  # a necessary-condition screen, never a schedulable-hours promise.
  available_by_day=[]
  for d in range(7):
   day=p['start']+timedelta(days=d);minutes=0
   for n in range(96):
    t=day+timedelta(minutes=15*n);end=t+timedelta(minutes=15)
    if not any(lo<=t and hi>=end for lo,hi in windows) or not is_open(t,e.home,p['schedule']):continue
    if any(datetime.fromisoformat(r['von'][:10])<=t<datetime.fromisoformat(r['bis'][:10])+timedelta(days=1) for r in absent):continue
    if d>=5 and a.get('wochenendverfuegbar_grundsaetzlich')!='Ja':continue
    if a.get('bereitschaft_nachtschicht')!='Ja' and (t.hour<6 or t.hour>=23):continue
    minutes+=15
   available_by_day.append(min(minutes,p['policy']['minor_daily_minutes' if minor else 'adult_daily_minutes']))
  availability_upper=sum(sorted(available_by_day,reverse=True)[:p['policy']['minor_max_workdays' if minor else 'adult_max_workdays']])/60
  if minor and not p['policy']['include_minors']:availability_upper=0
  if min(cap,availability_upper+p['context'].leave_credits.get(k,0)/60)<lower:flags.append('minimum_above_optimistic_availability_capacity')
  findings.append(dict(employee=k,branch=e.home,minor=minor,employment=a.get('beschaeftigt_als'),contract_lower_hours=lower,contract_target_hours=target,
   effective_cap_hours=cap,planned_hours=sum(v.shift.minutes for v in chosen if v.employee==k)/60,
   held_reserve_hours=sum(v.shift.minutes for v in p['context'].reserve if v.employee==k)/60,
   time_credit_hours=p['context'].leave_credits.get(k,0)/60,accounted_hours=used[k]/60,
   availability=[dict(start=x,end=y) for x,y in windows],optimistic_availability_hours=availability_upper,qualifications=quals,approved_absences=absent,overlapping_absence_categories=overlap,flags=flags))
 for b in p['schedule']:
  adults=[e for e in orig.values() if e.home==b and not e.minor(p['start'].date())]
  available=sum(week_cap(e,p['policy'],p['start'].date())-p['context'].leave_credits.get(e.id,0)-sum(v.shift.minutes for v in p['context'].reserve if v.employee==e.id) for e in adults)/60
  need=sum(s.demand*.25 for s in p['slots'] if s.branch==b)
  capacity.append(dict(branch=b,required_hours=need,optimistic_existing_capacity_hours=available,necessary_extra_hours=max(0,need-available),assumption='Unlimited availability and ideal timing, no cross-branch mobility, original caps/credits/reserve and minor exclusion retained'))
 proof=cp_model.CpModel()
 for r in capacity:
  v=proof.NewIntVar(0,round(r['optimistic_existing_capacity_hours']*4),r['branch']);proof.Add(v>=round(r['required_hours']*4))
 solver=cp_model.CpSolver();status=solver.Solve(proof)
 dump('all_173_audit.json',findings)
 active_capacity=[dict(branch=r['branch'],required_hours=r['required_hours'],capacity_if_all_held_reserve_activated=r['optimistic_existing_capacity_hours']+sum(a.shift.minutes for a in p['context'].reserve if a.shift.branch==r['branch'])/60) for r in capacity]
 dump('173_capacity_test.json',dict(status=solver.StatusName(status),seconds=solver.WallTime(),branches=capacity,
  scope='Held reserve remains inactive and cannot cover demand. No general 173-person impossibility across reserve activations, mobility or newly supplied incoming duties.',
  reserve_activation_relaxation=active_capacity,reserve_activation_relaxation_status='NOT_DISPROVED_BY_AGGREGATE_HOURS',
  boundary_obstacle='F02 Monday 00-02 and F04 Monday 00-01 cannot be covered by >=3h shifts entirely inside the week and opening hours. Original 173-person scenario has no incoming fixed duties covering these windows; held reserve does not cover them. Additional voluntary windows alone do not cure this horizon/template restriction.'))
 dump('semantics.json',dict(original_semantics='Not established: flex lower/contract target do not specify payable guarantee versus actual work obligation or averaging period. No contracts or per-credit justification supplied.',
  original_model='When enabled: selected current-week work + held reserve + dated leave credits >= flex lower; same accounted minutes consume weekly cap. Payroll is not modeled. Disabled by default.',
  strict_unchanged='Infeasible with positive individual minima and excluded minors; payroll cannot cure an unchanged actual-work obligation.',
  synthetic_agreement='Explicit one-week paid release for excluded minors, suspending work obligation while preserving full original target-hour pay guarantee. Adults retain original lower bounds as hard accounted-work conditions; original credits/reserves retained, no invented time credits. Only voluntary availability is extended where needed.',
  payroll='Pay-only topups are separate money obligations. They never count toward work minima, weekly resource consumption, or coverage.',
  reserve_agreement='Synthetic scenario treats held reserve as binding, paid and resource-booked reserve duty credited to the agreed work account, without operational base coverage. A mere optional availability promise must not automatically be credited this way.',
  youth_exclusion='Conservative C10 include_minors=false and missing confirmed youth eligibility, not a blanket statutory employment ban. School status, occupational restrictions and required evidence are not supplied; no exception assumed.',
  credit_basis='Existing dated credits are scenario inputs, not independently proven legal entitlements; no general-school hours or arbitrary shortfalls converted into time credits.',
  sources=['https://www.gesetze-im-internet.de/bgb/__615.html','https://www.gesetze-im-internet.de/tzbfg/__12.html','https://www.gesetze-im-internet.de/jarbschg/__9.html']))
 log('Audited 173 records; aggregate 173-person test '+solver.StatusName(status))

def repair():
 with (BASE/'final.pkl').open('rb') as f:p,old,existing,extras,result=pickle.load(f)
 p=copy.deepcopy(p);source=copy.deepcopy(p['employees']);p['policy']['enforce_contract_minimum']=True
 changes=[];agreements=[]
 for k,e in p['employees'].items():
  if k.startswith('SYN_'):continue
  if e.minor(p['start'].date()):
   changes.append(dict(employee=k,field='effective_work_minimum_for_test_week',before=e.attributes['flex_untergrenze_stunden'],after=0,reason='Explicit synthetic paid-release agreement, not payroll used as working-time credit'))
   agreements.append(dict(employee=k,kind='paid_release',week='2026-11-23',paid_guarantee_hours=e.target/60,work_obligation_suspended=True,synthetic=True))
   e.attributes['flex_untergrenze_stunden']=0
 used=used_minutes(p,existing+extras);per=defaultdict(list)
 for a in existing:per[a.employee].append(a)
 repaired=[];stages=[];failures=[]
 for k in sorted(per):
  e=p['employees'][k];lower=round(float(e.attributes.get('flex_untergrenze_stunden',0))*60)
  if used[k]>=lower:repaired.extend(per[k]);continue
  before=copy.deepcopy(e.details.get('Verfügbarkeit',[]))
  e.details['Verfügbarkeit']=[dict(wochentag=d,verfuegbar_ab='00:00',verfuegbar_bis='00:00',bis_folgetag='Ja',experiment_valid_from='2026-11-23') for d in ['Mo','Di','Mi','Do','Fr','Sa','So']]
  changes.append(dict(employee=k,field='Verfügbarkeit',before=before,after=e.details['Verfügbarkeit'],reason='Synthetic voluntary availability extension for this week only; night/weekend consent unchanged'))
  candidates=[];groups=[]
  for j,a in enumerate(per[k]):
   ids=[];variants={a.key:a}
   for front in range(0,151,15):
    for tail in range(0,151,15):
     begin=a.shift.start-timedelta(minutes=front);end=a.shift.end+timedelta(minutes=tail)
     if begin<p['start'] or end>p['end']:continue
     breaks=[a.shift.breaks]
     if not a.shift.breaks:
      if front>=45:breaks.append(((a.shift.start-timedelta(minutes=30),a.shift.start),))
      if tail>=45:breaks.append(((a.shift.end,a.shift.end+timedelta(minutes=30)),))
     for br in breaks:
      if any(not(begin<x<y<end) for x,y in br):continue
      s=Shift(a.shift.key+f'|extend|{front}|{tail}|{br}',a.shift.branch,begin,end,br)
      if s.minutes>480:continue
      v=Assignment(k,s,a.role)
      if eligibility(e,s,a.role,p['policy'],p['now'],p['context']) or boundary_conflict(p,v):continue
      if not all(any(lo<=x and hi>=y for lo,hi in s.work) for x,y in a.shift.work):continue
      if not all(is_open(begin+timedelta(minutes=m),s.branch,p['schedule']) for m in range(0,int((end-begin).total_seconds()/60),15)):continue
      variants[v.key]=v
   for v in variants.values():ids.append(len(candidates));candidates.append(v)
   groups.append(ids)
  q={**p,'employees':{k:e},'assignments':candidates}
  model=cp_model.CpModel();x=[model.NewBoolVar(f'x{i}') for i in range(len(candidates))]
  for group in groups:model.AddExactlyOne(x[i] for i in group)
  add_constraints(model,x,q,{k:list(range(len(candidates)))})
  model.Minimize(sum(a.shift.minutes*x[i] for i,a in enumerate(candidates)))
  solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=6;solver.parameters.num_search_workers=4;solver.parameters.random_seed=53;solver.parameters.cp_model_probing_level=0
  status=solver.Solve(model)
  selected=[a for i,a in enumerate(candidates) if solver.Value(x[i])] if status in (cp_model.FEASIBLE,cp_model.OPTIMAL) else per[k]
  issues=errors(q,selected,check_contract=True)
  stages.append(dict(employee=k,status=solver.StatusName(status),seconds=solver.WallTime(),candidates=len(candidates),errors=issues))
  if issues:failures.append(k)
  repaired.extend(selected);log(str(stages[-1]));dump('repair_stages.json',stages)
 dump('changes.json',changes);dump('release_agreements.json',agreements)
 dump('repair_status.json',dict(failed_employees=failures,solver_counts=dict(Counter(r['status'] for r in stages))))
 with (OUT/'repair.pkl').open('wb') as f:pickle.dump((p,source,old,existing,repaired,extras),f)

def rebuild():
 with (OUT/'repair.pkl').open('rb') as f:p,source,old,existing,repaired,extras=pickle.load(f)
 failed=json.loads((OUT/'repair_status.json').read_text())['failed_employees']
 policy=copy.deepcopy(p['policy']);policy['start_step_minutes']=60;policy['shift_net_minutes']=[180,240,300,360,420,480]
 ep=build_problem(p['demand_frame'],p['schedule'],{k:p['employees'][k] for k in failed},policy,p['start'],p['end'],p['now'],p['context'])
 pool=defaultdict(list)
 for a in ep['assignments']:
  if not boundary_conflict(p,a):pool[a.employee].append(a)
 stages=[]
 for k in failed:
  prior=[a for a in repaired if a.employee==k];candidate=list({a.key:a for a in pool[k]+prior}.values())
  q={**p,'employees':{k:p['employees'][k]},'assignments':candidate}
  model=cp_model.CpModel();x=[model.NewBoolVar(f'x{i}') for i in range(len(candidate))]
  add_constraints(model,x,q,{k:list(range(len(candidate)))})
  keys={a.key for a in prior}
  model.Maximize(sum((int(a.key in keys)*100000+a.shift.minutes)*x[i] for i,a in enumerate(candidate)))
  for i,a in enumerate(candidate):model.AddHint(x[i],int(a.key in keys))
  solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=12;solver.parameters.num_search_workers=4;solver.parameters.random_seed=53;solver.parameters.cp_model_probing_level=0;solver.parameters.symmetry_level=0
  status=solver.Solve(model)
  selected=[a for i,a in enumerate(candidate) if solver.Value(x[i])] if status in (cp_model.OPTIMAL,cp_model.FEASIBLE) else prior
  issues=errors(q,selected,check_contract=True)
  if not issues:repaired=[a for a in repaired if a.employee!=k]+selected
  stages.append(dict(employee=k,status=solver.StatusName(status),seconds=solver.WallTime(),candidates=len(candidate),errors=issues))
  log(str(stages[-1]));dump('rebuild_stages.json',stages)
 # Return to the 173-person input only; supplementary scenario will be rebuilt.
 p['employees']={k:e for k,e in p['employees'].items() if not k.startswith('SYN_')}
 p['context'].locked=[a for a in p['context'].locked if not a.employee.startswith('SYN_')]
 p['assignments']=repaired
 issues=errors(p,repaired,check_contract=True)
 dump('rebuild_status.json',dict(status='FEASIBLE' if not issues else 'NOT_ACHIEVED',errors=issues))
 with (OUT/'rebuild.pkl').open('wb') as f:pickle.dump((p,old,repaired,copy.deepcopy(p['employees'])),f)
 if not issues:
  with (OUT/'phase1.pkl').open('wb') as f:pickle.dump((p,old,repaired,copy.deepcopy(p['employees'])),f)
  log('All 173 work obligations consistent under explicit overlays')

def complete():
 with (OUT/'rebuild.pkl').open('rb') as f:p,old,repaired,orig=pickle.load(f)
 failed={r.split(':')[0] for r in errors(p,repaired,check_contract=True)}
 policy=copy.deepcopy(p['policy']);policy['start_step_minutes']=60;policy['shift_net_minutes']=[180,240,300,360,420,480]
 ep=build_problem(p['demand_frame'],p['schedule'],{k:p['employees'][k] for k in failed},policy,p['start'],p['end'],p['now'],p['context'])
 stages=[]
 for k in failed:
  unique={}
  for a in ep['assignments']:
   if a.employee!=k or a.shift.start.hour not in [0,6,8,12,16,18,20] or boundary_conflict(p,a):continue
   if a.shift.breaks and (a.shift.minutes<=360 or len(a.shift.breaks)!=1 or a.shift.breaks[0][1]-a.shift.breaks[0][0]!=timedelta(minutes=30) or a.shift.breaks[0][0]-a.shift.start!=timedelta(minutes=180)):continue
   unique.setdefault((a.shift.start,a.shift.end,a.shift.breaks),a)
  candidate=list(unique.values());q={**p,'employees':{k:p['employees'][k]},'assignments':candidate}
  model=cp_model.CpModel();x=[model.NewBoolVar(f'x{i}') for i in range(len(candidate))]
  add_constraints(model,x,q,{k:list(range(len(candidate)))})
  solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=20;solver.parameters.num_search_workers=4;solver.parameters.cp_model_probing_level=0;solver.parameters.symmetry_level=0;solver.parameters.stop_after_first_solution=True
  status=solver.Solve(model)
  if status in (cp_model.FEASIBLE,cp_model.OPTIMAL):
   selected=[a for i,a in enumerate(candidate) if solver.Value(x[i])];assert not errors(q,selected,check_contract=True)
   repaired=[a for a in repaired if a.employee!=k]+selected
  stages.append(dict(employee=k,status=solver.StatusName(status),seconds=solver.WallTime(),candidates=len(candidate)));log(str(stages[-1]))
 dump('completion_stages.json',stages)
 issues=errors(p,repaired,check_contract=True)
 dump('consistent_173_obligations.json',dict(status='FEASIBLE' if not issues else 'NOT_ACHIEVED',errors=issues))
 if not issues:
  p['assignments']=repaired
  with (OUT/'phase1.pkl').open('wb') as f:pickle.dump((p,old,repaired,copy.deepcopy(p['employees'])),f)

if __name__=='__main__':{'audit':audit_inputs,'repair':repair,'rebuild':rebuild,'complete':complete}[sys.argv[1]]()
