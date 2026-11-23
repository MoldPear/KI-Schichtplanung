"""Isolated fresh-search laboratory. No reference plan is a search input.

prepare: build a fresh, unselected native candidate universe once.
run: start a new heuristic and/or CP run, with an audited immutable universe.
Outputs use exclusive creation. Production source/settings remain unchanged.
"""
from pathlib import Path
from collections import defaultdict,Counter
from copy import deepcopy
from dataclasses import replace
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from time import perf_counter
import argparse
import hashlib
import heapq
import json
import pickle
import sys
import random
import math

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
from ortools.sat.python import cp_model
from restaurant_planning.optimization.domain import load_policy,Slot
from restaurant_planning.optimization.c10_rules import profile,add_constraints,hint_week,footprint
from restaurant_planning.optimization.c10_audit import errors,coverage,verify_rows
from restaurant_planning.optimization.partial import finish,greedy,solve_branch
from restaurant_planning.optimization.eligibility import incompatible,week_cap,preference_penalty
from restaurant_planning.optimization.role_refinement import refine,geometry
from restaurant_planning.optimization.service import prepare,plan_rows


def write(path,value):
    with path.open('x',encoding='utf8') as f: json.dump(value,f,ensure_ascii=False,indent=2,default=str)

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()

def no_reference(event,args):
    if event=='open' and isinstance(args[0],(str,bytes)):
        path=str(args[0]).replace('\\','/').lower()
        if any(s in path for s in ['/cp_hybrid','/cp_quantity','/confirmed_plan.json','/fresh_plan.json',
                                    '/stored_c10_','/new_c10_']):
            raise RuntimeError('Reference-plan access forbidden during fresh experiment: '+path)

def prepare_cache():
    sys.addaudithook(no_reference)
    policy=profile(load_policy()); policy.update(neighborhood_seconds=0)
    database=ROOT/'experiments/controlled_20261119/integration_20261121/run_final_30s/c10_test.sqlite'
    p=prepare('2026-11-16',['F01','F02','F03','F04'],policy=policy,
        now=datetime(2026,11,11,12,tzinfo=ZoneInfo('Europe/Berlin')),database=database)
    assert len(p['employees'])==173 and 'validated_incumbent' not in p and '_partial_baseline' not in p
    assert not p['context'].previous_keys and not p['context'].locked
    assert sum(a.shift.minutes for a in p['context'].reserve)==57*60
    with (HERE/'fresh_inputs.pkl').open('xb') as f: pickle.dump(p,f,protocol=5)
    manifest=invariants(p)
    write(HERE/'fresh_inputs_manifest.json',manifest)
    print(json.dumps(manifest),flush=True)

