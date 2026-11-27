"""C10 sickness repair: additions, then at most two bounded duty changes."""
from collections import defaultdict
from time import perf_counter
from ortools.sat.python import cp_model
from .c10_rules import add_constraints
from .c10_audit import coverage as independent_coverage, verify_rows
from .replan_audit import effective_work,coverage,personnel_errors
from .progress import phase


def _phase(state,warm,seconds,*,bounded=False):
    from .replanning import _output
    p=state['problem']; old=state['original']; oldkeys={a.key for a in old}
    protected=set(state['fixed_by_key'])
    from datetime import timedelta
    movable=[a for a in old if a.key not in protected and
             any(a.shift.start-timedelta(hours=2)<b and s<a.shift.end+timedelta(hours=2) for intervals in state['absences'].values() for s,b in intervals)]
    movable=sorted(movable,key=lambda a:(abs((a.shift.start-state['now']).total_seconds()),a.key))[:8] if bounded else []
    movable_keys={a.key for a in movable}; fixed=[a for a in old if a.key not in movable_keys]
    fixedkeys={a.key for a in fixed}; candidates=[]
    for a in state['candidate_by_key'].values():
        if a.key in fixedkeys: continue
        if a.key in oldkeys:
            if a.key in movable_keys: candidates.append(a)
            continue
        # New assignments overlapping a movable original duty are limited to its
        # calendar day and +/-120 minutes at each endpoint and in net duration.
        overlaps=[b for b in movable if a.employee==b.employee and a.shift.start<b.shift.end and b.shift.start<a.shift.end]
        if overlaps and not all(a.shift.start.date()==b.shift.start.date() and
            abs((a.shift.start-b.shift.start).total_seconds())<=7200 and
            abs((a.shift.end-b.shift.end).total_seconds())<=7200 and
            abs(a.shift.minutes-b.shift.minutes)<=120 and
            (len(a.shift.breaks)!=len(b.shift.breaks) or all(abs((c-e).total_seconds())<=7200 and abs((d-f).total_seconds())<=7200
                for (c,d),(e,f) in zip(a.shift.breaks,b.shift.breaks))) for b in overlaps): continue
        candidates.append(a)
    candidates=list({a.key:a for a in candidates+list(warm['assignments']) if a.key not in fixedkeys}.values())
    model=cp_model.CpModel(); x=[model.NewBoolVar(f'c10_repair_{i}') for i in range(len(candidates))]
    by=defaultdict(list)
    for i,a in enumerate(candidates): by[a.employee].append(i)
    sub=dict(p,assignments=candidates)
    add_constraints(model,x,sub,by,fixed=fixed+list(state['boundary']))
    removed=[1-x[i] for i,a in enumerate(candidates) if a.key in movable_keys]
    if removed: model.Add(sum(removed)<=2)
    before=coverage(p,old+state['boundary']); floor=warm['coverage']
    fixed_rows=coverage(p,fixed+state['boundary'],state['absences'])
    refs=[set() for _ in p['slots']]
    lookup={(s.branch,s.start):i for i,s in enumerate(p['slots'])}
    for i,a in enumerate(candidates):
        for begin,end in effective_work(a,state['absences']):
            t=begin
            while t<end:
                n=lookup.get((a.shift.branch,t))
                if n is not None: refs[n].add(i)
                t+=timedelta(minutes=15)
    extra=[]; total=[]
    for n,s in enumerate(p['slots']):
        counts=dict(staff=fixed_rows[n]['assigned']+sum(x[i] for i in refs[n]))
        counts.update({r:fixed_rows[n][f'role_{r}']+sum(x[i] for i in refs[n] if candidates[i].role==r) for r in s.roles})
        for kind,target,field in [('staff',s.demand,'shortage'),('staff',s.minimum,'minimum_shortage')]+[(r,v,None) for r,v in s.roles.items()]:
            oldgap=before[n][field] if field else max(0,target-before[n][f'role_{kind}'])
            floorgap=floor[n][field] if field else max(0,target-floor[n][f'role_{kind}'])
            model.Add(counts[kind]>=target-floorgap)
            gap=model.NewIntVar(0,target,f'g_{len(total)}'); model.AddMaxEquality(gap,[0,target-counts[kind]]); total.append(gap)
            additional=model.NewIntVar(0,target,f'a_{len(extra)}'); model.AddMaxEquality(additional,[0,gap-oldgap]); extra.append(additional)
    change=sum(removed)+sum(x[i] for i,a in enumerate(candidates) if a.key not in oldkeys)
    wage=sum(round(a.shift.minutes*p['employees'][a.employee].wage_cents/60)*x[i] for i,a in enumerate(candidates))
    warmkeys={a.key for a in warm['assignments']}
    for i,a in enumerate(candidates): model.AddHint(x[i],int(a.key in warmkeys))
    chosen=list(warm['assignments']); stages=[]; started=perf_counter()
    from .replanning import _score
    from .replan_audit import comparison
    for stage,objective in enumerate([sum(extra),change,sum(total),wage]):
        model.Minimize(objective); solver=cp_model.CpSolver()
        solver.parameters.max_time_in_seconds=max(.01,seconds*[.5,.2,.15,.15][stage])
        solver.parameters.random_seed=p['policy']['seed']; solver.parameters.num_search_workers=1
        status=solver.Solve(model); good=status in (cp_model.OPTIMAL,cp_model.FEASIBLE)
        stages.append(dict(stage=stage,status=solver.StatusName(status),seconds=solver.WallTime()))
        if not good: break
        trial=fixed+[a for i,a in enumerate(candidates) if solver.Value(x[i])]
        if personnel_errors(state,trial): raise RuntimeError('C10 repair model disagrees with independent personnel audit')
        if _score(state,trial)<=_score(state,chosen): chosen=trial
        checked,metrics=comparison(state,chosen)
        if stage==0: bound=sum(r['additional_shortage']+r['additional_minimum_shortage']+r['additional_role_shortage'] for r in checked)
        elif stage==1: bound=metrics['changed_assignments']
        elif stage==2: bound=sum(r['shortage']+r['minimum_shortage']+r['role_shortage'] for r in checked)
        else: bound=None
        stages[-1].update(objective_value=solver.Value(objective), retained_bound=bound)
        if bound is not None: model.Add(objective<=bound)
        model.ClearHints(); keys={a.key for a in chosen}
        for i,a in enumerate(candidates): model.AddHint(x[i],int(a.key in keys))
    output=_output(state,chosen,'cp_sat_repair',perf_counter()-started,dict(
        solver_status=stages[-1]['status'] if stages else 'NOT_RUN',stage_diagnostics=stages,
        search_scope='bounded_two_duties' if bounded else 'additions_only',global_weekly_optimality_proven=False))
    covered=list({a.key:a for a in list(chosen)+list(state['boundary'])}.values())
    mismatch=verify_rows(p,covered,output['coverage'],state['absences'])
    if mismatch: raise RuntimeError('C10 independent repair coverage: '+str(mismatch[:8]))
    activated={a.key for a in chosen}&{a.key for a in p['context'].reserve}
    output['metrics']['activated_reserve_hours']=sum(a.shift.minutes for a in p['context'].reserve if a.key in activated)/60
    output['metrics']['remaining_reserve_hours']=sum(a.shift.minutes for a in p['context'].reserve if a.key not in activated)/60
    return output


def solve_c10_replan(state,warm=None):
    from .replanning import greedy_replan
    warm=warm or greedy_replan(state)
    if personnel_errors(state,warm['assignments']): raise ValueError('Ungültiger C10-Reparaturstart')
    seconds=state['problem']['policy'].get('repair_seconds',15)
    with phase('Ersatzsuche: zusätzliche Dienste und gehaltene Reserve prüfen',.5):
        additions=_phase(state,warm,seconds,bounded=False)
    with phase('Ersatzsuche: bis zu zwei bestehende Dienste anpassen',.75):
        bounded=_phase(state,additions,seconds,bounded=True)
    bounded['additions_only_metrics']=additions['metrics']
    bounded['additions_only_stage_diagnostics']=additions['stage_diagnostics']
    return bounded
