"""Full-branch recovery from this run's own incumbent and input candidates."""
from time import perf_counter
from datetime import timedelta
import logging
import math
from ortools.sat.python import cp_model

from .c10_audit import coverage, errors
from .c10_week_search import Layout
from .c10_contract_start import candidate_pool
from .partial import layouts


def solve_complete_branch(problem,warm,seconds):
    """Feasibility CP with the unchanged C10 constraints and a repairable hint."""
    from .c10_rules import add_constraints,hint_week
    started=perf_counter(); assignments=problem['assignments']
    cover,by_employee,_=layouts(problem)
    model=cp_model.CpModel()
    x=[model.NewBoolVar(f'complete_{i}') for i in range(len(assignments))]
    add_constraints(model,x,problem,by_employee)
    locked={a.key for a in problem['context'].locked}
    for i,a in enumerate(assignments):
        if a.key in locked:model.Add(x[i]==1)
    for j,slot in enumerate(problem['slots']):
        model.Add(sum(x[i] for i in cover[j])>=max(slot.demand,slot.minimum))
        for role,n in slot.roles.items():
            model.Add(sum(x[i] for i in cover[j] if assignments[i].role==role)>=n)
    old={a.key for a in warm}
    model.Minimize(sum(1-x[i] if a.key in old else x[i] for i,a in enumerate(assignments)))
    hint=hint_week(model,x,problem,warm)
    build_seconds=perf_counter()-started
    solver=cp_model.CpSolver()
    solver.parameters.max_time_in_seconds=seconds
    solver.parameters.num_search_workers=4
    solver.parameters.random_seed=53
    solver.parameters.cp_model_presolve=False
    solver.parameters.linearization_level=2
    solver.parameters.cp_model_probing_level=0
    solver.parameters.symmetry_level=0
    solver.parameters.stop_after_first_solution=True
    status=solver.Solve(model)
    good=status in (cp_model.FEASIBLE,cp_model.OPTIMAL)
    chosen=[a for i,a in enumerate(assignments) if solver.Value(x[i])] if good else list(warm)
    return chosen,dict(solver_status=solver.StatusName(status),seconds=solver.WallTime(),
                       model_build_seconds=build_seconds,complete_hint=hint,
                       full_coverage_hard=True,coverage_optimality_proven=False,
                       solver_scope='hard_coverage_feasibility_with_incumbent_repair')


def coverage_role_pool(assignments, protected, required):
    """Equivalent support roles need only one column in a feasibility search."""
    from .role_refinement import geometry
    grouped={}
    for a in assignments: grouped.setdefault(geometry(a),[]).append(a)
    result=[]
    for values in grouped.values():
        useful=[a for a in values if a.role in required or a.key in protected]
        result.extend(useful or values[:1])
    return result


def boundary_candidates(problem):
    """Exact availability edges omitted by the coarse half-hour search grid."""
    from .eligibility import weekly_intervals, merge_intervals, week_cap, eligibility
    from .c10_rules import footprint
    from .domain import Assignment,Shift
    from .problem import is_open
    from .week_context import boundary_conflict
    result=[]; policy=problem['policy']; context=problem['context']
    for k,e in problem['employees'].items():
        fixed={a.key:a for a in context.locked+context.reserve if a.employee==k}
        prior=context.leave_credits.get(k,0)+sum(sum(n for d,n in footprint(a).items()
              if problem['start'].date()<=d<problem['end'].date()) for a in fixed.values())
        low=max(0,round(float(e.attributes.get('flex_untergrenze_stunden',0))*60)-prior)
        high=week_cap(e,policy,problem['start'].date())-prior
        nets=list(policy['shift_net_minutes'])
        if policy['enforce_contract_minimum'] and math.ceil(low/30)>math.floor(high/30):
            nets=sorted(set(nets)|set(range(195,481,30)))
        for lo,hi in merge_intervals(weekly_intervals(e,'Verfügbarkeit',problem['start'],problem['end'])):
            for net in nets:
                for pause,at in ([(0,0)] if net<=360 else [(30,180),(30,240)]):
                    duration=timedelta(minutes=net+pause)
                    for begin in (lo,hi-duration):
                        end=begin+duration
                        if begin.minute not in (15,45) or begin<max(lo,problem['start']) or end>min(hi,problem['end']): continue
                        if not all(is_open(begin+timedelta(minutes=m),e.home,problem['schedule']) for m in range(0,net+pause,15)): continue
                        breaks=((begin+timedelta(minutes=at),begin+timedelta(minutes=at+pause)),) if pause else ()
                        shift=Shift(f'{e.home}|availability_edge|{begin.isoformat()}|{net}|{at}',e.home,begin,end,breaks)
                        for role in policy['assignment_roles']:
                            a=Assignment(k,shift,role)
                            if not eligibility(e,shift,role,policy,problem['now'],context) and not boundary_conflict(problem,a): result.append(a)
    return list({a.key:a for a in result}.values())