def invariants(p):
    return dict(employees=len(p['employees']),ids_hash=digest(sorted(p['employees'])),
        people_hash=digest({i:dict(attributes=e.attributes,details=e.details) for i,e in p['employees'].items()}),
        candidate_count=len(p['assignments']),candidate_hash=digest([a.key for a in p['assignments']]),
        demand_hash=digest([(s.branch,s.start,s.end,s.minimum,s.demand,s.roles) for s in p['slots']]),
        rule_hash=digest({k:v for k,v in p['policy'].items() if k not in {'seed','solver_seconds','neighborhood_seconds','role_refinement_seconds'}}),
        reserve_hash=digest([a.key for a in p['context'].reserve]),
        reserve_hours=sum(a.shift.minutes for a in p['context'].reserve)/60,
        leave_hash=digest(p['context'].leave_credits),forecast=p['data_fingerprint'])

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
        for a in self.reps:
            ids=[]
            for begin,end in a.shift.work:
                t=begin
                while t<end:
                    q=lookup.get((a.shift.branch,t))
                    if q is not None: ids.append(q)
                    t+=timedelta(minutes=15)
            self.reverse.append(np.array(ids,dtype=np.int32))
        self.need=np.array([s.demand for s in self.slots],dtype=np.int32)
        self.roles=sorted(p['policy']['role_requirements'])
        self.role_targets={r:np.array([s.roles.get(r,0) for s in self.slots]) for r in self.roles}
        self.by_employee=defaultdict(list)
        for i,a in enumerate(self.reps): self.by_employee[a.employee].append(i)

    def counts(self,items):
        counts=np.zeros(self.n,dtype=np.int32); roles={r:np.zeros(self.n,dtype=np.int32) for r in self.roles}
        for a in items:
            ids=self.reverse[self.key_to_geo[a.key]]; counts[ids]+=1
            if a.role in roles: roles[a.role][ids]+=1
        return counts,roles

    def quality(self,items):
        counts,roles=self.counts(items); p=self.p; used=defaultdict(int)
        for a in list(items)+list(p['context'].reserve)+list(p['context'].locked): used[a.employee]+=a.shift.minutes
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
    """Global absolute marginal gain, generated only from unselected candidates."""
    rng=random.Random(seed); counts,roles=layout.counts(fixed)
    tie=list(range(len(layout.reps))) if mode=='ordered' else [rng.random() for _ in layout.reps]
    heap=[]; chosen=list(fixed); occupied=defaultdict(list)
    used=defaultdict(int)
    for a in p['context'].reserve+p['context'].locked+list(fixed):
        occupied[a.employee].append(a); used[a.employee]+=a.shift.minutes
    for i,n in p['context'].leave_credits.items(): used[i]+=n
    impossible=set(); selected=set(); rejected=0; pops=0
    def evaluate(i):
        ids=layout.reverse[i]
        quantity=int(np.count_nonzero(counts[ids]<layout.need[ids]))
        role_scores=[int(np.count_nonzero(roles[a.role][ids]<layout.role_targets[a.role][ids])) if a.role in roles else 0
                     for a in layout.options[i]]
        best=max(range(len(role_scores)),key=lambda j:(role_scores[j],-j))
        value=quantity*1000+role_scores[best]*10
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
        if used[a.employee]+a.shift.minutes>week_cap(e,p['policy'],p['start'].date()) or any(incompatible(a,b,e,p['policy']) for b in occupied[a.employee]):
            impossible.add(i); rejected+=1; continue
        trial=[v for v in chosen if v.employee==a.employee]+[a]
        if errors(p,trial): impossible.add(i); rejected+=1; continue
        chosen.append(a); selected.add(i); occupied[a.employee].append(a); used[a.employee]+=a.shift.minutes
        ids=layout.reverse[i]; counts[ids]+=1
        if a.role in roles: roles[a.role][ids]+=1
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
        score=layout.quality(trial); accepted=score<before
        if accepted: chosen=trial
        stats.append(dict(iteration=iteration,free=sorted(free),accepted=accepted,before=before,after=layout.quality(chosen)))
        iteration+=1
        if iteration%10==0 or (accepted and before[0]-score[0]>=20):
            print(json.dumps(dict(event='iterated_greedy',iteration=iteration,seconds=round(perf_counter()-started,2),quality=layout.quality(chosen)[:2])),flush=True)
    return chosen,stats


def role_step(p,items,seconds=3):
    result,info=refine(p,items,seconds)
    return result,info


