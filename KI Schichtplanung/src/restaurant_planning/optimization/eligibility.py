"""Kandidatenfilter und gemeinsam geprüfte harte Personalregeln."""
from datetime import datetime,timedelta,time
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from zoneinfo import ZoneInfo
from .domain import utc_minute
from restaurant_planning.models.time import interval

DAYS=['Mo','Di','Mi','Do','Fr','Sa','So']
_interval_cache=ContextVar('eligibility_interval_cache',default=None)


@contextmanager
def preparation_cache():
    """Reuse immutable interval expansions only within one candidate build.

    Never retain employee details across runs or illness-context changes.
    Every actual eligibility check still runs, including notice and absences.
    """
    token=_interval_cache.set({})
    try:
        yield
    finally:
        _interval_cache.reset(token)


@lru_cache(maxsize=32768)
def has_night_work(start_utc,end_utc):
    zone=ZoneInfo('Europe/Berlin')
    return any((hour:=datetime.fromtimestamp(minute*60,zone).hour)<6 or hour>=23
               for minute in range(start_utc,end_utc,15))


def overlap(a,b,c,d): return a<d and c<b


def merge_intervals(intervals):
    merged=[]
    for begin,finish in sorted(intervals):
        if merged and begin<=merged[-1][1]: merged[-1]=(merged[-1][0],max(finish,merged[-1][1]))
        else: merged.append((begin,finish))
    return merged


def contains_interval(intervals,start,end):
    """Vereinigung expliziter angrenzender Fenster, ohne zeitliche Lücken zu füllen."""
    return any(begin<=start and finish>=end for begin,finish in merge_intervals(intervals))


def weekly_intervals(employee,category,start,end):
    cache=_interval_cache.get()
    if cache is None:
        return _weekly_intervals(employee,category,start,end)
    key=(id(employee),category,start.date(),end.date())
    if key not in cache:
        cache[key]=tuple(_weekly_intervals(employee,category,start,end))
    return iter(cache[key])


def _weekly_intervals(employee,category,start,end):
    keys={'Verfügbarkeit':('verfuegbar_ab','verfuegbar_bis'),
          'Abruf-Referenzfenster':('referenzzeit_von','referenzzeit_bis'),
          'Schulzeiten':('unterricht_von','unterricht_bis')}
    first,last=keys[category]
    day=start.date()-timedelta(days=1)
    while day<=end.date():
        for row in employee.details.get(category,[]):
            if row['wochentag']==DAYS[day.weekday()]:
                begin,finish=interval(day,row[first],row[last],row.get('bis_folgetag','Nein')=='Ja')
                valid=row.get('experiment_valid_from') or row.get('effective_from')
                if valid: begin=max(begin,datetime.fromisoformat(valid[:10]))
                if finish>begin: yield begin,finish
        day+=timedelta(days=1)


def week_cap(employee,policy,day):
    a=employee.attributes
    maximum=min(float(a.get('flex_obergrenze_stunden',a['vertragsstunden_woche']))*60,
                policy['minor_weekly_minutes'] if employee.minor(day) else policy['adult_weekly_minutes'])
    call=employee.details.get('Abrufvereinbarungen',[])
    if a.get('arbeit_auf_abruf')=='Ja':
        if len(call)!=1: return 0
        maximum=min(maximum,float(call[0]['max_abrufstunden_woche'])*60)
    return int(maximum)


def mobility(employee,branch,policy):
    if branch==employee.home: return True
    confirmation=policy['confirmed_mobility'].get(f'{employee.id}|{employee.home}|{branch}')
    return bool(confirmation and confirmation.get('confirmed_by') and confirmation.get('available_confirmed') is True
                and confirmation.get('minutes',-1)>=0 and employee.attributes.get('filialwechsel_grundsaetzlich')=='Ja'
                and any(r['ziel_filiale_id']==branch and r['theoretisch_einsetzbar']=='Ja' for r in employee.details.get('Standortwechsel',[])))


