"""Independent, output-side C10 resource/coverage audit. No solver/model imports."""
from collections import defaultdict, Counter
from datetime import datetime, timedelta, time
from .eligibility import eligibility


def errors(problem, chosen, *, absences=None, original_keys=(), incident=None,
           fixed=None, check_contract=False):
    p=problem['policy']; ctx=problem['context']; errors=[]
    if len({a.key for a in chosen})!=len(chosen): errors.append('duplicate_assignment')
    originals=set(original_keys); reserves={a.key:a for a in ctx.reserve}
    commitments=list(ctx.locked if fixed is None else fixed)
    # Greedy checks one employee's insertion at a time. Other employees' already
    # validated bookings cannot change, so do not repeat their entire audit.
    scope={a.employee for a in chosen} if chosen and not check_contract else set(problem['employees'])
    pool={a.key:a for a in commitments+list(ctx.reserve) if a.employee in scope}
    for a in chosen:
        if a.key in pool and pool[a.key]!=a: errors.append('tampered_booked_assignment')
        pool[a.key]=a
    grouped=defaultdict(list)
    for a in pool.values():
        if a.employee not in problem['employees']:
            errors.append(f'{a.employee}: unknown_employee'); continue
        employee=problem['employees'][a.employee]
        if problem.get('adjacent_by_person'):
            from .week_context import boundary_conflict
            if boundary_conflict(problem,a): errors.append(f'{a.employee}: adjacent_rest_conflict')
        if not problem['start']<=a.shift.start<a.shift.end<=problem['end'] and a not in commitments:
            errors.append(f'{a.employee}: horizon')
        if a.shift.branch in problem.get('schedule',{}):
            opening,closing=problem['schedule'][a.shift.branch]
            t=a.shift.start
            while t<a.shift.end:
                minute=t.hour*60+t.minute
                if opening!=closing and not (opening<=minute<closing if opening<closing else minute>=opening or minute<closing):
                    errors.append(f'{a.employee}: closed'); break
                t+=timedelta(minutes=15)
        old=a.key in originals or a.key in reserves or a in commitments
        notice=problem['now'] if old or incident is None else incident
        reason=eligibility(employee,a.shift,a.role,p,notice,ctx)
        if reason: errors.append(f'{a.employee}: {reason}')
        if not old and absences and any(a.shift.start<b and s<a.shift.end for s,b in absences.get(a.employee,[])):
            errors.append(f'{a.employee}: new_assignment_during_illness')
        grouped[a.employee].append(a)
    if check_contract:
        # Hard minima and credit-only caps also apply to people without duties.
        for identifier in problem['employees']:
            grouped.setdefault(identifier,[])
    elif not chosen:
        for identifier in ctx.leave_credits:
            if identifier in problem['employees']: grouped.setdefault(identifier,[])
    for identifier,items in grouped.items():
        e=problem['employees'][identifier]; daily=Counter(); days=set(); week_minutes=0
        for a in items:
            day=a.shift.start.date()
            while datetime.combine(day,time())<a.shift.end:
                days.add(day); day+=timedelta(days=1)
            for start,end in a.shift.work:
                day=start.date()
                while datetime.combine(day,time())<end:
                    lo=datetime.combine(day,time()); hi=lo+timedelta(days=1)
                    from .domain import utc_minute
                    minutes=max(0,utc_minute(min(end,hi))-utc_minute(max(start,lo)))
                    daily[day]+=minutes
                    if problem['start'].date()<=day<problem['end'].date(): week_minutes+=minutes
                    day+=timedelta(days=1)
        used=week_minutes+ctx.leave_credits.get(identifier,0)
        cap=min(float(e.attributes['flex_obergrenze_stunden'])*60,p['minor_weekly_minutes' if e.minor(problem['start'].date()) else 'adult_weekly_minutes'])
        if e.attributes.get('arbeit_auf_abruf')=='Ja':
            calls=e.details.get('Abrufvereinbarungen',[])
            cap=min(cap,float(calls[0]['max_abrufstunden_woche'])*60) if len(calls)==1 else 0
        if used>cap: errors.append(f'{identifier}: weekly_limit_with_reserve_leave')
        if check_contract and p['enforce_contract_minimum'] and used<float(e.attributes.get('flex_untergrenze_stunden',0))*60:
            errors.append(f'{identifier}: contract_minimum')
        if any(n>p['minor_daily_minutes' if e.minor(d) else 'adult_daily_minutes'] for d,n in daily.items()):
            errors.append(f'{identifier}: daily_limit')
        in_week={d for d in days if problem['start'].date()<=d<problem['end'].date()}
        if len(in_week)>p['minor_max_workdays' if e.minor(problem['start'].date()) else 'adult_max_workdays']:
            errors.append(f'{identifier}: max_workdays')
        for left,right in zip(sorted(items,key=lambda a:a.shift.start), sorted(items,key=lambda a:a.shift.start)[1:]):
            rest=p['minor_rest_minutes' if e.minor(right.shift.start.date()) else 'adult_rest_minutes']
            if right.shift.start_utc-left.shift.end_utc<rest: errors.append(f'{identifier}: rest_or_overlap')
            if right.shift.start_utc-left.shift.start_utc<p['minimum_start_gap_minutes']: errors.append(f'{identifier}: start_gap')
            if left.shift.branch!=right.shift.branch:
                route=p['confirmed_mobility'].get(f'{identifier}|{left.shift.branch}|{right.shift.branch}')
                if not route or not route.get('confirmed_by') or route.get('available_confirmed') is not True or right.shift.start_utc-left.shift.end_utc<rest+route['minutes']:
                    errors.append(f'{identifier}: unconfirmed_transition')
        if any(d.weekday()==6 for d in in_week) and not e.minor(problem['start'].date()):
            busy=[(a.shift.start,a.shift.end) for a in items]
            busy += [(datetime.fromisoformat(r['von'][:10]),datetime.fromisoformat(r['bis'][:10])+timedelta(days=1))
                     for r in e.details.get('Abwesenheiten',[]) if r['status']=='Genehmigt']
            valid=False
            for d in range(6):
                midnight=problem['start']+timedelta(days=d)
                begin=max(problem['start'],midnight-timedelta(minutes=p['adult_rest_minutes']))
                while begin<=midnight:
                    end=begin+timedelta(minutes=p['sunday_replacement_rest_minutes'])
                    if end<=problem['end'] and all(not(begin<b and a<end) for a,b in busy): valid=True; break
                    begin+=timedelta(minutes=15)
                if valid: break
            if not valid: errors.append(f'{identifier}: calendar_day_replacement_rest')
    return sorted(set(errors))


