"""Sequential activation CP over duty variants from this experiment's own search.

Never loads the historical complete roster. Original employees are mandatory;
optional contracts exist iff activated, with the unchanged full lower bound.
"""
import pickle,json,logging,gc,copy
from collections import defaultdict,Counter
from time import perf_counter
from datetime import timedelta
from minimize_personnel import (HERE,OUT,master,write,candidates_for,Assignment,
    Shift,cp_model,eligibility,boundary_conflict,errors,coverage)
from validate_minimum_personnel import export
from restaurant_planning.optimization.c10_rules import add_constraints,footprint,hint_week
from restaurant_planning.optimization.c10_local_moves import move_duties
from restaurant_planning.optimization.problem import is_open

def resource_model(model,x,q,by,active):
    # add_constraints supplies ALL unchanged caps/rest/days/reserve rules.
    # Its unconditional minimum is replaced by exactly the same lower bound
    # conditional on employment. Original contracts remain unconditional.
    policy=dict(q['policy'],enforce_contract_minimum=False)
    add_constraints(model,x,dict(q,policy=policy),by)
    fixed={a.key:a for a in q['context'].locked+q['context'].reserve}
    for k,e in q['employees'].items():
        booked=[a for a in fixed.values() if a.employee==k]
        prior=sum(sum(n for d,n in footprint(a).items() if q['start'].date()<=d<q['end'].date()) for a in booked)+q['context'].leave_credits.get(k,0)
        total=prior+sum(q['assignments'][i].shift.minutes*x[i] for i in by[k] if q['assignments'][i].key not in fixed)
        minimum=round(float(e.attributes['flex_untergrenze_stunden'])*60)
        model.Add(total>=minimum*active[k] if k in active else total>=minimum)
        if k in active:
            for i in by[k]:model.Add(x[i]<=active[k])
            if booked:model.Add(active[k]==1)

def duty_search(p,chosen,branch,seconds=80,cap=None):
    """Movable shifts, variable employment, genuine original incumbent only."""
    begin=perf_counter();people={k:e for k,e in p['employees'].items() if e.home==branch}
    fixed={a.key:a for a in p['context'].locked+p['context'].reserve}
    original=[a for a in chosen if a.employee in people]
    duties=defaultdict(list)
    for a in original:duties[a.employee].append(a)
    candidates=[];groups=defaultdict(list)
    for k,e in people.items():
        geometries={}
        # Sample wider, independently generated times as well as day relocations.
        generated=candidates_for(p,e);buckets=defaultdict(list)
        for a in generated:buckets[a.shift.start.weekday(),a.shift.minutes].append(a)
        import random
        rng=random.Random(73+sum(map(ord,k)))
        for values in buckets.values():
            selected=[values[0],values[-1]]+rng.sample(values,min(2,len(values)))
            for a in selected:geometries[(a.shift.start,a.shift.end,a.shift.breaks)]=a.shift
        for a in duties[k]:
            geometries[(a.shift.start,a.shift.end,a.shift.breaks)]=a.shift
            if a.key in fixed:continue
            for day in range(-6,7):
                for minute in (-60,-30,0,30,60):
                    dt=timedelta(days=day,minutes=minute);lo=a.shift.start+dt;hi=a.shift.end+dt
                    if lo<p['start'] or hi>p['end']:continue
                    if not all(is_open(lo+timedelta(minutes=n),branch,p['schedule']) for n in range(0,int((hi-lo).total_seconds()/60),15)):continue
                    br=tuple((a0+dt,b0+dt) for a0,b0 in a.shift.breaks)
                    s=Shift(a.shift.key+f'|employment_move_{day}_{minute}',branch,lo,hi,br)
                    geometries[(lo,hi,br)]=s
        # Preserve exact keys/roles of our own new incumbent for a legal hint.
        for a in duties[k]:geometries[(a.shift.start,a.shift.end,a.shift.breaks)]=a.shift
        for s in geometries.values():
            proto=Assignment(k,s,'KASSE')
            if boundary_conflict(p,proto):continue
            roles=[r for r in p['policy']['role_requirements'] if not eligibility(e,s,r,p['policy'],p['now'],p['context'])]
            if not roles:roles=[r for r in p['policy']['assignment_roles'] if not eligibility(e,s,r,p['policy'],p['now'],p['context'])][:1]
            roles=sorted(set(roles)|{a.role for a in duties[k] if a.shift.key==s.key})
            locked=next((a for a in p['context'].locked if a.employee==k and a.shift.start==s.start and a.shift.end==s.end and a.shift.breaks==s.breaks),None)
            if locked:roles=[locked.role];s=locked.shift
            if not roles:continue
            group=[]
            for role in roles:
                group.append(len(candidates));candidates.append(Assignment(k,s,role))
            groups[k].append(group)
    q=dict(p,employees=people,assignments=candidates,slots=[s for s in p['slots'] if s.branch==branch])
    model=cp_model.CpModel();x=[model.NewBoolVar(f'x{i}') for i in range(len(candidates))]
    by=defaultdict(list);active={k:model.NewBoolVar('employed_'+k) for k in people if k.startswith('SYN_')}
    for i,a in enumerate(candidates):by[a.employee].append(i)
    resource_model(model,x,q,by,active)
    for k,glist in groups.items():
        for group in glist:model.Add(sum(x[i] for i in group)<=1)
    for a in p['context'].locked:
        if a.employee in people:
            ids=[i for i in by[a.employee] if candidates[i].key==a.key]
            assert ids;model.Add(sum(x[i] for i in ids)==1)
    refs=defaultdict(list);lookup={(s.branch,s.start):j for j,s in enumerate(q['slots'])}
    for i,a in enumerate(candidates):
        for lo,hi in a.shift.work:
            t=lo
            while t<hi:
                j=lookup.get((branch,t))
                if j is not None:refs[j].append(i)
                t+=timedelta(minutes=15)
    for j,s in enumerate(q['slots']):
        model.Add(sum(x[i] for i in refs[j])>=max(s.demand,s.minimum))
        for role,n in s.roles.items():model.Add(sum(x[i] for i in refs[j] if candidates[i].role==role)>=n)
    if cap is not None:model.Add(sum(active.values())<=cap)
    bounds_path=OUT/'quarter_relaxation_bound.json'
    if bounds_path.exists():
        bounds=json.loads(bounds_path.read_text(encoding='utf8'))
        bound=next(r['integer_extra_lower_bound'] for r in bounds['branches'] if r['branch']==branch)
        model.Add(sum(active.values())>=bound)
    model.Minimize(sum(active.values())*100000000+sum(a.shift.minutes*x[i] for i,a in enumerate(candidates)))
    # Hint only the freshly computed result of minimize_personnel.py.
    hint_week(model,x,q,original)
    used={a.employee for a in original}
    for k,y in active.items():model.AddHint(y,int(k in used))
    solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=seconds;solver.parameters.num_search_workers=4
    solver.parameters.random_seed=53;solver.parameters.cp_model_probing_level=0;solver.parameters.symmetry_level=0
    solver.parameters.cp_model_presolve=False
    if cap is not None:
        solver.parameters.stop_after_first_solution=True
        solver.parameters.repair_hint=True;solver.parameters.hint_conflict_limit=10000
    status=solver.Solve(model);good=status in (cp_model.FEASIBLE,cp_model.OPTIMAL)
    result=[a for a in chosen if a.employee not in people]
    if good:result += [a for i,a in enumerate(candidates) if solver.Value(x[i])]
    else:result=chosen
    selected={a.employee for a in result if a.employee.startswith('SYN_') and a.employee in people}
    info=dict(branch=branch,status=solver.StatusName(status),solver_seconds=solver.WallTime(),total_seconds=perf_counter()-begin,
        additional=len(selected),cap=cap,candidates=len(candidates),objective=solver.ObjectiveValue() if good else None,
        bound=solver.BestObjectiveBound(),global_minimality_proven=False,scope='Own freshly generated duties, clock and weekday relocations; all quarters hard')
    return result,info

