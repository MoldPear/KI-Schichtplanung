"""Fresh C10 portfolio and employee-group rebuild, from the validated weekly experiment."""
from collections import defaultdict
from datetime import timedelta
from time import perf_counter
import heapq
import random
import numpy as np
from .c10_audit import errors
from .eligibility import incompatible, preference_penalty, week_cap
from .role_refinement import geometry, refine
from .partial import finish, solve_branch
from .progress import phase
from .eligibility import preparation_cache


def repair_coverage(problem,chosen,*,seconds=120,rounds=2,require_complete=False):
    """Residual CP neighborhoods from this search's own legal incumbent.

    Other employees' coverage is a constant; every selected employee retains
    all resource/contract constraints. No reference roster is accepted here.
    """
    from .c10_audit import coverage
    from .domain import Slot
    import logging
    logger=logging.getLogger(__name__);statistics=[]
    if problem['policy']['confirmed_mobility']:
        return chosen,[dict(status='JOINT_MOBILITY_NEIGHBORHOOD_NOT_DECOMPOSED')]
    def score(items):
        rows=coverage(problem,items)
        return sum(r['shortage'] for r in rows),sum(r['role_shortage']+r['minimum_shortage'] for r in rows)
    best=score(chosen)
    for iteration in range(rounds):
        if best==(0,0):break
        rows=coverage(problem,chosen)
        for branch in sorted(problem['schedule']):
            deficient=[(s,r) for s,r in zip(problem['slots'],rows) if s.branch==branch and (r['shortage'] or r['role_shortage'] or r['minimum_shortage'])]
            if not deficient:continue
            # Index only the affected branch, retaining bounded role alternatives.
            candidates=[a for a in problem['assignments'] if a.shift.branch==branch]
            subbase=dict(problem,assignments=candidates)
            local_layout=Layout(subbase)
            from .c10_contract_start import candidate_pool
            candidates=candidate_pool(subbase,local_layout,chosen,512)
            del local_layout
            eligible=set()
            for a in candidates:
                if any(a.shift.covers(s) and (r['shortage'] or (a.role in s.roles and r['role_'+a.role]<s.roles[a.role])) for s,r in deficient):eligible.add(a.employee)
            def freedom(k):
                e=problem['employees'][k]
                return week_cap(e,problem['policy'],problem['start'].date())-round(float(e.attributes.get('flex_untergrenze_stunden',0))*60)
            ordered=sorted(eligible,key=lambda k:(-freedom(k),k))
            # Rotate on the second pass rather than retrying the same columns.
            if iteration:ordered=ordered[8:]+ordered[:8]
            free=set(ordered[:24 if require_complete else 16])
            if not free:continue
            fixed=[a for a in chosen if a.employee not in free]
            fixed_rows=coverage(problem,fixed)
            slots=[Slot(s.branch,s.start,s.end,max(0,s.minimum-r['assigned']),max(0,s.demand-r['assigned']),
                        {role:max(0,n-r['role_'+role]) for role,n in s.roles.items()})
                   for s,r in zip(problem['slots'],fixed_rows) if s.branch==branch]
            sub=dict(problem,slots=slots,schedule={branch:problem['schedule'][branch]},
                contract_recovery_search=True,
                require_complete_coverage=require_complete,neighborhood_search=require_complete,
                employees={k:problem['employees'][k] for k in free},
                assignments=[a for a in candidates if a.employee in free],
                policy=dict(problem['policy'],solver_seconds=max(5,seconds/len(problem['schedule'])),seed=53))
            items,info=solve_branch(sub,[a for a in chosen if a.employee in free])
            trial=fixed+items;after=score(trial)
            accepted=after<best and not errors(problem,trial,check_contract=True)
            if accepted:chosen=trial;best=after
            statistics.append(dict(branch=branch,iteration=iteration,employees=sorted(free),accepted=accepted,remaining_staff_quarters=best[0],remaining_operational_quarters=best[1],**info))
            logger.info('C10 coverage repair %s round %s: %s, remaining=%s',branch,iteration,info['solver_status'],best)
    return chosen,statistics


