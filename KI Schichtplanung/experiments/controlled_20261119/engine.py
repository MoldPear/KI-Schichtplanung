"""Experiment-only candidate construction and optimizers. Production is untouched."""
from __future__ import annotations
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import cached_property
from heapq import heappop, heappush
from time import perf_counter
from zoneinfo import ZoneInfo
import math
import json
import re
from ortools.sat.python import cp_model
from scenario import START, ROOT, OPEN, DAYS, RESERVES, cap, weekly, absence_windows
from rules import POLICY, replacement_starts

ZONE=ZoneInfo('Europe/Berlin')
UTC0=START.replace(tzinfo=ZONE).astimezone(timezone.utc)
END=10080


def minute(dt):
    if isinstance(dt,str):dt=datetime.fromisoformat(dt)
    if dt.tzinfo is None:
        values={dt.replace(tzinfo=ZONE,fold=f).astimezone(timezone.utc) for f in (0,1)
                if dt.replace(tzinfo=ZONE,fold=f).astimezone(timezone.utc).astimezone(ZONE).replace(tzinfo=None)==dt}
        if len(values)!=1:raise ValueError('Unresolved DST endpoint')
        dt=next(iter(values))
    return round((dt.astimezone(timezone.utc)-UTC0).total_seconds()/60)


def local(t):return (UTC0+timedelta(minutes=t)).astimezone(ZONE).replace(tzinfo=None)
def overlaps(a,b,c,d):return a<d and c<b
def contains(intervals,s,t):return any(a<=s and t<=b for a,b in intervals)


