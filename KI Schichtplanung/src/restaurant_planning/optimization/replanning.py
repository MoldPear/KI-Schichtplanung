"""Kurzfristige Neuplanung auf einem bestehenden Plan, ohne Quelldatenänderung."""
from collections import defaultdict
from datetime import datetime, timedelta, time, timezone
from time import perf_counter, process_time
from zoneinfo import ZoneInfo

from ortools.sat.python import cp_model

from .domain import PlanningContext, utc_minute
from .eligibility import eligibility, incompatible, overlap, week_cap, merge_intervals, preference_penalty
from .eligibility import preparation_cache
from .replan_audit import (local_time, monday, footprint, workdays, effective_work,
                          coverage, personnel_errors, comparison, audit_replan)


def prepare_replan(problem,original,absences,now,protected_keys=(),boundary=(),boundary_complete=False):
    with preparation_cache():
        return _prepare_replan(problem,original,absences,now,protected_keys,boundary,boundary_complete)


def _prepare_replan(problem,original,absences,now,protected_keys=(),boundary=(),boundary_complete=False):
    """Fresh candidate selection; no mutation of problem, employees or cached plans.

    Absence-overlapping originals are recorded unchanged as commitments, with
    exact non-working illness intervals. This preserves started/promised duties
    and their unaffected portions. They NEVER cover the illness period. Entire
    committed intervals still consume conservative hour/rest budgets.
    """
    moment=local_time(now)
    if not problem['start']<=moment<problem['end']:
        raise ValueError('Meldezeitpunkt muss innerhalb der vorhandenen Planwoche liegen')
    original=list(original); original_by_key={a.key:a for a in original}
    if len(original_by_key)!=len(original): raise ValueError('Originalplan enthält doppelte Dienste')
    protected_keys=set(protected_keys)
    if protected_keys-set(original_by_key): raise ValueError('Unbekannter fest zugesagter Dienst')
    windows={}
    for identifier,intervals in absences.items():
        if identifier not in problem['employees']: raise ValueError('Unbekannte ausgefallene Person')
        parsed=[]
        for begin,end in intervals:
            begin,end=local_time(begin),local_time(end)
            if end<=begin or begin<moment:
                raise ValueError('Ausfallzeitraum muss nach Meldung beginnen und eine positive Dauer haben')
            parsed.append((begin,end))
        if not parsed: raise ValueError('Leerer Ausfallzeitraum')
        windows[identifier]=merge_intervals(parsed)
    if not windows: raise ValueError('Mindestens einen Ausfall angeben')
    if not any(overlap(a,b,problem['start'],problem['end']) for v in windows.values() for a,b in v):
        raise ValueError('Ausfall betrifft die gewählte Woche nicht')
    # Imported candidate space and original rows must match in full, not key only.
    universe={a.key:a for a in problem['assignments']}
    if any(universe.get(a.key)!=a for a in original):
        raise ValueError('Originalplan gehört nicht zum geprüften Kandidatenraum')
    # Incoming commitments can already be visible rows in a freshly computed
    # roster. Keep that one row fixed rather than counting it again as boundary.
    # Explicitly uploaded duplicate rows remain invalid.
    boundary=list(boundary)
    if {a.key for a in boundary}&set(original_by_key):
        raise ValueError('Randdienst doppelt im Originalplan')
    commitments={a.key:a for a in problem['context'].locked}
    for key,a in commitments.items():
        if key in original_by_key:
            if original_by_key[key]!=a:raise ValueError('Fester Randdienst im Originalplan verändert')
        else:boundary.append(a)
    boundary_by_key={a.key:a for a in boundary}
    if len(boundary_by_key)!=len(boundary): raise ValueError('Doppelte Randdienste')
    if set(boundary_by_key)&set(original_by_key): raise ValueError('Randdienst doppelt im Originalplan')
    affected={a.key for a in original if effective_work(a,windows)!=a.shift.work}
    affected_branches={a.shift.branch for a in original if a.key in affected}
    fixed={a.key:a for a in original if a.shift.start<=moment or a.key in commitments or a.key in protected_keys or a.key in affected
           or a.shift.branch not in affected_branches}
    if problem['policy'].get('strategy')=='c10_v1':
        fixed.update({a.key:a for a in original if problem['employees'][a.employee].attributes.get('arbeit_auf_abruf')=='Ja'})
    unavailable={k:list(v) for k,v in problem['context'].unavailable.items()}
    for identifier,intervals in windows.items():
        unavailable[identifier]=merge_intervals(unavailable.get(identifier,[])+intervals)
    new_context=PlanningContext(unavailable=unavailable,previous_keys=set(original_by_key),locked=list(fixed.values())+boundary,
        reserve=list(problem['context'].reserve),leave_credits=dict(problem['context'].leave_credits))
    now_aware=moment.replace(tzinfo=ZoneInfo('Europe/Berlin'))
    candidates={a.key:a for a in original if a.key not in fixed}
    # Re-evaluate eligibility at the incident time: no stale greedy cache or
    # original on-call notice assumption may admit a newly announced shift.
    for a in list(problem['assignments'])+list(problem['context'].reserve):
        if a.key in original_by_key or a.shift.branch not in affected_branches: continue
        if not any(overlap(a.shift.start,a.shift.end,b,e) for intervals in windows.values() for b,e in intervals): continue
        notice=problem['now'] if a.key in {r.key for r in problem['context'].reserve} else now_aware
        if eligibility(problem['employees'][a.employee],a.shift,a.role,problem['policy'],notice,new_context): continue
        if any(b.employee==a.employee and incompatible(a,b,problem['employees'][a.employee],problem['policy'])
               for b in list(fixed.values())+boundary): continue
        candidates[a.key]=a
    state=dict(problem=problem,original=original,original_by_key=original_by_key,
               absences=windows,now=moment,now_aware=now_aware,protected_keys=protected_keys,
               fixed_by_key=fixed,affected_keys=affected,boundary=boundary,boundary_by_key=boundary_by_key,
               boundary_complete=bool(boundary_complete),new_context=new_context,
               candidate_by_key=candidates)
    errors=personnel_errors(state,original)
    if errors:
        raise ValueError('Originalplan / feste Randdienste verletzen Regeln: '+ '; '.join(errors[:8]))
    return state


