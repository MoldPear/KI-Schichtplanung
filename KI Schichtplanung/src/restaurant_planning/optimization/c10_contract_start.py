"""Bounded CP feasibility repair of a freshly generated C10 heuristic roster."""
from collections import defaultdict
from time import perf_counter
import logging
import math
import random
import heapq
from dataclasses import replace
from datetime import timedelta
from ortools.sat.python import cp_model
from .c10_audit import errors
from .c10_rules import add_constraints
from .eligibility import week_cap


def additive_completion(problem,chosen):
    """Scan the full input pool for legal insertions without another huge layout.

    Only candidates covering an existing gap enter the heap. All existing duties
    stay fixed; failure is NOT a proof against swaps or a different weekly plan.
    """
    from .c10_audit import coverage
    from .c10_rules import footprint
    from .eligibility import incompatible
    t=perf_counter();rows=coverage(problem,chosen);slots=problem['slots']
    staff=[r['assigned'] for r in rows]
    roles={r:[row.get('role_'+r,0) for row in rows] for r in problem['policy']['role_requirements']}
    deficient=defaultdict(list)
    for j,(s,r) in enumerate(zip(slots,rows)):
        if r['shortage'] or r['minimum_shortage'] or r['role_shortage']:deficient[s.branch].append(j)
    if not deficient:return chosen,dict(status='ALREADY_COMPLETE',added=0,seconds=perf_counter()-t)
    per=defaultdict(list);occupied=defaultdict(list);used=defaultdict(int)
    for a in chosen:per[a.employee].append(a)
    commitments=problem['context'].locked+problem['context'].reserve
    for a in {a.key:a for a in list(chosen)+commitments}.values():
        occupied[a.employee].append(a)
        used[a.employee]+=sum(n for d,n in footprint(a).items() if problem['start'].date()<=d<problem['end'].date())
    for k,n in problem['context'].leave_credits.items():used[k]+=n
    chosen=list(chosen);selected={a.key for a in chosen};booked={a.key for a in commitments};heap=[]
    def gain(a,ids):
        return sum(int(staff[j]<max(slots[j].demand,slots[j].minimum))*1000+
                   int(a.role in roles and roles[a.role][j]<slots[j].roles.get(a.role,0))*10 for j in ids)
    caps={k:week_cap(e,problem['policy'],problem['start'].date()) for k,e in problem['employees'].items()}
    deficient_by_shift={}
    for i,a in enumerate(problem['assignments']):
        if a.shift.branch not in deficient or a.key in selected or a.key in booked:continue
        if used[a.employee]+a.shift.minutes>caps[a.employee]:continue
        coverage_key=(a.shift.branch,a.shift.work)
        if coverage_key not in deficient_by_shift:
            deficient_by_shift[coverage_key]=tuple(j for j in deficient[a.shift.branch] if a.shift.covers(slots[j]))
        ids=deficient_by_shift[coverage_key]
        if not ids:continue
        value=gain(a,ids)
        if value:heap.append((-value,a.shift.minutes,i,ids))
    heapq.heapify(heap);added=0;checked=0
    while heap:
        old,_,i,ids=heapq.heappop(heap);a=problem['assignments'][i]
        if a.key in selected or used[a.employee]+a.shift.minutes>caps[a.employee]:continue
        value=gain(a,ids)
        if not value:continue
        if value<-old:heapq.heappush(heap,(-value,a.shift.minutes,i,ids));continue
        e=problem['employees'][a.employee]
        if any(incompatible(a,b,e,problem['policy']) for b in occupied[a.employee]):continue
        sub=dict(problem,employees={e.id:e});checked+=1
        if errors(sub,per[e.id]+[a],check_contract=True):continue
        chosen.append(a);selected.add(a.key);per[e.id].append(a);occupied[e.id].append(a);used[e.id]+=a.shift.minutes;added+=1
        for j in ids:
            staff[j]+=1
            if a.role in roles:roles[a.role][j]+=1
    assert not errors(problem,chosen,check_contract=True)
    return chosen,dict(status='FULL_POOL_ADDITIONS_SCANNED',added=added,checked_resource_insertions=checked,input_candidates=len(problem['assignments']),seconds=perf_counter()-t,global_infeasibility_proven=False)


