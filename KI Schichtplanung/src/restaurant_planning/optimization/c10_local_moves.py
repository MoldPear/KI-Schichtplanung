"""Duty-centred C10 repair: move adjacent duties, preserve every hard rule."""
from collections import defaultdict,Counter
from datetime import timedelta
from time import perf_counter
import logging
from ortools.sat.python import cp_model
from .domain import Assignment,Shift
from .eligibility import eligibility
from .eligibility import preparation_cache
from .progress import phase
from .problem import is_open
from .week_context import boundary_conflict
from .c10_rules import add_constraints
from .c10_audit import errors,coverage


def targeted_completion(problem,chosen,*,seconds=120):
    """Controlled widening, including calendar swaps when clock moves fail."""
    stages=[];unit=max(5,seconds/4)
    scopes=[dict(radius_hours=12,max_move_minutes=60,seconds=unit),
            dict(radius_hours=24,max_move_minutes=180,seconds=2*unit),
            dict(all_week=True,max_move_minutes=240,seconds=2*unit),
            dict(all_week=True,max_move_minutes=90,length_change_minutes=120,seconds=3*unit),
            dict(all_week=True,max_move_minutes=60,day_relocations=True,seconds=3*unit)]
    for scope_index,scope in enumerate(scopes):
        for branch in sorted(problem['schedule']):
            with phase(f'Dienständerungen für {branch} prüfen, Suchbereich {scope_index+1}/{len(scopes)}'):
                chosen,info=move_duties(problem,chosen,branch,**scope);stages.append(info)
        if all(r['shortage']==r['role_shortage']==r['minimum_shortage']==0 for r in coverage(problem,chosen)):break
    return chosen,stages


def move_duties(problem,chosen,branch,*,radius_hours=12,max_move_minutes=60,seconds=45,all_week=False,length_change_minutes=0,day_relocations=False):
    with preparation_cache():
        return _move_duties(problem,chosen,branch,radius_hours=radius_hours,max_move_minutes=max_move_minutes,
                            seconds=seconds,all_week=all_week,length_change_minutes=length_change_minutes,
                            day_relocations=day_relocations)


