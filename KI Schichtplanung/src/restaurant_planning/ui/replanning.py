"""Nachvollziehbare Ausfallsimulation; alte Pläne und Quelldaten bleiben erhalten."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import hashlib
import json

import pandas as pd
import streamlit as st
from .presentation import show_error
from .tables import display_table as show_table
from .theme import chart,number,notice

from restaurant_planning.pipeline import ROOT
from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan,solve_replan
from restaurant_planning.optimization.replan_audit import coverage
from restaurant_planning.optimization.replan_service import load_existing,annotated_plan,payload,write_scenario
from restaurant_planning.optimization.reporting32 import read_assignments
from .planning import input_revision,show_c10_metrics
from .manual_state import for_plan, open_workspace, selectable_workspaces
from .state import remember_result
from .progress import run_with_progress,job_exists,pending_notice,busy,submit,requested
from restaurant_planning.optimization.progress import PhaseTracker,phase


def compute_repair(problem,original,absences,now,protected_keys,boundary,boundary_complete,strategy='stable_v2',*,progress=None):
    tracker=PhaseTracker(progress)
    with tracker.activate():
        with phase('Ausfall und zulässige Ersatzkandidaten vorbereiten',.05):
            state=prepare_replan(problem,original,absences,now,protected_keys,boundary,boundary_complete)
        with phase('Ersten regelkonformen Ersatzplan erzeugen',.25):
            warm=greedy_replan(state)
        with phase('Reparatur optimieren und unabhängig prüfen',.4):
            result=solve_replan(state,warm,strategy=strategy)
        result['performance']=tracker.summary()
    return state,warm,result


def repair_problem_with_candidates(problem,source_result,owner):
    """Build candidates only when a repair is requested; cached by full input revisions."""
    if not source_result:
        return problem
    if problem.get('candidate_space_complete') or len(problem.get('assignments',[]))>len(source_result.get('assignments',[])):
        return problem
    if source_result.get('reference_plan_used'):
        from .reference_planning import load_reference_candidates
        checked=load_reference_candidates(owner)
    elif source_result.get('saved_demo_used'):
        from .saved_demo import load_saved_demo_candidates
        checked=load_saved_demo_candidates()
    else:
        return problem
    from .reference_metadata import scenario_metadata
    if scenario_metadata(checked[1])!=scenario_metadata(problem):
        raise ValueError('Der Plan passt nicht mehr zu Personalbestand, Woche, Nachfrage oder Regeln.')
    return dict(problem,assignments=checked[1]['assignments'],candidate_space_complete=True)


def compute_repair_from_source(problem,original,absences,now,protected_keys,boundary,boundary_complete,
                               strategy,source_result,owner,*,progress=None):
    if source_result and (source_result.get('reference_plan_used') or source_result.get('saved_demo_used')):
        if progress: progress({'label':'Zulässige Ersatzdienste vorbereiten und prüfen', 'progress':.05})
        problem=repair_problem_with_candidates(problem,source_result,owner)
    return compute_repair(problem,original,absences,now,protected_keys,boundary,boundary_complete,
                          strategy,progress=progress)


def current_source_revision(cached,owner):
    revision=input_revision(cached[1].get('personnel_basis',{}).get('database'))
    if cached[0][-1]!=revision: raise ValueError('Der aktuelle Plan ist veraltet. Bitte erneut erstellen.')
    if cached[1].get('scenario_id'):
        from restaurant_planning.optimization.scenarios import scenario_revision
        if cached[0][-2]!=scenario_revision(owner):
            raise ValueError('Die Szenario-Eingaben wurden geändert. Bitte den Schichtplan erneut erstellen.')
    return revision


def archived_plan_revision(result,owner):
    """Return the content identity of an archived base plan, if this source uses one."""
    if result.get('reference_plan_used'):
        directory=ROOT/'data/demo/reference_plans'
        path=directory/f'{owner}.json.gz'
        manifest=directory/'manifest.json'
        return (hashlib.sha256(path.read_bytes()).hexdigest(),
                hashlib.sha256(manifest.read_bytes()).hexdigest())
    if result.get('saved_demo_used'):
        from .saved_demo import SAVED_DEMO
        return (str(SAVED_DEMO.resolve()),hashlib.sha256(SAVED_DEMO.read_bytes()).hexdigest())
    return None


def render_replanning(selected):
    owner=st.session_state.get('active_scenario','original173')
    st.subheader('Krankheitsausfall bearbeiten')
    st.caption('Die Neuplanung ersetzt krankheitsbedingt fehlende Arbeitsanteile. Bestehende Ursprungslücken bleiben getrennt sichtbar.')
    st.caption('Verwendet den aktuellen Plan der ausgewählten Woche.')
    choices=[]
    from .plan_sources import matching_plan
    from .plan_versions import meaningful,workspace_version_ids,workspace_description,stored_description,current_description,SCENARIOS,verify_plan_inputs
    cached=matching_plan(st.session_state, owner)
    from .saved_plan_views import choose_plan,CURRENT,label_saved_plan
    selected_plan,selected_workspace,saved_catalog=choose_plan(owner,cached,'saved_plan_selection')
    if cached and cached[2].get('assignments'): choices.append('Aktueller Wochenplan')
    drafts, saved = selectable_workspaces(st.session_state, owner)
    manual_sources = {}
    for position, identifier in enumerate(workspace_version_ids(drafts,saved,cached,exclude_current=True), 1):
        if identifier in drafts:
            w = drafts[identifier]
            detail=workspace_description(w,saved.get(identifier))
        else:
            item = saved[identifier]
            detail=stored_description(owner,item)
        label=detail
        if label in manual_sources:
            label=f'{detail} · Version {position}'
        manual_sources[label] = (identifier, True)
    current_workspace=for_plan(st.session_state,owner,cached) if cached else None
    if current_workspace and meaningful(current_workspace,saved.get(current_workspace.id)):
        manual_sources['Aktueller Wochenplan']=(current_workspace.id,True)
    choices.extend(manual_sources)
    choices=list(dict.fromkeys(choices))
    context=(owner,id(cached[1]) if cached else None,id(cached[2]) if cached else None,
             str(st.session_state.get('scenario_preferences',{}).get(owner,{}).get('week')))
    other_key='p4_other_'+owner
    if st.session_state.get('_p4_choice_context')!=context:
        st.session_state[other_key]=False
        st.session_state.pop('p4_source',None)
        st.session_state['_p4_choice_context']=context
    alternate=st.session_state.get(other_key,False)
    if selected_workspace is None and st.button('Aktuellen Plan verwenden' if alternate else 'Andere Planversion öffnen',disabled=busy(st.session_state)):
        st.session_state[other_key]=not alternate; st.rerun()
    prior=st.session_state.get('_last_successful_repairs',{}).get(owner)
    stored_repairs=st.session_state.get('_saved_repair_versions',{})
    prior_saved=bool(prior and id(prior[3]) in stored_repairs)
    saved_selected=selected_workspace is not None and selected_plan!=CURRENT
    if not choices and not saved_selected:
        st.session_state.pop('phase4_loaded',None)
        st.session_state.pop('phase4_result',None)
        st.info('Zuerst im ausgewählten Szenario einen Schichtplan erstellen.'); return
    if saved_selected:
        item=next(row for row in saved_catalog if row['id']==selected_plan)
        source=label_saved_plan(item,owner)
        manual_sources[source]=(selected_plan,True)
        workspace=selected_workspace
    elif alternate:
        source=st.selectbox('Ausgangsplan',choices,key='p4_source', disabled=busy(st.session_state))
    elif cached and cached[2].get('assignments'):
        source='Aktueller Wochenplan'
    else:
        st.session_state.pop('phase4_loaded',None)
        st.session_state.pop('phase4_result',None)
        st.info('Kein aktueller Plan für dieses Szenario und diese Woche. Bitte zuerst einen Plan erstellen oder eine Schnell-Demo laden. Historische Pläne und Arbeitsversionen stehen unter „Andere Planversion öffnen“.')
        return
    manual = source in manual_sources
    try:
        current=source=='Aktueller Wochenplan'
        if manual:
            identifier, use_manual = manual_sources[source]
            workspace = open_workspace(st.session_state, owner, identifier)
            if saved_selected or current:
                verify_plan_inputs(workspace.signature,workspace.problem,owner)
            elif not alternate:
                current_source_revision(cached,owner)
            token = (source, workspace.id)
            if use_manual:
                token += (workspace.status, tuple(event['timestamp'] for event in workspace.history))
            artifact_revision=archived_plan_revision(workspace.original,owner)
            if artifact_revision:
                from restaurant_planning.optimization.scenarios import scenario_revision
                token+=(artifact_revision,input_revision(workspace.problem.get('personnel_basis',{}).get('database')),
                        scenario_revision(owner))
        elif not current:
            revision = input_revision()
            path=ROOT/'reports/phase3_2/cp_sat/result.json'
            token=(source,revision,hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            revision = current_source_revision(cached,owner)
            # A fresh search can retain the same roster while generating a
            # different repair universe. The loaded workspace keeps the old
            # problem alive, so its identity cannot be recycled underneath it.
            token=(source,cached[0],revision,id(cached[1]),id(cached[2]),
                   tuple(sorted(a.key for a in cached[2]['assignments'])),archived_plan_revision(cached[2],owner))
    except (OSError,ValueError) as error:
        st.session_state.pop('phase4_result',None); st.session_state.pop('phase4_loaded',None)
        show_error(error); return
    token=(owner,token)
    if st.session_state.get('_p4_form_source_context')!=token:
        for key in ('p4_person','p4_people','p4_period_context','p4_notice_day','p4_notice_time',
                    'p4_begin_day','p4_begin_time','p4_end_day','p4_end_time'):
            st.session_state.pop(key,None)
        st.session_state['_p4_form_source_context']=token
    loaded=st.session_state.get('phase4_loaded')
    if loaded and loaded[0]!=token:
        st.session_state.pop('phase4_loaded',None); st.session_state.pop('phase4_result',None); loaded=None
    load=st.button('Ausgangsplan laden', disabled=busy(st.session_state)) if alternate and not saved_selected else False
    if load or (saved_selected and not loaded) or (current and not alternate and not loaded):
        try:
            with st.spinner('Bestehenden Plan und unveränderte Prognosebasis prüfen …'):
                if manual:
                    problem = workspace.replan_problem(use_manual=use_manual)
                    original = list((workspace.result if use_manual else workspace.original)['assignments'])
                    if len(problem['assignments'])<=len(workspace.original['assignments']) and (
                            workspace.original.get('saved_demo_used') or workspace.original.get('reference_plan_used')):
                        if workspace.original.get('saved_demo_used'):
                            from .saved_demo import load_verified_saved_demo
                            checked=load_verified_saved_demo(build_candidates=False)
                        else:
                            from .reference_planning import load_verified_reference
                            checked=load_verified_reference(owner,build_candidates=False)
                        from .reference_metadata import scenario_metadata
                        if scenario_metadata(checked[1])!=scenario_metadata(problem):
                            raise ValueError('Die gespeicherte Arbeitsversion passt nicht mehr zu den aktuellen Szenario-Eingaben.')
                        if checked[2]['assignments']!=workspace.original['assignments']:
                            raise ValueError('Der gespeicherte Ausgangsplan stimmt nicht mit der Arbeitsversion überein.')
                        problem['assignments']=checked[1]['assignments']
                elif not current:
                    with ThreadPoolExecutor(max_workers=1) as pool: problem,original=pool.submit(load_existing).result()
                else:
                    problem,original=cached[1],list(cached[2]['assignments'])
                    if cached[2].get('reference_plan_used'):
                        from .reference_planning import load_verified_reference
                        # Reuse the exact checked base; replacement candidates are deferred until requested.
                        checked=load_verified_reference(owner,build_candidates=False)
                        if checked[2]['assignments']!=cached[2]['assignments']:
                            raise ValueError('Der gespeicherte Referenzplan stimmt nicht mit dem geladenen Plan überein.')
                        problem=checked[1]
                    elif cached[2].get('saved_demo_used'):
                        from .saved_demo import load_verified_saved_demo
                        checked=load_verified_saved_demo(build_candidates=False)
                        from .reference_metadata import scenario_metadata
                        if scenario_metadata(checked[1])!=scenario_metadata(cached[1]) or checked[2]['assignments']!=cached[2]['assignments']:
                            raise ValueError('Der gespeicherte Wochenplan des erweiterten Personalbestands passt nicht mehr zum aktuellen Ausgangsplan.')
                        problem=checked[1]
            loaded=(token,problem,original)
            if not remember_result(st.session_state,owner,'phase4_loaded',loaded):return
            st.session_state.pop('phase4_result',None)
        except (ValueError,OSError,RuntimeError,KeyError) as error:
            if st.session_state.get('active_scenario',owner)!=owner:return
            st.session_state.pop('phase4_loaded',None); st.session_state.pop('phase4_result',None)
            show_error(error, 'Ausgangsplan nicht verwendbar'); return
    if not loaded:
        st.info('Zuerst einen passenden Wochenplan laden.'); return
    _,problem,original=loaded
    if manual:
        description=(workspace_description(workspace,saved.get(workspace.id)) if use_manual else
                     current_description(workspace.problem,workspace.original).replace('Aktueller Wochenplan','Ursprungsplan der gewählten Arbeitsversion'))
    elif current:
        description=current_description(cached[1],cached[2])
    else:
        description=f"Gespeicherte Arbeitsversion · {SCENARIOS.get(owner,owner)} · Woche ab {problem['start']:%d.%m.%Y}"
    st.caption(description+f' · {len(original)} Dienste')
    st.subheader('2. Person und Ausfallzeitraum')
    mode=st.radio('Ausfallszenario',['Ein Personalausfall','Mehrere gleichzeitige Ausfälle'],horizontal=True,key='p4_mode', disabled=busy(st.session_state))
    ids=sorted({a.employee for a in original if (selected=='Alle' or a.shift.branch==selected)
                and any(lo<problem['end'] and problem['start']<hi for lo,hi in a.shift.work)})
    if not ids: st.info('Im ausgewählten Restaurant gibt es keine zugewiesenen Dienste.'); return
    branches=st.session_state.get('_restaurant_labels',{})
    def person(identifier):
        e=problem['employees'][identifier]
        return f"{e.attributes['vorname']} {e.attributes['nachname']} · {branches.get(e.home,e.home)}"
    if mode=='Ein Personalausfall':
        selected_ids=[st.selectbox('Ausgefallene Person',ids,format_func=person,key='p4_person', disabled=busy(st.session_state))]
    else:
        selected_ids=st.multiselect('Gleichzeitig ausgefallene Personen',ids,default=ids[:3],format_func=person,key='p4_people', disabled=busy(st.session_state))
    scheduled=sorted([a for a in original if a.employee in selected_ids
                      and any(lo<problem['end'] and problem['start']<hi for lo,hi in a.shift.work)],key=lambda a:a.shift.start)
    duty=scheduled[0] if scheduled else None
    default_begin=max(duty.shift.start,problem['start']) if duty else problem['start']
    default_end=duty.shift.end if duty else problem['start']+timedelta(hours=1)
    default_notice=default_begin-timedelta(hours=2)
    period_context=(token,tuple(selected_ids))
    if st.session_state.get('p4_period_context')!=period_context or any(key not in st.session_state for key in ('p4_notice_day','p4_notice_time','p4_begin_day','p4_begin_time','p4_end_day','p4_end_time')):
        for key,value in {'p4_notice_day':default_notice.date(),'p4_notice_time':default_notice.time(),
                          'p4_begin_day':default_begin.date(),'p4_begin_time':default_begin.time(),
                          'p4_end_day':default_end.date(),'p4_end_time':default_end.time()}.items():
            st.session_state[key]=value
        st.session_state['p4_period_context']=period_context
    a,b=st.columns(2)
    notice_day=a.date_input('Meldedatum',value=None,key='p4_notice_day',format='DD.MM.YYYY', disabled=busy(st.session_state))
    notice_time=b.time_input('Meldezeit',value=None,step=timedelta(minutes=15),key='p4_notice_time', disabled=busy(st.session_state))
    a,b=st.columns(2)
    start_day=a.date_input('Ausfall ab Datum',value=None,key='p4_begin_day',format='DD.MM.YYYY', disabled=busy(st.session_state))
    start_time=b.time_input('Ausfall ab Uhrzeit',value=None,step=timedelta(minutes=15),key='p4_begin_time', disabled=busy(st.session_state))
    a,b=st.columns(2)
    end_day=a.date_input('Ausfall bis Datum',value=None,key='p4_end_day',format='DD.MM.YYYY', disabled=busy(st.session_state))
    end_time=b.time_input('Ausfall bis Uhrzeit',value=None,step=timedelta(minutes=15),key='p4_end_time', disabled=busy(st.session_state))
    now=datetime.combine(notice_day,notice_time); begin=datetime.combine(start_day,start_time); end=datetime.combine(end_day,end_time)
    affected_preview=[a for a in original if a.employee in selected_ids and any(lo<end and begin<hi for lo,hi in a.shift.work)]
    with st.expander(f'Betroffene Dienste im gewählten Zeitraum ({len(affected_preview)})',expanded=True):
        from .roster import assignment_rows
        if affected_preview:show_table(assignment_rows(problem,affected_preview))
        else:st.info('Für diese Personen ist im gewählten Zeitraum kein betroffener Arbeitsanteil geplant.')
    with st.expander('Weitere Optionen zur Krankmeldung'):
        future={a.key:a for a in original if a.shift.start>now}
        promises=st.multiselect('Fest zugesagte Dienste zusätzlich schützen',sorted(future),
            format_func=lambda k:f"{person(future[k].employee)} · {future[k].shift.start:%d.%m. %H:%M} · "+{'KASSE':'Kasse','KUECHE':'Küche','SERVICE':'Service'}.get(future[k].role,future[k].role), disabled=busy(st.session_state))
        st.caption('Begonnene Dienste bleiben geschützt. Ausfallzeiten zählen nicht zur Besetzung, bleiben aber im Arbeitszeit- und Ruhezeitbudget berücksichtigt.')
        if 'adjacent_by_person' in problem:
            boundary=[]  # Already enforced in candidate generation and independent resource audit.
            boundary_bytes=b''
            complete_context=problem['personnel_basis']['boundary_complete']
            st.caption('Es gilt der datierte Randdienstkontext des ausgewählten Wochenplans.')
        else:
            uploaded=st.file_uploader('Optional: bestätigte Randdienste der Vor-/Folgewoche (Plan-JSON)',type=['json'], disabled=busy(st.session_state))
            boundary=[]; boundary_bytes=uploaded.getvalue() if uploaded else b''
            try:
                if boundary_bytes: boundary=read_assignments(json.loads(boundary_bytes))
            except (ValueError,KeyError,TypeError) as error:
                st.session_state.pop('phase4_result',None); show_error(error, 'Randdienste nicht lesbar'); return
            complete_context=st.checkbox('Vor- und Folgewoche sind vollständig angegeben und bestätigt (auch vollständig leere Wochen)',value=False, disabled=busy(st.session_state))
        c10 = problem['policy'].get('strategy') == 'c10_v1'
        if c10:
            st.caption('Die Ersatzsuche berücksichtigt gehaltene Personalreserve und kann bestehende Dienste begrenzt anpassen.')
            strategy='stable_v2'
        else:
            strategy=st.selectbox('Ersatzsuche',['stable_v2','legacy_v1'],
                format_func=lambda value:'Verbesserte Suche · wenige Änderungen' if value=='stable_v2' else 'Bisherige Suche · Vergleich', disabled=busy(st.session_state))
        if not complete_context:
            st.caption('Vollständige Nachbarwochen fehlen. Eine betriebliche Freigabe bleibt gesperrt.')
    signature=(token,now.isoformat(),begin.isoformat(),end.isoformat(),tuple(selected_ids),tuple(promises),
               hashlib.sha256(boundary_bytes).hexdigest(),complete_context,strategy)
    previous=st.session_state.get('phase4_result')
    result_reset=bool(previous and previous[0]!=signature)
    if result_reset:
        st.session_state.pop('phase4_result',None); previous=None
    if result_reset:
        st.caption('Die Auswahl wurde geändert. Der vorherige Vorschlag wurde verworfen; Sie können die Neuplanung jetzt erneut starten.')
    pending_notice(st.session_state)
    already_processed=bool(previous and previous[0]==signature)
    if already_processed: st.caption('Für diese Personenauswahl, diesen Zeitraum und diese Planversion liegt bereits ein Vorschlag vor. So wird dieselbe Krankmeldung nicht doppelt angewendet. Ändern Sie Zeitraum, Auswahl oder Ausgangsplan, um neu zu berechnen.')
    st.subheader('3. Neuplanung')
    start_repair=st.button('Ausfall-Neuplanung starten',type='primary',on_click=submit,args=('repair',), disabled=busy(st.session_state) or not affected_preview or begin>=end or already_processed,width='stretch')
    if not already_processed and (start_repair or requested('repair') or job_exists(st.session_state,('repair',signature))):
        try:
            absent={identifier:[(begin,end)] for identifier in selected_ids}
            source_result=workspace.original if manual else cached[2] if current else None
            state,warm,result=run_with_progress(compute_repair_from_source,problem,original,absent,now,promises,boundary,complete_context,strategy,source_result,owner,
                                               label='Krankheits-Neuplanung berechnen',job_key=('repair',signature))
            from .replan_proposal import as_proposal
            warm,result=as_proposal(warm),as_proposal(result)
            previous=(signature,state,warm,result)
            if not remember_result(st.session_state,owner,'phase4_result',previous):return
            st.session_state.setdefault('_last_successful_repairs', {})[owner] = previous
        except (ValueError,OSError,RuntimeError,KeyError) as error:
            if st.session_state.get('active_scenario',owner)!=owner:return
            st.session_state.pop('phase4_result',None); show_error(error, 'Neuplanung nicht möglich'); return
    if not previous: return
    _,state,warm,result=previous
    from .repair_result_view import render_result as render_repair_result
    render_repair_result(state,warm,result)
