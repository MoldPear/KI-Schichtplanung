"""CP-SAT mit harter Mindest-/Rollenbesetzung und separater Nachfrage-Unterdeckung."""
from collections import defaultdict
from datetime import datetime,timedelta,time
from time import perf_counter
from ortools.sat.python import cp_model
from .domain import utc_minute
from .eligibility import incompatible,week_cap,preference_penalty,eligibility,overlap


def indices(problem):
    cover=[[] for _ in problem['slots']]
    by_employee=defaultdict(list)
    lookup={(s.branch,s.start):i for i,s in enumerate(problem['slots'])}
    shift_slots={}
    for i,assignment in enumerate(problem['assignments']):
        by_employee[assignment.employee].append(i)
        shift=assignment.shift
        coverage_key=(shift.branch,shift.work)
        if coverage_key not in shift_slots:
            ids=[]
            for begin,end in shift.work:
                t=begin
                while t<end:
                    s=lookup.get((shift.branch,t))
                    if s is not None and end>=problem['slots'][s].end: ids.append(s)
                    t+=timedelta(minutes=15)
            shift_slots[coverage_key]=ids
        for s in shift_slots[coverage_key]: cover[s].append(i)
    return cover,by_employee


def preflight(problem,cover):
    failures=[]
    for n,slot in enumerate(problem['slots']):
        options=[problem['assignments'][i] for i in cover[n]]
        count=len({a.employee for a in options})
        if count<slot.minimum:
            failures.append(dict(branch=slot.branch,start=slot.start.isoformat(),rule='minimum_staff',required=slot.minimum,available=count))
        for role,required in slot.roles.items():
            possible=len({a.employee for a in options if a.role==role})
            if possible<required: failures.append(dict(branch=slot.branch,start=slot.start.isoformat(),rule=role,required=required,available=possible))
    return failures


def _weekly_constraints(model,x,problem,by_employee):
    if problem['policy'].get('strategy')=='c10_v1':
        from .c10_rules import add_constraints
        return add_constraints(model,x,problem,by_employee)
    deviations=[]; overtime=[]; fairness=[]
    policy=problem['policy']
    for employee_id,employee in problem['employees'].items():
        ids=by_employee.get(employee_id,[])
        total=sum(problem['assignments'][i].shift.minutes*x[i] for i in ids)
        cap=week_cap(employee,policy,problem['start'].date())
        model.Add(total<=cap)
        # Randdienste außerhalb des Lösungsbestands verbrauchen ihr tatsächliches Zeitbudget.
        fixed=sum(a.shift.minutes for a in problem['context'].locked if a.employee==employee_id and problem['start']<=a.shift.start<problem['end'])
        if fixed: model.Add(total+fixed<=cap)
        lower=round(float(employee.attributes.get('flex_untergrenze_stunden',employee.target/60))*60)
        if policy['enforce_contract_minimum'] and employee.home in {s.branch for s in problem['slots']}:
            model.Add(total+fixed>=lower)
        target=min(employee.target,cap)
        deviation=model.NewIntVar(0,10000,f'deviation_{employee_id}')
        model.AddAbsEquality(deviation,total+fixed-target); deviations.append(deviation)
        extra=model.NewIntVar(0,10000,f'extra_{employee_id}')
        model.AddMaxEquality(extra,[total+fixed-employee.target,0]); overtime.append(extra)
        ratio=model.NewIntVar(0,1000,f'ratio_{employee_id}')
        if target>0: model.AddDivisionEquality(ratio,(total+fixed)*100,max(target,1))
        else: model.Add(ratio==0)
        fairness.append(ratio)
        shiftints=[]
        minor=employee.minor(problem['start'].date())
        rest=policy['minor_rest_minutes' if minor else 'adult_rest_minutes']
        for i in ids:
            shift=problem['assignments'][i].shift
            length=max(shift.end_utc+rest-shift.start_utc,policy['minimum_start_gap_minutes'])
            shiftints.append(model.NewOptionalFixedSizeIntervalVar(shift.start_utc,length,x[i],f'rest_{i}'))
            for fixed_shift in problem['context'].locked:
                if fixed_shift.employee==employee_id and incompatible(problem['assignments'][i],fixed_shift,employee,policy): model.Add(x[i]==0)
        model.AddNoOverlap(shiftints)
        # Cross-site transition times require separate confirmed routes.
        if policy['confirmed_mobility']:
            for pos,i in enumerate(ids):
                for j in ids[pos+1:]:
                    if problem['assignments'][i].shift.branch!=problem['assignments'][j].shift.branch and incompatible(problem['assignments'][i],problem['assignments'][j],employee,policy): model.Add(x[i]+x[j]<=1)
        worked=[]; sunday=[]
        for d in range(7):
            begin=problem['start']+timedelta(days=d); end=begin+timedelta(days=1)
            day_ids=[i for i in ids if overlap(problem['assignments'][i].shift.start,problem['assignments'][i].shift.end,begin,end)]
            active=model.NewBoolVar(f'day_{employee_id}_{d}')
            if day_ids: model.AddMaxEquality(active,[x[i] for i in day_ids])
            else: model.Add(active==0)
            worked.append(active)
            if begin.weekday()==6: sunday.append(active)
            minutes=[]
            for i in day_ids:
                amount=sum(max(0,utc_minute(min(b,end))-utc_minute(max(a,begin))) for a,b in problem['assignments'][i].shift.work if overlap(a,b,begin,end))
                minutes.append(amount*x[i])
            model.Add(sum(minutes)<=policy['minor_daily_minutes' if minor else 'adult_daily_minutes'])
        model.Add(sum(worked)<=policy['minor_max_workdays' if minor else 'adult_max_workdays'])
        # Ersatzruhe innerhalb derselben Woche; Jahres-/Vormonatskontext bleibt Prüfvorbehalt.
        if sunday and not minor:
            options=[]
            for d in range(6):
                begin=problem['start']+timedelta(days=d)
                end=begin+timedelta(minutes=policy['sunday_replacement_rest_minutes'])
                free=model.NewBoolVar(f'replacement_{employee_id}_{d}')
                for i in ids:
                    if overlap(problem['assignments'][i].shift.start,problem['assignments'][i].shift.end,begin,end): model.Add(x[i]+free<=1)
                if any(a.employee==employee_id and overlap(a.shift.start,a.shift.end,begin,end) for a in problem['context'].locked): model.Add(free==0)
                options.append(free)
            model.Add(sum(options)>=sunday[0])
    spread=model.NewIntVar(0,1000,'fairness_spread')
    if fairness:
        high=model.NewIntVar(0,1000,'high'); low=model.NewIntVar(0,1000,'low')
        model.AddMaxEquality(high,fairness); model.AddMinEquality(low,fairness); model.Add(spread==high-low)
    else: model.Add(spread==0)
    return deviations,overtime,spread