def complete_branches(problem, chosen, *, seconds=120, limits=(256,768)):
    """Allow duty counts to change as well as weekdays; keep every resource rule.

    The small local move model requires exactly one variant per existing duty.
    This recovery instead frees ALL people in a deficient branch and may add or
    remove duties from the freshly generated pool. Every operational quarter is
    a hard constraint. A bounded timeout retains the independently valid draft.
    """
    if problem['policy']['confirmed_mobility']:
        return chosen,[dict(status='JOINT_MOBILITY_NOT_DECOMPOSED')]
    statistics=[]
    for branch in sorted(problem['schedule']):
        for limit in limits:
            rows=coverage(problem,chosen)
            if not any(r['branch_id']==branch and (r['shortage'] or r['role_shortage'] or r['minimum_shortage']) for r in rows):
                break
            started=perf_counter()
            sub=dict(problem,employees={k:e for k,e in problem['employees'].items() if e.home==branch},
                     slots=[s for s in problem['slots'] if s.branch==branch],
                     schedule={branch:problem['schedule'][branch]},
                     assignments=[a for a in problem['assignments'] if a.shift.branch==branch])
            warm=[a for a in chosen if a.shift.branch==branch]
            edges=boundary_candidates(sub)
            known={a.key for a in sub['assignments']}
            sub['assignments'].extend(a for a in edges if a.key not in known)
            protected={a.key for a in warm+problem['context'].locked+problem['context'].reserve}
            sub['assignments']=coverage_role_pool(sub['assignments'],protected,set(problem['policy']['role_requirements']))
            layout=Layout(sub)
            pool=candidate_pool(sub,layout,warm,limit)
            del layout
            sub.update(assignments=pool,contract_recovery_search=True,require_complete_coverage=True,
                       neighborhood_search=True,policy=dict(problem['policy'],solver_seconds=seconds,seed=53))
            logging.getLogger(__name__).info('C10 whole-branch model %s: %s columns, limit=%s',branch,len(pool),limit)
            items,info=solve_complete_branch(sub,warm,seconds)
            trial=[a for a in chosen if a.shift.branch!=branch]+items
            trial_rows=coverage(problem,trial)
            complete=all(not(r['shortage'] or r['role_shortage'] or r['minimum_shortage']) for r in trial_rows if r['branch_id']==branch)
            accepted=complete and not errors(problem,trial,check_contract=True)
            if accepted: chosen=trial
            statistics.append(dict(branch=branch,candidate_limit=limit,candidates=len(pool),accepted=accepted,
                                   availability_edge_candidates=len(edges),
                                   scope='all_branch_people_and_variable_duty_counts',
                                   total_seconds=perf_counter()-started,global_infeasibility_proven=False,**info))
            logging.getLogger(__name__).info('C10 whole-branch completion %s: %s, accepted=%s',branch,info['solver_status'],accepted)
    return chosen,statistics