def cp_geometry(p,layout,warm,free,seconds,seed,parameters='lp',primary_only=False):
    """Exact geometry projection for quantity search; relabel with native safe CP.

    All feasible geometries and their original role options remain in the common
    universe. Only role symmetry is removed from this quantity subproblem.
    Other employees remain fixed. No personnel rule is removed or weakened.
    """
    started=perf_counter(); fixed=[a for a in warm if a.employee not in free]
    ids=[i for e in sorted(free) for i in layout.by_employee[e]]
    candidates=[layout.reps[i] for i in ids]
    sub=dict(p,assignments=candidates,employees={i:p['employees'][i] for i in sorted(free)})
    model=cp_model.CpModel(); x=[model.NewBoolVar(f'g{i}') for i in range(len(ids))]
    by=defaultdict(list)
    for i,a in enumerate(candidates): by[a.employee].append(i)
    add_constraints(model,x,sub,by)
    fixed_counts,_=layout.counts(fixed); cover=[[] for _ in p['slots']]
    sub['slots']=[Slot(s.branch,s.start,s.end,max(0,s.minimum-int(fixed_counts[i])),
        max(0,s.demand-int(fixed_counts[i])),s.roles) for i,s in enumerate(p['slots'])]
    for j,i in enumerate(ids):
        for slot in layout.reverse[i]: cover[slot].append(j)
    gaps=[]
    for i,s in enumerate(p['slots']):
        if not cover[i]: continue
        gap=model.NewIntVar(0,s.demand,f'short_{i}')
        model.AddMaxEquality(gap,[s.demand-int(fixed_counts[i])-sum(x[j] for j in cover[i]),0]); gaps.append(gap)
    variable_slots=[i for i,v in enumerate(cover) if v]
    warm_counts,_=layout.counts(warm)
    warm_gap=sum(max(0,p['slots'][i].demand-int(warm_counts[i])) for i in variable_slots)
    model.Add(sum(gaps)<=warm_gap); model.Minimize(sum(gaps))
    selected_geo={layout.key_to_geo[a.key] for a in warm}
    complete_hint=hint_week(model,x,sub,[a for j,a in enumerate(candidates) if ids[j] in selected_geo])
    solver=cp_model.CpSolver(); solver.parameters.max_time_in_seconds=seconds
    solver.parameters.num_search_workers=1; solver.parameters.random_seed=seed
    solver.parameters.cp_model_presolve=parameters!='hint'
    solver.parameters.linearization_level=2 if parameters=='lp' else 1 if parameters=='default' else 0
    solver.parameters.search_branching=cp_model.AUTOMATIC_SEARCH if parameters!='hint' else cp_model.HINT_SEARCH
    solver.parameters.hint_conflict_limit=1000000
    build=perf_counter()-started; status=solver.Solve(model)
    accepted=False; chosen=list(warm)
    if status in (cp_model.FEASIBLE,cp_model.OPTIMAL):
        old_roles={layout.key_to_geo[a.key]:a for a in warm}
        trial=fixed+[old_roles.get(ids[j],a) for j,a in enumerate(candidates) if solver.Value(x[j])]
        # Quantity must improve before accepting a potentially different role
        # allocation. Equal-quantity role/cost regressions keep the incumbent.
        if layout.quality(trial)<=layout.quality(chosen):
            assert not errors(p,trial)
            chosen=trial; accepted=True
    return chosen,dict(status=solver.StatusName(status),solver_seconds=solver.WallTime(),
        build_seconds=build,elapsed_seconds=perf_counter()-started,accepted=accepted,
        geometries=len(candidates),free=sorted(free),objective=solver.ObjectiveValue() if status in (cp_model.FEASIBLE,cp_model.OPTIMAL) else None,
        bound=solver.BestObjectiveBound(),branches=solver.NumBranches(),parameters=parameters,
        complete_hint=complete_hint,global_optimality_proven=False)