def main():
    start=perf_counter()
    with (OUT/'fresh_library.pkl').open('rb') as f:p,patterns=pickle.load(f)
    library={k:dict(patterns=v) for k,v in patterns.items()}
    with (OUT/'best_branches.pkl').open('rb') as f:best=pickle.load(f)
    chosen=[a for items,info in best.values() for a in items];records=[]
    def save(items,status,seconds,tag):
        n=len({a.employee for a in items if a.employee.startswith('SYN_')})
        report=export(p,items,status,seconds,tag+f'_{n}')
        assert report['status']=='COMPLETE_VALIDATED'
        with (OUT/'refined_best.pkl').open('wb') as f:pickle.dump((p,items,records),f)
        logging.info('VALIDATED %s extras, %s',n,tag)
    save(chosen,'FEASIBLE_PATTERN_MASTER',sum(info['seconds'] for items,info in best.values()),'initial')
    # Systematic personnel caps: choose workers via binary activation, never
    # randomly remove a fixed roster. Use established C10 repairs on near misses.
    for branch in sorted(p['schedule']):
        old=len({a.employee for a in chosen if a.employee.startswith('SYN_') and p['employees'][a.employee].home==branch})
        items,info=master(p,library,branch,seconds=30,headcount_cap=max(0,old-2));records.append(dict(stage='capped_patterns',**info));logging.info('CAP %s',info)
        if info['gap_units'] is not None:
            trial=[a for a in chosen if a.shift.branch!=branch]+items
            selected={a.employee for a in trial};q=dict(p,employees={k:e for k,e in p['employees'].items() if not k.startswith('SYN_') or k in selected})
            assert not errors(q,trial,check_contract=True)
            report=export(p,trial,info['status'],info['seconds'],f'cap_{branch}_{old-2}')
            records[-1]['independent_audit']=report
            for scope in [dict(radius_hours=24,max_move_minutes=180,seconds=8),dict(all_week=True,max_move_minutes=60,day_relocations=True,seconds=25)]:
                if all(not(r['shortage'] or r['role_shortage'] or r['minimum_shortage']) for r in coverage(q,trial)):break
                trial,move=move_duties(q,trial,branch,**scope);records.append(dict(stage='c10_completion',**move));logging.info('C10 %s', {k:v for k,v in move.items() if k not in ('people_with_covering_variants','rejected')})
            if all(not(r['shortage'] or r['role_shortage'] or r['minimum_shortage']) for r in coverage(q,trial)):
                chosen=trial;save(chosen,'FEASIBLE_C10_WEEKDAY_REPAIR',sum(r.get('seconds',0) for r in records),'c10')
        write('refinement_runs.json',records)
        # Widen from pattern selection to independently movable duties and allow
        # previously inactive pool members to compete for employment as well.
        trial,info=duty_search(p,chosen,branch,seconds=100);records.append(dict(stage='activation_duties',**info));logging.info('DUTY %s',info)
        if info['status'] in ('FEASIBLE','OPTIMAL'):
            chosen=trial;save(chosen,info['status'],sum(r.get('seconds',r.get('solver_seconds',0)) for r in records),'duties')
        write('refinement_runs.json',records);gc.collect()
    write('refinement_summary.json',dict(seconds=perf_counter()-start,additional=len({a.employee for a in chosen if a.employee.startswith('SYN_')}),global_minimality_proven=False))
if __name__=='__main__':main()