def coverage(problem, chosen, absences=None):
    """Reconstruct effective quarter-hours. Reserve is absent unless activated."""
    absences=absences or {}; counts=Counter()
    for a in chosen:
        work=list(a.shift.work)
        for lo,hi in absences.get(a.employee,[]):
            work=[(start,end) for s,e in work for start,end in [(s,min(e,lo)),(max(s,hi),e)] if end>start]
        for start,end in work:
            t=start
            while t<end:
                counts[a.shift.branch,t,'staff']+=1
                counts[a.shift.branch,t,a.role]+=1
                t+=timedelta(minutes=15)
    rows=[]
    for s in problem['slots']:
        staff=counts[s.branch,s.start,'staff']
        rows.append(dict(branch_id=s.branch,start=s.start.isoformat(),end=s.end.isoformat(),
            required=s.demand,minimum=s.minimum,assigned=staff,shortage=max(0,s.demand-staff),
            minimum_shortage=max(0,s.minimum-staff),
            role_shortage=sum(max(0,n-counts[s.branch,s.start,r]) for r,n in s.roles.items()),
            **{f'role_{r}':counts[s.branch,s.start,r] for r in s.roles}))
    return rows


def verify_rows(problem,chosen,rows,absences=None):
    expected=coverage(problem,chosen,absences)
    if len(expected)!=len(rows): return ['coverage_row_count']
    return [f'{i}: metric_{key}' for i,(want,actual) in enumerate(zip(expected,rows))
            for key,value in want.items() if actual.get(key)!=value]