def eligibility(employee,shift,role,policy,now,context):
    a=employee.attributes
    if policy.get('strategy')=='c10_v1':
        if shift.minutes<180: return 'minimum_duty'
        if any(t.minute%15 or t.second or t.microsecond for t in [shift.start,shift.end]+[v for pair in shift.breaks for v in pair]): return 'time_grid'
    if a.get('status')!='Aktiv': return 'inactive'
    if shift.start_utc<int(now.timestamp()//60): return 'past'
    if shift.start.date()<datetime.fromisoformat(a['vertrag_seit']).date(): return 'contract_start'
    if a.get('vertrag_befristet_bis') and shift.end>datetime.combine(datetime.fromisoformat(a['vertrag_befristet_bis']).date()+timedelta(days=1),time()): return 'contract_end'
    if not mobility(employee,shift.branch,policy): return 'mobility_unconfirmed'
    qualifications=employee.details.get('Qualifikationen',[])
    if not any(q['qualifikation_code']==role and q['status']=='Aktiv' and float(q['niveau'])>=policy['qualification_min_level']
               and (not (q.get('experiment_valid_from') or q.get('effective_from')) or
                    shift.start.date()>=datetime.fromisoformat((q.get('experiment_valid_from') or q['effective_from'])[:10]).date()) for q in qualifications): return 'qualification'
    minor=employee.minor(shift.start.date())
    birth=datetime.fromisoformat(a['geburtsdatum']).date()
    age=shift.start.year-birth.year-((shift.start.month,shift.start.day)<(birth.month,birth.day))
    if age<15: return 'child_excluded'
    if minor and (not policy['include_minors'] or employee.id not in policy['confirmed_youth_eligibility']): return 'youth_unconfirmed'
    if minor:
        if shift.start.date()!=shift.end.date() or shift.start.hour<policy['minor_earliest_hour'] or shift.end>datetime.combine(shift.start.date(),time(policy['minor_latest_hour'])): return 'minor_hours'
        if shift.start.weekday()>=5 or shift.start.date().isoformat() in policy['holidays']: return 'minor_weekend_holiday'
    day=shift.start.date()
    while day<=shift.end.date():
        midnight=datetime.combine(day,time())
        if overlap(shift.start,shift.end,midnight,midnight+timedelta(days=1)):
            if day.weekday()>=5 and a.get('wochenendverfuegbar_grundsaetzlich')!='Ja': return 'weekend'
        day+=timedelta(days=1)
    if a.get('bereitschaft_nachtschicht')!='Ja' and has_night_work(shift.start_utc,shift.end_utc):
        return 'night_consent'
    if not contains_interval(weekly_intervals(employee,'Verfügbarkeit',shift.start,shift.end),shift.start,shift.end): return 'availability'
    for absence in employee.details.get('Abwesenheiten',[]):
        if absence['status']=='Genehmigt':
            begin=datetime.combine(datetime.fromisoformat(absence['von']).date(),time())
            finish=datetime.combine(datetime.fromisoformat(absence['bis']).date()+timedelta(days=1),time())
            if overlap(shift.start,shift.end,begin,finish): return 'approved_absence'
    for begin,finish in context.unavailable.get(employee.id,[]):
        if overlap(shift.start,shift.end,begin,finish): return 'scenario_unavailable'
    # Konservative Schultagssperre: keine fehlenden Schul-/Wegeanrechnungen erfinden.
    if employee.details.get('Schulzeiten'):
        school_days={begin.date() for begin,_ in weekly_intervals(employee,'Schulzeiten',shift.start,shift.end)}
        if shift.start.date() in school_days or (shift.end.time()!=time() and shift.end.date() in school_days): return 'school_day'
    if a.get('arbeit_auf_abruf')=='Ja':
        calls=employee.details.get('Abrufvereinbarungen',[])
        if len(calls)!=1: return 'missing_on_call_contract'
        call=calls[0]
        if shift.start.date()<datetime.fromisoformat(call['gueltig_ab']).date(): return 'on_call_validity'
        if shift.start_utc-int(now.timestamp()//60)<int(call['gesetzliche_ankundigungsfrist_tage'])*1440: return 'on_call_notice'
        if shift.minutes<float(call['vereinbarte_mindest_einsatzdauer_stunden'])*60: return 'on_call_min_duration'
        if not contains_interval(weekly_intervals(employee,'Abruf-Referenzfenster',shift.start,shift.end),shift.start,shift.end): return 'on_call_reference'
    if shift.minutes>policy['minor_daily_minutes' if minor else 'adult_daily_minutes']: return 'daily_limit'
    pauses=sum(utc_minute(b)-utc_minute(a) for a,b in shift.breaks)
    required=0
    if minor and shift.minutes>policy['minor_break_threshold_minutes']:
        required=policy['minor_long_break_minutes'] if shift.minutes>360 else policy['minor_short_break_minutes']
    elif not minor and shift.minutes>policy['adult_break_threshold_minutes']: required=policy['adult_break_minutes']
    if pauses<required: return 'break_duration'
    max_cont=policy['minor_max_continuous_minutes' if minor else 'adult_max_continuous_minutes']
    if any(utc_minute(b)-utc_minute(a)>max_cont for a,b in shift.work): return 'continuous_work'
    if any(utc_minute(b)-utc_minute(a)<15 for a,b in shift.breaks): return 'short_break'
    if minor and any((utc_minute(a)-shift.start_utc)<60 or (shift.end_utc-utc_minute(b))<60 for a,b in shift.breaks): return 'minor_break_position'
    return None


def incompatible(first,second,employee,policy):
    a,b=sorted([first.shift,second.shift],key=lambda s:s.start_utc)
    rest=policy['minor_rest_minutes' if employee.minor(a.start.date()) else 'adult_rest_minutes']
    if a.branch!=b.branch:
        route=policy['confirmed_mobility'].get(f'{employee.id}|{a.branch}|{b.branch}')
        if not route or not route.get('confirmed_by') or not route.get('available_confirmed'): return True
        rest+=route['minutes']
    return b.start_utc<max(a.end_utc+rest,a.start_utc+policy['minimum_start_gap_minutes'])


def preference_penalty(employee,shift):
    text=employee.attributes.get('praferenz','')
    if 'Früh-/Mittags' in text and shift.start.hour>=15: return 1
    if 'Spät' in text and shift.start.hour<12: return 1
    return 0
