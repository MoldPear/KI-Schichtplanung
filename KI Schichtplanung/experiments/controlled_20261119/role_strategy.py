"""Additional experiment strategy; engine.py and its legacy search stay intact."""
from collections import defaultdict
from dataclasses import replace
from time import perf_counter
import math
import engine as en
from ortools.sat.python import cp_model
from rules import POLICY, replacement_starts
from scenario import cap

SEVEN = [
    ('M0056','2026-11-19T15:30:00','KUECHE'),
    ('M0108','2026-11-18T18:00:00','KUECHE'),
    ('M0096','2026-11-17T15:30:00','KASSE'),
    ('M0140','2026-11-19T07:00:00','KUECHE'),
    ('M0145','2026-11-18T08:00:00','KUECHE'),
    ('M0140','2026-11-21T19:00:00','KASSE'),
    ('M0105','2026-11-21T07:00:00','KUECHE')]


def from_row(r):
    return en.Duty(r['employee_id'],r['branch_id'],r['role'],en.minute(r['start']),en.minute(r['end']),
                   tuple((en.minute(a),en.minute(b)) for a,b in r['breaks']))


def seven_relabels(plan,people):
    lookup={(i,en.minute(s)):r for i,s,r in SEVEN};found=set();out=[]
    for d in plan:
        pair=(d.employee,d.start)
        if pair in lookup:
            role=lookup[pair];assert role in en.qualified(people[d.employee])
            out.append(replace(d,role=role));found.add(pair)
        else:out.append(d)
    assert found==set(lookup),'Historical diagnosis does not match source plan'
    return out


def quality(rows,plan,people,absent=None,original=None):
    cov=en.coverage(rows,plan,absent);roles=sum(r['role_gap'] for r in cov)
    minimum=sum(r['minimum_gap'] for r in cov);staff=sum(r['shortage'] for r in cov)
    cost=sum(round(d.net*float(people[d.employee]['attributes']['bruttostundenlohn_eur'])) for d in plan)
    if original is None:return roles,minimum,staff,cost
    orig=en.coverage(rows,original)
    roles=sum(sum(max(0,max(0,1-b[r])-max(0,1-a[r])) for r in ['KASSE','KUECHE']) for a,b in zip(orig,cov))
    minimum=sum(max(0,b['minimum_gap']-a['minimum_gap']) for a,b in zip(orig,cov))
    staff=sum(max(0,b['shortage']-a['shortage']) for a,b in zip(orig,cov))
    changes=len({d.key for d in plan}^{d.key for d in original})
    return roles,minimum,staff,changes,cost


