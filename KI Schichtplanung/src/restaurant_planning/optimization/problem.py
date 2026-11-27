"""Erzeugt denselben Kandidatenraum für CP-SAT und Greedy-Baseline."""
from collections import Counter
from datetime import datetime,timedelta,time
import json
import sqlite3
from .domain import Employee,Shift,Slot,Assignment,PlanningContext,utc_minute
from .eligibility import eligibility,weekly_intervals,merge_intervals,incompatible
from .eligibility import preparation_cache
from .progress import phase


def load_employees(database,as_of=None):
    if as_of is not None:
        from .personnel_basis import load_version
        version=load_version(database,as_of)
        if version is not None: return version
    with sqlite3.connect(database) as db:
        employees={r[0]:Employee(r[0],json.loads(r[1])) for r in db.execute('SELECT mitarbeiter_id,attributes FROM employees')}
        for employee,category,attributes in db.execute('SELECT mitarbeiter_id,category,attributes FROM employee_details'):
            employees[employee].details.setdefault(category,[]).append(json.loads(attributes))
    return employees


def is_open(t,branch,schedule):
    start,end=schedule[branch]; minute=t.hour*60+t.minute
    return start==end or (start<=minute<end if end>start else minute>=start or minute<end)


def build_problem(demand,schedule,employees,policy,start,end,now,context=None,*,_build_candidates=True):
    """[start,end), lokale Mitternacht; ausschließlich zukünftige Schichten."""
    with preparation_cache(),phase('Zulässige Schichten und Zuordnungen ermitteln' if _build_candidates else 'Personalbedarf der Referenzwoche prüfen',.15):
        return _build_problem(demand,schedule,employees,policy,start,end,now,context,_build_candidates=_build_candidates)


def _build_problem(demand,schedule,employees,policy,start,end,now,context=None,*,_build_candidates=True):
    context=context or PlanningContext()
    if start.weekday()!=0 or end-start!=timedelta(days=7): raise ValueError('Diese Version plant eine vollständige Montag–Sonntag-Woche')
    slots=[]
    for r in demand.itertuples():
        t=r.timestamp.to_pydatetime()
        for minute in range(0,240,policy['coverage_step_minutes']):
            s=t+timedelta(minutes=minute)
            if start<=s<end and is_open(s,r.branch_id,schedule):
                # Ungeklärte DST-Rasterpunkte werden ausdrücklich nicht geraten.
                utc_minute(s); utc_minute(s+timedelta(minutes=15))
                slots.append(Slot(r.branch_id,s,s+timedelta(minutes=15),policy['minimum_staff'],int(r.required_staff),dict(policy['role_requirements'])))
    branches=sorted(set(s.branch for s in slots))
    if not _build_candidates:
        # Reference validation reconstructs authoritative inputs and the full
        # demand grid, while retaining the saved candidate universe for repair.
        return dict(slots=slots,assignments=[],employees=employees,policy=policy,context=context,
                    start=start,end=end,now=now,rejected={},schedule=schedule)
    shifts=[]
    rejected=Counter()
    for branch in branches:
        t=start
        while t<end:
            if is_open(t,branch,schedule):
                for net in policy['shift_net_minutes']:
                    variants=([(30,180),(30,240),(60,180),(60,240)] if net>360 else
                              [(0,None),(30,120),(30,180)] if net>270 else [(0,None)])
                    for pause,pause_at in variants:
                        finish=t+timedelta(minutes=net+pause)
                        if finish>end: continue
                        if not all(is_open(t+timedelta(minutes=m),branch,schedule) for m in range(0,net+pause,15)): continue
                        breaks=((t+timedelta(minutes=pause_at),t+timedelta(minutes=pause_at+pause)),) if pause else ()
                        key=f'{branch}|{t.isoformat()}|{finish.isoformat()}|{pause_at}|{pause}'
                        try:
                            shift=Shift(key,branch,t,finish,breaks)
                            _=shift.minutes
                        except ValueError:
                            rejected['dst_template']+=1; continue
                        shifts.append(shift)
                # Nur explizit erlaubte Randfragmente; keine pauschal erfundenen Vortagsschichten.
                if policy['boundary_short_shifts'] and t==start:
                    finish=t
                    while finish<start+timedelta(hours=4) and is_open(finish,branch,schedule): finish+=timedelta(minutes=15)
                    if finish<t+timedelta(hours=4): shifts.append(Shift(f'{branch}|edge|{t.isoformat()}',branch,t,finish))
            t+=timedelta(minutes=policy['start_step_minutes'])
    assignments=[]
    shifts_by_branch={branch:[s for s in shifts if s.branch==branch] for branch in branches}
    reserve_by_employee={identifier:[a for a in context.reserve if a.employee==identifier] for identifier in employees}
    for employee in employees.values():
        role_pool=policy.get('assignment_roles',list(policy['role_requirements']))
        available_roles=[r for r in role_pool if any(q['qualifikation_code']==r and q['status']=='Aktiv' and q['niveau']>=policy['qualification_min_level'] for q in employee.details.get('Qualifikationen',[]))]
        critical=[r for r in available_roles if r in policy['role_requirements']]
        # Additional roles are not staffing obligations. One representative
        # support activity avoids duplicate equivalent shift variables.
        selected_roles=critical or available_roles[:1]
        if not selected_roles:
            rejected['no_independent_task_qualification']+=1
            continue
        windows=merge_intervals(weekly_intervals(employee,'Verfügbarkeit',start,end))
        # Mobility depends only on employee/branch/policy in this build. Keep
        # precisely the same branch and candidate order as the original loop.
        allowed_shifts=(s for branch in branches if mobility_allowed(employee,branch,policy) for s in shifts_by_branch[branch])
        for shift in allowed_shifts:
            # Exact same positive-list semantics as eligibility(), cached across
            # shift variants. No missing availability is synthesized.
            if not any(a<=shift.start and b>=shift.end for a,b in windows):
                rejected['availability_precheck']+=len(selected_roles)
                continue
            for role in selected_roles:
                reason=eligibility(employee,shift,role,policy,now,context)
                if reason: rejected[reason]+=1
                else:
                    item=Assignment(employee.id,shift,role)
                    if policy.get('strategy')=='c10_v1' and any(
                        incompatible(item,b,employee,policy) for b in reserve_by_employee[employee.id]):
                        rejected['held_reserve_conflict']+=1
                    else: assignments.append(item)
    return dict(slots=slots,assignments=assignments,employees=employees,policy=policy,context=context,
                start=start,end=end,now=now,rejected=dict(rejected),schedule=schedule)


def mobility_allowed(employee,branch,policy):
    from .eligibility import mobility
    return mobility(employee,branch,policy)
