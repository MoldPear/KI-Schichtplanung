"""Phase 3.2: überprüfte Teilpläne; Personalregeln bleiben zwingend.

    Unbesetzte Betriebsanforderungen werden als Defizite bilanziert und niemals
    als regelkonforme vollständige Betriebsfreigabe ausgegeben.
"""
from collections import defaultdict
from datetime import timedelta,datetime,time,timezone
from time import perf_counter,process_time
import numpy as np
from ortools.sat.python import cp_model
from .eligibility import incompatible,week_cap,preference_penalty
from .domain import utc_minute,Slot
from .progress import phase


def layouts(problem):
    from .solver import indices
    cover,by_employee=indices(problem)
    reverse=[[] for _ in problem['assignments']]
    for slot,ids in enumerate(cover):
        for i in ids: reverse[i].append(slot)
    return cover,by_employee,reverse


def validate_assignments(problem,chosen):
    from .solver import audit
    unknown=[a.employee for a in chosen if a.employee not in problem['employees']]
    if unknown: return [f'{e}: unknown_employee' for e in unknown]
    errors=audit(problem,chosen,check_coverage=False)
    candidates={a.key for a in problem['assignments']}
    if len({a.key for a in chosen})!=len(chosen): errors.append('duplicate_assignment')
    for a in chosen:
        if a.key not in candidates: errors.append(f'{a.employee}: outside_candidate_space')
    if problem['policy']['enforce_contract_minimum']:
        used=defaultdict(int)
        for a in chosen: used[a.employee]+=a.shift.minutes
        if problem['policy'].get('strategy')=='c10_v1':
            selected={a.key for a in chosen}
            booked={a.key:a for a in problem['context'].locked+problem['context'].reserve if a.key not in selected}
            for a in booked.values(): used[a.employee]+=a.shift.minutes
            for identifier,minutes in problem['context'].leave_credits.items(): used[identifier]+=minutes
        branches={s.branch for s in problem['slots']}
        for e in problem['employees'].values():
            if e.home in branches and used[e.id]<round(float(e.attributes.get('flex_untergrenze_stunden',e.target/60))*60):
                errors.append(f'{e.id}: contract_minimum')
    return errors


def finish(problem,chosen,method,seconds,metadata=None):
    """Nachprüfung und transparente Defizite. Keine Abdeckungsklausel ignorieren."""
    errors=validate_assignments(problem,chosen)
    if errors: raise RuntimeError(f'Unabhängige Personalprüfung fehlgeschlagen: {errors[:12]}')
    return summarize(problem,chosen,method,seconds,metadata)


def summarize(problem,chosen,method,seconds,metadata=None):
    """Coverage and metrics for an already audited roster."""
    by_branch=defaultdict(list)
    for a in chosen: by_branch[a.shift.branch].append(a)
    coverage=[]; conflicts=[]
    for slot in problem['slots']:
        active=[a for a in by_branch[slot.branch] if a.shift.covers(slot)]
        gap=max(0,slot.demand-len(active)); minimum_gap=max(0,slot.minimum-len(active))
        role_gaps={r:max(0,count-sum(a.role==r for a in active)) for r,count in slot.roles.items()}
        row=dict(branch_id=slot.branch,start=slot.start.isoformat(),end=slot.end.isoformat(),required=slot.demand,
            slot_hours=(utc_minute(slot.end)-utc_minute(slot.start))/60,
            minimum=slot.minimum,assigned=len(active),shortage=gap,minimum_shortage=minimum_gap,
            role_shortage=sum(role_gaps.values()),unfilled_roles=', '.join(f'{r}:{n}' for r,n in role_gaps.items() if n),
            **{f'role_{r}':sum(a.role==r for a in active) for r in slot.roles})
        row['complete']=gap==minimum_gap==sum(role_gaps.values())==0
        coverage.append(row)
        if not row['complete']: conflicts.append(dict(row,reason='uncovered_staff_or_qualification_requirement'))
    if problem['policy'].get('strategy')=='c10_v1':
        from .c10_audit import verify_rows
        mismatches=verify_rows(problem,chosen,coverage)
        if mismatches: raise RuntimeError('Unabhängige Deckungsprüfung: '+str(mismatches[:8]))
    used=defaultdict(int)
    for a in chosen: used[a.employee]+=a.shift.minutes
    hours=[dict(employee_id=e.id,name=e.attributes['vorname']+' '+e.attributes['nachname'],branch_id=e.home,
        contract_hours=e.target/60,planned_hours=used[e.id]/60,shortfall_hours=max(0,e.target-used[e.id])/60,
        overtime_hours=max(0,used[e.id]-e.target)/60) for e in problem['employees'].values()]
    demand=sum(r['required']*r['slot_hours'] for r in coverage)
    covered=sum(min(r['required'],r['assigned'])*r['slot_hours'] for r in coverage)
    planned=sum(a.shift.minutes for a in chosen)/60
    complete=not conflicts
    return dict(status='COMPLETE' if complete else 'PARTIAL_NOT_RELEASABLE',method=method,assignments=chosen,
        coverage=coverage,employee_hours=hours,conflicts=conflicts,complete=complete,legally_released=False,
        release_blockers=problem['policy']['release_blockers'],rejected_candidates=problem['rejected'],
        metrics=dict(seconds=seconds,employees_scheduled=sum(m>0 for m in used.values()),required_staff_hours=demand,staff_hours=planned,
            covered_staff_hours=covered,uncovered_staff_hours=demand-covered,coverage_ratio=covered/demand if demand else 1,
            surplus_staff_hours=planned-covered,rule_violations=0,personnel_rule_violations=0,
            unmet_minimum_staff_quarters=sum(r['minimum_shortage']*r['slot_hours']*4 for r in coverage),
            unmet_role_staff_quarters=sum(r['role_shortage']*r['slot_hours']*4 for r in coverage),
            shifts=len(chosen),contract_shortfall_hours=sum(r['shortfall_hours'] for r in hours),
            absolute_contract_deviation_hours=sum(abs(r['planned_hours']-r['contract_hours']) for r in hours),
            overtime_hours=sum(r['overtime_hours'] for r in hours),
            wage_cost_eur=round(sum(a.shift.minutes*problem['employees'][a.employee].wage_cents/6000 for a in chosen),2),
            cross_site_assignments=sum(a.shift.branch!=problem['employees'][a.employee].home for a in chosen)),
        **(metadata or {}))