def solve(problem):
    if problem['policy'].get('allow_partial_plan',False):
        from .partial import solve as solve_partial
        output=solve_partial(problem)
        if problem['policy'].get('strategy')=='c10_v1' and output.get('assignments'):
            from .role_refinement import refine_result
            output=refine_result(problem,output)
        return output
    started=perf_counter(); cover,by_employee=indices(problem)
    impossible=preflight(problem,cover)
    if impossible: return result(problem,[], 'INFEASIBLE',perf_counter()-started,impossible,cover,'cp_sat')
    model=cp_model.CpModel(); assignments=problem['assignments']; p=problem['policy']; w=p['weights']
    x=[model.NewBoolVar(f'assign_{i}') for i in range(len(assignments))]
    short=[]
    for n,slot in enumerate(problem['slots']):
        staffing=sum(x[i] for i in cover[n])
        model.Add(staffing>=slot.minimum)
        for role,required in slot.roles.items(): model.Add(sum(x[i] for i in cover[n] if assignments[i].role==role)>=required)
        gap=model.NewIntVar(0,max(slot.demand,0),f'gap_{n}')
        model.Add(gap>=slot.demand-staffing); short.append(gap)
    deviations,overtime,spread=_weekly_constraints(model,x,problem,by_employee)
    costs=sum(round(a.shift.minutes*problem['employees'][a.employee].wage_cents/60)*x[i] for i,a in enumerate(assignments))
    preferences=sum(preference_penalty(problem['employees'][a.employee],a.shift)*x[i] for i,a in enumerate(assignments))
    switches=sum(x[i] for i,a in enumerate(assignments) if a.shift.branch!=problem['employees'][a.employee].home)
    previous=problem['context'].previous_keys
    changes=sum((1-x[i] if a.key in previous else x[i]) for i,a in enumerate(assignments)) if previous else 0
    secondary=w['contract_deviation']*sum(deviations)+w['overtime']*sum(overtime)+w['fairness']*spread+w['cost']*costs+w['preference']*preferences+w['switch']*switches+w['change']*changes
    model.Minimize(sum(short))
    solver=cp_model.CpSolver(); solver.parameters.max_time_in_seconds=p['solver_seconds']*.6; solver.parameters.num_search_workers=1; solver.parameters.random_seed=p['seed']
    status=solver.Solve(model)
    label=solver.StatusName(status)
    if status not in (cp_model.OPTIMAL,cp_model.FEASIBLE):
        return result(problem,[],label,perf_counter()-started,[dict(rule='combined_hard_constraints',message='Keine zulässige Lösung gefunden' if status==cp_model.INFEASIBLE else 'Zeitlimit ohne zulässigen Plan; Unlösbarkeit nicht bewiesen')],cover,'cp_sat')
    coverage_proven=status==cp_model.OPTIMAL
    best_shortage=sum(solver.Value(v) for v in short)
    initial=solver
    model.Add(sum(short)<=best_shortage)
    for variable in x: model.AddHint(variable,solver.Value(variable))
    model.Minimize(secondary)
    refined=cp_model.CpSolver(); refined.parameters.max_time_in_seconds=max(.01,p['solver_seconds']-(perf_counter()-started)); refined.parameters.num_search_workers=1; refined.parameters.random_seed=p['seed']
    refined_status=refined.Solve(model)
    if refined_status in (cp_model.OPTIMAL,cp_model.FEASIBLE):
        solver=refined; label='OPTIMAL' if coverage_proven and refined_status==cp_model.OPTIMAL else 'FEASIBLE'
    else: solver=initial; label='FEASIBLE'
    chosen=[a for i,a in enumerate(assignments) if solver.Value(x[i])]
    output=result(problem,chosen,label,perf_counter()-started,[],cover,'cp_sat')
    output['objective']=solver.ObjectiveValue(); output['bound']=solver.BestObjectiveBound()
    output['coverage_optimality_proven']=coverage_proven
    output['primary_shortage_staff_quarters']=best_shortage
    return output