def solve(rows,cands,fixed,people,credits,guards,warm,seconds,*,groups=None,
          absent=None,original=None,floors=None,movable=(),max_changed=2):
    """Four lexicographic phases. OPTIMAL is local to this exact model only.

    groups fixes one role per unchanged duty and needs no new temporal model.
    Other calls reproduce the legacy personal constraints with the same POLICY.
    Repair floors prevent every quarter-hour/role gap from worsening.
    """
    begun=perf_counter();model=cp_model.CpModel();x=[model.NewBoolVar(f'x{j}') for j in range(len(cands))]
    by=defaultdict(list);cover=defaultdict(list);guardkeys={d.key for d in guards}
    for j,d in enumerate(cands):
        if d.key not in guardkeys:by[d.employee].append(j)
        for q in d.slots:cover[d.branch,q,'staff'].append(j);cover[d.branch,q,d.role].append(j)
    person_hints={};fixedby=defaultdict(list)
    for d in fixed+guards:fixedby[d.employee].append(d)
    if groups is not None:
        for ids in groups:model.AddExactlyOne(x[j] for j in ids)
    else:
        branches={b for b,q,n in rows}
        for i,p in people.items():
            if p['attributes']['stammfiliale_id'] not in branches:continue
            ids=by[i];ff=fixedby[i]
            model.Add(sum(cands[j].net*x[j] for j in ids)+sum(d.net for d in ff)+credits[i]<=cap(p))
            rests=[];working=[]
            for j in ids:
                d=cands[j];rests.append(model.NewOptionalFixedSizeIntervalVar(d.start,d.end-d.start+POLICY['rest'],x[j],f'r{j}'))
                working.append(model.NewOptionalFixedSizeIntervalVar(d.start,d.end-d.start,x[j],f'w{j}'))
            for k,d in enumerate(ff):
                rests.append(model.NewFixedSizeIntervalVar(d.start,d.end-d.start+POLICY['rest'],f'fr{i}_{k}'))
                working.append(model.NewFixedSizeIntervalVar(d.start,d.end-d.start,f'fw{i}_{k}'))
            model.AddNoOverlap(rests)
            if p.get('_start_gap',0):
                intervals=[model.NewOptionalFixedSizeIntervalVar(cands[j].start,p['_start_gap'],x[j],f's{j}') for j in ids]
                intervals += [model.NewFixedSizeIntervalVar(d.start,p['_start_gap'],f'fs{i}_{k}') for k,d in enumerate(ff)]
                model.AddNoOverlap(intervals)
            active=[]
            for day in range(7):
                yy=model.NewBoolVar(f'day{i}_{day}');terms=[x[j] for j in ids if day in cands[j].days]
                if any(day in d.days for d in ff):model.Add(yy==1)
                elif terms:model.AddMaxEquality(yy,terms)
                else:model.Add(yy==0)
                active.append(yy)
                model.Add(sum(cands[j].daily.get(day,0)*x[j] for j in ids)+sum(d.daily.get(day,0) for d in ff)<=POLICY['daily'])
            model.Add(sum(active)<=POLICY['max_days'])
            allowed=[s for s in replacement_starts() if all(not en.overlaps(s,s+POLICY['replacement'],a,b) for a,b in p['_absence'])]
            if not allowed:model.Add(active[6]==0);allowed=[0]
            rs=model.NewIntVarFromDomain(cp_model.Domain.FromValues(allowed),f'rs{i}')
            re=model.NewIntVar(POLICY['replacement'],en.END,f're{i}')
            rr=model.NewOptionalIntervalVar(rs,POLICY['replacement'],re,active[6],f'rr{i}')
            model.AddNoOverlap(working+[rr]);person_hints[i]=(active,rs,re,allowed)
    index={d.key:j for j,d in enumerate(cands)}
    if movable:
        assert all(d.key in index for d in movable)
        model.Add(sum(1-x[index[d.key]] for d in movable)<=max_changed)
    fixedcov={(r['branch'],r['slot']):r for r in en.coverage(rows,fixed,absent)}
    origcov={(r['branch'],r['slot']):r for r in en.coverage(rows,original)} if original is not None else None
    floorcov={(r['branch'],r['slot']):r for r in floors or []}
    refs=[];objectives=defaultdict(list)
    for b,q,n in rows:
        f=fixedcov[b,q]
        for role,target,name,field in [('KASSE',1,'roles','KASSE'),('KUECHE',1,'roles','KUECHE'),('staff',2,'minimum','assigned'),('staff',n,'staff','assigned')]:
            filled=f[field]+sum(x[j] for j in cover[b,q,role])
            var=model.NewIntVar(0,target,f'{name}{b}_{q}_{role}');model.AddMaxEquality(var,[target-filled,0])
            refs.append((var,b,q,field,target,False))
            if (b,q) in floorcov:model.Add(var<=max(0,target-floorcov[b,q][field]))
            if origcov is not None:
                old=max(0,target-origcov[b,q][field]);a=model.NewIntVar(0,target,f'add{name}{b}_{q}_{role}')
                model.AddMaxEquality(a,[var-old,0]);objectives[name].append(a)
                refs.append((a,b,q,field,target,True))
            else:objectives[name].append(var)
    oldkeys={d.key for d in original or []}
    edits=sum(1-x[j] if d.key in oldkeys else x[j] for j,d in enumerate(cands))
    cost=sum(round(d.net*float(people[d.employee]['attributes']['bruttostundenlohn_eur']))*x[j] for j,d in enumerate(cands))
    phases=[(name,sum(objectives[name])) for name in ['roles','minimum','staff']]
    phases.append(('changes' if original is not None else 'wage',edits if original is not None else cost))
    def hint(plan):
        model.ClearHints();keys={d.key for d in plan}
        for j,d in enumerate(cands):model.AddHint(x[j],int(d.key in keys))
        duties=defaultdict(dict)
        for d in plan+guards:duties[d.employee][d.key]=d
        for i,(active,rs,re,allowed) in person_hints.items():
            dd=list(duties[i].values());days=set().union(*(d.days for d in dd)) if dd else set()
            for day,yy in enumerate(active):model.AddHint(yy,int(day in days))
            start=next((s for s in allowed if all(not en.overlaps(s,s+POLICY['replacement'],d.start,d.end) for d in dd)),allowed[0])
            model.AddHint(rs,start);model.AddHint(re,start+POLICY['replacement'])
        cc={(r['branch'],r['slot']):r for r in en.coverage(rows,plan,absent)}
        for var,b,q,field,target,add in refs:
            v=max(0,target-cc[b,q][field])
            if add:v=max(0,v-max(0,target-origcov[b,q][field]))
            model.AddHint(var,v)
        proto=model.Proto();hinted=set(proto.solution_hint.vars)
        for j,v in enumerate(proto.variables):
            if j not in hinted and len(v.domain)==2 and v.domain[0]==v.domain[1]:model.AddHint(model.GetIntVarFromProtoIndex(j),v.domain[0])
        assert len(model.Proto().solution_hint.vars)==len(model.Proto().variables)
    # A warm-start bound protects the actual priority, not the old quantity goal.
    model.Add(phases[0][1]<=quality(rows,warm,people,absent,original)[0]);hint(warm)
    stages=[];selected=list(warm);last_good=None;used=0
    for j,(name,obj) in enumerate(phases):
        remaining=seconds-used
        if remaining<=0:break
        budget=max(.01,remaining*[.50,.40,.60,1][j]);model.Minimize(obj)
        solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=budget
        solver.parameters.num_search_workers=1;solver.parameters.random_seed=42
        solver.parameters.cp_model_presolve=len(cands)<10000;solver.parameters.hint_conflict_limit=1000000
        status=solver.Solve(model);used+=solver.WallTime();good=status in (cp_model.FEASIBLE,cp_model.OPTIMAL)
        stages.append(dict(stage=name,status=solver.StatusName(status),seconds=solver.WallTime(),
            objective=solver.ObjectiveValue() if good else None,bound=solver.BestObjectiveBound()))
        if not good:break
        trial=fixed+[d for j,d in enumerate(cands) if solver.Value(x[j])]
        if quality(rows,trial,people,absent,original)<=quality(rows,selected,people,absent,original):selected=trial
        # Even a rejected incumbent can tighten the solved objective only when the
        # retained plan satisfies it; otherwise keep the retained quality's bound.
        retained={(r['branch'],r['slot']):r for r in en.coverage(rows,selected,absent)}
        if name in ['roles','minimum','staff']:
            pos=['roles','minimum','staff'].index(name);value=quality(rows,selected,people,absent,original)[pos]
        elif name=='changes':value=len({d.key for d in selected}^oldkeys)
        else:value=sum(round(d.net*float(people[d.employee]['attributes']['bruttostundenlohn_eur'])) for d in selected if d.key not in {v.key for v in fixed})
        model.Add(obj<=value);hint(selected);last_good=solver.StatusName(status)
    all_proven=len(stages)==4 and all(s['status']=='OPTIMAL' for s in stages)
    return selected,dict(status='OPTIMAL' if all_proven else ('FEASIBLE' if last_good else 'FALLBACK'),
        stages=stages,last_search_status=stages[-1]['status'] if stages else 'NOT_RUN',
        seconds=perf_counter()-begun,solver_seconds=used,candidates=len(cands),
        local_lexicographic_optimality_proven=all_proven,global_optimality_proven=False)