class Layout:
    def __init__(self,p):
        self.p=p; self.slots=p['slots']; self.n=len(self.slots)
        lookup={(s.branch,s.start):i for i,s in enumerate(self.slots)}
        groups={}
        for a in p['assignments']: groups.setdefault(geometry(a),[]).append(a)
        self.options=[sorted(v,key=lambda a:a.role) for v in groups.values()]
        self.reps=[v[0] for v in self.options]
        self.key_to_geo={a.key:i for i,v in enumerate(self.options) for a in v}
        self.reverse=[]
        shift_indices={}
        for a in self.reps:
            coverage_key=(a.shift.branch,a.shift.work)
            if coverage_key not in shift_indices:
                ids=[]
                for begin,end in a.shift.work:
                    t=begin
                    while t<end:
                        q=lookup.get((a.shift.branch,t))
                        if q is not None: ids.append(q)
                        t+=timedelta(minutes=15)
                shift_indices[coverage_key]=np.array(ids,dtype=np.int32)
            self.reverse.append(shift_indices[coverage_key])
        self.coverage_keys=[(id(ids),tuple(a.role for a in options)) for ids,options in zip(self.reverse,self.options)]
        coverage_groups={}
        self.coverage_group_ids=[coverage_groups.setdefault(key,len(coverage_groups)) for key in self.coverage_keys]
        self.coverage_group_count=len(coverage_groups)
        self.need=np.array([s.demand for s in self.slots],dtype=np.int32)
        self.roles=sorted(p['policy']['role_requirements'])
        self.role_targets={r:np.array([s.roles.get(r,0) for s in self.slots]) for r in self.roles}
        self.by_employee=defaultdict(list)
        for i,a in enumerate(self.reps): self.by_employee[a.employee].append(i)

    def counts(self,items):
        counts=np.zeros(self.n,dtype=np.int32); roles={r:np.zeros(self.n,dtype=np.int32) for r in self.roles}
        for a in items:
            index=self.key_to_geo.get(a.key)
            ids=self.reverse[index] if index is not None else np.array([i for i,s in enumerate(self.slots) if a.shift.branch==s.branch and a.shift.covers(s)],dtype=np.int32)
            counts[ids]+=1
            if a.role in roles: roles[a.role][ids]+=1
        return counts,roles

    def quality(self,items):
        counts,roles=self.counts(items); p=self.p; used=defaultdict(int)
        from .c10_rules import footprint
        for a in {a.key:a for a in list(items)+list(p['context'].reserve)+list(p['context'].locked)}.values():
            used[a.employee]+=sum(n for d,n in footprint(a).items() if p['start'].date()<=d<p['end'].date())
        w=p['policy']['weights']; soft=0; ratios=[]
        for e in p['employees'].values():
            total=used[e.id]+p['context'].leave_credits.get(e.id,0)
            target=min(e.target,week_cap(e,p['policy'],p['start'].date()))
            soft+=w['contract_deviation']*abs(total-target)+w['overtime']*max(0,total-e.target)
            ratios.append(total*100//max(1,target))
        soft+=w['fairness']*(max(ratios,default=0)-min(ratios,default=0))
        soft+=sum(w['cost']*round(a.shift.minutes*p['employees'][a.employee].wage_cents/60)+
            w['preference']*preference_penalty(p['employees'][a.employee],a.shift)+
            w['switch']*(a.shift.branch!=p['employees'][a.employee].home) for a in items)
        return int(np.maximum(0,self.need-counts).sum()),int(sum(np.maximum(0,self.role_targets[r]-roles[r]).sum() for r in self.roles)),soft


def global_greedy(p,layout,seed,mode='global',fixed=(),free=None):
    with preparation_cache():
        return _global_greedy(p,layout,seed,mode,fixed,free)


def _global_greedy(p,layout,seed,mode='global',fixed=(),free=None):
    """Global absolute marginal gain, generated only from unselected candidates."""
    fixed=list({a.key:a for a in list(p['context'].locked)+list(fixed)}.values())
    rng=random.Random(seed); counts,roles=layout.counts(fixed)
    tie=list(range(len(layout.reps))) if mode=='ordered' else [rng.random() for _ in layout.reps]
    heap=[]; chosen=list(fixed); occupied=defaultdict(list)
    used=defaultdict(int)
    caps={k:week_cap(e,p['policy'],p['start'].date()) for k,e in p['employees'].items()}
    from .c10_rules import footprint
    for a in {a.key:a for a in p['context'].reserve+p['context'].locked+list(fixed)}.values():
        occupied[a.employee].append(a)
        used[a.employee]+=sum(n for d,n in footprint(a).items() if p['start'].date()<=d<p['end'].date())
    for i,n in p['context'].leave_credits.items(): used[i]+=n
    impossible=set(); selected=set(); rejected=0; pops=0
    coverage_scores=[None]*layout.coverage_group_count
    coverage_versions=[-1]*layout.coverage_group_count
    coverage_version=0
    def evaluate(i):
        ids=layout.reverse[i]
        key=layout.coverage_group_ids[i]
        if coverage_versions[key]!=coverage_version:
            quantity=int(np.count_nonzero(counts[ids]<layout.need[ids]))
            role_scores=[int(np.count_nonzero(roles[a.role][ids]<layout.role_targets[a.role][ids])) if a.role in roles else 0
                         for a in layout.options[i]]
            best=max(range(len(role_scores)),key=lambda j:(role_scores[j],-j))
            coverage_scores[key]=(quantity,best,role_scores[best])
            coverage_versions[key]=coverage_version
        quantity,best,role_gain=coverage_scores[key]
        value=quantity*1000+role_gain*10
        if p['policy']['enforce_contract_minimum']:
            e=p['employees'][layout.reps[i].employee]
            remaining=max(0,round(float(e.attributes.get('flex_untergrenze_stunden',0))*60)-used[e.id])
            # A coverage-only greedy can consume all flexible staff before
            # mandatory hours are placed. Respect the hard-account deficit in
            # the heuristic as well; CP still verifies/repairs it independently.
            value+=min(remaining,layout.reps[i].shift.minutes)*100
        if mode=='density': value/=layout.reps[i].shift.minutes
        return value,layout.options[i][best]
    for i in range(len(layout.reps)) if free is None else [j for e in sorted(free) for j in layout.by_employee[e]]:
        value,_=evaluate(i)
        if value: heapq.heappush(heap,(-value,tie[i],i))
    while heap:
        last,_,i=heapq.heappop(heap); pops+=1
        if i in impossible or i in selected: continue
        value,a=evaluate(i)
        if value<=0: continue
        if value < -last-1e-8:
            heapq.heappush(heap,(-value,tie[i],i)); continue
        e=p['employees'][a.employee]
        if used[a.employee]+a.shift.minutes>caps[a.employee] or any(incompatible(a,b,e,p['policy']) for b in occupied[a.employee]):
            impossible.add(i); rejected+=1; continue
        trial=[v for v in chosen if v.employee==a.employee]+[a]
        if errors(p,trial): impossible.add(i); rejected+=1; continue
        chosen.append(a); selected.add(i); occupied[a.employee].append(a); used[a.employee]+=a.shift.minutes
        ids=layout.reverse[i]; counts[ids]+=1
        if a.role in roles: roles[a.role][ids]+=1
        # Marginal coverage is shared only until the next accepted duty. Hour
        # deficits, compatibility and the full resource audit remain individual.
        coverage_version+=1
    assert not errors(p,chosen)
    return chosen,dict(geometries=len(layout.reps),heap_pops=pops,rejected=rejected,mode=mode)


def iterated_greedy(p,layout,initial,budget,seed,group_size=6):
    """Destroy/rebuild small employee groups; all starts originate in this run."""
    rng=random.Random(seed); chosen=list(initial); started=perf_counter(); stats=[]; iteration=0
    branches=sorted(p['schedule'])
    peers={b:sorted(i for i in layout.by_employee if p['employees'][i].home==b) for b in branches}
    while perf_counter()-started<budget:
        branch=branches[iteration%len(branches)]; population=peers[branch]
        free=set(rng.sample(population,min(group_size,len(population))))
        fixed=[a for a in chosen if a.employee not in free]
        before=layout.quality(chosen)
        trial,info=global_greedy(p,layout,seed+iteration+1000,'global',fixed=fixed,free=free)
        score=layout.quality(trial); accepted=score<before and not errors(p,trial,check_contract=True)
        if accepted: chosen=trial
        stats.append(dict(iteration=iteration,free=sorted(free),accepted=accepted,before=before,after=layout.quality(chosen)))
        iteration+=1
    return chosen,stats


def plan_week(problem, *, seed=53, rebuild_seconds=60, cp_seconds=40):
    if problem['policy'].get('strategy') != 'c10_v1':
        raise ValueError('C10-Profil erforderlich')
    started = perf_counter()
    invalid=errors(problem,[],check_contract=False)
    if problem['policy']['enforce_contract_minimum']:
        for k,e in problem['employees'].items():
            lower=round(float(e.attributes.get('flex_untergrenze_stunden',0))*60)
            if lower<0 or lower>week_cap(e,problem['policy'],problem['start'].date()):
                invalid.append(k+': contract_minimum_outside_cap')
    if invalid: raise ValueError('Invalid C10 fixed inputs: '+repr(invalid[:12]))
    # Locked incoming duties are input commitments, not a reference roster.
    keys={a.key for a in problem['assignments']}
    incoming=[a for a in problem['context'].locked if a.key not in keys]
    del keys
    if incoming: problem=dict(problem,assignments=problem['assignments']+incoming)
    from .c10_contract_start import complete_time_grid
    problem,time_grid=complete_time_grid(problem)
    full_problem=problem
    with phase('Schichtmöglichkeiten aufbereiten und Startpläne erstellen',.25):
        layout = Layout(problem)
        starts = [global_greedy(problem, layout, seed+i)[0] for i in range(3)]
        initial, _ = refine(problem, min(starts,key=layout.quality), 3)
    start_diagnostics=[dict(time_grid_completion=time_grid)]; restricted=False; legal_start=True
    if errors(problem,initial,check_contract=True):
        from .c10_contract_start import repair_start,candidate_pool
        for limit in (256,1024):
            with phase(f'Vertragsstunden im Startplan prüfen und reparieren ({limit} Kandidaten)',.3):
                repaired,info=repair_start(problem,layout,initial,seconds=max(2,min(8,cp_seconds/4)),limit=limit)
            start_diagnostics.append(info)
            if repaired is not None:
                initial=repaired; break
        else:
            # A failed bounded seed repair is not invalid input and must not
            # prevent the weekly CP model from attempting a cold search.
            legal_start=False
        # Avoid millions of optional intervals in one CP model. The restricted
        # pool includes the run's legal incumbent and all its role alternatives.
        problem=dict(problem,assignments=candidate_pool(problem,layout,initial,512))
        layout=Layout(problem); restricted=True
    if not restricted and problem['policy']['enforce_contract_minimum'] and len(problem['assignments'])>100000:
        from .c10_contract_start import candidate_pool
        problem=dict(problem,assignments=candidate_pool(problem,layout,initial,512))
        layout=Layout(problem);restricted=True
    if legal_start:
        baseline = finish(problem,initial,'c10_fresh_portfolio',perf_counter()-started)
        with phase('Schichtzuordnungen schrittweise verbessern',.35):
            chosen,_ = iterated_greedy(problem,layout,initial,rebuild_seconds,seed)
            chosen,_ = refine(problem,chosen,3)
    else:
        baseline=dict(status='NO_VALID_START',complete=False,assignments=[],coverage=[],metrics={})
        chosen=[]
    branches = sorted(problem['schedule'])
    groups = [branches] if problem['policy']['confirmed_mobility'] else [[b] for b in branches]
    duties = []
    for group_index,group in enumerate(groups):
        sub = dict(problem,slots=[s for s in problem['slots'] if s.branch in group],
                   schedule={b:problem['schedule'][b] for b in group},
                   employees={i:e for i,e in problem['employees'].items() if e.home in group},
                   assignments=[a for a in problem['assignments'] if a.shift.branch in group],
                   policy=dict(problem['policy'],solver_seconds=cp_seconds/len(groups),seed=seed))
        with phase('Wochenplan optimieren: '+', '.join(group),.45+.2*group_index/len(groups)):
            items,stat = solve_branch(sub,[a for a in chosen if a.shift.branch in group])
        duties.extend(items)
        start_diagnostics.append(dict(branches=group,**stat))
    if errors(problem,duties,check_contract=True):
        result=dict(status='NO_VALID_PLAN',complete=False,assignments=[],coverage=[],employee_hours=[],conflicts=[],metrics={},release_blockers=problem['policy']['release_blockers'],start_diagnostics=start_diagnostics,restricted_candidate_search=restricted)
        return result,baseline
    with phase('Rollenbesetzung prüfen und verbessern',.65):
        duties,roles = refine(problem,duties,3)
    residual=[]
    if restricted:
        with phase('Besetzungslücken mit zusätzlichen Suchläufen schließen',.7):
            duties,residual=repair_coverage(problem,duties,seconds=cp_seconds)
            duties,completion=repair_coverage(problem,duties,seconds=cp_seconds*2,rounds=1,require_complete=True)
        residual.extend(completion)
        from .c10_contract_start import additive_completion,verify_cp_witness
        with phase('Gesamten Kandidatenraum auf weitere zulässige Dienste prüfen',.75):
            duties,additions=additive_completion(full_problem,duties);residual.append(additions)
        from .c10_local_moves import targeted_completion
        with phase('Verbleibende Lücken durch Dienständerungen bearbeiten',.8):
            duties,moves=targeted_completion(full_problem,duties,seconds=cp_seconds)
        residual.append(dict(duty_move_completion=moves))
        known={a.key for a in full_problem['assignments']}
        extension=[a for a in duties if a.key not in known]
        if extension:full_problem=dict(full_problem,assignments=full_problem['assignments']+extension)
        del known
        duties,post_roles=refine(full_problem,duties,3)
        roles['after_coverage_repair']=post_roles
        from .c10_audit import coverage
        if all(r['shortage']==r['role_shortage']==r['minimum_shortage']==0 for r in coverage(full_problem,duties)):
            witness=verify_cp_witness(full_problem,duties)
            if witness['status'] not in ('OPTIMAL','FEASIBLE'):
                raise RuntimeError('C10 completion not confirmed by CP-SAT: '+witness['status'])
            residual.append(dict(final_cp_witness=witness))
    with phase('Ergebnis unabhängig prüfen und auswerten'):
        result = finish(full_problem,duties,'c10_fresh_cp_sat',perf_counter()-started,dict(role_refinement=roles,start_diagnostics=start_diagnostics,coverage_repair=residual,restricted_candidate_search=restricted))
    return result,baseline
