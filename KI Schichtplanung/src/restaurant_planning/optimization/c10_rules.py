"""C10 resource model. Held reserve consumes resources, never base coverage."""
from collections import defaultdict
from datetime import datetime, timedelta, time
from ortools.sat.python import cp_model
from .domain import utc_minute, validate_policy
from .eligibility import incompatible, week_cap, overlap


def profile(legacy):
    from copy import deepcopy
    p=deepcopy(legacy)
    p.update(strategy='c10_v1', profile='c10_synthetic_preview_not_activated',
             minimum_start_gap_minutes=0, role_refinement_seconds=5,
             replacement_rest_mode='calendar_day', allow_partial_plan=True)
    p['release_blockers'].append('C10 preview: synthetic qualifications/consents and adjacent-week context require confirmation')
    return validate_policy(p)


def replacement_windows(start, policy):
    duration=policy['sunday_replacement_rest_minutes']
    for day in range(6):
        midnight=start+timedelta(days=day)
        first=max(start,midnight-timedelta(minutes=policy['adult_rest_minutes']))
        begin=first
        while begin<=midnight:
            end=begin+timedelta(minutes=duration)
            if end<=start+timedelta(days=7): yield begin,end
            begin+=timedelta(minutes=15)


def footprint(a):
    result=defaultdict(int)
    for begin,end in a.shift.work:
        day=begin.date()
        while datetime.combine(day,time())<end:
            lo=datetime.combine(day,time()); hi=lo+timedelta(days=1)
            result[day]+=max(0,utc_minute(min(end,hi))-utc_minute(max(begin,lo)))
            day+=timedelta(days=1)
    return result


def busy_days(a):
    day=a.shift.start.date()
    while datetime.combine(day,time())<a.shift.end:
        yield day
        day+=timedelta(days=1)


def add_constraints(model,x,problem,by_employee,*,fixed=None):
    """Same resources for week search, role search and sickness repair.

    A selected held duty is an activation: its resources are already booked.
    Only one instance is counted, and nonactivated reserve never covers demand.
    """
    p=problem['policy']; ctx=problem['context']
    fixed=list(ctx.locked if fixed is None else fixed)+list(ctx.reserve)
    fixed=list({a.key:a for a in fixed}.values()); booked={a.key for a in fixed}
    assignments=problem['assignments']; devs=[]; extras=[]; ratios=[]
    for identifier,e in problem['employees'].items():
        ids=by_employee.get(identifier,[])
        committed=[a for a in fixed if a.employee==identifier]
        variable=[i for i in ids if assignments[i].key not in booked]
        # Reuse day footprints within this employee model, without retaining a
        # global cache proportional to the million-candidate input pool.
        resource_days={i:set(busy_days(assignments[i])) for i in variable}
        resource_minutes={i:footprint(assignments[i]) for i in variable}
        prior=sum(sum(n for day,n in footprint(a).items() if problem['start'].date()<=day<problem['end'].date()) for a in committed)
        credit=ctx.leave_credits.get(identifier,0)
        total=sum(assignments[i].shift.minutes*x[i] for i in variable)+prior+credit
        cap=week_cap(e,p,problem['start'].date()); model.Add(total<=cap)
        if p['enforce_contract_minimum'] and e.home in {s.branch for s in problem['slots']}:
            model.Add(total>=round(float(e.attributes.get('flex_untergrenze_stunden',0))*60))
        target=min(e.target,cap)
        dev=model.NewIntVar(0,100000,f'c10_dev_{identifier}'); model.AddAbsEquality(dev,total-target); devs.append(dev)
        extra=model.NewIntVar(0,100000,f'c10_extra_{identifier}'); model.AddMaxEquality(extra,[total-e.target,0]); extras.append(extra)
        ratio=model.NewIntVar(0,10000,f'c10_ratio_{identifier}'); model.AddDivisionEquality(ratio,total*100,max(1,target)); ratios.append(ratio)
        intervals=[]
        for i in variable:
            a=assignments[i]; rest=p['minor_rest_minutes' if e.minor(a.shift.start.date()) else 'adult_rest_minutes']
            intervals.append(model.NewOptionalFixedSizeIntervalVar(a.shift.start_utc,
                max(a.shift.end_utc+rest-a.shift.start_utc,p['minimum_start_gap_minutes']),x[i],f'c10_rest_{i}'))
        model.AddNoOverlap(intervals)
        for i in ids:
            a=assignments[i]
            if any(b.key!=a.key and incompatible(a,b,e,p) for b in committed): model.Add(x[i]==0)
        if p['confirmed_mobility']:
            for n,i in enumerate(variable):
                for j in variable[n+1:]:
                    if assignments[i].shift.branch!=assignments[j].shift.branch and incompatible(assignments[i],assignments[j],e,p):
                        model.Add(x[i]+x[j]<=1)
        days=[]
        for d in range(7):
            day=problem['start'].date()+timedelta(days=d)
            occupied=any(day in set(busy_days(a)) for a in committed)
            day_ids=[i for i in variable if day in resource_days[i]]
            active=model.NewBoolVar(f'c10_day_{identifier}_{d}')
            if occupied: model.Add(active==1)
            elif day_ids: model.AddMaxEquality(active,[x[i] for i in day_ids])
            else: model.Add(active==0)
            days.append(active)
            daily=sum(footprint(a).get(day,0) for a in committed)
            model.Add(sum(resource_minutes[i].get(day,0)*x[i] for i in day_ids)+daily<=p['minor_daily_minutes' if e.minor(day) else 'adult_daily_minutes'])
        model.Add(sum(days)<=p['minor_max_workdays' if e.minor(problem['start'].date()) else 'adult_max_workdays'])
        if not e.minor(problem['start'].date()):
            absences=[(datetime.fromisoformat(r['von'][:10]),datetime.fromisoformat(r['bis'][:10])+timedelta(days=1))
                      for r in e.details.get('Abwesenheiten',[]) if r['status']=='Genehmigt']
            starts=sorted({utc_minute(begin) for begin,end in replacement_windows(problem['start'],p)
                if not any(overlap(a.shift.start,a.shift.end,begin,end) for a in committed)
                and not any(overlap(a,b,begin,end) for a,b in absences)})
            if not starts: model.Add(days[6]==0)
            else:
                start=model.NewIntVarFromDomain(cp_model.Domain.FromValues(starts),f'c10_replace_start_{identifier}')
                rest=model.NewOptionalFixedSizeIntervalVar(start,p['sunday_replacement_rest_minutes'],days[6],f'c10_replace_{identifier}')
                work=[model.NewOptionalFixedSizeIntervalVar(assignments[i].shift.start_utc,
                    assignments[i].shift.end_utc-assignments[i].shift.start_utc,x[i],f'c10_work_{i}') for i in variable]
                model.AddNoOverlap([rest]+work)
    spread=model.NewIntVar(0,10000,'c10_spread')
    if ratios:
        high=model.NewIntVar(0,10000,'c10_high'); low=model.NewIntVar(0,10000,'c10_low')
        model.AddMaxEquality(high,ratios); model.AddMinEquality(low,ratios); model.Add(spread==high-low)
    else: model.Add(spread==0)
    return devs,extras,spread


