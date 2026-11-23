"""CP-SAT roles only. Every employee, time, break and reserved hour is fixed."""
from collections import Counter
from dataclasses import replace
from time import perf_counter
from ortools.sat.python import cp_model
from .eligibility import eligibility


def geometry(a):
    return (a.employee,a.shift.branch,a.shift.start,a.shift.end,a.shift.breaks,a.shift.minutes)


def refine(problem,chosen,seconds=None):
    from .c10_audit import coverage,errors
    before=coverage(problem,chosen); model=cp_model.CpModel(); options=[]; groups=[]
    universe={a.key for a in problem['assignments']}
    protected=set(problem.get('protected_assignment_keys',()))|{a.key for a in problem['context'].locked}
    for a in chosen:
        roles=[a.role] if a.key in protected else sorted({a.role}|set(problem['policy']['role_requirements']))
        group=[]
        for role in roles:
            candidate=replace(a,role=role)
            if candidate.key not in universe or eligibility(problem['employees'][a.employee],a.shift,role,
                    problem['policy'],problem['now'],problem['context']): continue
            variable=model.NewBoolVar(f'role_{len(options)}')
            model.AddHint(variable,int(role==a.role)); group.append(variable); options.append((candidate,variable))
        if not group: raise ValueError('Originalrolle ist nicht zulässig')
        model.Add(sum(group)==1); groups.append(group)
    gaps=[]
    for s,old in zip(problem['slots'],before):
        for role,target in s.roles.items():
            count=sum(x for a,x in options if a.role==role and a.shift.branch==s.branch and a.shift.covers(s))
            # No newly missing required role in ANY quarter-hour, including breaks.
            model.Add(count>=min(target,old[f'role_{role}']))
            gap=model.NewIntVar(0,target,f'gap_{len(gaps)}'); model.Add(gap>=target-count); gaps.append(gap)
    model.Minimize(sum(gaps)); solver=cp_model.CpSolver()
    solver.parameters.max_time_in_seconds=seconds if seconds is not None else problem['policy'].get('role_refinement_seconds',5)
    solver.parameters.num_search_workers=1; solver.parameters.random_seed=problem['policy']['seed']
    started=perf_counter(); status=solver.Solve(model)
    result=list(chosen)
    if status in (cp_model.OPTIMAL,cp_model.FEASIBLE): result=[a for a,x in options if solver.Value(x)]
    if Counter(map(geometry,result))!=Counter(map(geometry,chosen)): raise RuntimeError('Rollenschritt veränderte Dienstgeometrie')
    after=coverage(problem,result)
    if any(a['assigned']!=b['assigned'] or any(min(s.roles[r],a[f'role_{r}'])<min(s.roles[r],b[f'role_{r}']) for r in s.roles)
           for s,a,b in zip(problem['slots'],after,before)): raise RuntimeError('Rollenschritt verschlechterte Deckung')
    if errors(problem,result): raise RuntimeError('Unabhängige Prüfung des Rollenschritts fehlgeschlagen')
    return result,dict(solver_status=solver.StatusName(status),seconds=perf_counter()-started,
        geometry_preserved=True,staff_counts_preserved=True,no_new_role_gaps=True,
        old_role_gap_hours=sum(r['role_shortage'] for r in before)/4,
        new_role_gap_hours=sum(r['role_shortage'] for r in after)/4,
        global_weekly_optimality_proven=False)


def refine_result(problem,result):
    from .partial import finish
    chosen,info=refine(problem,result['assignments'])
    metadata={k:v for k,v in result.items() if k not in {'status','method','assignments','coverage','employee_hours',
        'conflicts','complete','legally_released','release_blockers','rejected_candidates','metrics'}}
    metadata['role_refinement']=info
    return finish(problem,chosen,result['method'],result['metrics']['seconds']+info['seconds'],metadata)
