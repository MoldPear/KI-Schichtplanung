"""Nachvollziehbare Ausfallsimulation; alte Pläne und Quelldaten bleiben erhalten."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import hashlib
import json

import pandas as pd
import streamlit as st

from restaurant_planning.pipeline import ROOT
from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan,solve_replan
from restaurant_planning.optimization.replan_audit import coverage
from restaurant_planning.optimization.replan_service import load_existing,annotated_plan,payload,write_scenario
from restaurant_planning.optimization.reporting32 import read_assignments
from .planning import input_revision,show_c10_metrics
from .state import remember_result


def compute_repair(problem,original,absences,now,protected_keys,boundary,boundary_complete,strategy='stable_v2'):
    state=prepare_replan(problem,original,absences,now,protected_keys,boundary,boundary_complete)
    warm=greedy_replan(state)
    return state,warm,solve_replan(state,warm,strategy=strategy)


def render_replanning(selected):
    owner=st.session_state.get('active_scenario','original173')
    st.header('Krankheit & Ausfall-Neuplanung')
    st.warning('Synthetische Simulation, keine Betriebsfreigabe. Bestehende Besetzungslücken bleiben sichtbar. Rohdaten, Modelle und historische Pläne werden nicht verändert.')
    choices=['Gespeicherter Phase-3.2-Plan'] if owner=='original173' else []
    cached=st.session_state.get('planning_result')
    if cached and cached[2].get('assignments'): choices.append('Aktueller Plan aus der Schichtplanung')
    if not choices:
        st.info('Zuerst im ausgewählten Szenario einen Schichtplan erstellen.'); return
    source=st.selectbox('Ausgangsplan',choices,key='p4_source')
    try:
        current=source=='Aktueller Plan aus der Schichtplanung'
        preview_database=cached[1].get('personnel_basis',{}).get('database') if cached and current else None
        revision=input_revision(preview_database)
        if not current:
            path=ROOT/'reports/phase3_2/cp_sat/result.json'
            token=(source,revision,hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            if cached[0][-1]!=revision: raise ValueError('Der aktuelle Plan ist veraltet. Bitte erneut erstellen.')
            if cached[1].get('scenario_id'):
                from restaurant_planning.optimization.scenarios import scenario_revision
                if cached[0][-2]!=scenario_revision(owner):
                    raise ValueError('Die Szenario-Eingaben wurden geändert. Bitte den Schichtplan erneut erstellen.')
            token=(source,cached[0],revision,tuple(sorted(a.key for a in cached[2]['assignments'])))
    except (OSError,ValueError) as error:
        st.session_state.pop('phase4_result',None); st.session_state.pop('phase4_loaded',None)
        st.error(str(error)); return
    loaded=st.session_state.get('phase4_loaded')
    if loaded and loaded[0]!=token:
        st.session_state.pop('phase4_loaded',None); st.session_state.pop('phase4_result',None); loaded=None
    if st.button('Ausgangsplan laden'):
        try:
            with st.spinner('Bestehenden Plan und unveränderte Prognosebasis prüfen …'):
                if not current:
                    with ThreadPoolExecutor(max_workers=1) as pool: problem,original=pool.submit(load_existing).result()
                else: problem,original=cached[1],list(cached[2]['assignments'])
            loaded=(token,problem,original)
            if not remember_result(st.session_state,owner,'phase4_loaded',loaded):return
            st.session_state.pop('phase4_result',None)
        except (ValueError,OSError,RuntimeError,KeyError) as error:
            if st.session_state.get('active_scenario',owner)!=owner:return
            st.session_state.pop('phase4_loaded',None); st.session_state.pop('phase4_result',None)
            st.error(f'Ausgangsplan nicht verwendbar: {error}'); return
    if not loaded:
        st.info('Zuerst einen bestehenden Plan laden. Der gespeicherte Plan umfasst 16.–22.11.2026.'); return
    _,problem,original=loaded
    original_rows=coverage(problem,original)
    st.metric('Bereits vorhandene Besetzungslücke (Stunden)',f"{sum(r['shortage']*r['slot_hours'] for r in original_rows):.2f}")
    st.caption(f"Ursprungswoche {problem['start']:%d.%m.%Y} bis {problem['end']-timedelta(days=1):%d.%m.%Y}. Nachfrageprognose und Regelprofil bleiben eingefroren.")
    with st.expander('Ursprüngliche Besetzung und bestehende Lücken'):
        st.dataframe(pd.DataFrame(original_rows),hide_index=True)
    day=problem['start']+timedelta(days=2)
    a,b=st.columns(2)
    notice_day=a.date_input('Meldedatum',value=day.date(),key='p4_notice_day')
    notice_time=b.time_input('Meldezeit',value=datetime.min.replace(hour=10).time(),step=timedelta(minutes=15),key='p4_notice_time')
    a,b=st.columns(2)
    start_day=a.date_input('Ausfall ab Datum',value=day.date(),key='p4_begin_day')
    start_time=b.time_input('Ausfall ab Uhrzeit',value=datetime.min.replace(hour=12).time(),step=timedelta(minutes=15),key='p4_begin_time')
    a,b=st.columns(2)
    end_day=a.date_input('Ausfall bis Datum',value=(day+timedelta(days=1)).date(),key='p4_end_day')
    end_time=b.time_input('Ausfall bis Uhrzeit',value=datetime.min.replace(hour=12).time(),step=timedelta(minutes=15),key='p4_end_time')
    now=datetime.combine(notice_day,notice_time); begin=datetime.combine(start_day,start_time); end=datetime.combine(end_day,end_time)
    mode=st.radio('Ausfallszenario',['Ein Personalausfall','Mehrere gleichzeitige Ausfälle'],horizontal=True,key='p4_mode')
    ids=sorted({a.employee for a in original if selected=='Alle' or a.shift.branch==selected})
    if not ids: st.info('Im ausgewählten Restaurant gibt es keine zugewiesenen Dienste.'); return
    def person(identifier):
        e=problem['employees'][identifier]
        return f"{identifier} · {e.attributes['vorname']} {e.attributes['nachname']} · {e.home}"
    if mode=='Ein Personalausfall':
        selected_ids=[st.selectbox('Ausgefallene Person',ids,format_func=person,key='p4_person')]
    else:
        selected_ids=st.multiselect('Gleichzeitig ausgefallene Personen',ids,default=ids[:3],format_func=person,key='p4_people')
    future={a.key:a for a in original if a.shift.start>now}
    promises=st.multiselect('Fest zugesagte Dienste zusätzlich schützen',sorted(future),
        format_func=lambda k:f"{future[k].employee} · {future[k].shift.start:%d.%m. %H:%M} · {future[k].role}")
    st.caption('Begonnene und abgeschlossene Dienste sind automatisch geschützt. Bei Krankheit zählt ausschließlich die Arbeitszeit außerhalb des Ausfallzeitraums zur Besetzung. Alte Dienstintervalle reservieren weiterhin konservativ das Stunden-/Ruhebudget.')
    if 'adjacent_by_person' in problem:
        boundary=[]  # Already enforced in candidate generation and independent resource audit.
        boundary_bytes=b''
        complete_context=problem['personnel_basis']['boundary_complete']
        st.caption('Es gilt der datierte Randdienstkontext des ausgewählten Wochenplans.')
    else:
        uploaded=st.file_uploader('Optional: bestätigte Randdienste der Vor-/Folgewoche (Plan-JSON)',type=['json'])
        boundary=[]; boundary_bytes=uploaded.getvalue() if uploaded else b''
        try:
            if boundary_bytes: boundary=read_assignments(json.loads(boundary_bytes))
        except (ValueError,KeyError,TypeError) as error:
            st.session_state.pop('phase4_result',None); st.error(f'Randdienste nicht lesbar: {error}'); return
        complete_context=st.checkbox('Vor- und Folgewoche sind vollständig angegeben und bestätigt (auch vollständig leere Wochen)',value=False)
    c10 = problem['policy'].get('strategy') == 'c10_v1'
    if c10:
        st.caption('C10-Ersatzsuche mit gehaltenen Reserven und begrenzten Dienständerungen.')
        strategy='stable_v2'
    else:
        strategy=st.selectbox('Ersatzsuche',['stable_v2','legacy_v1'],
            format_func=lambda value:'Verbesserte Suche · wenige Änderungen' if value=='stable_v2' else 'Bisherige Suche · Vergleich')
    if not complete_context:
        st.warning('Vollständige Nachbarwochen fehlen. Nur bekannte Randdienste werden geprüft; eine reale Betriebsfreigabe bleibt gesperrt.')
    signature=(token,now.isoformat(),begin.isoformat(),end.isoformat(),tuple(selected_ids),tuple(promises),
               hashlib.sha256(boundary_bytes).hexdigest(),complete_context,strategy)
    previous=st.session_state.get('phase4_result')
    if previous and previous[0]!=signature:
        st.session_state.pop('phase4_result',None); previous=None
    if st.button('Ausfall simulieren und Ersatz suchen',type='primary'):
        try:
            absent={identifier:[(begin,end)] for identifier in selected_ids}
            with st.spinner('Zulässigen Ersatz suchen, Änderungen begrenzen und unabhängig prüfen …'):
                with ThreadPoolExecutor(max_workers=1) as pool:
                    state,warm,result=pool.submit(compute_repair,problem,original,absent,now,promises,boundary,complete_context,strategy).result()
            previous=(signature,state,warm,result)
            if not remember_result(st.session_state,owner,'phase4_result',previous):return
        except (ValueError,OSError,RuntimeError,KeyError) as error:
            if st.session_state.get('active_scenario',owner)!=owner:return
            st.session_state.pop('phase4_result',None); st.error(f'Neuplanung nicht möglich: {error}'); return
    if not previous: return
    _,state,warm,result=previous
    if c10:
        show_c10_metrics(problem,result)
        active, remaining = st.columns(2)
        active.metric('Aktivierte Reservestunden', f"{result['metrics']['activated_reserve_hours']:.2f}")
        remaining.metric('Verbleibende Reservestunden', f"{result['metrics']['remaining_reserve_hours']:.2f}")
    if not state['affected_keys']: st.info('Die ausgewählten Personen haben im Ausfallzeitraum keine betroffenen Arbeitsanteile. Es entsteht keine zusätzliche Ausfalllücke.')
    if result['complete']: st.info('Vollständige Deckung im synthetischen Szenario; keine rechtliche Betriebsfreigabe.')
    else: st.error('UNVOLLSTÄNDIGER TEILPLAN – NICHT FREIGABEFÄHIG. Verbleibende Lücken sind unten ausgewiesen.')
    st.subheader('Vergleich mit unverändertem Ausgangsplan')
    fields=['original_covered_hours','original_uncovered_hours','outage_uncovered_hours','covered_staff_hours',
            'uncovered_staff_hours','additional_gap_hours','restored_hours','remaining_role_gap_hours',
            'original_gap_improvement_hours',
            'changed_assignments','absence_affected_duties','wage_cost_eur','cost_delta_eur','seconds']
    labels=dict(original_covered_hours='Vorher gedeckt (h)',original_uncovered_hours='Ursprüngliche Lücke (h)',
                outage_uncovered_hours='Lücke ohne Ersatz (h)',covered_staff_hours='Neu gedeckt (h)',
                uncovered_staff_hours='Verbleibende Lücke (h)',additional_gap_hours='Zusätzliche Lücke (h)',
                restored_hours='Nach Ausfall wieder gedeckt (h)',remaining_role_gap_hours='Offene Pflichtrollen (h)',
                original_gap_improvement_hours='Alte Lücken verbessert (h)',changed_assignments='Geänderte Zuweisungen',
                absence_affected_duties='Krankheitsbetroffene Dienste',wage_cost_eur='Neue Plankosten (EUR)',
                cost_delta_eur='Kostenänderung (EUR)',seconds='Berechnungszeit (s)')
    st.dataframe(pd.DataFrame([dict(Methode='CP-SAT' if r['method']=='cp_sat_repair' else 'Einfacher Ersatz',
                                      **{labels[k]:r['metrics'][k] for k in fields}) for r in [warm,result]]),hide_index=True)
    st.caption('Geänderte Zuweisungen = hinzugefügte plus entfernte Zuordnungen. Krankheitsbedingte Arbeitsanteile werden zusätzlich gezählt. Kosten sind nominale Planlohnkosten einschließlich Krankheitsanteilen; keine Lohnabrechnung.')
    st.caption('Verbesserte Ursprungslücken und neue Ausfalllücken können gleichzeitig auftreten. Deshalb wird jede Viertelstunde einzeln verglichen; eine kleinere Gesamtlücke allein belegt keine vollständige Wiederherstellung.')
    st.subheader('Lücken je Viertelstunde: vorher, nach Ausfall und nach Ersatzsuche')
    display_columns=dict(branch_id='Filiale',start='Beginn',required='Bedarf',original_assigned='Besetzung vorher',
                         outage_assigned='Besetzung ohne Ersatz',assigned='Neue Besetzung',original_shortage='Ursprüngliche Lücke',
                         shortage='Verbleibende Lücke',additional_shortage='Zusätzliche Lücke',role_shortage='Offene Pflichtrollen')
    st.dataframe(pd.DataFrame(result['coverage'])[list(display_columns)].rename(columns=display_columns),hide_index=True)
    with st.expander('Neuer Plan mit Krankheitsanteilen und geschützten Diensten'):
        st.dataframe(pd.DataFrame(annotated_plan(state,result)),hide_index=True)
    with st.expander('Solverstatus und unabhängige Regelprüfung'):
        st.json(dict(search_strategy=result['search_scope'] if c10 else result['search_strategy'],solver_status=result['solver_status'],stages=result['stage_diagnostics'],audit=result['audit'],
                     release_blockers=result['release_blockers']))
    export_prefix=f"{problem['scenario_id']}_{problem['start']:%Y-%m-%d}" if 'scenario_id' in problem else 'phase4'
    st.download_button('Neuplanung als JSON herunterladen',json.dumps(payload(state,result),ensure_ascii=False,indent=2),
                       f'{export_prefix}_neuplanung.json','application/json')
    st.download_button('Lückenvergleich als CSV herunterladen',pd.DataFrame(result['coverage']).to_csv(index=False).encode('utf-8-sig'),
                       f'{export_prefix}_luecken.csv','text/csv')
    if st.button('Vergleich unter reports/phase4 speichern'):
        target=ROOT/'reports/phase4'/datetime.now(timezone.utc).strftime('ui_%Y%m%dT%H%M%S%fZ')
        try:
            write_scenario(state,[warm,result],target)
            st.success(f'Neuer Bericht gespeichert: {target.relative_to(ROOT)}')
        except (ValueError,OSError) as error: st.error(str(error))
