"""Fresh legal employee-week columns, combined by a small coverage master.

Adapted from the tested personnel experiment; all 199 contracts stay active.
Patterns originate only in this invocation's candidates and legal incumbent.
"""
from collections import defaultdict
from datetime import timedelta
import hashlib
import logging
import os
import random
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

from ortools.sat.python import cp_model
from .c10_audit import coverage,errors
from .c10_rules import add_constraints,hint_week
from .domain import Assignment,Shift
from .eligibility import eligibility,incompatible
from .eligibility import preparation_cache
from .progress import phase
from .role_refinement import geometry
from .scenario_completion import boundary_candidates


def pricing_parallelism():
    # Each independent pricing solve retains its original four CP workers and
    # time budget. Queue every employee, but avoid 4 x 4 native workers on a
    # machine with fewer than 16 logical CPUs.
    cpus=getattr(os,'process_cpu_count',os.cpu_count)() or 1
    return min(4,max(1,cpus//4))


def prepare_employee(problem,identifier,seed,candidates):
    with preparation_cache():
        return _prepare_employee(problem,identifier,seed,candidates)


def _prepare_employee(problem,identifier,seed,candidates):
    employee=problem['employees'][identifier]
    q=dict(problem,employees={identifier:employee})
    fixed=[a for a in problem['context'].locked if a.employee==identifier]
    fixed_geometry={geometry(a) for a in fixed}
    preferred={geometry(a):a for a in seed}
    groups={}
    for a in candidates:
        if geometry(a) not in fixed_geometry:groups.setdefault(geometry(a),preferred.get(geometry(a),a))
    q['assignments']=list(groups.values())
    for a in boundary_candidates(q):groups.setdefault(geometry(a),a)
    buckets=defaultdict(list)
    for a in groups.values():buckets[a.shift.start.weekday(),a.shift.minutes].append(a)
    rng=random.Random(int(hashlib.sha256(identifier.encode()).hexdigest()[:8],16))
    selected={geometry(a):a for a in seed if geometry(a) not in fixed_geometry}
    for values in buckets.values():
        values.sort(key=lambda a:(a.shift.start,a.shift.end,a.shift.breaks))
        for a in [values[0],values[-1]]+rng.sample(values,min(6,len(values))): selected[geometry(a)]=a
    # The documented complete experiment uses interior quarter-hour starts,
    # including after voluntary windows were extended. Availability edges alone
    # do not supply those legal columns on a half-hour base grid.
    from .problem import is_open
    from .week_context import boundary_conflict
    booked=[a for a in problem['context'].locked+problem['context'].reserve if a.employee==identifier]
    for a in list(selected.values()):
        for minute in (-15,15):
            delta=timedelta(minutes=minute);start=a.shift.start+delta;end=a.shift.end+delta
            if start<problem['start'] or end>problem['end']:continue
            if not all(is_open(start+timedelta(minutes=m),employee.home,problem['schedule']) for m in range(0,int((end-start).total_seconds()/60),15)):continue
            shift=Shift(f'{employee.home}|pattern_quarter|{start.isoformat()}|{end.isoformat()}|{a.shift.breaks}',
                        employee.home,start,end,tuple((lo+delta,hi+delta) for lo,hi in a.shift.breaks))
            candidate=Assignment(identifier,shift,a.role)
            if eligibility(employee,shift,a.role,problem['policy'],problem['now'],problem['context']) or boundary_conflict(problem,candidate):continue
            if any(incompatible(candidate,b,employee,problem['policy']) for b in booked):continue
            selected.setdefault(geometry(candidate),candidate)
    candidates=list(selected.values());q['assignments']=candidates
    if errors(q,seed,check_contract=True):raise ValueError('Ungültiger frischer Wochenstart für '+identifier)
    model=cp_model.CpModel();x=[model.NewBoolVar(f'week_{i}') for i in range(len(candidates))]
    add_constraints(model,x,q,{identifier:list(range(len(candidates)))})
    lookup={(s.branch,s.start):j for j,s in enumerate(problem['slots'])}
    positions=[]
    role_options=[]
    for a in candidates:
        ids=[]
        for lo,hi in a.shift.work:
            t=lo
            while t<hi:
                j=lookup.get((a.shift.branch,t))
                if j is not None and a.shift.covers(problem['slots'][j]):ids.append(j)
                t+=timedelta(minutes=15)
        positions.append(ids)
        role_options.append([r for r,n in problem['policy']['role_requirements'].items() if n>0 and not eligibility(employee,a.shift,r,problem['policy'],problem['now'],problem['context'])])
    return dict(q=q,model=model,x=x,candidates=candidates,positions=positions,role_options=role_options,fixed=fixed,
                last=list(seed),patterns=[list(seed)],seen={tuple(sorted(geometry(a) for a in seed))},selected=0)


def price_employee(data,weights,seed,seconds,duals=None,workers=4):
    with preparation_cache():
        return _price_employee(data,weights,seed,seconds,duals,workers)


def _price_employee(data,weights,seed,seconds,duals=None,workers=4):
    if not data['candidates']:return False
    rng=random.Random(seed);model=data['model'];x=data['x']
    if duals and any(v for values in duals.values() for v in values):
        coeff=[round(sum(duals['staff'][j]+(duals['union'][j] if roles else 0)+sum(duals[r][j] for r in roles)+weights[j]*.0001 for j in ids)*100000)+rng.randrange(50)
               for ids,roles in zip(data['positions'],data['role_options'])]
    else:coeff=[sum(weights[j] for j in ids)*100+rng.randrange(50) for ids in data['positions']]
    model.Maximize(sum(c*v for c,v in zip(coeff,x)))
    complete_hint=hint_week(model,x,data['q'],data['last'])
    solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=seconds
    solver.parameters.num_search_workers=workers;solver.parameters.random_seed=seed
    solver.parameters.cp_model_presolve=False;solver.parameters.cp_model_probing_level=0
    solver.parameters.symmetry_level=0
    status=solver.Solve(model)
    data['last_pricing']=dict(status=solver.StatusName(status),seconds=solver.WallTime(),
                              complete_hint=complete_hint,candidates=len(x),workers=workers)
    if status not in (cp_model.FEASIBLE,cp_model.OPTIMAL):return False
    chosen=[a for i,a in enumerate(data['candidates']) if solver.Value(x[i])]+data['fixed']
    chosen=list({a.key:a for a in chosen}.values())
    if errors(data['q'],chosen,check_contract=True):raise RuntimeError('Ungültiges berechnetes Wochenmuster')
    data['last']=chosen;key=tuple(sorted(geometry(a) for a in chosen))
    if key in data['seen']:return False
    data['seen'].add(key);data['patterns'].append(chosen)
    return True


def master_cp(problem,library,branch,warm,seconds,forbidden=()):
    # Only week choices belong in the master. Role coloring is a separate small
    # exact CP after selection; per-slot role bounds include distinct people.
    from dataclasses import replace
    from .role_refinement import refine
    model=cp_model.CpModel();pattern_vars={};refs=defaultdict(list)
    role_refs=defaultdict(list);union_refs=defaultdict(list);hints={};eligibility_cache={}
    lookup={(s.branch,s.start):j for j,s in enumerate(problem['slots'])}
    required={r for r,n in problem['policy']['role_requirements'].items() if n>0}
    costs=[]
    for k,data in library.items():
        ys=[]
        for n,items in enumerate(data['patterns']):
            y=model.NewBoolVar(f'pattern_{k}_{n}');ys.append(y);pattern_vars[k,n]=y
            hints[y.Index()]=int(n==data['selected']);model.AddHint(y,hints[y.Index()])
            costs.append(sum(a.shift.minutes for a in items)*y)
            staff=set();union=set();roles=defaultdict(set)
            for a in items:
                g=geometry(a)
                if g not in eligibility_cache:
                    eligibility_cache[g]=[r for r in required if not eligibility(problem['employees'][k],a.shift,r,problem['policy'],problem['now'],problem['context'])]
                for lo,hi in a.shift.work:
                    t=lo
                    while t<hi:
                        j=lookup.get((branch,t))
                        if j is not None and a.shift.covers(problem['slots'][j]):
                            staff.add(j)
                            if eligibility_cache[g]:union.add(j)
                            for r in eligibility_cache[g]:roles[r].add(j)
                        t+=timedelta(minutes=15)
            for j in staff:refs[j].append(y)
            for j in union:union_refs[j].append(y)
            for r,ids in roles.items():
                for j in ids:role_refs[j,r].append(y)
        model.AddExactlyOne(ys)  # Every original and supplementary contract is retained.
    for selection in forbidden:
        model.Add(sum(pattern_vars[k,n] for k,n in selection.items())<=len(selection)-1)
    gaps=[]
    for j,s in enumerate(problem['slots']):
        if s.branch!=branch:continue
        demands=[(max(s.demand,s.minimum),refs[j],'staff'),
                 (sum(s.roles.values()),union_refs[j],'qualified_union')]
        demands += [(n,role_refs[j,r],r) for r,n in s.roles.items()]
        for target,values,label in demands:
            gap=model.NewIntVar(0,target,f'gap_{j}_{label}');model.Add(gap>=target-sum(values));gaps.append(gap)
            model.AddHint(gap,max(0,target-sum(hints[v.Index()] for v in values)))
    model.Minimize(sum(gaps))
    solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=seconds
    solver.parameters.num_search_workers=4;solver.parameters.random_seed=53
    status=solver.Solve(model);good=status in (cp_model.FEASIBLE,cp_model.OPTIMAL)
    chosen=list(warm)
    selection={}
    if good:
        chosen=[]
        for (k,n),var in pattern_vars.items():
            if solver.Value(var):library[k]['selected']=n;selection[k]=n;chosen.extend(library[k]['patterns'][n])
        options=[]
        for a in chosen:
            for r in {a.role}|required:
                if not eligibility(problem['employees'][a.employee],a.shift,r,problem['policy'],problem['now'],problem['context']):options.append(replace(a,role=r))
        chosen,_=refine(dict(problem,assignments=options),chosen,seconds=3)
    actual=[r for r in coverage(problem,chosen) if r['branch_id']==branch]
    return chosen,dict(branch=branch,status=solver.StatusName(status),seconds=solver.WallTime(),
                       patterns=sum(len(d['patterns']) for d in library.values()),duties=len(chosen),
                       gap_quarters=sum(r['shortage']+r['minimum_shortage']+r['role_shortage'] for r in actual),
                       relaxed_gap_quarters=sum(solver.Value(g) for g in gaps) if good else None,
                       _selection=selection,
                       all_contracts_retained=True,global_optimality_proven=False)


def complete_by_patterns(problem,chosen,*,cycles=8,price_seconds=.5,master_seconds=20):
    from .pattern_master import select_weeks
    if problem['policy']['confirmed_mobility']:return chosen,[]
    started=perf_counter();statistics=[];by_employee=defaultdict(list)
    known={a.key for a in problem['assignments']}
    for a in problem['assignments']:by_employee[a.employee].append(a)
    def score(items):
        rows=coverage(problem,items)
        return sum(r['shortage'] for r in rows),sum(r['role_shortage']+r['minimum_shortage'] for r in rows)
    best=score(chosen)
    for branch in sorted(problem['schedule']):
        rows=coverage(problem,chosen)
        if not any(r['branch_id']==branch and (r['shortage'] or r['minimum_shortage'] or r['role_shortage']) for r in rows):continue
        people={k:e for k,e in problem['employees'].items() if e.home==branch}
        with phase(f'Wochenmuster für {branch} vorbereiten'):
            library={k:prepare_employee(problem,k,[a for a in chosen if a.employee==k],by_employee[k]) for k in people}
        forbidden=[];duals=None
        logging.getLogger(__name__).info('Fresh pattern library %s: %s people',branch,len(library))
        for cycle in range(cycles):
            previous_columns=sum(len(data['patterns']) for data in library.values())
            rows=coverage(problem,chosen)
            weights=[1+200*r['shortage']+300*r['role_shortage']+200*r['minimum_shortage'] for r in rows]
            def price(data):
                for n in range(2):price_employee(data,weights,53+cycle*7+n,price_seconds,duals)
            with phase(f'Wochenmuster für {branch}: Suchlauf {cycle+1}/{cycles}'):
                with ThreadPoolExecutor(max_workers=pricing_parallelism()) as executor:
                    list(executor.map(price,library.values()))
                local,info=select_weeks(problem,library,branch,[a for a in chosen if a.shift.branch==branch],master_seconds,forbidden)
            duals=info.pop('_pricing_duals',None)
            info['new_patterns_generated']=sum(len(data['patterns']) for data in library.values())-previous_columns
            selection=info.pop('_selection',{})
            local_rows=[r for r in coverage(problem,local) if r['branch_id']==branch]
            if selection and not any(r['shortage'] or r['minimum_shortage'] for r in local_rows) and any(r['role_shortage'] for r in local_rows):
                forbidden.append(selection)
            trial=[a for a in chosen if a.shift.branch!=branch]+local;quality=score(trial)
            accepted=quality<best and not errors(problem,trial,check_contract=True)
            if accepted:chosen=trial;best=quality
            statistics.append(dict(cycle=cycle,accepted=accepted,total_seconds=perf_counter()-started,
                                   pricing_parallel_workers=pricing_parallelism(),pricing_tasks=len(library),
                                   pricing_solver_workers=4,**info))
            logging.getLogger(__name__).info('Fresh pattern master %s cycle %s: %s, gaps=%s, added=%s',branch,cycle,info['status'],best,info['new_patterns_generated'])
            if info.get('gap_quarters')==0:break
        # Retain only columns generated in this run, so another bounded pass can
        # build on its own learned geometry rather than restarting the sample.
        for data in library.values():
            for items in data['patterns']:
                for a in items:
                    if a.key not in known:problem['assignments'].append(a);known.add(a.key)
        del library
    return chosen,statistics
