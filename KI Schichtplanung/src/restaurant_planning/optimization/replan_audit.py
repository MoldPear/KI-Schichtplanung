"""Phase 4: vom Suchmodell getrennte Prüfung und zeitgenaue Ausfallbilanz."""
from collections import defaultdict
from datetime import datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo

from .domain import PlanningContext, utc_minute
from .eligibility import eligibility, incompatible, overlap, week_cap


def local_time(value):
    """Alle internen Intervalle sind lokale, eindeutig auflösbare Berlin-Zeiten."""
    if not isinstance(value, datetime):
        raise ValueError('Zeitpunkte müssen datetime-Werte sein')
    if value.tzinfo is not None:
        value=value.astimezone(ZoneInfo('Europe/Berlin')).replace(tzinfo=None)
    if value.second or value.microsecond or value.minute % 15:
        raise ValueError('Phase 4 benötigt Zeitpunkte auf dem 15-Minuten-Raster')
    utc_minute(value)
    return value


def monday(day):
    return day-timedelta(days=day.weekday())


def footprint(assignment):
    """Netto-Minuten pro Kalendertag; Dienste können über Montag 00:00 reichen."""
    s=assignment.shift; daily=defaultdict(int)
    day=s.start.date()
    while day<=s.end.date():
        begin=datetime.combine(day,time()); end=begin+timedelta(days=1)
        for a,b in s.work:
            if overlap(a,b,begin,end):
                daily[day]+=utc_minute(min(b,end))-utc_minute(max(a,begin))
        day+=timedelta(days=1)
    return dict(daily)


def workdays(assignment):
    s=assignment.shift; result=[]; day=s.start.date()
    while datetime.combine(day,time())<s.end:
        result.append(day); day+=timedelta(days=1)
    return result


def effective_work(assignment,absences):
    """Arbeitsanteile außerhalb [Ausfallbeginn, Ausfallende), ohne Schichtmutation."""
    work=list(assignment.shift.work)
    for begin,end in absences.get(assignment.employee,[]):
        remaining=[]
        for a,b in work:
            if not overlap(a,b,begin,end):
                remaining.append((a,b)); continue
            if a<begin: remaining.append((a,min(b,begin)))
            if end<b: remaining.append((max(a,end),b))
        work=remaining
    return tuple(work)


def coverage(problem,assignments,absences=None):
    absences=absences or {}; by_branch=defaultdict(list)
    for a in assignments:
        by_branch[a.shift.branch].append((a,effective_work(a,absences)))
    rows=[]
    for slot in problem['slots']:
        active=[a for a,work in by_branch[slot.branch]
                if any(begin<=slot.start and end>=slot.end for begin,end in work)]
        roles={r:sum(a.role==r for a in active) for r in slot.roles}
        row=dict(branch_id=slot.branch,start=slot.start.isoformat(),end=slot.end.isoformat(),
                 slot_hours=(utc_minute(slot.end)-utc_minute(slot.start))/60,
                 required=slot.demand,minimum=slot.minimum,assigned=len(active),
                 shortage=max(0,slot.demand-len(active)),
                 minimum_shortage=max(0,slot.minimum-len(active)),
                 role_shortage=sum(max(0,n-roles[r]) for r,n in slot.roles.items()),
                 **{f'role_{r}':n for r,n in roles.items()})
        row['complete']=row['shortage']==row['minimum_shortage']==row['role_shortage']==0
        rows.append(row)
    return rows


