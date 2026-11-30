"""Readable, deliberately unconfirmed schedule-change proposals."""
from collections import defaultdict
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st

from restaurant_planning.optimization.replan_audit import effective_work,comparison,coverage
from .theme import number

ROLES={'KASSE':'Kasse','KUECHE':'Küche','SERVICE':'Service'}


def local(value):
    return value.astimezone(ZoneInfo('Europe/Berlin')).replace(tzinfo=None) if value.tzinfo else value


def interval(begin,end):
    begin,end=local(begin),local(end)
    return f'{begin:%d.%m.%Y} · {begin:%H:%M}–{end:%H:%M}'+(' (+1)' if end.date()!=begin.date() else '')


def duty_text(a):
    pauses=', '.join(f'{local(s):%H:%M}–{local(e):%H:%M}' for s,e in a.shift.breaks) or 'keine vorgesehen'
    return interval(a.shift.start,a.shift.end)+f' · {ROLES.get(a.role,a.role)} · Pause: {pauses}'


def duty_rows(problem,assignments,branches=None):
    branches=branches or {}
    return pd.DataFrame([{'Mitarbeitende':problem['employees'][a.employee].attributes['vorname']+' '+problem['employees'][a.employee].attributes['nachname'],
        'Restaurant':branches.get(a.shift.branch,a.shift.branch),'Zeitraum':interval(a.shift.start,a.shift.end),
        'Aufgabe':ROLES.get(a.role,a.role),
        'Pause':', '.join(f'{local(s):%H:%M}–{local(e):%H:%M}' for s,e in a.shift.breaks) or 'keine vorgesehen',
        'Nettoarbeitszeit (Stunden)':a.shift.minutes/60} for a in assignments])


def as_proposal(result):
    if (result.get('organizational_status')=='unconfirmed_proposal' and result.get('organizationally_confirmed') is False
            and result.get('employee_consent_documented') is False and result.get('management_approval_documented') is False):
        return result
    return dict(result,organizational_status='unconfirmed_proposal',organizationally_confirmed=False,
                employee_consent_documented=False,management_approval_documented=False)


def changes(state,result):
    old={a.key:a for a in state['original']}; new={a.key:a for a in result['assignments']}
    before=defaultdict(list); after=defaultdict(list)
    for key,a in old.items():
        if key not in new: before[a.employee].append(a)
    for key,a in new.items():
        if key not in old: after[a.employee].append(a)
    original_people={a.employee for a in old.values()}
    rows=[]
    for person in sorted(set(before)|set(after)):
        left=sorted(before[person],key=lambda a:a.shift.start)
        right=sorted(after[person],key=lambda a:a.shift.start)
        kind=('Neu eingeplante Person' if person not in original_people else
              'Dienst geändert – bereits eingeplant' if left and right else
              'Zusätzlicher Dienst – bereits eingeplant' if right else 'Dienst entfällt')
        # Display a group, not an invented one-to-one match when several duties change.
        delta=(sum(a.shift.minutes for a in right)-sum(a.shift.minutes for a in left))/60
        highlights=[]
        if len(left)==len(right)==1:
            a,b=left[0],right[0]
            if local(a.shift.start)!=local(b.shift.start): highlights.append(f'Beginn: {local(a.shift.start):%d.%m. %H:%M} → {local(b.shift.start):%d.%m. %H:%M}')
            if local(a.shift.end)!=local(b.shift.end): highlights.append(f'Ende: {local(a.shift.end):%d.%m. %H:%M} → {local(b.shift.end):%d.%m. %H:%M}')
            if a.shift.breaks!=b.shift.breaks:
                old_breaks=', '.join(f'{local(lo):%H:%M}–{local(hi):%H:%M}' for lo,hi in a.shift.breaks) or 'keine'
                new_breaks=', '.join(f'{local(lo):%H:%M}–{local(hi):%H:%M}' for lo,hi in b.shift.breaks) or 'keine'
                highlights.append(f'Pause: {old_breaks} → {new_breaks}')
            if a.role!=b.role: highlights.append(f'Rollenwechsel: {ROLES.get(a.role,a.role)} → {ROLES.get(b.role,b.role)}')
            if a.shift.branch!=b.shift.branch: highlights.append('Restaurantwechsel')
        rows.append(dict(person=person,kind=kind,before=left,after=right,net_delta=delta,highlights=highlights))
    return rows