@dataclass(frozen=True)
class Duty:
    employee: str
    branch: str
    role: str
    start: int
    end: int
    breaks: tuple=()

    @cached_property
    def work(self):
        points=[self.start]+[t for pair in self.breaks for t in pair]+[self.end]
        return tuple(zip(points[::2],points[1::2]))
    @cached_property
    def net(self):return sum(b-a for a,b in self.work)
    @cached_property
    def slots(self):return tuple(m//15 for a,b in self.work for m in range(a,b,15))
    @cached_property
    def daily(self):
        result=Counter()
        for m in self.slots:result[m//96]+=15
        return dict(result)
    @cached_property
    def days(self):return set(range(self.start//1440,(self.end-1)//1440+1))
    @cached_property
    def key(self):return f'{self.employee}|{self.branch}|{self.role}|{self.start}|{self.end}|{self.breaks}'
    def row(self):
        return dict(employee_id=self.employee,branch_id=self.branch,role=self.role,
                    start=local(self.start).isoformat(),end=local(self.end).isoformat(),
                    breaks=[[local(a).isoformat(),local(b).isoformat()] for a,b in self.breaks],
                    net_hours=self.net/60,key=self.key)


def qualified(p):
    return [q['qualifikation_code'] for q in p['details'].get('Qualifikationen',[])
            if q['status']=='Aktiv' and float(q['niveau'])>=2]


def effective(d,absent):
    parts=list(d.work)
    for a,b in absent.get(d.employee,[]):
        parts=[piece for s,t in parts for piece in [(s,min(t,a)),(max(s,b),t)] if piece[1]>piece[0]]
    return parts


def open_slots(branch):
    a,b=OPEN[branch]
    return {q for q in range(672) if a==b or (a<=q%96*15<b if a<b else q%96*15>=a or q%96*15<b)}


def demand_rows(forecast,k):
    result=[]
    for r in forecast:
        s=minute(r['timestamp']);h=float(r['open_hours']);q=float(r['predicted_orders'])
        n=max(2,math.ceil(q/(k*h))) if h else 0
        for t in range(s,s+240,15):
            if t//15 in open_slots(r['branch_id']):result.append((r['branch_id'],t//15,n))
    result.sort()
    return result


def guards(people):
    out=[]
    for i,day,s,t in RESERVES:
        role=next(q for q in qualified(people[i]) if q in ['KASSE','KUECHE'])
        start=day*1440+s;end=day*1440+t
        br=((start+180,start+210),) if end-start>360 else ()
        out.append(Duty(i,people[i]['attributes']['stammfiliale_id'],role,start,end,br))
    assert sum(d.net for d in out)==48*60
    return out


def anchors():
    source=json.loads((ROOT/'reports/phase3_2/cp_sat/result.json').read_text(encoding='utf-8'))
    wanted={'M0001','M0136','M0138','M0139'};out=[]
    for row in source['plan']:
        if row['employee_id'] not in wanted:continue
        s,t=minute(row['start']),minute(row['end'])
        if not overlaps(s,t,2*1440+720,3*1440+720):continue
        vals=re.findall(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d',row['breaks'])
        br=tuple((minute(a),minute(b)) for a,b in zip(vals[::2],vals[1::2]))
        out.append(Duty(row['employee_id'],row['branch_id'],row['role'],s,t,br))
    assert len(out)==5
    return out


def static_ok(d,p,now=-6480,absent=None,already_announced=False):
    a=p['attributes'];s,t=d.start,d.end
    if a['status']!='Aktiv' or a['geburtsdatum'][:10]>'2008-11-16':return False
    if d.branch!=a['stammfiliale_id'] or d.role not in qualified(p):return False
    if s<now or s<0 or t>END or t<=s:return False
    if local(s).date()<datetime.fromisoformat(a['vertrag_seit']).date():return False
    if a.get('vertrag_befristet_bis') and local(t)>datetime.fromisoformat(a['vertrag_befristet_bis'][:10])+timedelta(days=1):return False
    if not contains(p['_windows'],s,t):return False
    if any(overlaps(s,t,a,b) for a,b in p['_absence']):return False
    if any(overlaps(s,t,a,b) for a,b in (absent or {}).get(d.employee,[])):return False
    if a['wochenendverfuegbar_grundsaetzlich']!='Ja' and any(day%7>=5 for day in d.days):return False
    if a['bereitschaft_nachtschicht']!='Ja' and any(m%1440<360 or m%1440>=1380 for m in range(s,t,15)):return False
    if any(DAYS[x%7] in p['_school'] for x in d.days):return False
    if d.net>POLICY['daily'] or d.net<POLICY['minimum_duty'] or any(b-a>POLICY['continuous'] for a,b in d.work):return False
    if d.net>POLICY['break_threshold'] and sum(b-a for a,b in d.breaks)<POLICY['break_minutes']:return False
    previous=s
    for bs,be in d.breaks:
        if be-bs<15 or not previous<bs<be<t:return False
        previous=be
    if any(m%15 for m in [s,t]+[v for pair in d.breaks for v in pair]):return False
    if any(m//15 not in p['_open'] for m in range(s,t,15)):return False
    if a['arbeit_auf_abruf']=='Ja':
        calls=p['details'].get('Abrufvereinbarungen',[])
        if len(calls)!=1:return False
        c=calls[0]
        if local(s).date()<datetime.fromisoformat(c['gueltig_ab']).date():return False
        if not already_announced and s-now<int(c['gesetzliche_ankundigungsfrist_tage'])*1440:return False
        if d.net<float(c['vereinbarte_mindest_einsatzdauer_stunden'])*60:return False
        if not contains(p['_call_windows'],s,t):return False
    return True


def prepare_people(people):
    for p in people.values():
        p['_windows']=weekly(p);p['_absence']=absence_windows(p)
        p['_call_windows']=weekly(p,'Abruf-Referenzfenster')
        p['_school']={r['wochentag'] for r in p['details'].get('Schulzeiten',[])}
        p['_open']=open_slots(p['attributes']['stammfiliale_id'])


def compatible_person(duties,p,credit=0):
    if sum(d.net for d in duties)+credit>cap(p):return False
    ds=sorted(duties,key=lambda d:d.start)
    if any(b.start<a.end+POLICY['rest'] for a,b in zip(ds,ds[1:])):return False
    if any(b.start<a.start+p.get('_start_gap',0) for a,b in zip(ds,ds[1:])):return False
    days=set().union(*(d.days for d in ds)) if ds else set()
    if len(days)>POLICY['max_days']:return False
    if any(sum(d.daily.get(day,0) for d in ds)>POLICY['daily'] for day in days):return False
    if 6 in days:
        blocked=[(d.start,d.end) for d in ds]+p.get('_absence',[])
        if not any(all(not overlaps(s,s+POLICY['replacement'],a,b) for a,b in blocked)
                   for s in replacement_starts()):return False
    return True


def candidates(people,guardlist,fixed,credits=None):
    begun=perf_counter();prepare_people(people);out=[]
    guardby=defaultdict(list)
    for d in guardlist+fixed:guardby[d.employee].append(d)
    fixedkeys={d.key for d in fixed}
    for i,p in people.items():
        if p['attributes']['geburtsdatum'][:10]>'2008-11-16':continue
        qs=qualified(p);roles=[q for q in ['KASSE','KUECHE'] if q in qs] or [q for q in qs if q in ['SERVICE','DRIVE','GETRAENKE','LOBBY','WARE']][:1]
        if not roles:continue
        for s in range(0,END,30):
            if s//15 not in p['_open'] or not any(a<=s<b for a,b in p['_windows']):continue
            for net in range(180,481,30):
                variants=[(30,180),(30,240),(60,180),(60,240)] if net>360 else [(0,0)]+([(30,120),(30,180)] if net>270 else [])
                for pause,at in variants:
                    t=s+net+pause
                    if t>END or not contains(p['_windows'],s,t):continue
                    br=((s+at,s+at+pause),) if pause else ()
                    d=Duty(i,p['attributes']['stammfiliale_id'],roles[0],s,t,br)
                    if not static_ok(d,p):continue
                    if not compatible_person(guardby[i]+[d],p,(credits or {}).get(i,0)):continue
                    for role in roles:
                        a=Duty(i,d.branch,role,s,t,br)
                        if a.key not in fixedkeys:out.append(a)
    print(json.dumps(dict(event='candidates',count=len(out),seconds=round(perf_counter()-begun,2))),flush=True)
    return out


def coverage(rows,chosen,absent=None):
    counts=Counter()
    for d in chosen:
        for a,b in effective(d,absent or {}):
            for m in range(a,b,15):counts[d.branch,m//15,'staff']+=1;counts[d.branch,m//15,d.role]+=1
    result=[]
    for b,q,n in rows:
        assigned=counts[b,q,'staff'];cash=counts[b,q,'KASSE'];kitchen=counts[b,q,'KUECHE']
        result.append(dict(branch=b,slot=q,start=local(q*15).isoformat(),required=n,assigned=assigned,
                           KASSE=cash,KUECHE=kitchen,shortage=max(0,n-assigned),
                           minimum_gap=max(0,2-assigned),role_gap=max(0,1-cash)+max(0,1-kitchen)))
    return result


def metrics(rows,chosen,people,absent=None):
    cov=coverage(rows,chosen,absent)
    out={}
    for branch in ['F01','F02','F03','F04','All']:
        cc=[r for r in cov if branch=='All' or r['branch']==branch]
        dd=[d for d in chosen if branch=='All' or d.branch==branch]
        need=sum(r['required'] for r in cc)/4;gap=sum(r['shortage'] for r in cc)/4
        actual=sum(sum(b-a for a,b in effective(d,absent or {})) for d in dd)/60
        out[branch]=dict(required_hours=need,covered_hours=need-gap,uncovered_hours=gap,
                         coverage_ratio=(need-gap)/need if need else 1,net_hours=actual,
                         minimum_gap_hours=sum(r['minimum_gap'] for r in cc)/4,
                         role_gap_hours=sum(r['role_gap'] for r in cc)/4,
                         cash_gap_hours=sum(max(0,1-r['KASSE']) for r in cc)/4,
                         kitchen_gap_hours=sum(max(0,1-r['KUECHE']) for r in cc)/4,
                         wage_cost_eur=sum(sum(b-a for a,b in effective(d,absent or {}))/60*
                             float(people[d.employee]['attributes']['bruttostundenlohn_eur']) for d in dd),
                         employees=len({d.employee for d in dd}),duties=len(dd))
    return out,cov


def greedy(rows,cands,fixed,people,credits,guardlist,absent=None,original=None):
    started=perf_counter();chosen=list(fixed);by=defaultdict(list)
    for d in fixed+guardlist:by[d.employee].append(d)
    required={(b,q):n for b,q,n in rows};counts=Counter();heap=[];serial=0
    def add(d):
        for a,b in effective(d,absent or {}):
            for m in range(a,b,15):counts[d.branch,m//15,'staff']+=1;counts[d.branch,m//15,d.role]+=1
    for d in fixed:add(d)
    oldcoverage=coverage(rows,original,absent={}) if original is not None else None
    floors={(r['branch'],r['slot']):r for r in oldcoverage or []}
    def score(d):
        staff=role=0
        for q in d.slots:
            n=required.get((d.branch,q),0)
            if original is not None:
                floor=floors.get((d.branch,q),{})
                n=min(n,floor.get('assigned',0))
            staff+=counts[d.branch,q,'staff']<n
            target=min(1,floors.get((d.branch,q),{}).get(d.role,0)) if original is not None else 1
            role+=d.role in ['KASSE','KUECHE'] and counts[d.branch,q,d.role]<target
        # Absolute marginal coverage: density ties otherwise systematically choose
        # a three-hour duty first and block the remaining day with 11h rest.
        return staff*1000+role*10
    for d in cands:
        sc=score(d)
        if sc:heappush(heap,(-sc,serial,d));serial+=1
    keys={d.key for d in fixed};guardkeys={d.key for d in guardlist}
    while heap:
        last,_,d=heappop(heap)
        if d.key in keys:continue
        sc=score(d)
        if not sc:continue
        if sc<-last-1e-8:
            heappush(heap,(-sc,serial,d));serial+=1;continue
        if d.key not in guardkeys and not compatible_person(by[d.employee]+[d],people[d.employee],credits[d.employee]):continue
        chosen.append(d)
        if d.key not in guardkeys:by[d.employee].append(d)
        keys.add(d.key);add(d)
    # Repair warm starts preserve original future assignments if feasible; additions only.
    return chosen,dict(status='GREEDY',seconds=perf_counter()-started)


def solve_branch(branch,rows,cands,fixed,people,credits,guardlist,warm,seconds=30,absent=None,original=None):
    begun=perf_counter();model=cp_model.CpModel();x=[model.NewBoolVar(f'x{i}') for i in range(len(cands))]
    by=defaultdict(list);cover=defaultdict(list)
    guardkeys={d.key for d in guardlist}
    for j,d in enumerate(cands):
        if d.key not in guardkeys:by[d.employee].append(j)
        for q in d.slots:cover[q,'staff'].append(j);cover[q,d.role].append(j)
    fixedby=defaultdict(list)
    for d in fixed+guardlist:fixedby[d.employee].append(d)
    person_hints={}
    for i,p in people.items():
        if p['attributes']['stammfiliale_id']!=branch:continue
        ids=by[i];ff=fixedby[i]
        model.Add(sum(cands[j].net*x[j] for j in ids)+sum(d.net for d in ff)+credits[i]<=cap(p))
        extended=[];working=[]
        for j in ids:
            d=cands[j]
            extended.append(model.NewOptionalFixedSizeIntervalVar(d.start,d.end-d.start+POLICY['rest'],x[j],f'rest{j}'))
            working.append(model.NewOptionalFixedSizeIntervalVar(d.start,d.end-d.start,x[j],f'work{j}'))
        for k,d in enumerate(ff):
            extended.append(model.NewFixedSizeIntervalVar(d.start,d.end-d.start+POLICY['rest'],f'fixedrest{i}_{k}'))
            working.append(model.NewFixedSizeIntervalVar(d.start,d.end-d.start,f'fixedwork{i}_{k}'))
        model.AddNoOverlap(extended)
        if p.get('_start_gap',0):
            starts=[model.NewOptionalFixedSizeIntervalVar(cands[j].start,p['_start_gap'],x[j],f'start{j}') for j in ids]
            starts += [model.NewFixedSizeIntervalVar(d.start,p['_start_gap'],f'fixedstart{i}_{k}') for k,d in enumerate(ff)]
            model.AddNoOverlap(starts)
        active=[]
        for day in range(7):
            fixedday=any(day in d.days for d in ff)
            yy=model.NewBoolVar(f'day{i}_{day}')
            terms=[x[j] for j in ids if day in cands[j].days]
            if fixedday:model.Add(yy==1)
            elif terms:model.AddMaxEquality(yy,terms)
            else:model.Add(yy==0)
            active.append(yy)
            model.Add(sum(cands[j].daily.get(day,0)*x[j] for j in ids)+sum(d.daily.get(day,0) for d in ff)<=POLICY['daily'])
        model.Add(sum(active)<=POLICY['max_days'])
        allowed=[s for s in replacement_starts() if all(not overlaps(s,s+POLICY['replacement'],a,b) for a,b in p['_absence'])]
        if not allowed:
            model.Add(active[6]==0)
            allowed=[0]
        rs=model.NewIntVarFromDomain(cp_model.Domain.FromValues(allowed),f'replacement_start{i}')
        re=model.NewIntVar(POLICY['replacement'],END,f'replacement_end{i}')
        rr=model.NewOptionalIntervalVar(rs,POLICY['replacement'],re,active[6],f'replacement{i}')
        model.AddNoOverlap(working+[rr])
        person_hints[i]=(active,rs,re,allowed)
    fixedcov={r['slot']:r for r in coverage(rows,fixed,absent)}
    originalcov={r['slot']:r for r in coverage(rows,original,{})} if original is not None else None
    directcov={r['slot']:r for r in coverage(rows,original,absent)} if original is not None else None
    gap=[];roles=[];additional=[];staffgaps=[];gap_hints=[]
    for _,q,n in rows:
        f=fixedcov[q];staff=f['assigned']+sum(x[j] for j in cover[q,'staff'])
        g=model.NewIntVar(0,n,f'gap{q}');model.AddMaxEquality(g,[n-staff,0]);gap.append(g);staffgaps.append(g)
        gap_hints.append((g,q,'staff',n,False))
        if originalcov is not None:
            orig=originalcov[q];direct=directcov[q]
            if direct['shortage']<=orig['shortage']:
                model.Add(g<=orig['shortage'])
            model.Add(g<=direct['shortage'])
            a=model.NewIntVar(0,n,f'additional{q}');model.AddMaxEquality(a,[g-orig['shortage'],0]);additional.append(a)
            gap_hints.append((a,q,'staff',n,True))
        for role in ['KASSE','KUECHE']:
            filled=f[role]+sum(x[j] for j in cover[q,role])
            gg=model.NewIntVar(0,1,f'{role}{q}');model.AddMaxEquality(gg,[1-filled,0]);roles.append(gg)
            gap_hints.append((gg,q,role,1,False))
            if originalcov is not None:
                orig=originalcov[q];direct=directcov[q]
                oldgap=max(0,1-orig[role]);directgap=max(0,1-direct[role])
                if directgap<=oldgap:model.Add(gg<=oldgap)
                model.Add(gg<=directgap)
                a=model.NewIntVar(0,1,f'add_{role}{q}');model.AddMaxEquality(a,[gg-oldgap,0]);additional.append(a)
                gap_hints.append((a,q,role,1,True))
    oldkeys={d.key for d in original or []};warmkeys={d.key for d in warm}
    def hint_plan(plan):
        model.ClearHints();keys={d.key for d in plan}
        for j,d in enumerate(cands):model.AddHint(x[j],int(d.key in keys))
        dutyby=defaultdict(dict)
        for d in plan+guardlist:dutyby[d.employee][d.key]=d
        for i,(active,rs,re,allowed) in person_hints.items():
            duties=list(dutyby[i].values());days=set().union(*(d.days for d in duties)) if duties else set()
            for day,yy in enumerate(active):model.AddHint(yy,int(day in days))
            start=next((s for s in allowed if all(not overlaps(s,s+POLICY['replacement'],d.start,d.end) for d in duties)),allowed[0])
            model.AddHint(rs,start);model.AddHint(re,start+POLICY['replacement'])
        cov={r['slot']:r for r in coverage(rows,plan,absent)}
        for var,q,role,n,add in gap_hints:
            value=max(0,n-cov[q]['assigned' if role=='staff' else role])
            if add:value=max(0,value-max(0,n-originalcov[q]['assigned' if role=='staff' else role]))
            model.AddHint(var,value)
        proto=model.Proto();hinted=set(proto.solution_hint.vars)
        for j,var in enumerate(proto.variables):
            if j not in hinted and len(var.domain)==2 and var.domain[0]==var.domain[1]:
                model.AddHint(model.GetIntVarFromProtoIndex(j),var.domain[0])
        assert len(model.Proto().solution_hint.vars)==len(model.Proto().variables),'Incomplete incumbent hint'
    hint_plan(warm)
    primary=sum(additional) if original is not None else sum(gap)
    secondary=sum(gap)+sum(roles) if original is not None else sum(roles)
    edits=sum((1-x[j] if d.key in oldkeys else x[j]) for j,d in enumerate(cands))
    cost=sum(round(d.net*float(people[d.employee]['attributes']['bruttostundenlohn_eur']))*x[j] for j,d in enumerate(cands))
    phases=[('additional_gaps' if original is not None else 'staff_shortage',primary),
            ('all_gaps' if original is not None else 'mandatory_roles',secondary),
            ('assignment_changes' if original is not None else 'nominal_wage',edits if original is not None else cost)]
    wc=coverage(rows,warm,absent)
    if original is None:
        model.Add(primary<=sum(r['shortage'] for r in wc))
    else:
        model.Add(primary<=sum(max(0,r['shortage']-originalcov[r['slot']]['shortage'])+
            sum(max(0,max(0,1-r[role])-max(0,1-originalcov[r['slot']][role])) for role in ['KASSE','KUECHE']) for r in wc))
    print(json.dumps(dict(event='model_built',branch=branch,candidates=len(cands),seconds=round(perf_counter()-begun,2))),flush=True)
    selected=list(warm);stages=[];used=0.;complete_proof=True;last_good=None
    for phase,(name,obj) in enumerate(phases):
        budget=max(.01,(seconds-used)*([.65,.65,1][phase]))
        model.Minimize(obj)
        solver=cp_model.CpSolver();solver.parameters.max_time_in_seconds=budget
        solver.parameters.num_search_workers=1;solver.parameters.random_seed=42
        # Full hints include day/rest/gap variables. Dense full-week models use
        # direct search; smaller repair/neighborhood models benefit from presolve.
        solver.parameters.cp_model_presolve=len(cands)<10000
        solver.parameters.hint_conflict_limit=1000000
        status=solver.Solve(model);used+=solver.WallTime()
        good=status in (cp_model.OPTIMAL,cp_model.FEASIBLE)
        record=dict(stage=name,status=solver.StatusName(status),seconds=solver.WallTime(),
                    objective=solver.ObjectiveValue() if good else None,
                    lower_bound=solver.BestObjectiveBound(),workers=1,seed=42)
        stages.append(record)
        if not good:complete_proof=False;break
        selected=fixed+[d for j,d in enumerate(cands) if solver.Value(x[j])]
        last_good=solver.StatusName(status)
        value=round(solver.ObjectiveValue());model.Add(obj<=value)
        hint_plan(selected)
        if status!=cp_model.OPTIMAL:complete_proof=False
        if used>=seconds:break
    primary_stage=stages[0]
    overall='OPTIMAL' if complete_proof and len(stages)==3 else ('FEASIBLE' if last_good else 'FALLBACK_GREEDY')
    return selected,dict(status=overall,last_feasible_stage_status=last_good,last_search_status=stages[-1]['status'],stages=stages,seconds=perf_counter()-begun,
                         solver_seconds=used,candidates=len(cands),
                         coverage_optimality_proven=primary_stage['status']=='OPTIMAL',
                         primary_lower_bound=primary_stage['lower_bound'],
                         primary_value=primary_stage['objective'],lexicographic_optimality_proven=complete_proof and len(stages)==3)


def optimize_branch(branch,rows,cands,fixed,people,credits,guardlist,warm,seconds=60):
    """Global attempt then bounded employee neighborhoods on the same candidates.

    Frozen neighborhoods provide feasible full plans, never global optimality.
    The overall wall budget includes model construction; each subsearch records
    its own actual solver time. No new templates or availability are invented.
    """
    started=perf_counter();selected=list(warm);attempts=[]
    plan,info=solve_branch(branch,rows,cands,fixed,people,credits,guardlist,warm,min(5,seconds*.15))
    attempts.append(dict(scope='full_candidate_model',**info))
    def quality(ds):
        mm,_=metrics(rows,ds,people);a=mm['All']
        return (a['uncovered_hours'],a['role_gap_hours'],round(a['wage_cost_eur'],6))
    if quality(plan)<=quality(selected):selected=plan
    if info['lexicographic_optimality_proven']:
        return selected,dict(info,attempts=attempts,seconds=perf_counter()-started)
    employees=sorted({d.employee for d in cands});anchor_keys={d.key for d in fixed}
    pool=defaultdict(list)
    for d in cands:pool[d.employee].append(d)
    iteration=0
    while perf_counter()-started<seconds-1 and employees:
        # Rotate deterministic blocks; offset successive sweeps to pair employees
        # across block boundaries. Prioritize people who can work in current gaps.
        cov=coverage(rows,selected);gaps={r['slot']:r['shortage'] for r in cov}
        ranked=sorted(employees,key=lambda i:(-max((sum(gaps.get(q,0)>0 for q in d.slots) for d in pool[i]),default=0),i))
        groups=max(1,math.ceil(len(ranked)/4));sweep=iteration//groups
        offset=((iteration%groups)*4+sweep*2)%len(ranked)
        free={ranked[(offset+j)%len(ranked)] for j in range(min(4,len(ranked)))}
        ff=[d for d in selected if d.employee not in free or d.key in anchor_keys]
        cc=[d for i in sorted(free) for d in pool[i] if d.key not in anchor_keys]
        budget=min(5,max(.1,seconds-(perf_counter()-started)-.5))
        trial,ii=solve_branch(branch,rows,cc,ff,people,credits,guardlist,selected,budget)
        accept=quality(trial)<=quality(selected)
        if accept:selected=trial
        attempts.append(dict(scope='employee_neighborhood',free_employees=sorted(free),accepted=accept,**ii))
        iteration+=1
    certified=any(a['status'] in ['OPTIMAL','FEASIBLE'] for a in attempts)
    mm,_=metrics(rows,selected,people)
    return selected,dict(status='FEASIBLE' if certified else 'FALLBACK_GREEDY',
        last_search_status=attempts[-1]['last_search_status'],stages=attempts[0]['stages'],attempts=attempts,
        seconds=perf_counter()-started,solver_seconds=sum(a['solver_seconds'] for a in attempts),
        candidates=len(cands),coverage_optimality_proven=info['coverage_optimality_proven'],
        primary_lower_bound=info['primary_lower_bound'],primary_value=round(mm['All']['uncovered_hours']*4),
        lexicographic_optimality_proven=False,search_scope='Full-model attempt plus frozen employee neighborhoods; local OPTIMAL is not global')