def verify_cp_witness(problem,chosen,seconds=15):
    """Compact CP feasibility check of this run's computed duties, all fixed."""
    from .c10_rules import add_constraints
    sub=dict(problem,assignments=chosen);by=defaultdict(list)
    model=cp_model.CpModel();x=[model.NewBoolVar(f'witness_{i}') for i in range(len(chosen))]
    for i,a in enumerate(chosen):model.Add(x[i]==1);by[a.employee].append(i)
    add_constraints(model,x,sub,by)
    for s in problem['slots']:
        active=[i for i,a in enumerate(chosen) if a.shift.branch==s.branch and a.shift.covers(s)]
        model.Add(sum(x[i] for i in active)>=max(s.demand,s.minimum))
        for role,n in s.roles.items():model.Add(sum(x[i] for i in active if chosen[i].role==role)>=n)
    solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=seconds;solver.parameters.num_search_workers=1
    status=solver.Solve(model)
    return dict(status=solver.StatusName(status),seconds=solver.WallTime(),duties=len(chosen),full_coverage_hard=True)


def complete_time_grid(problem):
    """Add legal quarter-hour columns only where the coarse grid cannot meet
    a hard credited-hours corridor. No person, credit, demand or cap is changed.
    """
    from .c10_rules import footprint
    from .eligibility import eligibility,incompatible
    from .week_context import boundary_conflict
    from .problem import is_open
    from .domain import Assignment,Shift
    ctx=problem['context']; p=problem['policy']; required=set()
    for k,e in problem['employees'].items():
        fixed={a.key:a for a in ctx.locked+ctx.reserve if a.employee==k}
        credit=ctx.leave_credits.get(k,0)+sum(sum(n for d,n in footprint(a).items() if problem['start'].date()<=d<problem['end'].date()) for a in fixed.values())
        low=max(0,round(float(e.attributes.get('flex_untergrenze_stunden',0))*60)-credit)
        high=week_cap(e,p,problem['start'].date())-credit
        if p['enforce_contract_minimum'] and math.ceil(low/30)>math.floor(high/30): required.add(k)
    if not required:return problem,dict(employees=[],added_candidates=0)
    # Idempotent when continuing a fresh run or revalidating its export.
    required-={a.employee for a in problem['assignments'] if a.employee in required and a.shift.minutes%30==15}
    if not required:return problem,dict(employees=[],added_candidates=0)
    added=[]; seen=set()
    for a in problem['assignments']:
        if a.employee not in required:continue
        s=a.shift;e=problem['employees'][a.employee]
        end=s.end+timedelta(minutes=15)
        if end>problem['end'] or s.minutes+15>p['adult_daily_minutes']:continue
        candidate=Assignment(a.employee,Shift(s.key+'|quarter_tail',s.branch,s.start,end,s.breaks),a.role)
        if candidate.key in seen:continue
        if eligibility(e,candidate.shift,a.role,p,problem['now'],ctx) or boundary_conflict(problem,candidate):continue
        if not is_open(s.end,s.branch,problem['schedule']):continue
        if any(b.employee==a.employee and incompatible(candidate,b,e,p) for b in ctx.reserve+ctx.locked):continue
        seen.add(candidate.key);added.append(candidate)
    return dict(problem,assignments=problem['assignments']+added),dict(employees=sorted(required),added_candidates=len(added))


