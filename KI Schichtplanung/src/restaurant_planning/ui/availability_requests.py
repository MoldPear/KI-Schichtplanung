"""Non-operational availability enquiries; never alter personnel or candidate pools.

The planning context has aggregate weekly leave credits, not a transactional
leave/consent ledger. Even a documented confirmation remains outside scheduling.
An isolated diagnostic copy may test a wider availability window; it is never
returned as the workspace's problem or accepted by Workspace.preview/apply.
"""
from copy import copy,deepcopy
from datetime import datetime,timezone
from uuid import uuid4

from restaurant_planning.optimization.domain import Assignment
from restaurant_planning.optimization.eligibility import DAYS
from .manual_state import personnel_errors,timestamp
from .manual_options import exclusion_reason

STATUSES={'requested':'Anfrage dokumentiert · nicht versendet',
          'confirmed':'Bestätigung dokumentiert · nicht eingeplant',
          'rejected':'Abgelehnt · nicht eingeplant'}


def records(workspace):
    return deepcopy(getattr(workspace,'availability_requests',[]))


def assess(workspace,assignment,baseline=None,known=None):
    p=workspace.problem; person=assignment.employee
    if person not in p['employees']:
        return dict(category='C',reason='Person gehört nicht zur Personalbasis.')
    if not p['start']<=assignment.shift.start<assignment.shift.end<=p['end']:
        return dict(category='C',reason='Dienst liegt außerhalb der Planwoche.')
    if baseline is None: baseline=personnel_errors(p,workspace.result['assignments'])
    if baseline: return dict(category='C',reason='Die Arbeitsversion muss zuerst die Personalregelprüfung bestehen.')
    original=p['employees'][person]
    context=copy(p['context'])
    context.locked=[a for a in context.locked if a.employee==person]
    context.reserve=[a for a in context.reserve if a.employee==person]
    context.leave_credits={k:v for k,v in context.leave_credits.items() if k==person}
    current=[a for a in workspace.result['assignments'] if a.employee==person]
    scoped=dict(p,employees={person:original},context=context,assignments=[*current,assignment])
    errors=personnel_errors(scoped,[*current,assignment])
    if not errors:
        actual=known.get(assignment.key) if known is not None else next((a for a in p['assignments'] if a.key==assignment.key),None)
        if actual==assignment: return dict(category='A',reason='Regulär geprüfter Dienst.')
        return dict(category='C',reason='Kein regulär geprüfter Dienstvorschlag im Kandidatenraum.')
    # Only a weekly availability window is inspected, never consent flags,
    # approved absences, credits, school rules, contracts or other hard limits.
    if not any(': availability' in error for error in errors):
        return dict(category='C',reason=exclusion_reason(errors))
    employee=deepcopy(original)
    employee.details.setdefault('Verfügbarkeit',[]).append(dict(
        wochentag=DAYS[assignment.shift.start.weekday()],
        verfuegbar_ab=assignment.shift.start.strftime('%H:%M'),
        verfuegbar_bis=assignment.shift.end.strftime('%H:%M'),
        bis_folgetag='Ja' if assignment.shift.end.date()>assignment.shift.start.date() else 'Nein',
        effective_from=assignment.shift.start.date().isoformat()))
    inspected=dict(scoped,employees={person:employee})
    blocked=personnel_errors(inspected,[*current,assignment])
    if blocked:
        return dict(category='C',reason=exclusion_reason(blocked))
    windows=[r for r in original.details.get('Verfügbarkeit',[]) if r['wochentag']==DAYS[assignment.shift.start.weekday()]]
    restriction='; '.join(f"{r['wochentag']} {r['verfuegbar_ab']}–{r['verfuegbar_bis']}" for r in windows) or 'Kein Verfügbarkeitsfenster für diesen Wochentag dokumentiert'
    return dict(category='B',reason='Die dokumentierte Verfügbarkeit deckt diesen Dienst nicht ab.',restriction=restriction,
                usable=False,assignment=assignment)