def hint_week(model,x,problem,chosen):
    """Complete feasible hint, including replacement-rest and deficit variables.

    Assignment-only hints left the large tested models timing out before their
    first incumbent. Every value here is computed from the audited fixed roster.
    Unknown auxiliary variables remain unhinted instead of inventing values.
    """
    from .c10_audit import coverage
    ctx=problem['context']; p=problem['policy']; keys={a.key for a in chosen}
    booked={a.key:a for a in list(ctx.locked)+list(ctx.reserve)+list(chosen)}
    values={}; ratios=[]
    for identifier,e in problem['employees'].items():
        duties=[a for a in booked.values() if a.employee==identifier]
        total=sum(sum(n for day,n in footprint(a).items() if problem['start'].date()<=day<problem['end'].date()) for a in duties)+ctx.leave_credits.get(identifier,0)
        target=min(e.target,week_cap(e,p,problem['start'].date()))
        ratio=total*100//max(1,target); ratios.append(ratio)
        values.update({f'c10_dev_{identifier}':abs(total-target),f'c10_extra_{identifier}':max(0,total-e.target),f'c10_ratio_{identifier}':ratio})
        for d in range(7):
            day=problem['start'].date()+timedelta(days=d)
            values[f'c10_day_{identifier}_{d}']=int(any(day in set(busy_days(a)) for a in duties))
        busy=[(a.shift.start,a.shift.end) for a in duties]
        busy += [(datetime.fromisoformat(r['von'][:10]),datetime.fromisoformat(r['bis'][:10])+timedelta(days=1))
                 for r in e.details.get('Abwesenheiten',[]) if r['status']=='Genehmigt']
        valid=[utc_minute(begin) for begin,end in replacement_windows(problem['start'],p)
               if all(not overlap(a,b,begin,end) for a,b in busy)]
        if valid: values[f'c10_replace_start_{identifier}']=valid[0]
    values.update(c10_high=max(ratios,default=0),c10_low=min(ratios,default=0),c10_spread=max(ratios,default=0)-min(ratios,default=0))
    proto=model.Proto()
    # Employee-week pricing models contain only personal resource variables.
    # Their hints never consume quarter-hour staffing gaps. Avoid calculating
    # thousands of unused coverage values for each of these pricing solves.
    if any(v.name.startswith(('short_','role_')) for v in proto.variables):
        for n,(s,row) in enumerate(zip(problem['slots'],coverage(problem,chosen))):
            values[f'short_{n}']=row['shortage']
            for role,target in s.roles.items(): values[f'role_{n}_{role}']=max(0,target-row[f'role_{role}'])
    model.ClearHints(); hinted=set()
    for i,var in enumerate(x):
        model.AddHint(var,int(problem['assignments'][i].key in keys)); hinted.add(var.Index())
    for i,var in enumerate(proto.variables):
        if i in hinted: continue
        value=values.get(var.name)
        if value is None and len(var.domain)==2 and var.domain[0]==var.domain[1]: value=var.domain[0]
        # An inactive replacement variable still needs a value in its allowed domain.
        if value is None and var.name.startswith('c10_replace_start_'):
            value=var.domain[0]
        if value is not None:
            domain=list(var.domain)
            if not any(a<=value<=b for a,b in zip(domain[::2],domain[1::2])):
                raise ValueError('Audited incumbent does not fit C10 hint domain: '+var.name)
            model.AddHint(model.GetIntVarFromProtoIndex(i),value); hinted.add(i)
    return len(hinted)==len(proto.variables)