def greedy(problem):
    if '_partial_baseline' in problem: return problem['_partial_baseline']
    from .solver import audit
    start=perf_counter(); cover,by_employee,reverse=layouts(problem)
    a=problem['assignments']; p=problem['policy']; n=len(problem['slots'])
    counts=np.zeros(n,dtype=int)
    req=np.array([s.demand for s in problem['slots']])
    roles=set(r for s in problem['slots'] for r in s.roles)
    role_counts={r:np.zeros(n,dtype=int) for r in roles}
    role_req={r:np.array([s.roles.get(r,0) for s in problem['slots']]) for r in roles}
    used=defaultdict(int); per_employee=defaultdict(list); chosen=[]; selected=set()
    for s,slot in enumerate(problem['slots']):
        for role,target in list(slot.roles.items())+[(None,slot.demand)]:
            while (counts[s] if role is None else role_counts[role][s])<target:
                options=[]
                for i in cover[s]:
                    item=a[i]; e=problem['employees'][item.employee]
                    if i in selected or (role is not None and item.role!=role): continue
                    if used[e.id]+item.shift.minutes>week_cap(e,p,problem['start'].date()): continue
                    if any(incompatible(item,b,e,p) for b in per_employee[e.id]): continue
                    ids=reverse[i]
                    gain=int((counts[ids]<req[ids]).sum())
                    role_gain=int((role_counts[item.role][ids]<role_req[item.role][ids]).sum()) if item.role in roles else 0
                    if not gain and not role_gain: continue
                    options.append(((-gain,-role_gain,used[e.id]/max(1,e.target),e.wage_cents,item.key),i))
                picked=None
                for _,i in sorted(options):
                    item=a[i]
                    if not audit(problem,per_employee[item.employee]+[item],check_coverage=False): picked=i; break
                if picked is None: break
                item=a[picked]; chosen.append(item); selected.add(picked)
                used[item.employee]+=item.shift.minutes; per_employee[item.employee].append(item)
                ids=reverse[picked]; counts[ids]+=1
                if item.role in roles: role_counts[item.role][ids]+=1
    # Strict lower bounds remain hard, including when they make all plans impossible.
    if validate_assignments(problem,chosen):
        return dict(status='NO_PLAN_CONTRACT_CONFLICT',method='greedy',assignments=[],coverage=[],employee_hours=[],conflicts=[dict(reason='strict_personnel_constraints_not_met')],
            metrics=dict(seconds=perf_counter()-start,coverage_ratio=0,rule_violations=None),complete=False,legally_released=False,
            release_blockers=p['release_blockers'])
    result=finish(problem,chosen,'greedy',perf_counter()-start)
    problem['_partial_baseline']=result
    return result