def coverage_effect(state,result):
    rows,metrics=comparison(state,result['assignments'])
    before=coverage(state['problem'],state['original']+state['boundary'])
    new_gaps=[]
    for slot,row,old in zip(state['problem']['slots'],rows,before,strict=True):
        if (any(row[k]>row['original_'+k] for k in ('shortage','minimum_shortage','role_shortage')) or
                any(min(n,row['role_'+role])<min(n,old['role_'+role]) for role,n in slot.roles.items())):
            new_gaps.append(row)
    return dict(metrics=metrics,new_gaps=new_gaps,complete=bool(rows) and all(row['complete'] for row in rows))


def outcome(state,result):
    """Compare the incident with its original coverage, not with all weekly gaps."""
    p=state['problem']
    before=coverage(p,state['original']+state['boundary'])
    outage=coverage(p,state['original']+state['boundary'],state['absences'])
    after=coverage(p,result['assignments']+state['boundary'],state['absences'])
    stages=[]
    for label,rows in [('Ursprünglicher Plan',before),('Nach Ausfall · ohne Ersatz',outage),('Nach Neuplanung',after)]:
        required=sum(r['required']*r['slot_hours'] for r in rows)
        missing=sum(r['shortage']*r['slot_hours'] for r in rows)
        stages.append(dict(label=label,coverage_ratio=(required-missing)/required if required else 1.,open_hours=missing,
                           role_hours=sum(r['role_shortage']*r['slot_hours'] for r in rows),
                           minimum_hours=sum(r['minimum_shortage']*r['slot_hours'] for r in rows)))
    totals=dict(lost_staff=0.,remaining_staff=0.,restored_staff=0.,lost_roles=0.,remaining_roles=0.,restored_roles=0.,lost_minimum=0.,restored_minimum=0.,remaining_minimum=0.)
    windows=[]
    for slot,old,lost,new in zip(p['slots'],before,outage,after,strict=True):
        hours=old['slot_hours']
        staff_lost=max(0,min(slot.demand,old['assigned'])-min(slot.demand,lost['assigned']))
        staff_remaining=max(0,min(slot.demand,old['assigned'])-min(slot.demand,new['assigned']))
        staff_restored=min(staff_lost,max(0,min(slot.demand,new['assigned'])-min(slot.demand,lost['assigned'])))
        role_lost=role_remaining=role_restored=0
        role_gaps={}
        for role,target in slot.roles.items():
            a,b,c=(min(target,row['role_'+role]) for row in (old,lost,new))
            role_lost+=max(0,a-b); role_remaining+=max(0,a-c)
            role_gaps[role]=max(0,a-c)
            role_restored+=min(max(0,a-b),max(0,c-b))
        a,b,c=(min(slot.minimum,row['assigned']) for row in (old,lost,new))
        minimum=max(0,a-c)
        minimum_lost=max(0,a-b)
        minimum_restored=min(minimum_lost,max(0,c-b))
        for key,value in [('lost_staff',staff_lost),('remaining_staff',staff_remaining),('restored_staff',staff_restored),
                          ('lost_roles',role_lost),('remaining_roles',role_remaining),('restored_roles',role_restored),('remaining_minimum',minimum),('lost_minimum',minimum_lost),('restored_minimum',minimum_restored)]:
            totals[key]+=value*hours
        if staff_remaining or role_remaining or minimum:
            windows.append(dict(branch=slot.branch,start=slot.start,end=slot.end,missing=staff_remaining,roles=role_remaining,role_gaps=role_gaps,minimum=minimum,hours=staff_remaining*hours))
    merged=[]
    for item in sorted(windows,key=lambda w:(w['branch'],w['start'])):
        if merged and all(merged[-1][k]==item[k] for k in ('branch','missing','role_gaps','minimum')) and merged[-1]['end']==item['start']:
            merged[-1]['end']=item['end']; merged[-1]['hours']+=item['hours']
        else: merged.append(dict(item))
    remaining=totals['remaining_staff']+totals['remaining_roles']+totals['remaining_minimum']
    lost=totals['lost_staff']+totals['lost_roles']+totals['lost_minimum']
    restored=totals['restored_staff']+totals['restored_roles']+totals['restored_minimum']
    changeset=changes(state,result)
    new_people=sum(r['kind']=='Neu eingeplante Person' for r in changeset)
    changed_duties=sum(min(len(r['before']),len(r['after'])) for r in changeset
                        if r['kind']=='Dienst geändert – bereits eingeplant')
    added_existing_duties=sum(len(r['after']) for r in changeset
                              if r['kind']=='Zusätzlicher Dienst – bereits eingeplant')
    valid=(result.get('status') in ('COMPLETE','PARTIAL_NOT_RELEASABLE') and
           not result.get('audit',{}).get('errors')) if result.get('status') else True
    fully_covered=bool(after) and all(not row['shortage'] and not row['role_shortage'] and not row['minimum_shortage'] for row in after)
    status=('Keine gültige Neuplanung gefunden' if not valid else
            'Vollständig gedeckt' if fully_covered else 'Teilweise gedeckt')
    totals.update(status=status,valid=valid,fully_covered=fully_covered,new_people=new_people,
                  changed_duties=changed_duties,added_existing_duties=added_existing_duties,
                  changed_people=sum(bool(r['after']) and r['kind']!='Neu eingeplante Person' for r in changeset),
                  windows=merged,stages=stages)
    return totals


