"""Manual roster editing using existing candidates and independent personnel audits."""
import pandas as pd
import streamlit as st
import sqlite3

from restaurant_planning.optimization.service import export_excel, week_rows, plan_rows
from .manual_state import (create_workspace, selectable_workspaces,
                           open_workspace, save_workspace)
from .tables import display_table as show_table


def duty_label(a, problem=None, branches=None):
    branches=branches or {}
    person=a.employee
    if problem is not None:
        e=problem['employees'][a.employee]
        person=f"{e.attributes['vorname']} {e.attributes['nachname']}"
    pauses = pause_text(a,problem)
    role={'KASSE':'Kasse','KUECHE':'Küche','SERVICE':'Service'}.get(a.role,a.role)
    return (f'{person} · {branches.get(a.shift.branch,a.shift.branch)} · {a.shift.start:%d.%m.%Y %H:%M}–'
            f'{a.shift.end:%H:%M}' + (' (+1)' if a.shift.end.date()!=a.shift.start.date() else '') + f' · {role} · Pausen: {pauses}')


def pause_text(assignment,problem=None):
    shift=assignment.shift
    times=', '.join(f'{s:%H:%M}–{e:%H:%M}' for s,e in shift.breaks)
    if problem is None or 'policy' not in problem: return times or 'nicht ausgewiesen'
    from restaurant_planning.optimization.domain import utc_minute
    policy=problem['policy']; person=problem['employees'][assignment.employee]
    minor=person.minor(shift.start.date())
    required=0
    if minor and shift.minutes>policy['minor_break_threshold_minutes']:
        required=policy['minor_long_break_minutes'] if shift.minutes>360 else policy['minor_short_break_minutes']
    elif not minor and shift.minutes>policy['adult_break_threshold_minutes']:
        required=policy['adult_break_minutes']
    actual=sum(utc_minute(e)-utc_minute(s) for s,e in shift.breaks)
    invalid=(actual<required or any(utc_minute(e)-utc_minute(s)>policy['minor_max_continuous_minutes' if minor else 'adult_max_continuous_minutes'] for s,e in shift.work)
             or any(utc_minute(e)-utc_minute(s)<15 for s,e in shift.breaks)
             or (minor and any(utc_minute(s)-shift.start_utc<60 or shift.end_utc-utc_minute(e)<60 for s,e in shift.breaks)))
    if invalid: return (times+' · ' if times else '')+'Pausenregel nicht erfüllt'
    return times or 'keine erforderlich'


def explain_error(error):
    text=str(error)
    if 'duplicate_assignment' in text:
        message='Dieser Dienst ist bereits zugeordnet. Wählen Sie einen anderen Dienst oder verwenden Sie „Dienst ersetzen“.'
    elif any(code in text for code in ('overlap','rest','incompatible')):
        message='Die Dienste überschneiden sich oder die erforderliche Ruhezeit fehlt. Wählen Sie eine andere Zeit oder Person.'
    elif 'Personalregeln verletzt' in text:
        message='Diese Änderung ist nach den Personalregeln nicht zulässig. Wählen Sie eine andere Person oder einen anderen Dienst; beachten Sie Qualifikation, Verfügbarkeit und Stundenlimits.'
    elif isinstance(error, (OSError, RuntimeError, sqlite3.Error)):
        message='Die Arbeitsversion konnte nicht verarbeitet werden. Bitte den passenden Plan erneut öffnen.'
    else: message=text
    st.info(message)
    if message!=text:
        with st.expander('Expertenbereich: vollständiger Prüfnachweis'): st.code(text)


def open_direct_edit():
    st.session_state['manual_edit_mode']='Weitere Bearbeitungsmöglichkeiten'