def personnel_errors(state,chosen,check_contract=True):
    """Kein Solveraufruf: Regeln direkt auf ausgegebenen und festen Diensten prüfen.

    Bereits kommunizierte Originaldienste behalten ihren ursprünglichen
    Ankündigungszeitpunkt. Neue Dienste müssen am Ausfall-Meldezeitpunkt zulässig
    sein. Krankheitsanteile zählen nie zur Deckung; für Obergrenzen und Ruhezeiten
    bleiben die vollständigen alten Dienstintervalle konservativ reserviert.
    """
    p=state['problem']; policy=p['policy']; errors=[]
    if policy.get('strategy')=='c10_v1':
        from .c10_audit import errors as resource_errors
        errors=resource_errors(p,chosen,absences=state['absences'],original_keys=state['original_by_key'],
            incident=state['now_aware'],fixed=state['boundary']+list(p['context'].locked),check_contract=check_contract)
        chosen_by={a.key:a for a in chosen}
        for key,a in state['fixed_by_key'].items():
            if chosen_by.get(key)!=a: errors.append('protected_assignment_changed')
        allowed={**state['original_by_key'],**state['candidate_by_key']}
        for a in chosen:
            if allowed.get(a.key)!=a: errors.append('outside_candidate_space')
        return sorted(set(errors))
    originals=state['original_by_key']; selected={a.key:a for a in chosen}
    if len(selected)!=len(chosen): errors.append('duplicate_assignment')
    for key,a in state['fixed_by_key'].items():
        if selected.get(key)!=a: errors.append(f'{key}: protected_assignment_changed')
    all_items=list(chosen)+list(state['boundary'])
    if len({a.key for a in all_items})!=len(all_items): errors.append('duplicate_boundary_assignment')
    grouped=defaultdict(list)
    for a in all_items:
        e=p['employees'].get(a.employee)
        if e is None:
            errors.append(f'{a.employee}: unknown_employee'); continue
        old=originals.get(a.key)
        if old is not None and old!=a: errors.append(f'{a.key}: original_assignment_tampered')
        boundary=a.key in state['boundary_by_key']
        if boundary and state['boundary_by_key'][a.key]!=a:
            errors.append(f'{a.key}: boundary_assignment_tampered')
        if old is not None or boundary:
            # Existing commitments are not newly announced at the incident time.
            notice=p['now']
            if boundary:
                notice=datetime.fromtimestamp(min(notice.timestamp(),a.shift.start_utc*60-60),timezone.utc)
            context=p['context']
        else:
            if a.key not in state['candidate_by_key'] or state['candidate_by_key'][a.key]!=a:
                errors.append(f'{a.key}: outside_candidate_space')
            notice=state['now_aware']; context=state['new_context']
        reason=eligibility(e,a.shift,a.role,policy,notice,context)
        if reason: errors.append(f'{a.key}: {reason}')
        grouped[a.employee].append(a)
    # Check complete known work history in each touched ISO week, not start-week totals.
    for identifier,items in grouped.items():
        e=p['employees'][identifier]; daily=defaultdict(int); days=set()
        for a in items:
            for day,amount in footprint(a).items(): daily[day]+=amount
            days.update(workdays(a))
        weekly=defaultdict(int)
        for day,amount in daily.items():
            weekly[monday(day)]+=amount
            limit=policy['minor_daily_minutes' if e.minor(day) else 'adult_daily_minutes']
            if amount>limit: errors.append(f'{identifier}: daily_limit:{day}')
        for week,amount in weekly.items():
            if amount>week_cap(e,policy,week): errors.append(f'{identifier}: weekly_limit:{week}')
        for week in {monday(d) for d in days}:
            in_week={d for d in days if monday(d)==week}; minor=e.minor(week)
            if len(in_week)>policy['minor_max_workdays' if minor else 'adult_max_workdays']:
                errors.append(f'{identifier}: max_workdays:{week}')
            if any(d.weekday()==6 for d in in_week) and not minor:
                begin=datetime.combine(week,time())
                if not any(all(not overlap(a.shift.start,a.shift.end,begin+timedelta(days=d),
                           begin+timedelta(days=d,minutes=policy['sunday_replacement_rest_minutes']))
                           for a in items) for d in range(6)):
                    errors.append(f'{identifier}: sunday_replacement:{week}')
        for pos,a in enumerate(items):
            if any(incompatible(a,b,e,policy) for b in items[pos+1:]):
                errors.append(f'{identifier}: overlap_or_rest')
    if check_contract and policy['enforce_contract_minimum']:
        for e in p['employees'].values():
            if e.home not in {s.branch for s in p['slots']}: continue
            minutes=sum(amount for a in grouped[e.id] for day,amount in footprint(a).items()
                        if monday(day)==p['start'].date())
            lower=round(float(e.attributes.get('flex_untergrenze_stunden',e.target/60))*60)
            if minutes<lower: errors.append(f'{e.id}: contract_minimum')
    return sorted(set(errors))