def _move_duties(problem,chosen,branch,*,radius_hours=12,max_move_minutes=60,seconds=45,all_week=False,length_change_minutes=0,day_relocations=False):
    """One legal variant per existing duty, including a genuine unchanged option.

    All quarters in the branch, not only the holes, are hard coverage constraints.
    Duty lengths are retained unless length variants are explicitly requested;
    calendar-day budgets/rest and contractual totals are always recomputed.
    Fixed input duties and reserve bookings cannot be shifted.
    """
    started=perf_counter();rows=coverage(problem,chosen)
    holes=[s for s,r in zip(problem['slots'],rows) if s.branch==branch and (r['shortage'] or r['minimum_shortage'] or r['role_shortage'])]
    if not holes:return chosen,dict(branch=branch,status='ALREADY_COMPLETE',seconds=0)
    protected={a.key for a in problem['context'].locked+problem['context'].reserve}
    radius=timedelta(hours=radius_hours)
    movable=[a for a in chosen if a.shift.branch==branch and a.key not in protected and
             (all_week or any(a.shift.start<s.end+radius and a.shift.end>s.start-radius for s in holes))]
    movable_keys={a.key for a in movable};fixed=[a for a in chosen if a.key not in movable_keys]
    people={k:e for k,e in problem['employees'].items() if e.home==branch}
    candidates=[];groups=[];rejected=Counter();relevant=defaultdict(set)
    for a in movable:
        group=[];employee=problem['employees'][a.employee]
        options={a.key:a}
        geometries=[]
        offsets=[day*1440+minute for day in (range(-6,7) if day_relocations else [0])
                 for minute in range(-max_move_minutes,max_move_minutes+1,30 if length_change_minutes or day_relocations else 15)]
        for delta in offsets:
            dt=timedelta(minutes=delta)
            begin=a.shift.start+dt;end=a.shift.end+dt
            if begin<problem['start'] or end>problem['end']:continue
            pause=tuple((lo+dt,hi+dt) for lo,hi in a.shift.breaks)
            geometries.append((delta,Shift(a.shift.key+f'|local_move_{delta}',branch,begin,end,pause)))
            if length_change_minutes:
                for change in range(-length_change_minutes,length_change_minutes+1,60):
                    net=a.shift.minutes+change
                    if not 180<=net<=480:continue
                    pause_minutes=30 if net>360 else 0
                    end=begin+timedelta(minutes=net+pause_minutes)
                    if end>problem['end']:continue
                    for at in ([180,240] if pause_minutes else [0]):
                        br=((begin+timedelta(minutes=at),begin+timedelta(minutes=at+pause_minutes)),) if pause_minutes else ()
                        geometries.append((delta,Shift(a.shift.key+f'|reshape_{delta}_{change}_{at}',branch,begin,end,br)))
        for delta,shift in geometries:
            begin=shift.start;end=shift.end
            if not all(is_open(begin+timedelta(minutes=n),branch,problem['schedule']) for n in range(0,int((end-begin).total_seconds()/60),15)):
                rejected['closed']+=1;continue
            for role in sorted({a.role}|set(problem['policy']['role_requirements'])):
                option=a if shift.start==a.shift.start and shift.end==a.shift.end and shift.breaks==a.shift.breaks and role==a.role else Assignment(a.employee,shift,role)
                reason=eligibility(employee,shift,role,problem['policy'],problem['now'],problem['context'])
                if reason:rejected[reason]+=1;continue
                if boundary_conflict(problem,option):rejected['adjacent_rest']+=1;continue
                options[option.key]=option
        unique={}
        for option in options.values():
            unique.setdefault((option.shift.start,option.shift.end,option.shift.breaks,option.role),option)
        for option in unique.values():
            group.append(len(candidates));candidates.append(option)
            for s in holes:
                if option.shift.covers(s):relevant[s.start.isoformat()].add(a.employee)
        groups.append(group)
    model=cp_model.CpModel();x=[model.NewBoolVar(f'move_{i}') for i in range(len(candidates))]
    for group in groups:model.AddExactlyOne(x[i] for i in group)
    sub=dict(problem,employees=people,assignments=candidates,
             slots=[s for s in problem['slots'] if s.branch==branch])
    by=defaultdict(list)
    for i,a in enumerate(candidates):by[a.employee].append(i)
    add_constraints(model,x,sub,by,fixed=fixed+problem['context'].locked)
    fixed_rows=coverage(problem,fixed)
    lookup={(s.branch,s.start):j for j,s in enumerate(problem['slots'])};refs=defaultdict(list)
    for i,a in enumerate(candidates):
        for lo,hi in a.shift.work:
            t=lo
            while t<hi:
                j=lookup.get((branch,t))
                if j is not None:refs[j].append(i)
                t+=timedelta(minutes=15)
    for j,(s,row) in enumerate(zip(problem['slots'],fixed_rows)):
        if s.branch!=branch:continue
        model.Add(row['assigned']+sum(x[i] for i in refs[j])>=max(s.demand,s.minimum))
        for role,n in s.roles.items():model.Add(row['role_'+role]+sum(x[i] for i in refs[j] if candidates[i].role==role)>=n)
    original={a.key for a in movable}
    model.Minimize(sum(x[i] for i,a in enumerate(candidates) if a.key not in original))
    for i,a in enumerate(candidates):model.AddHint(x[i],int(a.key in original))
    solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=seconds
    solver.parameters.num_search_workers=4;solver.parameters.random_seed=53
    solver.parameters.stop_after_first_solution=True
    status=solver.Solve(model);good=status in (cp_model.FEASIBLE,cp_model.OPTIMAL)
    logging.getLogger(__name__).info('C10 duty moves %s: %s, days=%s, length=%s, candidates=%s',
        branch,solver.StatusName(status),day_relocations,length_change_minutes,len(candidates))
    trial=fixed+[a for i,a in enumerate(candidates) if solver.Value(x[i])] if good else list(chosen)
    if good:
        issues=errors(problem,trial,check_contract=True)
        if issues:raise RuntimeError('Local move CP/audit disagreement: '+repr(issues))
        assert all(not(r['shortage'] or r['role_shortage'] or r['minimum_shortage']) for r in coverage(problem,trial) if r['branch_id']==branch)
    return trial,dict(branch=branch,status=solver.StatusName(status),seconds=solver.WallTime(),total_seconds=perf_counter()-started,
        radius_hours=radius_hours,max_move_minutes=max_move_minutes,length_change_minutes=length_change_minutes,day_relocations=day_relocations,all_week=all_week,movable_duties=len(movable),
        movable_people=len({a.employee for a in movable}),candidates=len(candidates),hard_complete_branch=True,
        unchanged_duties=len(original&{a.key for a in trial}),rejected=dict(rejected),
        people_with_covering_variants={k:sorted(v) for k,v in relevant.items()},
        restricted_infeasibility_only=not good,global_infeasibility_proven=False)