def _score(state,chosen):
    rows,metrics=comparison(state,chosen)
    additional=sum(r['additional_shortage']+r['additional_minimum_shortage']+r['additional_role_shortage'] for r in rows)
    total=sum(r['shortage']+r['minimum_shortage']+r['role_shortage'] for r in rows)
    p=state['problem']; w=p['policy']['weights']; all_items=list(chosen)+state['boundary']
    soft=0; ratios=[]
    for e in p['employees'].values():
        minutes=sum(n for a in all_items if a.employee==e.id for day,n in footprint(a).items()
                    if monday(day)==p['start'].date())
        target=min(e.target,week_cap(e,p['policy'],p['start'].date()))
        soft+=w['contract_deviation']*abs(minutes-target)+w['overtime']*max(0,minutes-e.target)
        ratios.append(minutes*100//max(1,target))
    soft+=w['fairness']*(max(ratios,default=0)-min(ratios,default=0))
    soft+=sum(w['cost']*round(a.shift.minutes*p['employees'][a.employee].wage_cents/60)+
              w['preference']*preference_penalty(p['employees'][a.employee],a.shift)+
              w['switch']*(a.shift.branch!=p['employees'][a.employee].home) for a in chosen)
    return additional,metrics['changed_assignments'],total,soft


def _output(state,chosen,method,seconds,metadata=None):
    output_started=perf_counter()
    rows,metrics=comparison(state,chosen); complete=bool(rows) and all(r['complete'] for r in rows)
    metrics['seconds']=seconds
    blockers=list(state['problem']['policy']['release_blockers'])
    if not state['boundary_complete']:
        blockers.append('Keine vollständigen bestätigten Vor-/Folgewochen: Randprüfung gilt nur für übergebene Dienste')
    result=dict(method=method,status='COMPLETE' if complete else 'PARTIAL_NOT_RELEASABLE',
                complete=complete,legally_released=False,assignments=chosen,coverage=rows,metrics=metrics,
                conflicts=[r for r in rows if not r['complete']],release_blockers=blockers,
                boundary_context_complete=state['boundary_complete'],synthetic=True,**(metadata or {}))
    checked=audit_replan(state,result)
    if checked['errors']: raise RuntimeError('Unabhängige Neuplanungsprüfung: '+'; '.join(checked['errors'][:10]))
    result['audit']=checked
    result['metrics']['seconds']+=perf_counter()-output_started
    return result


def greedy_replan(state):
    """Keep all commitments, then insert admissible replacements; no swaps/search."""
    started=perf_counter(); chosen=list(state['original']); p=state['problem']
    selected={a.key for a in chosen}; rows=coverage(p,chosen+state['boundary'],state['absences'])
    original_rows=coverage(p,state['original']+state['boundary'])
    def count(row,slot,role):
        return row['assigned'] if role is None else row[f'role_{role}']
    by_slot=[[] for _ in p['slots']]
    for a in state['candidate_by_key'].values():
        if a.key in selected: continue
        for i,s in enumerate(p['slots']):
            if a.shift.branch==s.branch and a.shift.covers(s): by_slot[i].append(a)
    checked_invalid=set()
    for i,slot in enumerate(p['slots']):
        targets=[(role,min(n,original_rows[i][f'role_{role}'])) for role,n in slot.roles.items()]
        targets.append((None,min(max(slot.demand,slot.minimum),original_rows[i]['assigned'])))
        for role,target in targets:
            while count(rows[i],slot,role)<target:
                options=[]
                for a in by_slot[i]:
                    if a.key in selected or a.key in checked_invalid or (role is not None and a.role!=role): continue
                    gain=sum((r['assigned']<min(max(s.demand,s.minimum),before['assigned']))+
                             (a.role in s.roles and r.get(f'role_{a.role}',0)<min(s.roles[a.role],before[f'role_{a.role}']))
                             for s,r,before in zip(p['slots'],rows,original_rows)
                             if a.shift.branch==s.branch and a.shift.covers(s))
                    if gain: options.append((-gain,a.shift.minutes*p['employees'][a.employee].wage_cents,a.key,a))
                picked=None
                for *_,a in sorted(options,key=lambda v:v[:3]):
                    # Other employees cannot be affected by this insertion.
                    sub=dict(state,problem=dict(p,employees={a.employee:p['employees'][a.employee]}),
                             fixed_by_key={k:b for k,b in state['fixed_by_key'].items() if b.employee==a.employee},
                             boundary=[b for b in state['boundary'] if b.employee==a.employee])
                    trial=[b for b in chosen if b.employee==a.employee]+[a]
                    if not personnel_errors(sub,trial,check_contract=False): picked=a; break
                    checked_invalid.add(a.key)  # This additive baseline never frees a budget.
                if picked is None: break
                chosen.append(picked); selected.add(picked.key)
                rows=coverage(p,chosen+state['boundary'],state['absences'])
    return _output(state,chosen,'greedy_repair',perf_counter()-started,
                   dict(solver_status='NOT_USED',search_scope='additions_only'))


def _personnel_constraints(model,x,candidates,state):
    p=state['problem']; policy=p['policy']; fixed=list(state['fixed_by_key'].values())+state['boundary']
    by_employee=defaultdict(list)
    for i,a in enumerate(candidates): by_employee[a.employee].append(i)
    deviations=[]; extras=[]; ratios=[]
    for identifier,e in p['employees'].items():
        ids=by_employee[identifier]; committed=[a for a in fixed if a.employee==identifier]
        daily=defaultdict(list); fixed_minutes=defaultdict(int); days=defaultdict(list); fixed_days=set()
        for a in committed:
            for d,n in footprint(a).items(): fixed_minutes[d]+=n
            fixed_days.update(workdays(a))
        intervals=[]
        for i in ids:
            a=candidates[i]
            for d,n in footprint(a).items(): daily[d].append(n*x[i])
            for d in workdays(a): days[d].append(x[i])
            rest=policy['minor_rest_minutes' if e.minor(a.shift.start.date()) else 'adult_rest_minutes']
            length=max(a.shift.end_utc+rest-a.shift.start_utc,policy['minimum_start_gap_minutes'])
            intervals.append(model.NewOptionalFixedSizeIntervalVar(a.shift.start_utc,length,x[i],f'rest_{i}'))
            if any(incompatible(a,b,e,policy) for b in committed): model.Add(x[i]==0)
        model.AddNoOverlap(intervals)
        if policy['confirmed_mobility']:
            for pos,i in enumerate(ids):
                for j in ids[pos+1:]:
                    if candidates[i].shift.branch!=candidates[j].shift.branch and incompatible(candidates[i],candidates[j],e,policy):
                        model.Add(x[i]+x[j]<=1)
        all_days=set(daily)|set(fixed_minutes)|set(days)|fixed_days
        active={}
        for day in sorted(all_days):
            active[day]=model.NewBoolVar(f'day_{identifier}_{day}')
            if day in fixed_days: model.Add(active[day]==1)
            elif days[day]: model.AddMaxEquality(active[day],days[day])
            else: model.Add(active[day]==0)
            model.Add(sum(daily[day])+fixed_minutes[day]<=policy['minor_daily_minutes' if e.minor(day) else 'adult_daily_minutes'])
        weeks={monday(d) for d in all_days}|{p['start'].date()}
        for week in sorted(weeks):
            ds=[d for d in all_days if monday(d)==week]
            total=sum(v for d in ds for v in daily[d])+sum(fixed_minutes[d] for d in ds)
            cap=week_cap(e,policy,week); model.Add(total<=cap)
            model.Add(sum(active[d] for d in ds)<=policy['minor_max_workdays' if e.minor(week) else 'adult_max_workdays'])
            if week==p['start'].date():
                if policy['enforce_contract_minimum'] and e.home in {s.branch for s in p['slots']}:
                    model.Add(total>=round(float(e.attributes.get('flex_untergrenze_stunden',e.target/60))*60))
                deviation=model.NewIntVar(0,100000,f'dev_{identifier}')
                model.AddAbsEquality(deviation,total-min(e.target,cap)); deviations.append(deviation)
                extra=model.NewIntVar(0,100000,f'extra_{identifier}')
                model.AddMaxEquality(extra,[total-e.target,0]); extras.append(extra)
                ratio=model.NewIntVar(0,10000,f'ratio_{identifier}')
                model.AddDivisionEquality(ratio,total*100,max(1,min(e.target,cap))); ratios.append(ratio)
            sunday=week+timedelta(days=6)
            if sunday in active and not e.minor(week):
                options=[]; begin=datetime.combine(week,time())
                for d in range(6):
                    b=begin+timedelta(days=d); end=b+timedelta(minutes=policy['sunday_replacement_rest_minutes'])
                    free=model.NewBoolVar(f'replacement_{identifier}_{week}_{d}')
                    if any(overlap(a.shift.start,a.shift.end,b,end) for a in committed): model.Add(free==0)
                    for i in ids:
                        if overlap(candidates[i].shift.start,candidates[i].shift.end,b,end): model.Add(x[i]+free<=1)
                    options.append(free)
                model.Add(sum(options)>=active[sunday])
    spread=model.NewIntVar(0,10000,'spread')
    if ratios:
        high=model.NewIntVar(0,10000,'high'); low=model.NewIntVar(0,10000,'low')
        model.AddMaxEquality(high,ratios); model.AddMinEquality(low,ratios); model.Add(spread==high-low)
    else: model.Add(spread==0)
    return deviations,extras,spread


def solve_replan(state,warm=None,*,strategy='stable_v2'):
    """Lexicographic repair: additional gaps, edits, total gaps, existing soft goals.

    No deficit may exceed the immediate outage plan at any individual time/role.
    A timeout keeps the independently valid incumbent and its honest raw status.
    """
    if strategy not in ('legacy_v1','stable_v2'):
        raise ValueError('Unbekannte CP-SAT-Suchstrategie')
    if state['problem']['policy'].get('strategy')=='c10_v1':
        from .c10_replanning import solve_c10_replan
        return solve_c10_replan(state,warm)
    started=perf_counter(); cpu_started=process_time(); p=state['problem']; policy=p['policy']
    warm=warm or greedy_replan(state); chosen=list(warm['assignments'])
    if audit_replan(state,warm)['errors']: raise ValueError('Ungültiger Startplan')
    candidates=sorted(state['candidate_by_key'].values(),key=lambda a:a.key)
    fixed=list(state['fixed_by_key'].values()); model=cp_model.CpModel()
    x=[model.NewBoolVar(f'assign_{i}') for i in range(len(candidates))]
    by_slot=[[] for _ in p['slots']]
    lookup={(s.branch,s.start):i for i,s in enumerate(p['slots'])}
    for i,a in enumerate(candidates):
        for b,e in a.shift.work:
            while b<e:
                pos=lookup.get((a.shift.branch,b))
                if pos is not None and p['slots'][pos].end<=e: by_slot[pos].append(i)
                b+=timedelta(minutes=15)
    old=coverage(p,state['original']+state['boundary'])
    outage=coverage(p,state['original']+state['boundary'],state['absences'])
    fixed_rows=coverage(p,fixed+state['boundary'],state['absences']); additional=[]; deficits=[]
    for s,slot in enumerate(p['slots']):
        staffing=fixed_rows[s]['assigned']+sum(x[i] for i in by_slot[s])
        model.Add(staffing>=min(max(slot.demand,slot.minimum),outage[s]['assigned']))
        for name,target,expression,oldgap in [
            ('demand',slot.demand,staffing,old[s]['shortage']),
            ('minimum',slot.minimum,staffing,old[s]['minimum_shortage']),
            *[(r,n,fixed_rows[s][f'role_{r}']+sum(x[i] for i in by_slot[s] if candidates[i].role==r),
               max(0,n-old[s][f'role_{r}'])) for r,n in slot.roles.items()]]:
            gap=model.NewIntVar(0,target,f'gap_{s}_{name}')
            model.AddMaxEquality(gap,[target-expression,0]); deficits.append(gap)
            extra=model.NewIntVar(0,target,f'additional_{s}_{name}')
            model.AddMaxEquality(extra,[gap-oldgap,0]); additional.append(extra)
            if name not in ('demand','minimum'):
                model.Add(expression>=min(target,outage[s][f'role_{name}']))
    deviations,extras,spread=_personnel_constraints(model,x,candidates,state)
    oldkeys=set(state['original_by_key']); weights=policy['weights']
    changes=sum(1-x[i] if a.key in oldkeys else x[i] for i,a in enumerate(candidates))
    costs=sum(round(a.shift.minutes*p['employees'][a.employee].wage_cents/60)*x[i] for i,a in enumerate(candidates))
    soft=weights['cost']*costs+weights['contract_deviation']*sum(deviations)+weights['overtime']*sum(extras)+weights['fairness']*spread
    soft+=sum((weights['preference']*preference_penalty(p['employees'][a.employee],a.shift)+
               weights['switch']*(a.shift.branch!=p['employees'][a.employee].home))*x[i] for i,a in enumerate(candidates))
    objectives=[sum(additional),changes,sum(deficits),soft]
    if strategy=='stable_v2':
        from .replan_search import search_stable
        return search_stable(state,warm,model,x,candidates,fixed,objectives,started,cpu_started)
    model_build=perf_counter()-started; stages=[]; incumbent={a.key for a in chosen}
    accepted=False
    for stage,objective in enumerate(objectives):
        # Every variable has a full known incumbent. This upper bound protects
        # it even if a later search phase returns UNKNOWN.
        model.ClearHints()
        for i,a in enumerate(candidates): model.AddHint(x[i],int(a.key in incumbent))
        model.Minimize(objective)
        solver=cp_model.CpSolver(); solver.parameters.num_search_workers=1
        solver.parameters.random_seed=policy['seed']
        solver.parameters.cp_model_presolve=False; solver.parameters.linearization_level=0
        solver.parameters.search_branching=cp_model.HINT_SEARCH
        solver.parameters.max_time_in_seconds=policy['solver_seconds']*[.45,.25,.2,.1][stage]
        begin=perf_counter(); cpu=process_time(); utc_start=datetime.now(timezone.utc).isoformat()
        status=solver.Solve(model); response=solver.ResponseProto()
        if status in (cp_model.MODEL_INVALID,cp_model.INFEASIBLE):
            raise RuntimeError(f'CP-SAT meldet {solver.StatusName(status)} trotz geprüftem Startplan: {response.solution_info}')
        record=dict(stage=stage,status=solver.StatusName(status),status_code=int(status),
                    objective_name=['additional_gaps','assignment_changes','all_gaps','existing_soft_goals'][stage],
                    started_at_utc=utc_start,ended_at_utc=datetime.now(timezone.utc).isoformat(),
                    time_limit_seconds=solver.parameters.max_time_in_seconds,seed=policy['seed'],workers=1,
                    elapsed_seconds=perf_counter()-begin,process_cpu_seconds=process_time()-cpu,
                    solver_wall_seconds=response.wall_time,deterministic_time=response.deterministic_time,
                    conflicts=response.num_conflicts,branches=response.num_branches,solution_info=response.solution_info)
        if status in (cp_model.OPTIMAL,cp_model.FEASIBLE):
            trial=fixed+[a for i,a in enumerate(candidates) if solver.Value(x[i])]
            # Model phases may improve earlier objectives, never worsen them.
            if _score(state,trial)<=_score(state,chosen):
                chosen=trial; incumbent={a.key for a in chosen}; accepted=True
            else:
                # The first solve needs an explicit incumbent bound; CP-SAT
                # may return a weaker feasible solution under a short limit.
                record['weaker_solution_discarded']=True
            record.update(objective=solver.ObjectiveValue(),best_bound=solver.BestObjectiveBound())
        else: record.update(objective=None,best_bound=None)
        stages.append(record)
        # Evaluate each objective at the retained full hint, even after UNKNOWN.
        # Auxiliary deficits/deviations are not direct assignment variables, so
        # bounds are derived independently from the retained roster below.
        rows,metrics=comparison(state,chosen)
        if stage==0: bound=sum(r['additional_shortage']+r['additional_minimum_shortage']+r['additional_role_shortage'] for r in rows)
        elif stage==1: bound=metrics['changed_assignments']
        elif stage==2: bound=sum(r['shortage']+r['minimum_shortage']+r['role_shortage'] for r in rows)
        else: bound=None
        if bound is not None: model.Add(objective<=bound)
    return _output(state,chosen,'cp_sat_repair',perf_counter()-started,
        dict(solver_status='FEASIBLE' if accepted else 'WARM_START_ONLY',stage_diagnostics=stages,
             search_strategy='legacy_v1',
             model_build_seconds=model_build,process_cpu_seconds=process_time()-cpu_started,
             primary_optimality_proven=bool(stages and stages[0]['status']=='OPTIMAL'),
             candidates=len(candidates),search_scope='existing_templates_overlapping_outage_plus_originals'))