def solve_branch(problem,warm):
    from .solver import _weekly_constraints,preflight
    started=perf_counter(); cpu_started=process_time(); a=problem['assignments']; p=problem['policy']
    cover,by_employee,reverse=layouts(problem)
    model=cp_model.CpModel(); x=[model.NewBoolVar(f'x{i}') for i in range(len(a))]
    if p.get('strategy')=='c10_v1':
        locked={v.key for v in problem['context'].locked}
        for i,item in enumerate(a):
            if item.key in locked: model.Add(x[i]==1)
    staff_gaps=[]; role_gaps=[]
    for s,slot in enumerate(problem['slots']):
        staffing=sum(x[i] for i in cover[s])
        gap=model.NewIntVar(0,slot.demand,f'short_{s}'); model.Add(gap>=slot.demand-staffing); staff_gaps.append(gap)
        # Minima remain acceptance requirements; deficits explicitly block release.
        for r,count in slot.roles.items():
            g=model.NewIntVar(0,count,f'role_{s}_{r}')
            model.Add(g>=count-sum(x[i] for i in cover[s] if a[i].role==r)); role_gaps.append(g)
            if problem.get('require_complete_coverage'):
                model.Add(sum(x[i] for i in cover[s] if a[i].role==r)>=count)
        if problem.get('require_complete_coverage'):
            model.Add(staffing>=max(slot.demand,slot.minimum))
    deviations,overtime,spread=_weekly_constraints(model,x,problem,by_employee)
    warm_keys={v.key for v in warm}
    for i,item in enumerate(a): model.AddHint(x[i],int(item.key in warm_keys))
    costs=sum(round(item.shift.minutes*problem['employees'][item.employee].wage_cents/60)*x[i] for i,item in enumerate(a))
    preferences=sum(preference_penalty(problem['employees'][item.employee],item.shift)*x[i] for i,item in enumerate(a))
    switches=sum(x[i] for i,item in enumerate(a) if item.shift.branch!=problem['employees'][item.employee].home)
    previous=problem['context'].previous_keys
    changes=sum(1-x[i] if item.key in previous else x[i] for i,item in enumerate(a)) if previous else 0
    w=p['weights']
    objectives=[sum(staff_gaps),sum(role_gaps),w['cost']*costs+w['contract_deviation']*sum(deviations)+w['overtime']*sum(overtime)+w['fairness']*spread+w['preference']*preferences+w['switch']*switches+w['change']*changes]
    if problem.get('neighborhood_search'): objectives=objectives[:1]
    values=[]; proven=[]; chosen=warm; best_status='WARM_START_ONLY'; primary_bound=None
    stage_diagnostics=[]
    model_build_seconds=perf_counter()-started
    branch_label=', '.join(sorted({slot.branch for slot in problem['slots']}))
    for stage,objective in enumerate(objectives):
        if p.get('strategy')=='c10_v1':
            from .c10_rules import hint_week
            complete_hint=hint_week(model,x,problem,chosen)
        model.Minimize(objective)
        solver=cp_model.CpSolver(); solver.parameters.num_search_workers=1; solver.parameters.random_seed=p['seed']
        # The full, independently audited greedy hint is feasible. Large optional
        # interval models otherwise spend the entire short UI budget in presolve.
        solver.parameters.cp_model_presolve=False
        solver.parameters.linearization_level=0
        solver.parameters.search_branching=cp_model.HINT_SEARCH
        if problem.get('contract_recovery_search'):
            # Small, bounded recovery neighborhoods only; keep ordinary C10
            # parameters unchanged and never replicate a million-row model.
            solver.parameters.num_search_workers=4
            solver.parameters.linearization_level=2
            solver.parameters.search_branching=cp_model.AUTOMATIC_SEARCH
        solver.parameters.max_time_in_seconds=p['solver_seconds']*(1 if problem.get('neighborhood_search') else [.55,.15,.30][stage])
        stage_started=perf_counter(); stage_cpu=process_time()
        diagnostic=dict(stage=stage,started_at_utc=datetime.now(timezone.utc).isoformat(),
            time_limit_seconds=solver.parameters.max_time_in_seconds,
            seed=solver.parameters.random_seed,workers=solver.parameters.num_search_workers)
        if p.get('strategy')=='c10_v1': diagnostic['complete_hint']=complete_hint
        with phase(f'Optimierung für {branch_label} · '+('Personalabdeckung','Rollenbesetzung','Kosten und Stundenverteilung')[stage]):
            status=solver.Solve(model)
        response=solver.ResponseProto()
        diagnostic.update(status=solver.StatusName(status),status_code=int(status),
            ended_at_utc=datetime.now(timezone.utc).isoformat(),
            elapsed_seconds=perf_counter()-stage_started,
            process_cpu_seconds=process_time()-stage_cpu,
            solver_wall_seconds=response.wall_time,solver_user_seconds=response.user_time,
            deterministic_time=response.deterministic_time,
            conflicts=response.num_conflicts,branches=response.num_branches,
            objective=solver.ObjectiveValue() if status in (cp_model.OPTIMAL,cp_model.FEASIBLE) else None,
            best_bound=solver.BestObjectiveBound() if status in (cp_model.OPTIMAL,cp_model.FEASIBLE) else None,
            solution_info=response.solution_info)
        stage_diagnostics.append(diagnostic)
        if status not in (cp_model.OPTIMAL,cp_model.FEASIBLE):
            if not chosen and status==cp_model.INFEASIBLE:
                return [],dict(solver_status='INFEASIBLE',coverage_optimality_proven=False,
                    stage_diagnostics=stage_diagnostics,model_build_seconds=model_build_seconds,
                    process_cpu_seconds=process_time()-cpu_started,seconds=perf_counter()-started)
            # Still attempt the soft objective after a timed-out role stage,
            # retaining the incumbent's actual role-deficit upper bound.
            if stage==1 and chosen:
                keys={v.key for v in chosen}
                bound=sum(max(0,count-sum(a[i].key in keys and a[i].role==r for i in cover[s]))
                    for s,slot in enumerate(problem['slots']) for r,count in slot.roles.items())
                model.Add(sum(role_gaps)<=bound)
                continue
            break
        chosen=[item for i,item in enumerate(a) if solver.Value(x[i])]
        value=round(solver.ObjectiveValue()); values.append(value); proven.append(status==cp_model.OPTIMAL)
        if stage==0: primary_bound=solver.BestObjectiveBound()
        best_status=solver.StatusName(status)
        model.Add(objective<=value)
        model.ClearHints()
        for i,var in enumerate(x): model.AddHint(var,solver.Value(var))
    # A timed-out stage must not discard a stronger valid warm start.
    def score(items):
        counts=np.zeros(len(problem['slots']),dtype=int)
        roles=defaultdict(lambda:np.zeros(len(problem['slots']),dtype=int))
        selected={v.key for v in items}
        for i,item in enumerate(a):
            if item.key in selected: counts[reverse[i]]+=1; roles[item.role][reverse[i]]+=1
        used=defaultdict(int)
        for item in items: used[item.employee]+=item.shift.minutes
        deviation=extra=0; ratios=[]
        for e in problem['employees'].values():
            fixed=sum(v.shift.minutes for v in problem['context'].locked if v.employee==e.id and problem['start']<=v.shift.start<problem['end'])
            target=min(e.target,week_cap(e,p,problem['start'].date()))
            total=used[e.id]+fixed
            deviation+=abs(total-target); extra+=max(0,total-e.target)
            ratios.append(total*100//target if target else 0)
        secondary=w['cost']*sum(round(v.shift.minutes*problem['employees'][v.employee].wage_cents/60) for v in items)
        secondary+=w['contract_deviation']*deviation+w['overtime']*extra+w['fairness']*(max(ratios,default=0)-min(ratios,default=0))
        secondary+=w['preference']*sum(preference_penalty(problem['employees'][v.employee],v.shift) for v in items)
        secondary+=w['switch']*sum(v.shift.branch!=problem['employees'][v.employee].home for v in items)
        if previous: secondary+=w['change']*(len(items)-2*len(selected&previous))
        return (sum(max(0,s.demand-counts[i]) for i,s in enumerate(problem['slots'])),
                sum(max(0,n-roles[r][i]) for i,s in enumerate(problem['slots']) for r,n in s.roles.items()),secondary)
    if score(warm)<score(chosen) and not validate_assignments(problem,warm): chosen=warm; best_status='BASELINE_FALLBACK'
    return chosen,dict(solver_status=best_status,stage_values=values,stage_optimality_proven=proven,
        stage_diagnostics=stage_diagnostics,model_build_seconds=model_build_seconds,
        process_cpu_seconds=process_time()-cpu_started,
        coverage_optimality_proven=bool(proven and proven[0]),primary_bound_staff_quarters=primary_bound,
        local_full_plan_conflicts=preflight(problem,cover),seconds=perf_counter()-started,
        full_coverage_found=score(chosen)[:2]==(0,0))


def refine_neighborhoods(problem,chosen,min_candidates=5000):
    """CP-SAT repairs small employee groups while every other shift stays fixed.

    Only the search neighborhood changes, never the inputs or personal rules.
    Residual staff/role demands have exactly the same deficit as the full plan.
    """
    budget=problem['policy'].get('neighborhood_seconds',0)
    if budget<=0 or len(problem['assignments'])<min_candidates: return chosen,[]
    employees=sorted({a.employee for a in problem['assignments']})
    rng=np.random.default_rng(problem['policy']['seed']); rng.shuffle(employees)
    groups=[set(employees[i:i+8]) for i in range(0,len(employees),8)]
    stats=[]
    for group in groups:
        fixed=[a for a in chosen if a.employee not in group]
        slots=[]
        for s in problem['slots']:
            active=[a for a in fixed if a.shift.branch==s.branch and a.shift.covers(s)]
            slots.append(Slot(s.branch,s.start,s.end,max(0,s.minimum-len(active)),max(0,s.demand-len(active)),
                {r:max(0,n-sum(a.role==r for a in active)) for r,n in s.roles.items()}))
        p=dict(problem['policy'],solver_seconds=budget/len(groups))
        sub=dict(problem,policy=p,slots=slots,neighborhood_search=True,
            employees={k:e for k,e in problem['employees'].items() if k in group},
            assignments=[a for a in problem['assignments'] if a.employee in group])
        repaired,stat=solve_branch(sub,[a for a in chosen if a.employee in group])
        trial=fixed+repaired
        if not validate_assignments(problem,trial): chosen=trial
        stats.append(dict(employees=sorted(group),**{k:v for k,v in stat.items() if k!='local_full_plan_conflicts'}))
    return chosen,stats


def solve(problem):
    started=perf_counter(); baseline=greedy(problem)
    warm=baseline.get('assignments',[])
    if problem.get('validated_incumbent'):
        incumbent=problem['validated_incumbent']
        if validate_assignments(problem,incumbent): raise ValueError('Ungültiger bereitgestellter Startplan')
        def quality(items):
            from .c10_audit import coverage
            rows=coverage(problem,items)
            return sum(r['shortage'] for r in rows),sum(r['role_shortage'] for r in rows)
        if quality(incumbent)<=quality(warm): warm=list(incumbent)
    if problem['policy']['enforce_contract_minimum'] and baseline['status']=='NO_PLAN_CONTRACT_CONFLICT': warm=[]
    branches=sorted({s.branch for s in problem['slots']})
    chosen=[]; branch_stats=[]
    decomposable=not problem['policy']['confirmed_mobility']
    for branch in branches if decomposable else ['joint']:
        if decomposable:
            sub=dict(problem,slots=[s for s in problem['slots'] if s.branch==branch],
                assignments=[a for a in problem['assignments'] if a.shift.branch==branch],
                employees={k:e for k,e in problem['employees'].items() if e.home==branch},
                schedule={branch:problem.get('schedule',{}).get(branch,(0,0))})
        else: sub=problem
        items,stats=solve_branch(sub,[a for a in warm if branch=='joint' or a.shift.branch==branch])
        items,repairs=refine_neighborhoods(sub,items)
        stats['neighborhood_search']=repairs
        if repairs: stats['coverage_optimality_proven']=False
        chosen.extend(items); branch_stats.append(dict(branch=branch,**stats))
        if problem.get('progress'): print(f"CP-SAT {branch}: {stats['solver_status']}, {len(items)} Dienste",flush=True)
    errors=validate_assignments(problem,chosen)
    if errors:
        return dict(status='NO_PLAN_HARD_CONSTRAINT_CONFLICT',method='cp_sat',assignments=[],coverage=[],employee_hours=[],
            conflicts=[dict(reason=e) for e in errors],metrics=dict(seconds=perf_counter()-started,coverage_ratio=0,rule_violations=None),
            complete=False,legally_released=False,release_blockers=problem['policy']['release_blockers'])
    return finish(problem,chosen,'cp_sat',perf_counter()-started,
        dict(branch_solver_statistics=branch_stats,coverage_optimality_proven=all(r['coverage_optimality_proven'] for r in branch_stats),
             optimality_scope='coverage separable by branch; secondary fairness optimized within branches' if decomposable else 'joint',
             warm_start_seconds=baseline['metrics']['seconds']))