def comparison(state,chosen):
    p=state['problem']; old=state['original']; absences=state['absences']
    before=coverage(p,old+state['boundary']); outage=coverage(p,old+state['boundary'],absences)
    after=coverage(p,list(chosen)+state['boundary'],absences)
    rows=[]
    c10 = p['policy'].get('strategy') == 'c10_v1'
    for slot,a,b,c in zip(p['slots'],before,outage,after):
        row=dict(c,original_assigned=a['assigned'],outage_assigned=b['assigned'])
        for field in ['shortage','minimum_shortage','role_shortage']:
            row[f'original_{field}']=a[field]; row[f'outage_{field}']=b[field]
            row[f'additional_{field}']=max(0,c[field]-a[field])
            row[f'restored_{field}']=max(0,b[field]-c[field])
            row[f'improved_original_{field}']=max(0,a[field]-c[field])
        if c10:
            for prefix in ('additional', 'restored', 'improved_original'):
                row[f'{prefix}_role_shortage'] = 0
            for role, target in slot.roles.items():
                original, lost, repaired = (
                    max(0, target - counts[f'role_{role}']) for counts in (a,b,c)
                )
                row[f'shortage_{role}'] = repaired
                for prefix, delta in [('additional', repaired-original),
                                      ('restored', lost-repaired),
                                      ('improved_original', original-repaired)]:
                    row[f'{prefix}_shortage_{role}'] = max(0, delta)
                    row[f'{prefix}_role_shortage'] += max(0, delta)
        rows.append(row)
    def hours(field): return sum(r[field]*r['slot_hours'] for r in rows)
    oldkeys={a.key for a in old}; newkeys={a.key for a in chosen}
    def minutes(a):
        return sum(n for day,n in footprint(a).items() if p['start'].date()<=day<p['end'].date())
    required=hours('required'); nominal=sum(minutes(a) for a in list(chosen)+state['boundary'])/60
    effective=sum(utc_minute(min(b,p['end']))-utc_minute(max(a,p['start']))
                  for item in list(chosen)+state['boundary'] for a,b in effective_work(item,absences)
                  if overlap(a,b,p['start'],p['end']))/60
    # Integer cent-minutes match the base plan even at half-cent boundaries.
    original_cost=round(sum(minutes(a)*p['employees'][a.employee].wage_cents for a in old+state['boundary'])/60)/100
    cost=round(sum(minutes(a)*p['employees'][a.employee].wage_cents for a in list(chosen)+state['boundary'])/60)/100
    metrics=dict(required_staff_hours=required,
        original_uncovered_hours=hours('original_shortage'),
        original_covered_hours=required-hours('original_shortage'),
        outage_uncovered_hours=hours('outage_shortage'),
        outage_added_gap_hours=hours('outage_shortage')-hours('original_shortage'),
        uncovered_staff_hours=hours('shortage'),covered_staff_hours=required-hours('shortage'),
        additional_gap_hours=hours('additional_shortage'),restored_hours=hours('restored_shortage'),
        original_gap_improvement_hours=hours('improved_original_shortage'),
        remaining_minimum_gap_hours=hours('minimum_shortage'),remaining_role_gap_hours=hours('role_shortage'),
        original_minimum_gap_hours=hours('original_minimum_shortage'),
        additional_minimum_gap_hours=hours('additional_minimum_shortage'),
        original_role_gap_hours=hours('original_role_shortage'),
        additional_role_gap_hours=hours('additional_role_shortage'),
        coverage_ratio=(required-hours('shortage'))/required if required else 1,
        added_assignments=len(newkeys-oldkeys),removed_assignments=len(oldkeys-newkeys),
        changed_assignments=len(oldkeys^newkeys),absence_affected_duties=len(state['affected_keys']),
        changed_duties_including_absence=len(oldkeys^newkeys)+len(state['affected_keys']),
        original_staff_hours=sum(minutes(a) for a in old+state['boundary'])/60,
        staff_hours=nominal,effective_staff_hours=effective,absence_hours=nominal-effective,
        original_wage_cost_eur=original_cost,wage_cost_eur=cost,cost_delta_eur=round(cost-original_cost,2),
        personnel_rule_violations=0,rule_violations=0,shifts=len(chosen))
    if c10:
        for role in p['policy']['role_requirements']:
            metrics[f'additional_{role}_gap_hours'] = sum(
                row.get(f'additional_shortage_{role}', 0)*row['slot_hours'] for row in rows
            )
    return rows,metrics


