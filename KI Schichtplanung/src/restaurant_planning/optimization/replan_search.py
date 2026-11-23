"""Search-only improvements; personnel/coverage constraints stay in replanning."""
from datetime import datetime, timezone
from math import ceil
from time import perf_counter, process_time

from ortools.sat.python import cp_model


def search_stable(state,warm,model,x,candidates,fixed,objectives,started,cpu_started):
    """Exact primary/edit priority, followed by lower goals only after proof.

    Integer scaling preserves the original lexicographic order: changing every
    assignment costs less than one extra primary deficit unit. Unlike a pure
    coverage first stage, every incumbent already has an edit tie-breaker.
    All stages share one cumulative solver-wall-time budget; unused time carries.
    """
    from .replanning import _score, _output
    policy=state['problem']['policy']; chosen=list(warm['assignments'])
    score=_score(state,chosen); incumbent={a.key for a in chosen}
    primary,changes,gaps,soft=objectives
    scale=len(candidates)+1
    phases=[('additional_gaps_then_assignment_changes',primary*scale+changes),
            ('all_gaps',gaps),('existing_soft_goals',soft)]
    stages=[]; used=0.; accepted=False; primary_proven=False; edits_proven=False
    build_seconds=perf_counter()-started
    for stage,(name,objective) in enumerate(phases):
        remaining=max(0.,policy['solver_seconds']-used)
        if remaining<=0: break
        model.ClearHints()
        for i,a in enumerate(candidates): model.AddHint(x[i],int(a.key in incumbent))
        model.Minimize(objective)
        solver=cp_model.CpSolver()
        solver.parameters.num_search_workers=1; solver.parameters.random_seed=policy['seed']
        solver.parameters.cp_model_presolve=True; solver.parameters.linearization_level=2
        solver.parameters.search_branching=cp_model.AUTOMATIC_SEARCH
        solver.parameters.max_time_in_seconds=remaining
        begin=perf_counter(); cpu=process_time(); utc_start=datetime.now(timezone.utc).isoformat()
        status=solver.Solve(model); response=solver.ResponseProto()
        if status in (cp_model.MODEL_INVALID,cp_model.INFEASIBLE):
            raise RuntimeError(f'CP-SAT meldet {solver.StatusName(status)} trotz geprüftem Startplan: {response.solution_info}')
        used+=response.wall_time
        record=dict(stage=stage,objective_name=name,status=solver.StatusName(status),status_code=int(status),
            started_at_utc=utc_start,ended_at_utc=datetime.now(timezone.utc).isoformat(),
            time_limit_seconds=solver.parameters.max_time_in_seconds,seed=policy['seed'],workers=1,
            elapsed_seconds=perf_counter()-begin,process_cpu_seconds=process_time()-cpu,
            solver_wall_seconds=response.wall_time,deterministic_time=response.deterministic_time,
            conflicts=response.num_conflicts,branches=response.num_branches,solution_info=response.solution_info,
            presolve=True,linearization_level=2,search_branching='AUTOMATIC_SEARCH')
        if status in (cp_model.OPTIMAL,cp_model.FEASIBLE):
            trial=fixed+[a for i,a in enumerate(candidates) if solver.Value(x[i])]
            trial_score=_score(state,trial)
            if trial_score<=score:
                chosen=trial; score=trial_score; incumbent={a.key for a in chosen}; accepted=True
            else: record['weaker_solution_discarded']=True
            record.update(objective=solver.ObjectiveValue(),best_bound=solver.BestObjectiveBound())
            if stage==0:
                lower=max(0,ceil((solver.BestObjectiveBound()-len(candidates)-1e-6)/scale))
                primary_proven=lower==score[0]
                edits_proven=status==cp_model.OPTIMAL and not record.get('weaker_solution_discarded',False)
                record.update(primary_objective=score[0],primary_best_bound=lower,
                              assignment_changes=score[1],integer_priority_scale=scale)
        else: record.update(objective=None,best_bound=None)
        stages.append(record)
        # An unproved priority is not traded away for cheap lower-priority goals.
        if status!=cp_model.OPTIMAL or record.get('weaker_solution_discarded'): break
        if stage==0:
            model.Add(primary<=score[0]); model.Add(changes<=score[1])
        elif stage==1: model.Add(gaps<=score[2])
    optimal=len(stages)==len(phases) and all(s['status']=='OPTIMAL' and not s.get('weaker_solution_discarded') for s in stages)
    return _output(state,chosen,'cp_sat_repair',perf_counter()-started,
        dict(solver_status='OPTIMAL' if optimal else 'FEASIBLE' if accepted else 'WARM_START_ONLY',
             search_strategy='stable_v2',stage_diagnostics=stages,
             primary_optimality_proven=primary_proven,assignment_changes_optimality_proven=edits_proven,
             lexicographic_optimality_proven=optimal,solver_budget_seconds=policy['solver_seconds'],
             solver_wall_seconds=used,model_build_seconds=build_seconds,
             process_cpu_seconds=process_time()-cpu_started,candidates=len(candidates),
             search_scope='existing_templates_overlapping_outage_plus_originals'))