def audit(problem,chosen,check_coverage=True):
    """Unabhängige Nachprüfung des ausgegebenen Plans, auch für die Baseline."""
    if problem['policy'].get('strategy')=='c10_v1':
        from .c10_audit import errors as resource_errors,coverage
        errors=resource_errors(problem,chosen,check_contract=check_coverage)
        if check_coverage:
            for row in coverage(problem,chosen):
                if row['minimum_shortage'] or row['role_shortage']: errors.append('uncovered_operational_requirement')
        return errors
    errors=[]; p=problem['policy']; by_employee=defaultdict(list)
    for a in chosen:
        reason=eligibility(problem['employees'][a.employee],a.shift,a.role,p,problem['now'],problem['context'])
        if reason: errors.append(f'{a.key}: {reason}')
        by_employee[a.employee].append(a)
    for employee_id,assignments in by_employee.items():
        employee=problem['employees'][employee_id]
        if sum(a.shift.minutes for a in assignments)>week_cap(employee,p,problem['start'].date()): errors.append(f'{employee_id}: weekly_limit')
        if check_coverage and p['enforce_contract_minimum'] and sum(a.shift.minutes for a in assignments)<float(employee.attributes.get('flex_untergrenze_stunden',employee.target/60))*60: errors.append(f'{employee_id}: contract_minimum')
        for pos,a in enumerate(assignments):
            for b in assignments[pos+1:]:
                if incompatible(a,b,employee,p): errors.append(f'{employee_id}: overlap_or_rest')
            if any(locked.employee==employee_id and incompatible(a,locked,employee,p) for locked in problem['context'].locked): errors.append(f'{employee_id}: locked_conflict')
        days=set()
        for a in assignments:
            day=a.shift.start.date()
            while datetime.combine(day,time())<a.shift.end:
                days.add(day); day+=timedelta(days=1)
        minor=employee.minor(problem['start'].date())
        for day in days:
            begin=datetime.combine(day,time()); finish=begin+timedelta(days=1)
            daily=sum(max(0,utc_minute(min(b,finish))-utc_minute(max(a,begin))) for assignment in assignments for a,b in assignment.shift.work if overlap(a,b,begin,finish))
            if daily>p['minor_daily_minutes' if minor else 'adult_daily_minutes']: errors.append(f'{employee_id}: daily_limit')
        if len(days)>p['minor_max_workdays' if minor else 'adult_max_workdays']: errors.append(f'{employee_id}: max_workdays')
        if any(day.weekday()==6 for day in days) and not minor:
            if not any(all(not overlap(a.shift.start,a.shift.end,problem['start']+timedelta(days=d),problem['start']+timedelta(days=d,minutes=p['sunday_replacement_rest_minutes'])) for a in assignments) for d in range(6)):
                errors.append(f'{employee_id}: sunday_replacement')
    for slot in problem['slots'] if check_coverage else []:
        active=[a for a in chosen if a.shift.branch==slot.branch and a.shift.covers(slot)]
        if len(active)<slot.minimum: errors.append(f'{slot.branch} {slot.start}: minimum_staff')
        for role,count in slot.roles.items():
            if sum(a.role==role for a in active)<count: errors.append(f'{slot.branch} {slot.start}: role_{role}')
    if check_coverage and p['enforce_contract_minimum']:
        for employee in problem['employees'].values():
            if employee.id not in by_employee and employee.home in {s.branch for s in problem['slots']} and float(employee.attributes.get('flex_untergrenze_stunden',0))>0:
                errors.append(f'{employee.id}: contract_minimum')
    return errors