def diagnose(workspace,need,direct_people=(),limit=12):
    p=workspace.problem; roles={r for r,n in need['roles'].items() if n}
    templates={}
    for a in p['assignments']:
        if a.shift.branch!=need['slot'].branch or not a.shift.covers(need['slot']) or (roles and a.role not in roles): continue
        templates.setdefault((a.shift.start,a.shift.end,a.shift.breaks,a.role),(a.shift,a.role))
    ordered=sorted(templates.values(),key=lambda pair:(pair[0].end<need['end'],pair[0].minutes,abs((pair[0].start-need['slot'].start).total_seconds()),pair[1]))[:limit]
    baseline=personnel_errors(p,workspace.result['assignments'])
    known={a.key:a for a in p['assignments']}
    b=[]; c=[]
    for person in sorted(set(p['employees'])-set(direct_people)):
        reasons=set()
        for shift,role in ordered:
            option=assess(workspace,Assignment(person,shift,role),baseline,known)
            if option['category']=='B': b.append(option); break
            reasons.add(option['reason'])
        else:
            c.append(dict(person=person,reason='; '.join(sorted(reasons)) or 'Keine passende geprüfte Dienstvorlage vorhanden.'))
    return dict(requestable=b,blocked=c,templates_checked=len(ordered),usable=False)


def create_request(workspace,assignment,*,reason,requested_by):
    if not reason.strip() or not requested_by.strip():
        raise ValueError('Bitte Grund und verantwortliche Person für die Anfrage angeben.')
    checked=assess(workspace,assignment)
    if checked['category']!='B':
        raise ValueError('Für diesen Dienst kann keine reine Verfügbarkeitsanfrage erfasst werden: '+checked['reason'])
    item=dict(id=uuid4().hex,assignment=assignment,status='requested',usable=False,evidence_independently_verified=False,
              reason=reason.strip(),requested_by=requested_by.strip(),restriction=checked['restriction'],
              history=[dict(at=timestamp(),action='requested',by=requested_by.strip())])
    items=deepcopy(getattr(workspace,'availability_requests',[])); items.append(item)
    workspace.availability_requests=items
    return item['id']


def record_decision(workspace,identifier,decision,*,responsible,note,employee_confirmed=False,
                    manager_confirmed=False,employee_evidence='',confirmed_at=None):
    if decision not in ('confirmed','rejected'): raise ValueError('Bitte Bestätigung oder Ablehnung auswählen.')
    if not responsible.strip() or not note.strip(): raise ValueError('Bitte verantwortliche Freigabe und Begründung dokumentieren.')
    if decision=='confirmed':
        if employee_confirmed is not True or manager_confirmed is not True or not employee_evidence.strip() or not isinstance(confirmed_at,datetime):
            raise ValueError('Bestätigung unvollständig: Mitarbeiterzustimmung, Nachweis, Datum und verantwortliche Freigabe sind erforderlich.')
        if confirmed_at.tzinfo is None:
            from zoneinfo import ZoneInfo
            confirmed_at=confirmed_at.replace(tzinfo=ZoneInfo('Europe/Berlin'))
        if confirmed_at>datetime.now(timezone.utc): raise ValueError('Das Bestätigungsdatum darf nicht in der Zukunft liegen.')
    items=deepcopy(getattr(workspace,'availability_requests',[]))
    item=next((r for r in items if r['id']==identifier),None)
    if item is None: raise ValueError('Anfrage in dieser Arbeitsversion nicht gefunden.')
    if item['status']=='rejected': raise ValueError('Die Anfrage wurde bereits abgelehnt. Bei Bedarf eine neue Anfrage erfassen.')
    if item['status']=='confirmed' and decision=='confirmed': raise ValueError('Die Bestätigung ist bereits dokumentiert.')
    current=assess(workspace,item['assignment'])
    item.update(status=decision,usable=False,current_check=current['category'],current_reason=current['reason'])
    item['history'].append(dict(at=timestamp(),action=decision,by=responsible.strip(),note=note.strip(),
        employee_confirmed=bool(employee_confirmed),manager_confirmed=bool(manager_confirmed),
        employee_evidence=employee_evidence.strip() if decision=='confirmed' else '',
        confirmed_at=confirmed_at.isoformat() if decision=='confirmed' else None))
    workspace.availability_requests=items


def export_records(workspace):
    data=records(workspace)
    for row in data:
        a=row.pop('assignment')
        row.update(employee=a.employee,branch=a.shift.branch,start=a.shift.start.isoformat(),end=a.shift.end.isoformat(),role=a.role)
    return dict(timezone='Europe/Berlin',operational_changes_supported=False,evidence_independently_verified=False,organizationally_confirmed_plan=False,requests=data)