def render(state,result,branches):
    p=state['problem']
    summary=outcome(state,result)
    st.subheader('Personalabdeckung im Vergleich')
    for index,(col,stage) in enumerate(zip(st.columns(3),summary['stages'],strict=True)):
        unavailable=index==2 and not summary['valid']
        col.metric(stage['label'],'—' if unavailable else number(stage['coverage_ratio']*100,2,' %'))
        col.caption('keine gültige Berechnung' if unavailable else number(stage['open_hours'],2)+' Personalstunden offen')
    st.markdown('**'+summary['status']+'**')
    st.subheader('Krankheitsausfall')
    selected_people=list(state['absences'])
    for identifier in selected_people:
        employee=p['employees'][identifier]
        name=employee.attributes['vorname']+' '+employee.attributes['nachname']
        duties=[a for a in state['original'] if a.employee==identifier and a.key in state['affected_keys']]
        with st.container(border=True):
            st.markdown(f'**{name}**')
            if not duties:
                st.caption('Kein geplanter Dienst im Ausfallzeitraum betroffen.')
            for a in duties:
                lost=[(max(start,lo),min(end,hi)) for start,end in a.shift.work
                      for lo,hi in state['absences'].get(identifier,[]) if start<hi and lo<end]
                hours=sum((end-start).total_seconds()/3600 for start,end in lost)
                st.write(f"{branches.get(a.shift.branch,a.shift.branch)} · {ROLES.get(a.role,a.role)} · {interval(a.shift.start,a.shift.end)} · {number(hours,2)} Arbeitsstunden entfallen")
                st.caption('Ausfall: '+'; '.join(interval(start,end) for start,end in state['absences'].get(identifier,[])))
    if not summary['valid']:
        st.error('Keine gültige Neuplanung gefunden. Die unabhängige Prüfung hat den Vorschlag nicht bestätigt; es werden keine Ergebnisänderungen angezeigt.')
        return
    st.subheader('Ergebnis der Neuplanung')
    st.write(f"Neu eingeplante Ersatzpersonen: {summary['new_people']} · Geänderte bestehende Dienste: {summary['changed_duties']}")
    baseline,after_stage=summary['stages'][0],summary['stages'][2]
    st.caption('Offene Personalstunden insgesamt: '+number(after_stage['open_hours'],2)+
               ' · im Ausgangsplan: '+number(baseline['open_hours'],2)+
               ' · zusätzliche Lücke durch den Ausfall: '+number(summary['remaining_staff'],2))
    if summary['added_existing_duties']:
        st.caption('Zusätzlich eingeplante Dienste für bereits eingeplante Mitarbeitende: '+str(summary['added_existing_duties']))
    kitchen_absence=any(a.role=='KUECHE' and state['absences'].get(a.employee)
                        for a in state['original'] if a.key in state['affected_keys'])
    if kitchen_absence and summary['status']=='Vollständig gedeckt' and summary['new_people']==0:
        after=coverage(p,result['assignments']+state['boundary'],state['absences'])
        affected_slots=[(slot,row) for slot,row in zip(p['slots'],after,strict=True)
                        if slot.branch in {a.shift.branch for a in state['original'] if a.key in state['affected_keys'] and a.role=='KUECHE'}
                        and any(a.key in state['affected_keys'] and a.role=='KUECHE' and a.shift.branch==slot.branch
                                and a.shift.start<slot.end and slot.start<a.shift.end
                                for a in state['original'])]
        if (affected_slots and summary['restored_staff']>0 and summary['changed_people']>0
                and all(row['role_KUECHE']>=slot.roles.get('KUECHE',0) for slot,row in affected_slots)):
            st.info('Die Küche blieb im betroffenen Zeitraum ausreichend besetzt. Die verbleibende Personallücke wurde durch eine Änderung an einem bereits geplanten Dienst geschlossen; eine neue Ersatzperson kam nicht hinzu.')
    role_gap=after_stage['role_hours']; minimum_gap=after_stage['minimum_hours']
    baseline_role=baseline['role_hours']; baseline_minimum=baseline['minimum_hours']
    if after_stage['open_hours'] or role_gap or minimum_gap:
        st.warning('Offen nach Neuplanung: '+number(after_stage['open_hours'],2,' Personalstunden')+
                   ' · '+number(role_gap,2,' Pflichtrollenstunden')+' · '+number(minimum_gap,2,' Mindestbesetzungsstunden'))
    st.caption('Davon bereits im Ausgangsplan: '+number(baseline['open_hours'],2,' Personalstunden')+
               ', '+number(baseline_role,2,' Pflichtrollenstunden')+' und '+number(baseline_minimum,2,' Mindestbesetzungsstunden')+
               '. Durch den Ausfall zusätzlich: '+number(summary['remaining_staff'],2,' Personalstunden')+
               ', '+number(summary['remaining_roles'],2,' Pflichtrollenstunden')+' und '+number(summary['remaining_minimum'],2,' Mindestbesetzungsstunden')+'.')
    if summary['windows']:
        st.markdown('**Zusätzliche Lücken durch den Ausfall**')
        for window in summary['windows']:
            st.write(branches.get(window['branch'],window['branch'])+' · '+interval(window['start'],window['end'])+
                     f" · {window['missing']} Mitarbeitende fehlen · {number(window['hours'],2)} Personalstunden offen"+
                     (' · '+', '.join(ROLES.get(role,role)+f': {count} offen' for role,count in window['role_gaps'].items() if count) if window['roles'] else '')+
                     (f" · Mindestbesetzung: {window['minimum']} offen" if window['minimum'] else ''))
    st.caption('Änderungsvorschlag · organisatorische Zustimmung und betriebliche Freigabe sind nicht dokumentiert.')
    st.subheader('Vorgeschlagene Änderungen')
    records=changes(state,result)
    visible=[r for r in records if r['after'] or any(a.key not in state['affected_keys'] for a in r['before'])]
    if not visible: st.caption('Keine zusätzlichen oder geänderten Dienste vorgeschlagen.')
    for row in visible:
        e=p['employees'][row['person']]
        st.markdown(f"**{e.attributes['vorname']} {e.attributes['nachname']} · {row['kind']}**")
        a,b=st.columns(2)
        a.caption('Ursprünglicher Dienst'); b.caption('Vorgeschlagener Dienst')
        for col,items in ((a,row['before']),(b,row['after'])):
            if not items: col.write('Kein entsprechender Dienst')
            for item in items: col.write(branches.get(item.shift.branch,item.shift.branch)+' · '+duty_text(item))
        if row['highlights']: st.write(' · '.join(row['highlights']))
        st.caption('Nettoarbeitszeit: '+('+' if row['net_delta']>0 else '')+number(row['net_delta'],2,' Stunden')+' · Organisatorische Bestätigung nicht dokumentiert')