def candidate_pool(problem, layout, chosen, limit):
    """Stratify geometries, retaining the run's incumbent and every role option.

    This is a search restriction, not a claim of infeasibility of omitted columns.
    Only indices into the original pool are retained; no second million-row copy.
    """
    keys={a.key for a in chosen}; keep=set()
    for employee, ids in layout.by_employee.items():
        required={layout.key_to_geo[k] for k in keys if k in layout.key_to_geo
                  and layout.reps[layout.key_to_geo[k]].employee==employee}
        buckets=defaultdict(list)
        for i in ids:
            a=layout.reps[i]; s=a.shift
            buckets[s.start.weekday(),s.minutes].append(i)
        # Round-robin avoids starving late days/short durations behind long shifts.
        ordered=sorted(buckets,key=lambda b:(b[1],b[0]))
        rng=random.Random(53)
        for values in buckets.values():
            # Opening/closing quarters have very few compatible endpoints.
            # Preserve those columns before sampling interior starts.
            values.sort(key=lambda i:(layout.reps[i].shift.start,layout.reps[i].shift.end))
            edge=list(dict.fromkeys([values[0],values[-1]]))
            middle=[i for i in values if i not in edge];rng.shuffle(middle)
            values[:]=edge+middle
        depth=0; picked=set(required)
        while len(picked)<limit and ordered:
            remaining=[]
            for key in ordered:
                values=buckets[key]
                if depth<len(values):
                    picked.add(values[depth]); remaining.append(key)
                    if len(picked)>=limit: break
            ordered=remaining; depth+=1
        keep.update(picked)
    return [a for i in sorted(keep) for a in layout.options[i]]


def repair_start(problem, layout, heuristic, *, seconds=3, limit=256):
    """Solve employee resource feasibility; coverage remains a later objective.

    The only hints are duties generated during this invocation. An INFEASIBLE
    restricted pool never labels the original input/model infeasible.
    """
    started=perf_counter(); pool=candidate_pool(problem,layout,heuristic,limit)
    by=defaultdict(list); current=defaultdict(list)
    for a in pool: by[a.employee].append(a)
    for a in heuristic: current[a.employee].append(a)
    selected=[]; statistics=[]
    for identifier, employee in problem['employees'].items():
        sub=dict(problem,employees={identifier:employee})
        warm=current[identifier]
        if not errors(sub,warm,check_contract=True):
            selected.extend(warm); continue
        # Roles are equivalent for one person's resource feasibility. Preserve
        # the heuristic role when available, then refine roles in the week model.
        preferred={a.shift:a for a in warm}; geometries={}
        for a in by[identifier]: geometries.setdefault(a.shift,preferred.get(a.shift,a))
        candidates=list(geometries.values()); sub['assignments']=candidates
        model=cp_model.CpModel(); x=[model.NewBoolVar(f'x{i}') for i in range(len(candidates))]
        add_constraints(model,x,sub,{identifier:list(range(len(candidates)))})
        old={a.key for a in warm}
        model.Maximize(sum((100000*int(a.key in old)-a.shift.minutes)*x[i] for i,a in enumerate(candidates)))
        for i,a in enumerate(candidates): model.AddHint(x[i],int(a.key in old))
        solver=cp_model.CpSolver(); solver.parameters.max_time_in_seconds=seconds
        solver.parameters.num_search_workers=1; solver.parameters.cp_model_probing_level=0
        solver.parameters.symmetry_level=0; solver.parameters.random_seed=problem['policy'].get('seed',53)
        status=solver.Solve(model)
        items=[a for i,a in enumerate(candidates) if solver.Value(x[i])] if status in (cp_model.OPTIMAL,cp_model.FEASIBLE) else []
        issues=errors(sub,items,check_contract=True)
        statistics.append(dict(employee=identifier,status=solver.StatusName(status),candidates=len(candidates),seconds=solver.WallTime(),audit_errors=issues))
        logging.getLogger(__name__).info('C10 start repair %s: %s (%d candidates)',identifier,solver.StatusName(status),len(candidates))
        if issues:
            return None,dict(status='NO_FEASIBLE_START_IN_RESTRICTED_POOL',seconds=perf_counter()-started,employees=statistics,candidate_limit=limit,global_infeasibility_proven=False)
        # Include fixed incoming duties in output coverage, exactly once.
        selected.extend(items)
        selected.extend(a for a in problem['context'].locked if a.employee==identifier)
    selected=list({a.key:a for a in selected}.values())
    issues=errors(problem,selected,check_contract=True)
    return (None if issues else selected),dict(status='FEASIBLE' if not issues else 'AUDIT_FAILED',seconds=perf_counter()-started,employees=statistics,candidate_limit=limit,audit_errors=issues)
