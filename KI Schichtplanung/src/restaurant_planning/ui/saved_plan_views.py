"""Compact selector shared by manual editing and illness replanning."""
from datetime import date, datetime, timedelta
import streamlit as st

from .manual_state import open_workspace, saved_plan_catalog
from .scenario_overview import SCENARIO_LABELS

CURRENT='__current_week__'


def label_saved_plan(item,owner):
    week=date.fromisoformat(item['week'][:10])
    end=week+timedelta(days=6)
    saved_at=datetime.fromisoformat(item['saved_at']).astimezone().strftime('%d.%m.%Y %H:%M') if item.get('saved_at') else 'Datum unbekannt'
    origin={'Schnell-Demo':'Schnell-Demo','Gespeicherter Wochenplan':'Schnell-Demo','Automatische Wochenplanung':'Neuberechnung'}.get(item.get('origin'),'manuelle Bearbeitung')
    count=item.get('changes') or 0
    status=('Vorschlag · organisatorisch unbestätigt' if count or item.get('status','').startswith('Änderungsvorschlag')
            else 'Gespeichert · keine betriebliche Freigabe')
    scenario={'original173':'Original173','c10_173':'C10-173','demo199':'Demo199'}.get(owner,owner)
    return f"{item.get('label') or 'Schichtplan'} \u00b7 {week:%d.}\u2013{end:%d.%m.%Y} \u00b7 {scenario}"



def choose_plan(owner,cached,key):
    """Return the current source or a persisted named workspace, without changing either."""
    catalog=saved_plan_catalog(owner)
    options=([CURRENT] if cached and cached[2].get('assignments') else [])+[row['id'] for row in catalog]
    labels={CURRENT:'Aktueller Wochenplan'}
    labels.update({row['id']:label_saved_plan(row,owner) for row in catalog})
    if not options:
        st.info('Noch kein passender Wochenplan. Erstellen oder laden Sie zuerst einen Plan.')
        return CURRENT,None,catalog
    key=f'{key}_{owner}'
    pending=st.session_state.pop(f'_select_saved_plan_after_save_{owner}',None)
    if pending in options:
        st.session_state[key]=pending
    selected=st.session_state.get(key,CURRENT if CURRENT in options else options[0])
    if selected not in options: selected=CURRENT if CURRENT in options else options[0]
    choice=st.selectbox('Meine gespeicherten Schichtpläne',options,index=options.index(selected),
                        format_func=labels.get,key=key)
    if choice==CURRENT:
        if cached:
            start=cached[1].get('start')
            week=start.date() if hasattr(start,'date') else start
            origin='Schnell-Demo' if cached[2].get('reference_plan_used') else 'Neuberechnung'
            if week:
                end=week+timedelta(days=6)
                st.caption(f'Aktueller Wochenplan \u00b7 {origin} \u00b7 Woche {week:%d.%m.}\u2013{end:%d.%m.%Y}')
        return choice,None,catalog
    item=next(row for row in catalog if row['id']==choice)
    st.caption(f"{item.get('saved_at','')} \u00b7 {item.get('origin','')} \u00b7 {item.get('changes',0)} \u00c4nderungen \u00b7 {item.get('status','Gespeichert')}")
    try:
        return choice,open_workspace(st.session_state,owner,choice),catalog
    except (OSError,ValueError,TypeError) as error:
        st.error(f'Der gespeicherte Plan konnte nicht geöffnet werden: {error}')
        return CURRENT,None,catalog


def show_save_notice(owner):
    message=st.session_state.pop(f'_saved_plan_notice_{owner}',None)
    if message: st.success(message)