def relabel(rows,plan,people,credits,guards,protected,seconds=3):
    fixed=[];cands=[];groups=[];locked={d.key for d in protected}
    for d in plan:
        if d.key in locked:fixed.append(d);continue
        options=[d.role]+[r for r in ['KASSE','KUECHE'] if r in en.qualified(people[d.employee]) and r!=d.role]
        ids=[]
        for role in options:ids.append(len(cands));cands.append(replace(d,role=role))
        groups.append(ids)
    out,info=solve(rows,cands,fixed,people,credits,guards,plan,seconds,groups=groups)
    info['scope']='Roles only: all duty geometry, hours and reserve unchanged'
    return out,info


def optimize(branch,rows,cands,fixed,people,credits,guards,warm,seconds=60):
    begun=perf_counter();attempts=[];selected=list(warm);certified=False
    def accept(trial,info,scope):
        nonlocal selected,certified
        good=info['status'] in ['FEASIBLE','OPTIMAL']
        take=good and quality(rows,trial,people)<=quality(rows,selected,people)
        if take:selected=trial;certified=True
        attempts.append(dict(info,scope=scope,accepted=take))
    trial,info=relabel(rows,selected,people,credits,guards,fixed,min(3,seconds*.1));accept(trial,info,'initial_roles_only')
    trial,info=solve(rows,cands,fixed,people,credits,guards,selected,min(5,max(.1,seconds*.1)))
    accept(trial,info,'full_candidate_model')
    pool=defaultdict(list)
    for d in cands:pool[d.employee].append(d)
    employees=sorted(pool);anchors={d.key for d in fixed};iteration=0
    while employees and perf_counter()-begun<seconds-4:
        cc={r['slot']:r for r in en.coverage(rows,selected)}
        def potential(i):
            return max((sum((10000*int(d.role in ['KASSE','KUECHE'] and cc[q][d.role]==0)+100*cc[q]['minimum_gap']+int(cc[q]['shortage']>0)) for q in d.slots if q in cc) for d in pool[i]),default=0)
        ranked=sorted(employees,key=lambda i:(-potential(i),i));groups=max(1,math.ceil(len(ranked)/4))
        start=((iteration%groups)*4+(iteration//groups)*2)%len(ranked)
        free={ranked[(start+j)%len(ranked)] for j in range(min(4,len(ranked)))}
        ff=[d for d in selected if d.employee not in free or d.key in anchors]
        cand=[d for i in sorted(free) for d in pool[i] if d.key not in anchors]
        budget=min(5,max(.05,seconds-(perf_counter()-begun)-3))
        trial,info=solve(rows,cand,ff,people,credits,guards,selected,budget)
        info['free_employees']=sorted(free);accept(trial,info,'employee_neighborhood');iteration+=1
    remaining=seconds-(perf_counter()-begun)
    if remaining>.1:
        trial,info=relabel(rows,selected,people,credits,guards,fixed,min(3,remaining));accept(trial,info,'final_roles_only')
    return selected,dict(status='FEASIBLE' if certified else 'FALLBACK',seconds=perf_counter()-begun,
        solver_seconds=sum(a['solver_seconds'] for a in attempts),attempts=attempts,
        global_optimality_proven=False,priority=['roles','minimum','staff','wage'])


def repair_pool(rows,candidates,base,people,credits,guards,absent,now):
    occupied=defaultdict(list);keys={d.key for d in base};out=[]
    for d in base+guards:occupied[d.employee].append(d)
    for d in candidates:
        if d.key in keys or not en.overlaps(d.start,d.end,3600,5040):continue
        if en.static_ok(d,people[d.employee],now,absent) and en.compatible_person(occupied[d.employee]+[d],people[d.employee],credits[d.employee]):out.append(d)
    for d in guards:
        if en.overlaps(d.start,d.end,3600,5040) and en.static_ok(d,people[d.employee],now,absent,True):out.append(d)
    return list({d.key:d for d in out}.values())


def bounded_pool(rows,candidates,base,people,guards,absent,now,explicit=()):
    """At most 8 original duties eligible; at most 2 may actually change.

    Begun, explicit, historical anchors, on-call and illness duties stay fixed.
    New times/endpoints/net minutes are limited to +/-120 minutes. All new
    assignments are rechecked at the illness report time, including call notice.
    """
    locked={d.key for d in explicit};by=defaultdict(list)
    for d in candidates:by[d.employee].append(d)
    scores=[];originalkeys={d.key for d in base}
    for d in base:
        sick=any(en.overlaps(d.start,d.end,a,b) for a,b in absent.get(d.employee,[]))
        if d.start<=now or d.key in locked or sick or people[d.employee]['attributes']['arbeit_auf_abruf']=='Ja':continue
        if not en.overlaps(d.start-120,d.end+120,3600,5040):continue
        scores.append(d)
    # Prioritize duties near the illness, deterministic IDs break ties.
    scores.sort(key=lambda d:(min(abs(d.start-3600),abs(d.start-4740)),d.employee,d.start))
    movable=scores[:8];keys={d.key for d in movable};fixed=[d for d in base if d.key not in keys]
    options={d.key:d for d in movable}
    for old in movable:
        for d in by[old.employee]:
            if d.start//1440!=old.start//1440 or abs(d.start-old.start)>120 or abs(d.end-old.end)>120 or abs(d.net-old.net)>120:continue
            if len(d.breaks)==len(old.breaks) and any(abs(a-c)>120 or abs(b-e)>120 for (a,b),(c,e) in zip(d.breaks,old.breaks)):continue
            if en.static_ok(d,people[d.employee],now,absent):options[d.key]=d
    return list(options.values()),fixed,movable


def repair(rows,candidates,base,people,credits,guards,absent,seconds=15,explicit=()):
    begun=perf_counter();now=3480
    pool=repair_pool(rows,candidates,base,people,credits,guards,absent,now)
    warm,greedy_info=en.greedy(rows,pool,base,people,credits,guards,absent,base)
    direct=en.coverage(rows,base,absent)
    additions,ai=solve(rows,pool,base,people,credits,guards,warm,seconds,absent=absent,original=base,floors=direct)
    if quality(rows,additions,people,absent,base)>quality(rows,warm,people,absent,base):additions=warm
    ai.update(warm_start_seconds=greedy_info['seconds'],method_seconds=perf_counter()-begun)
    # Independent second search with the additions result as a protected floor.
    movement,ff,movable=bounded_pool(rows,candidates,base,people,guards,absent,now,explicit)
    allc={d.key:d for d in pool+movement}
    # All added warm duties must be available to the bounded model as well.
    for d in additions:
        if d.key not in {v.key for v in ff}:allc[d.key]=d
    floors=en.coverage(rows,additions,absent)
    changed,bi=solve(rows,list(allc.values()),ff,people,credits,guards,additions,seconds,
                    absent=absent,original=base,floors=floors,movable=movable,max_changed=2)
    if quality(rows,changed,people,absent,base)>quality(rows,additions,people,absent,base):changed=additions
    bi.update(method_seconds=bi['seconds'],cumulative_seconds=perf_counter()-begun,
              protected_keys=sorted(d.key for d in ff),movable_keys=sorted(d.key for d in movable),
              max_changed_original=2,max_shift_minutes=120,floor='additions_only_result')
    return (additions,ai),(changed,bi)