def result(problem,chosen,status,seconds,conflicts,cover,method):
    coverage=[]
    for slot in problem['slots']:
        active=[a for a in chosen if a.shift.branch==slot.branch and a.shift.covers(slot)]
        coverage.append(dict(branch_id=slot.branch,start=slot.start.isoformat(),end=slot.end.isoformat(),required=slot.demand,minimum=slot.minimum,assigned=len(active),shortage=max(0,slot.demand-len(active)),
                             **{f'role_{r}':sum(a.role==r for a in active) for r in slot.roles}))
    demand=sum(r['required'] for r in coverage)
    filled=sum(min(r['required'],r['assigned']) for r in coverage)
    employees=problem['employees']; used=defaultdict(int)
    for a in chosen: used[a.employee]+=a.shift.minutes
    hours=[dict(employee_id=e.id,name=e.attributes['vorname']+' '+e.attributes['nachname'],contract_hours=e.target/60,planned_hours=used[e.id]/60,shortfall_hours=max(0,e.target-used[e.id])/60,overtime_hours=max(0,used[e.id]-e.target)/60) for e in employees.values() if e.home in {s.branch for s in problem['slots']} or e.id in used]
    feasible=status in ('OPTIMAL','FEASIBLE','BASELINE_FEASIBLE')
    errors=audit(problem,chosen) if feasible else []
    if errors: raise RuntimeError(f'Plan-Nachprüfung fehlgeschlagen: {errors[:10]}')
    return dict(status=status,method=method,assignments=chosen,coverage=coverage,employee_hours=hours,conflicts=conflicts,
                metrics=dict(seconds=seconds,coverage_ratio=filled/demand if demand else 1.0,rule_violations=len(errors) if feasible else None,shifts=len(chosen),
                    staff_hours=sum(a.shift.minutes for a in chosen)/60,wage_cost_eur=sum(a.shift.minutes*employees[a.employee].wage_cents/6000 for a in chosen),
                    contract_shortfall_hours=sum(r['shortfall_hours'] for r in hours),overtime_hours=sum(r['overtime_hours'] for r in hours),
                    cross_site_assignments=sum(a.shift.branch!=employees[a.employee].home for a in chosen)),
                legally_released=False,release_blockers=problem['policy']['release_blockers'],rejected_candidates=problem['rejected'])


def baseline(problem):
    """Greedy füllt nur mit gemeinsam nachgeprüften zulässigen Zuweisungen.

    Kein Backtracking: Scheitern beweist keine Unlösbarkeit des CP-Modells.
    """
    if problem['policy'].get('allow_partial_plan',False):
        from .partial import greedy
        return greedy(problem)
    started=perf_counter(); cover,by_employee=indices(problem)
    impossible=preflight(problem,cover)
    if impossible: return result(problem,[],'BASELINE_NO_PLAN',perf_counter()-started,impossible,cover,'greedy')
    chosen=[]; selected=set(); used=defaultdict(int)
    for slot_index,slot in enumerate(problem['slots']):
        for role,count in list(slot.roles.items())+[(None,slot.demand)]:
            while sum((role is None or a.role==role) and a.shift.branch==slot.branch and a.shift.covers(slot) for a in chosen)<count:
                options=[]
                for i in cover[slot_index]:
                    a=problem['assignments'][i]; employee=problem['employees'][a.employee]
                    if (role is not None and a.role!=role) or a.key in selected: continue
                    if used[a.employee]+a.shift.minutes>week_cap(employee,problem['policy'],problem['start'].date()): continue
                    trial=[b for b in chosen if b.employee==a.employee]+[a]
                    if audit(problem,trial,check_coverage=False): continue
                    gain=sum(s.demand>sum(b.shift.branch==s.branch and b.shift.covers(s) for b in chosen) for s in problem['slots'] if s.branch==a.shift.branch and a.shift.covers(s))
                    options.append(((-gain,used[a.employee]/max(employee.target,1),employee.wage_cents,a.key),a))
                if not options:
                    if role is None: break  # Prognoseüberhang darf offen bleiben, Hard-Minima nicht.
                    return result(problem,[],'BASELINE_NO_PLAN',perf_counter()-started,[dict(rule='greedy_dead_end',branch=slot.branch,start=slot.start.isoformat(),role=role)],cover,'greedy')
                a=min(options,key=lambda item:item[0])[1]; chosen.append(a); selected.add(a.key); used[a.employee]+=a.shift.minutes
    errors=audit(problem,chosen)
    if errors: return result(problem,[],'BASELINE_NO_PLAN',perf_counter()-started,[dict(rule='final_audit',errors=errors)],cover,'greedy')
    return result(problem,chosen,'BASELINE_FEASIBLE',perf_counter()-started,[],cover,'greedy')