def audit_replan(state,result):
    """Auch exportierte Kennzahlen und die Behauptung einer vollständigen Lösung prüfen."""
    chosen=result['assignments']; errors=personnel_errors(state,chosen)
    rows,metrics=comparison(state,chosen)
    # No moving shortages to other periods or sacrificing an existing mandatory role.
    for slot,row in zip(state['problem']['slots'],rows):
        if row['shortage']>row['outage_shortage'] or row['minimum_shortage']>row['outage_minimum_shortage']:
            errors.append(f"{row['start']}: worsened_existing_coverage")
        outage=coverage(dict(state['problem'],slots=[slot]),state['original']+state['boundary'],state['absences'])[0]
        for role in slot.roles:
            if min(row[f'role_{role}'],slot.roles[role])<min(outage[f'role_{role}'],slot.roles[role]):
                errors.append(f"{row['start']}: worsened_role_{role}")
    for field,value in metrics.items():
        if abs(result['metrics'].get(field,float('inf'))-value)>1e-7:
            errors.append(f'{field}: metric_mismatch')
    if result['coverage']!=rows: errors.append('coverage_mismatch')
    complete=bool(rows) and all(r['complete'] for r in rows)
    if result.get('complete')!=complete or (result.get('status')=='COMPLETE')!=complete:
        errors.append('false_complete_status')
    if result.get('legally_released') is not False: errors.append('false_legal_release')
    if 'plan' in result:
        by_key={a.key:a for a in chosen}; plan=result['plan']
        if len(plan)!=len(chosen) or {r['shift_key'] for r in plan}!=set(by_key):
            errors.append('export_plan_mismatch')
        for row in plan:
            a=by_key.get(row['shift_key'])
            if a is None: continue
            work=effective_work(a,state['absences'])
            expected=[[b.isoformat(),e.isoformat()] for b,e in work]
            if row.get('effective_work_intervals')!=expected: errors.append('export_illness_coverage_mismatch')
            if row.get('effective_hours')!=sum(utc_minute(e)-utc_minute(b) for b,e in work)/60:
                errors.append('export_effective_hours_mismatch')
            if row.get('protected')!=(a.key in state['fixed_by_key']): errors.append('export_protection_mismatch')
            expected_illness=[[b.isoformat(),e.isoformat()] for b,e in state['absences'].get(a.employee,[])]
            if row.get('illness_intervals')!=expected_illness: errors.append('export_illness_intervals_mismatch')
            if row.get('illness_affected')!=(a.key in state['affected_keys']): errors.append('export_illness_flag_mismatch')
            if row.get('explicitly_promised')!=(a.key in state['protected_keys']): errors.append('export_promise_mismatch')
        expected_absences={k:[[b.isoformat(),e.isoformat()] for b,e in v] for k,v in state['absences'].items()}
        if result.get('absences')!=expected_absences: errors.append('export_absences_mismatch')
        if result.get('incident_now')!=state['now'].isoformat(): errors.append('export_incident_time_mismatch')
    return dict(errors=sorted(set(errors)),complete=complete,checked_assignments=len(chosen),
                checked_boundary_assignments=len(state['boundary']),checked_slots=len(rows),
                boundary_context_complete=state['boundary_complete'])
