"""Manual roster editing using existing candidates and independent personnel audits."""
import pandas as pd
import streamlit as st
import sqlite3

from restaurant_planning.optimization.service import export_excel, week_rows, plan_rows
from .manual_state import (latest_plan, create_workspace, selectable_workspaces,
                           open_workspace, save_workspace)
from .tables import show_table


def duty_label(a):
    pauses = ', '.join(f'{s:%H:%M}–{e:%H:%M}' for s, e in a.shift.breaks) or 'keine'
    return (f'{a.employee} · {a.shift.branch} · {a.shift.start:%d.%m. %H:%M}–'
            f'{a.shift.end:%d.%m. %H:%M} · {a.role} · Pausen: {pauses}')


def render_manual(selected, branch_names):
    owner = st.session_state.get('active_scenario', 'original173')
    cached = latest_plan(st.session_state, owner)
    try:
        drafts, saved = selectable_workspaces(st.session_state, owner)
        ids = list(dict.fromkeys([*drafts, *saved]))
        choices = (['Letzter Wochenplan'] if cached and cached[2].get('metrics') else []) + ids
        if not choices:
            st.info('Zuerst im ausgewählten Szenario einen Schichtplan erstellen.'); return
        source = st.selectbox('Plan zur manuellen Anpassung', choices,
                              format_func=lambda x: x if x == 'Letzter Wochenplan' else
                              f"{drafts[x].label if x in drafts else saved[x]['label']} · {x[:8]}")
        w = (create_workspace(st.session_state, owner, cached) if source == 'Letzter Wochenplan'
             else open_workspace(st.session_state, owner, source))
        st.caption(f'{w.problem["start"]:%d.%m.%Y} · {w.status} · {w.changes} Änderungen')
        st.warning('Arbeitsversion im Hochschulprototyp; keine rechtliche Betriebsfreigabe.')
        show_table(pd.DataFrame(week_rows(w.problem, w.result)), hide_index=True)
        gaps = [r for r in w.result['coverage'] if r.get('shortage') or r.get('minimum_shortage') or r.get('role_shortage')]
        st.subheader('Offene Besetzungen und Dienste bearbeiten')
        gap = st.selectbox('Offenen Personalbedarf auswählen', [None, *range(len(gaps))],
                           format_func=lambda i: 'Dienst direkt bearbeiten' if i is None else
                           f"{gaps[i]['branch_id']} · {gaps[i]['start']} · Bedarf {gaps[i]['required']}, besetzt {gaps[i]['assigned']}")
        action = st.radio('Änderung', ['Dienst hinzufügen', 'Dienst ersetzen', 'Dienst entfernen'], horizontal=True)
        old = None
        if action != 'Dienst hinzufügen':
            duties = list(w.result['assignments'])
            if not duties:
                st.info('Keine Dienste zum Bearbeiten vorhanden.'); return
            old = st.selectbox('Bisheriger Dienst', duties, format_func=duty_label)
        new = None
        if action != 'Dienst entfernen':
            candidates = w.problem['assignments']
            if gap is not None:
                slot = w.problem['slots'][w.result['coverage'].index(gaps[gap])]
                candidates = [a for a in candidates if a.shift.branch == slot.branch and a.shift.covers(slot)]
            people = sorted({a.employee for a in candidates})
            if not people:
                st.info('Keine Kandidaten für diesen Bedarf vorhanden.'); return
            person = st.selectbox('Person für neuen Dienst', people)
            candidates = [a for a in candidates if a.employee == person]
            new = st.selectbox('Neuer Dienst (Zeit, Rolle und Pause)', candidates, format_func=duty_label)
        reason = st.text_input('Begründung (optional)')
        try:
            _, preview = w.preview(old.key if old else None, new)
        except ValueError as error:
            st.info(str(error))
        else:
            st.write('Auswirkungen nach Übernahme:')
            show_table(pd.DataFrame(plan_rows(w.problem, preview)), hide_index=True)
            show_table(pd.DataFrame([dict(Stand=label, **result['metrics']) for label, result in
                                     [('Vorher', w.result), ('Nachher', preview)]]), hide_index=True)
            confirm = st.checkbox('Angezeigte Auswirkungen bestätigen',
                                  key=f'confirm_{w.id}_{w.changes}_{old.key if old else ""}_{new.key if new else ""}')
            if st.button('Änderung übernehmen', disabled=not confirm):
                w.apply(old.key if old else None, new, reason=reason, confirmed=confirm)
                st.rerun()
        st.subheader('Änderungsprotokoll und Speicherung')
        show_table(pd.DataFrame([dict(Zeitpunkt=e['timestamp'], Vorher=duty_label(e['before']) if e['before'] else '—',
                                     Nachher=duty_label(e['after']) if e['after'] else '—', Begründung=e['reason'])
                                 for e in w.history]), hide_index=True)
        w.label = st.text_input('Bezeichnung der Arbeitsversion', value=w.label, key=f'manual_label_{w.id}')
        if st.button('Arbeitsversion speichern'):
            save_workspace(w); st.success('Arbeitsversion lokal gespeichert.')
        accept = st.checkbox('Offenen Prognosebedarf ausdrücklich bestätigen')
        if st.button('Freigabe im Prototyp'):
            w.release(accept_demand_gap=accept)
            save_workspace(w)
            st.rerun()
        st.download_button('Excel-Export der Arbeitsversion', export_excel(w.problem, w.export_result()),
                           f'arbeitsversion_{w.id[:8]}.xlsx',
                           'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
        st.error(str(error))