def render_manual(selected, branch_names):
    owner = st.session_state.get('active_scenario', 'original173')
    from .plan_sources import matching_plan
    from .plan_versions import meaningful,workspace_version_ids,workspace_description,stored_description,current_description,workspace_preserve_reason,default_plan_name,verify_plan_inputs
    cached = matching_plan(st.session_state, owner)
    from .saved_plan_views import choose_plan,CURRENT
    selected_plan,selected_workspace,saved_catalog=choose_plan(owner,cached,'saved_plan_selection')
    from .saved_plan_views import show_save_notice
    try:
        drafts, saved = selectable_workspaces(st.session_state, owner)
        ids = workspace_version_ids(drafts,saved,cached,exclude_current=True)
        choices = (['Aktueller Wochenplan'] if cached and cached[2].get('metrics') else []) + ids
        context=(owner,id(cached[1]) if cached else None,id(cached[2]) if cached else None,
                 str(st.session_state.get('scenario_preferences',{}).get(owner,{}).get('week')))
        if st.session_state.get('_manual_choice_context')!=context:
            st.session_state['manual_other_'+owner]=False
            st.session_state.pop('manual_source_'+owner,None)
            st.session_state['_manual_choice_context']=context
        alternate=st.session_state.get('manual_other_'+owner,False)
        if selected_workspace is None and st.button('Aktuellen Plan verwenden' if alternate else 'Andere Planversion öffnen'):
            st.session_state['manual_other_'+owner]=not alternate; st.rerun()
        if not choices and selected_workspace is None:
            st.info('Zuerst einen passenden Plan für das ausgewählte Szenario und die Planwoche erstellen oder eine Schnell-Demo laden.'); return
        if selected_workspace is not None:
            source=selected_plan
            w=selected_workspace
        elif alternate:
            labels={x:(current_description(cached[1],cached[2]) if x=='Aktueller Wochenplan' else
                (workspace_description(drafts[x],saved.get(x)) if x in drafts else stored_description(owner,saved[x])))
                for x in choices}
            source=st.selectbox('Plan zur manuellen Anpassung',choices,format_func=labels.get,key='manual_source_'+owner)
        elif cached:
            source='Aktueller Wochenplan'
        else:
            st.info('Kein passender aktueller Ausgangsplan. Unter „Andere Planversion öffnen“ können Sie eine gespeicherte Arbeitsversion ausdrücklich öffnen.'); return
        if selected_workspace is None:
            w = (create_workspace(st.session_state, owner, cached) if source == 'Aktueller Wochenplan'
                 else open_workspace(st.session_state, owner, source))
        else:
            verify_plan_inputs(w.signature,w.problem,owner)
        if w.original.get('reference_plan_used') and len(w.problem['assignments'])<=len(w.original['assignments']):
            from .reference_planning import load_reference
            with st.spinner('Verfügbare Dienste anhand der aktuellen Regeln vorbereiten …'):
                checked=load_reference(owner,build_candidates=True)
            from .reference_metadata import scenario_metadata
            if scenario_metadata(checked[1])!=scenario_metadata(w.problem):
                raise ValueError('Die Arbeitsversion gehört zu anderen Eingaben. Bitte den passenden Referenzplan neu laden.')
            w.problem['assignments']=checked[1]['assignments']
        elif w.original.get('saved_demo_used') and len(w.problem['assignments'])<=len(w.original['assignments']):
            from .saved_demo import load_saved_demo
            from .reference_metadata import scenario_metadata
            with st.spinner('Zulässige Dienste für den gespeicherten Lauf vorbereiten …'):
                checked=load_saved_demo(build_candidates=True)
            if scenario_metadata(checked[1])!=scenario_metadata(w.problem):
                raise ValueError('Die Arbeitsversion passt nicht mehr zum gespeicherten Wochenplan des erweiterten Personalbestands.')
            w.problem['assignments']=checked[1]['assignments']
        version_caption=st.empty()
        version_caption.caption(workspace_description(w,saved.get(w.id)) if meaningful(w,saved.get(w.id)) else current_description(w.problem,w.original))
        if st.session_state.get('_manual_active_workspace')!=w.id:
            st.session_state['manual_edit_mode']='Offene Besetzung schließen'
            st.session_state.pop('_manual_options',None)
            st.session_state['_manual_active_workspace']=w.id
        label=lambda a:duty_label(a,w.problem,branch_names)
        with st.expander('Wochenplan der Arbeitsversion'):
            from .roster import show_roster
            roster=pd.DataFrame(week_rows(w.problem,w.result))
            roster['Filiale']=roster['Filiale'].map(lambda b:branch_names.get(b,b))
            for column in roster.columns:
                if str(column).startswith(('Mo ','Di ','Mi ','Do ','Fr ','Sa ','So ')):
                    for identifier,name in branch_names.items():
                        roster[column]=roster[column].str.replace('['+identifier+']','['+name+']',regex=False)
            show_roster(roster)
        from .manual_options import open_needs, suitable_assignments
        focus=st.session_state.pop('_manual_gap_focus',None)
        if focus and (focus['owner']!=owner or focus['week']!=w.problem['start'].date().isoformat()
                      or focus.get('problem') is not w.problem):
            st.caption('Die frühere Engpassauswahl wurde verworfen. Angezeigt wird die aktuelle Arbeitsversion.')
            focus=None
        if focus:
            st.session_state[f'manual_gap_branch_{w.id}']=focus['branch']
            st.session_state[f'manual_gap_day_{w.id}']=pd.Timestamp(focus['start']).date()
        last_change=st.session_state.get('_manual_last_change')
        if last_change and last_change[0]==w.id:
            st.success(last_change[1])
        st.subheader('1. Offene Besetzung auswählen')
        all_needs = open_needs(w)
        filters = st.columns(2)
        branches = sorted({s.branch for s in w.problem['slots']})
        external=(w.id,selected)
        if st.session_state.get('_manual_restaurant_context')!=external:
            st.session_state[f'manual_gap_branch_{w.id}']=selected if selected in branches else 'Alle'
            st.session_state['_manual_restaurant_context']=external
        if focus: st.session_state[f'manual_gap_branch_{w.id}']=focus['branch']
        if st.session_state.get(f'manual_gap_branch_{w.id}','Alle') not in ['Alle',*branches]:
            st.session_state[f'manual_gap_branch_{w.id}']='Alle'
        branch = filters[0].selectbox('Restaurant der offenen Besetzungen', ['Alle', *branches],
                                    index=branches.index(selected)+1 if selected in branches else 0,
                                    format_func=lambda b: branch_names.get(b, b),key=f'manual_gap_branch_{w.id}')
        days = sorted({s.start.date() for s in w.problem['slots'] if branch=='Alle' or s.branch==branch})
        if st.session_state.get(f'manual_gap_day_{w.id}') not in [None,*days]:
            st.session_state[f'manual_gap_day_{w.id}']=None
        day = filters[1].selectbox('Tag der offenen Besetzungen', [None, *days],
                                  format_func=lambda d: d.strftime('%d.%m.%Y') if d else 'Alle Tage',key=f'manual_gap_day_{w.id}')
        needs = open_needs(w, branch, day)
        if focus:
            matching=[n for n in needs if n['slot'].start<=pd.Timestamp(focus['start']).to_pydatetime()<n['end']]
            if matching: st.session_state[f'need_{w.id}_{w.changes}']=matching[0]['index']
            else: st.success('Der ausgewählte Engpass ist in der aktuellen Arbeitsversion bereits geschlossen.')
        def need_label(n):
            slot=n['slot']
            roles=', '.join({'KASSE':'Kasse','KUECHE':'Küche'}.get(r,r) for r,v in n['roles'].items() if v)
            return (f"{branch_names.get(slot.branch,slot.branch)} · {slot.start:%d.%m. %H:%M}–{n['end']:%H:%M}"
                    f" · {n['missing']} Personen fehlen" + (f" · offene Rollen: {roles}" if roles else ''))
        if needs:
            show_table(pd.DataFrame([dict(Restaurant=branch_names.get(n['slot'].branch,n['slot'].branch),
                Datum=n['slot'].start.strftime('%d.%m.%Y'), Zeit=f"{n['slot'].start:%H:%M}–{n['end']:%H:%M}",
                Benötigt=n['required'], Vorhanden=n['assigned'], Fehlend=n['missing'],
                **{'Kasse fehlt':n['roles'].get('KASSE',0), 'Küche fehlt':n['roles'].get('KUECHE',0)}) for n in needs]),
                hide_index=True, height=280)
        else:
            st.success('Keine offenen Besetzungen.' if not all_needs else 'Keine offenen Besetzungen für diese Filter.')
        with st.expander('Weitere Optionen'):
            mode = st.radio('Bearbeitungsweg', ['Offene Besetzung schließen', 'Weitere Bearbeitungsmöglichkeiten'], horizontal=True,key='manual_edit_mode')
            reason = st.text_input('Begründung (optional)')
        need = None
        action = 'Dienst hinzufügen'
        old = new = None
        editing = mode == 'Weitere Bearbeitungsmöglichkeiten'
        if editing:
            action = st.radio('Änderung', ['Dienst hinzufügen', 'Dienst ersetzen', 'Dienst entfernen'], horizontal=True,key=f'manual_action_{w.id}')
            if action != 'Dienst hinzufügen':
                duties = list(w.result['assignments'])
                if duties:
                    old = st.selectbox('Bisheriger Dienst', duties, format_func=label,key=f'manual_old_{w.id}')
                else:
                    st.info('Keine Dienste zum Bearbeiten vorhanden.')
        elif needs:
            if st.session_state.get(f'need_{w.id}_{w.changes}',needs[0]['index']) not in [n['index'] for n in needs]:
                st.session_state[f'need_{w.id}_{w.changes}']=needs[0]['index']
            index = st.selectbox('Offenen Personalbedarf auswählen', [n['index'] for n in needs],
                                 format_func=lambda i: need_label(next(n for n in needs if n['index']==i)),
                                 key=f'need_{w.id}_{w.changes}')
            need = next(n for n in needs if n['index']==index)
            st.write(f"{branch_names.get(need['slot'].branch,need['slot'].branch)} · {need['slot'].start:%d.%m.%Y %H:%M}–{need['end']:%H:%M}")
            role_text=', '.join({'KASSE':'Kasse','KUECHE':'Küche'}.get(role,role)+f': {count}' for role,count in need['roles'].items() if count) or 'keine'
            st.caption(f"Benötigt: {need['required']} · Vorhanden: {need['assigned']} · Fehlend: {need['missing']} · Fehlende Pflichtrollen: {role_text}")
        can_edit = editing or need is not None
        available_people=[]
        if can_edit and action != 'Dienst entfernen' and (action=='Dienst hinzufügen' or old is not None):
            st.subheader('2. Einsatz prüfen')
            duty_branch=duty_day=None
            if editing:
                locations=sorted({s.branch for s in w.problem['slots']})
                default_branch=old.shift.branch if old else selected
                duty_branch=st.selectbox('Restaurant für neuen Dienst',locations,
                    index=locations.index(default_branch) if default_branch in locations else 0,format_func=lambda b:branch_names.get(b,b))
                dates=sorted({s.start.date() for s in w.problem['slots'] if s.branch==duty_branch})
                duty_day=st.selectbox('Tag für neuen Dienst',dates,
                    index=dates.index(old.shift.start.date()) if old and old.shift.start.date() in dates else 0,
                    format_func=lambda d:d.strftime('%d.%m.%Y'))
            cache_key=(w.id,w.changes,need['index'] if need else None,old.key if old else None,duty_branch,duty_day,id(w.problem['assignments']))
            cached_options=st.session_state.get('_manual_options')
            if not cached_options or cached_options[0]!=cache_key:
                with st.spinner('Verfügbare Dienste prüfen …'):
                    options,reasons=suitable_assignments(w,need,old,branch=duty_branch,day=duty_day)
                st.session_state['_manual_options']=(cache_key,options,reasons)
            else:
                _,options,reasons=cached_options
            people=sorted({a.employee for a in options},key=lambda i:(w.problem['employees'][i].attributes['nachname'],i))
            available_people=people
            if people:
                names={i:f"{w.problem['employees'][i].attributes['vorname']} {w.problem['employees'][i].attributes['nachname']}" for i in people}
                person=st.selectbox('Person für neuen Dienst',people,format_func=names.get,
                                    key=f'person_{w.id}_{w.changes}_{need["index"] if need else "direct"}_{old.key if old else ""}')
                new=st.selectbox('Neuer Dienst (Zeit, Rolle und Pause)',[a for a in options if a.employee==person],format_func=label,
                    key=f'manual_new_{w.id}_{w.changes}_{need["index"] if need else str(duty_day)+str(duty_branch)}_{person}_{old.key if old else ""}')
            else:
                st.info('Keine geeignete Person verfügbar')
                st.caption('Kein zulässiger Dienst besetzt diesen Engpass direkt. Bestehende Dienste und andere Zeiten können Sie gesondert prüfen.')
                st.button('Erweiterte Dienstbearbeitung öffnen',on_click=open_direct_edit)
                with st.expander('Warum ist niemand verfügbar?'):
                    for reason,count in reasons.items():
                        st.write(f'{reason}: {count} Personen')
                    st.caption('Geprüft: Verfügbarkeit, Qualifikation, Abwesenheiten, Arbeitszeiten, Pausen und Ruhezeiten einschließlich der aktuellen Änderungen.')
        if need is not None and not editing and (not available_people or getattr(w,'availability_requests',[])):
            from .availability_request_view import render as render_requests
            render_requests(w,need,available_people)
        preview=None
        try:
            if not can_edit or (action!='Dienst hinzufügen' and old is None):
                raise ValueError('')
            if action!='Dienst entfernen' and new is None:
                raise ValueError('Bitte zuerst einen verfügbaren neuen Dienst auswählen. Es wird nichts entfernt oder übernommen.')
            _, preview = w.preview(old.key if old else None, new)
        except ValueError as error:
            if str(error) and (new is not None or (action=='Dienst entfernen' and old is not None)): explain_error(error)
        else:
            st.subheader('3. Änderung übernehmen')
            if new is not None: st.write(label(new))
            if need:
                from .theme import number
                def gap_hours(result, roles=False):
                    return sum((r['role_shortage'] if roles else max(r['shortage'],r['minimum_shortage']))*r['slot_hours']
                               for i in need['indices'] for r in [result['coverage'][i]])
                st.write(f"Ausgewählter Engpass: {number(gap_hours(w.result),2)} → {number(gap_hours(preview),2)} offene Personalstunden · Kasse/Küche: {number(gap_hours(w.result,True),2)} → {number(gap_hours(preview,True),2)} offene Rollenstunden.")
            from .theme import number
            st.caption('Wochenplan: '+number(w.result['metrics']['uncovered_staff_hours'],2)+' → '+number(preview['metrics']['uncovered_staff_hours'],2)+' offene Personalstunden · Plankosten: '+number(w.result['metrics']['wage_cost_eur'],2)+' → '+number(preview['metrics']['wage_cost_eur'],2)+' €')
            st.caption('Die Übernahme erstellt einen Vorschlag. Mitarbeiterzustimmung und betriebliche Freigabe bleiben erforderlich.')
            confirm = st.checkbox('Angezeigte Auswirkungen bestätigen',
                                  key=f'confirm_{w.id}_{w.changes}_{old.key if old else ""}_{new.key if new else ""}')
            if st.button('Änderung übernehmen', disabled=not confirm):
                from .theme import number
                before=w.result['metrics']['coverage_ratio']
                w.apply(old.key if old else None, new, reason=reason, confirmed=confirm)
                st.session_state['_manual_last_change']=(w.id,
                    f"Änderung als Vorschlag übernommen · Rechnerische Abdeckung {number(before*100,2)} → {number(w.result['metrics']['coverage_ratio']*100,2)} % · {number(w.result['metrics']['uncovered_staff_hours'],2)} Personalstunden bleiben offen.")
                st.rerun()
        plan_name_key=f'manual_named_plan_name_{w.id}'
        plan_name=st.text_input('Name des Schichtplans',value=w.label if w.label!='Manuelle Arbeitsversion' else
                                default_plan_name(owner,w.problem['start']),
                                key=plan_name_key,max_chars=100)
        if st.button('Planvorschlag speichern',type='primary',width='stretch',key=f'manual_save_{w.id}',disabled=not plan_name.strip(),
                     help='Speichert diese geprüfte Planfassung lokal. Eine betriebliche Freigabe wird dadurch nicht erteilt.'):
            from .manual_state import save_named_plan
            try:
                stored_plan=save_named_plan(w,plan_name,update_id=w.id)
                st.session_state[f'_select_saved_plan_after_save_{owner}']=stored_plan.id
                st.success(f'{stored_plan.label} wurde erfolgreich lokal gespeichert. Keine betriebliche Freigabe.')
            except (ValueError,OSError,sqlite3.Error) as error:
                explain_error(error)
        st.download_button('Excel-Datei der Arbeitsversion herunterladen', export_excel(w.problem, w.export_result()),
                           f'arbeitsversion_{w.problem["start"]:%Y-%m-%d}.xlsx',
                           'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        with st.expander('Technischer Bereich: Änderungsverlauf und Exporte'):
            if preview is not None:
                with st.expander('Technischer Änderungsnachweis'):
                    show_table(pd.DataFrame(plan_rows(w.problem,preview)),hide_index=True)
                    show_table(pd.DataFrame([dict(Stand=name,**result['metrics']) for name,result in [('Vorher',w.result),('Nachher',preview)]]),hide_index=True)
            with st.expander(f'Änderungsverlauf ({w.changes})'):
                show_table(pd.DataFrame([dict(Zeitpunkt=e['timestamp'], Vorher=label(e['before']) if e['before'] else '—',
                                         Nachher=label(e['after']) if e['after'] else '—', Begründung=e['reason'])
                                     for e in w.history]), hide_index=True)
            if saved.get(w.id,{}).get('kind')!='saved_plan':
                w.label = st.text_input('Bezeichnung der Arbeitsversion', value=w.label, key=f'manual_label_{w.id}')
                if st.button('Arbeitsversion speichern'):
                    save_workspace(w)
                    version_caption.caption(workspace_description(w,saved.get(w.id)))
                    st.success('Arbeitsversion lokal gespeichert.')
            accept = st.checkbox('Offenen Prognosebedarf ausdrücklich bestätigen')
            st.caption('Die Prototyp-Freigabe ist eine technische Prüfung. Sie ersetzt keine Mitarbeiterzustimmung oder betriebliche Einsatzfreigabe.')
            if st.button('Freigabe im Prototyp'):
                w.release(accept_demand_gap=accept)
                save_workspace(w)
                st.rerun()
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
        explain_error(error)