def lns(p,layout,initial,budget,seed,parameters='lp',group_size=6,scheme='balanced',chunk=5):
    rng=random.Random(seed); chosen=list(initial); stats=[]; solver_spent=0; iteration=0
    population=sorted(layout.by_employee)
    while solver_spent<budget-.01:
        counts,_=layout.counts(chosen); gap=np.maximum(0,layout.need-counts)
        # Alternate randomized exploration and neighborhoods touching current gaps.
        potential={i:max((int(gap[layout.reverse[j]].sum()) for j in layout.by_employee[i]),default=0) for i in population}
        ranked=sorted(population,key=lambda i:(-potential[i],rng.random()))
        if scheme=='balanced':
            branches=sorted(p['schedule']); branch=branches[iteration%len(branches)]
            peers=[i for i in ranked if p['employees'][i].home==branch]
            local=iteration//len(branches); groups=max(1,math.ceil(len(peers)/group_size))
            start=((local%groups)*group_size+(local//groups)*max(1,group_size//2))%len(peers)
            free=set(rng.sample(peers,min(group_size,len(peers)))) if local%3==2 else {
                peers[(start+j)%len(peers)] for j in range(min(group_size,len(peers)))}
        elif iteration%3==0: free=set(rng.sample(population,min(group_size,len(population))))
        else:
            branch=p['employees'][ranked[iteration%min(8,len(ranked))]] .home
            peers=[i for i in ranked if p['employees'][i].home==branch]
            # Shift the targeted window so the same employees are not freed forever.
            start=(iteration//3*group_size)%max(1,len(peers))
            free={peers[(start+j)%len(peers)] for j in range(min(group_size,len(peers)))}
        limit=min(chunk,budget-solver_spent)
        before=layout.quality(chosen)
        trial,info=cp_geometry(p,layout,chosen,free,limit,seed+iteration,parameters)
        if layout.quality(trial)<=before: chosen=trial
        solver_spent+=max(info['solver_seconds'],.01)
        info.update(iteration=iteration,before=list(before[:2]),after=list(layout.quality(chosen)[:2]))
        stats.append(info); iteration+=1
        print(json.dumps(dict(event='lns',iteration=iteration,solver_spent=round(solver_spent,2),quality=layout.quality(chosen)[:2])),flush=True)
        if iteration>=100: break
    return chosen,stats


def run(args):
    script_hash=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    sys.addaudithook(no_reference)
    with (HERE/'fresh_inputs.pkl').open('rb') as f: p=pickle.load(f)
    assert 'validated_incumbent' not in p and '_partial_baseline' not in p
    manifest=json.loads((HERE/'fresh_inputs_manifest.json').read_text(encoding='utf8'))
    assert invariants(p)==manifest
    p['policy']['seed']=args.seed
    out=HERE/'runs'/args.name; out.mkdir(parents=True,exist_ok=False)
    layout=Layout(p); started=perf_counter()
    if args.heuristic=='chronological':
        initial=greedy(p)['assignments']; hinfo={'mode':'chronological_native'}
    elif args.heuristic=='portfolio':
        attempts=[]; initial=[]; hinfo={}
        for offset in range(3):
            trial,detail=global_greedy(p,layout,args.seed+offset,'global')
            attempts.append(dict(seed=args.seed+offset,quality=layout.quality(trial),plan_hash=digest([a.key for a in trial])))
            if not initial or layout.quality(trial)<layout.quality(initial): initial=trial
        hinfo=dict(mode='three_fresh_greedy_starts',attempts=attempts)
    else: initial,hinfo=global_greedy(p,layout,args.seed,args.heuristic)
    heuristic_seconds=perf_counter()-started
    initial,ri=role_step(p,initial,args.role_seconds)
    init_result=finish(p,initial,'fresh_heuristic',heuristic_seconds)
    write(out/'heuristic.json',dict(metrics=init_result['metrics'],details=hinfo,roles=ri,plan=plan_rows(p,init_result)))
    print(json.dumps(dict(event='heuristic',name=args.name,coverage=init_result['metrics']['coverage_ratio'],seconds=round(heuristic_seconds,2))),flush=True)
    chosen=initial; stats=[]; prepared_metrics=None; heuristic_repair_statistics=[]
    if args.search=='igs_native':
        chosen,heuristic_repair_statistics=iterated_greedy(p,layout,initial,args.heuristic_budget,args.seed,args.group_size)
        chosen,prepared_roles=role_step(p,chosen,args.role_seconds)
        prepared=finish(p,chosen,'fresh_iterated_heuristic',perf_counter()-started)
        prepared_metrics=prepared['metrics']
        write(out/'fresh_cp_start.json',dict(metrics=prepared_metrics,plan=plan_rows(p,prepared),roles=prepared_roles))
        print(json.dumps(dict(event='fresh_cp_start',name=args.name,coverage=prepared_metrics['coverage_ratio'])),flush=True)
    if args.search in {'native','igs_native'}:
        warm=list(chosen)
        for branch in sorted(p['schedule']):
            sub=dict(p,slots=[s for s in p['slots'] if s.branch==branch],
                assignments=[a for a in p['assignments'] if a.shift.branch==branch],
                employees={i:e for i,e in p['employees'].items() if e.home==branch},
                schedule={branch:p['schedule'][branch]},policy=dict(p['policy'],solver_seconds=args.budget/4))
            items,info=solve_branch(sub,[a for a in warm if a.shift.branch==branch])
            chosen=[a for a in chosen if a.shift.branch!=branch]+items
            stats.append(dict(branch=branch,**info))
            print('Native CP',branch,info['solver_status'],flush=True)
    elif args.search=='geometry':
        for branch in sorted(p['schedule']):
            free={i for i,e in p['employees'].items() if e.home==branch}
            chosen,info=cp_geometry(p,layout,chosen,free,args.budget/4,args.seed,args.parameters)
            stats.append(dict(branch=branch,**info))
            print('Geometry CP',branch,info['status'],flush=True)
    elif args.search=='lns':
        chosen,stats=lns(p,layout,initial,args.budget,args.seed,args.parameters,args.group_size,args.group_scheme,args.chunk_seconds)
    elif args.search=='igs':
        chosen,stats=iterated_greedy(p,layout,initial,args.budget,args.seed,args.group_size)
    chosen,roles=role_step(p,chosen,args.role_seconds)
    result=finish(p,chosen,'isolated_'+args.search,perf_counter()-started)
    assert not errors(p,chosen) and not verify_rows(p,chosen,result['coverage'])
    cash=sum(max(0,s.roles.get('KASSE',0)-r.get('role_KASSE',0)) for s,r in zip(p['slots'],result['coverage']))/4
    kitchen=sum(max(0,s.roles.get('KUECHE',0)-r.get('role_KUECHE',0)) for s,r in zip(p['slots'],result['coverage']))/4
    payload=dict(name=args.name,seed=args.seed,heuristic=args.heuristic,search=args.search,parameters=args.parameters,
        requested_solver_seconds=args.budget,workers=1,heuristic_seconds=heuristic_seconds,
        group_size=args.group_size,group_scheme=args.group_scheme,chunk_seconds=args.chunk_seconds,
        heuristic_budget=args.heuristic_budget,cp_start_metrics=prepared_metrics,
        heuristic_repair_statistics=heuristic_repair_statistics,
        elapsed_seconds=perf_counter()-started,metrics=dict(result['metrics'],cash_gap_hours=cash,kitchen_gap_hours=kitchen,
            reserve_hours=manifest['reserve_hours']),initial_metrics=init_result['metrics'],roles=roles,search_statistics=stats,
        plan=plan_rows(p,result),invariants=manifest,reference_plan_read=False,
        initial_plan_hash=digest([a.key for a in initial]),final_plan_hash=digest([a.key for a in chosen]),
        protocol_revision='v4_fresh_bootstrap',script_sha256=script_hash,
        warnings=['Partial scenario, not a deployment release','Single verified week only','No global optimum or 90 percent guarantee'])
    write(out/'result.json',payload)
    print(json.dumps(dict(event='finished',name=args.name,coverage=payload['metrics']['coverage_ratio'],cash=cash,kitchen=kitchen,
                         gap=payload['metrics']['uncovered_staff_hours'],seconds=payload['elapsed_seconds'])),flush=True)


def main():
    ap=argparse.ArgumentParser(); sub=ap.add_subparsers(dest='mode',required=True)
    sub.add_parser('prepare')
    r=sub.add_parser('run'); r.add_argument('--name',required=True);r.add_argument('--seed',type=int,default=11)
    r.add_argument('--heuristic',choices=['chronological','global','ordered','density','portfolio'],default='global')
    r.add_argument('--search',choices=['none','native','geometry','lns','igs','igs_native'],default='none')
    r.add_argument('--parameters',choices=['lp','auto','hint','default'],default='lp')
    r.add_argument('--budget',type=float,default=60);r.add_argument('--group-size',type=int,default=6)
    r.add_argument('--group-scheme',choices=['balanced','legacy'],default='balanced')
    r.add_argument('--chunk-seconds',type=float,default=5)
    r.add_argument('--heuristic-budget',type=float,default=30)
    r.add_argument('--role-seconds',type=float,default=3)
    args=ap.parse_args()
    if args.mode=='prepare': prepare_cache()
    else: run(args)

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8');main()
