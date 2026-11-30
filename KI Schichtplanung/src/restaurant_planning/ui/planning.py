"""Interaktive Wochenplanung; keine stillen Lockerungen bei Unlösbarkeit."""
from restaurant_planning.paths import planning_database, c10_database
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import json
import hashlib
import os
import sqlite3
from pathlib import Path
import pandas as pd
import altair as alt
import streamlit as st
from .presentation import show_error
from .tables import display_table as show_table
from .theme import chart,number,notice,chart_style
from .presentation import label
from restaurant_planning.optimization.domain import load_policy
from restaurant_planning.optimization.service import prepare,export_excel,plan_rows,week_rows
from restaurant_planning.optimization.solver import solve,baseline
from restaurant_planning.pipeline import ROOT
from .state import remember_plan
from .scenario_overview import SCENARIO_LABELS
from .progress import run_with_progress,job_exists,pending_notice,busy,submit,requested
from .plan_display import presentation
from .manual_state import for_plan
from restaurant_planning.optimization.progress import PhaseTracker,phase
from restaurant_planning.runtime_cache import revisions

REFERENCE_ROOT = ROOT / 'experiments/controlled_20261119'
REFERENCE_DATABASE = c10_database()
REFERENCE_CONTEXT = REFERENCE_ROOT / 'reusable_weeks/context_23.json'


def show_c10_metrics(problem, result, *, legacy=False):
    metrics=result['metrics']
    columns=st.columns(4)
    columns[0].metric('Rechnerische Personalabdeckung' if result.get('organizationally_confirmed') is False else 'Personalabdeckung',number(metrics['coverage_ratio']*100,2,' %'))
    columns[1].metric('Offene Personalstunden',number(metrics['uncovered_staff_hours'],2,' h'))
    columns[2].metric('Plankosten (EUR)',number(metrics['wage_cost_eur'],2,' €'))
    violations=metrics.get('personnel_rule_violations',metrics.get('rule_violations'))
    columns[3].metric('Personalregelfehler',number(violations,0))
    if violations: st.error('Personalregelverstöße festgestellt. Keine Freigabe möglich.')



def selected_result(cached):
    owner = st.session_state.get('active_scenario', 'original173')
    workspace = for_plan(st.session_state, owner, cached)
    original = cached[2]
    if not workspace or not (workspace.changes or workspace.released):
        return original
    version = st.radio('Planstand für Ansicht und Excel', ['Automatisch erstellter Plan', 'Manuelle Arbeitsversion'],
                       horizontal=True, key=f'plan_version_{workspace.id}')
    if version == 'Automatisch erstellter Plan':
        return original
    stored = st.session_state.get('_manual_plan_display')
    if not stored or stored[0] is not workspace.result or stored[1] != workspace.status:
        stored = (workspace.result, workspace.status, workspace.export_result())
        st.session_state['_manual_plan_display'] = stored
    st.info(f'Manuelle Arbeitsversion · {workspace.status}')
    return stored[2]


def input_revision(database=None):
    """Invalidate in-memory plans after import, retraining or policy changes."""
    paths=[planning_database(),ROOT/'models/demand_production.joblib',ROOT/'config/planning.json']
    if database: paths.append(Path(database))
    return revisions(paths)


def compute_plan(start,branches,method,policy,now,scenario,database=None,week_document=None,*,progress=None):
    """Pure computation outside Streamlit's instrumented script thread."""
    tracker=PhaseTracker(progress)
    with tracker.activate():
        with phase('Personaldaten, Nachfrage und Kandidaten vorbereiten',.05):
            problem=prepare(start,branches,method,policy,now,test_scenario=scenario,database=database,week_document=week_document)
        if week_document is not None:
            from restaurant_planning.optimization.c10_week_search import plan_week
            result,reference=plan_week(problem)
        else:
            with phase('Schichtplan optimieren und unabhängig prüfen',.4):
                result=solve(problem)
            with phase('Vergleichsplan berechnen',.9):
                reference=baseline(problem)
        result['performance']=tracker.summary()
    return problem,result,reference


def render_legacy_planning(selected):
    st.subheader('Woche und Eingaben festlegen')
    st.caption('Zusätzlicher historischer Planungspfad für einzelne Filialen oder separat bestätigte Personalimporte. Für reguläre Wochenpläne verwenden Sie „Wochenplan erstellen“.')
    st.warning('Synthetischer Planungstest, keine rechtlich freigegebene Einsatzplanung. Kapazität und Rollenbesetzung sind Szenarioannahmen. Fehlende Bestätigungen werden nicht erfunden.')
    strategy=st.selectbox('Zusätzliche Prüffunktion',['Bisherige Strategie','C10 – isolierte Vorschau'],
                          format_func=lambda value: 'Historische Einzel- oder Mehrfilialplanung' if value=='Bisherige Strategie' else 'Separaten datierten Personalimport prüfen',
                          help='Die separate Vorschau benötigt eine eigene Testdatenbank und bestätigte Wochenangaben.', disabled=busy(st.session_state))
    database=None; replay=False; week_bytes=None
    if strategy!='Bisherige Strategie':
        st.info('C10-Vorschau: keine Aktivierung der produktiven Datenbasis. 173 Mitarbeitende, getrennte Personalversion und gehaltene Reserve.')
        database=st.text_input('C10-Testdatenbank',value=os.environ.get('RESTAURANT_C10_PREVIEW_DATABASE',''),
                               key='c10_preview_database', disabled=busy(st.session_state))
        if not database:
            st.session_state.pop('planning_result',None)
            if REFERENCE_DATABASE.is_file():
                st.button('Geprüfte Referenzdatenbank auswählen', on_click=st.session_state.update,
                          args=({'c10_preview_database': str(REFERENCE_DATABASE)},), disabled=busy(st.session_state))
            st.info('Zuerst die C10-Excel und ihre Metadaten mit dem isolierten Import prüfen. Pfad der Testdatenbank angeben.'); return
        if not Path(database).is_file():
            st.session_state.pop('planning_result',None)
            st.error('C10-Testdatenbank nicht gefunden. Bitte den Pfad zur isolierten SQLite-Datei prüfen.')
            return
        replay=st.checkbox('Testwoche mit simuliertem Planungszeitpunkt wiederholen',value=False, disabled=busy(st.session_state))
    if not database:
        replay=st.checkbox('Testwoche mit simuliertem Planungszeitpunkt wiederholen',value=False, disabled=busy(st.session_state))
    now=datetime.now(ZoneInfo('Europe/Berlin'))
    if replay:
        now=datetime(2026,11,11,12,tzinfo=ZoneInfo('Europe/Berlin'))
        st.warning('Simulation mit Planungszeitpunkt fünf Tage vor dem ausgewählten Montag.')
    tomorrow=now.date()+timedelta(days=1)
    first_monday=tomorrow+timedelta(days=(-tomorrow.weekday())%7)
    restaurant=st.selectbox('Planungsrestaurant',['Alle vier Restaurants','F01','F02','F03','F04'],index=0 if database or selected=='Alle' else int(selected[-1]),disabled=(busy(st.session_state) or (bool(database))))
    start=st.date_input('Wochenbeginn (Montag)',value=first_monday,min_value=first_monday if replay else tomorrow,format='DD.MM.YYYY', disabled=busy(st.session_state))
    if database:
        if replay:
            now=datetime.combine(start-timedelta(days=5),datetime.min.time(),tzinfo=ZoneInfo('Europe/Berlin'))+timedelta(hours=12)
        upload=st.file_uploader('Bestätigter Wochenkontext (JSON)',type=['json'], disabled=busy(st.session_state))
        try:
            if upload is not None:
                week_bytes=upload.getvalue()
            elif os.environ.get('RESTAURANT_C10_WEEKS'):
                path=Path(os.environ['RESTAURANT_C10_WEEKS'])/(start.isoformat()+'.json')
                if path.is_file(): week_bytes=path.read_bytes()
            elif start.isoformat()=='2026-11-23' and st.checkbox('Bestätigten Referenzkontext für 23.–29.11.2026 laden', disabled=busy(st.session_state)):
                week_bytes=REFERENCE_CONTEXT.read_bytes()
            if week_bytes is not None:
                document=json.loads(week_bytes)
                if not isinstance(document,dict) or document.get('week_start')!=start.isoformat():
                    raise ValueError('Der Wochenkontext muss den gewählten Montag als week_start enthalten.')
        except (ValueError,OSError) as error:
            st.session_state.pop('planning_result',None)
            st.error(f'Wochenkontext (JSON) nicht verwendbar: {error}')
            return
        if week_bytes is None:
            st.session_state.pop('planning_result',None)
            st.info('Bitte Reserve, Zeitgutschriften für alle 173 IDs und bekannte Randdienste für diesen Montag bestätigen und den Wochenkontext laden.')
            return
        st.caption('Frische Wochenplanung für alle vier Restaurants mit CP-SAT und anschließender Rollenprüfung.')
        restaurant='Alle vier Restaurants'
        method='random_forest'
    else:
        method=st.selectbox('Bedarfsmethode',['random_forest','historical_mean'],format_func=lambda value:'Modellprognose (Random Forest)' if value=='random_forest' else 'Historischer Durchschnitt',
                            help='Verfahren zur Schätzung der erwarteten Bestellungen. Daraus wird der Personalbedarf berechnet.', disabled=busy(st.session_state))
    a,b=st.columns(2)
    capacity=a.selectbox('Bestellungen pro Mitarbeiterstunde',[5,6,7,8],index=1,
                         help='Annahme: Wie viele Bestellungen bearbeitet eine Person pro Arbeitsstunde? Ein kleinerer Wert erhöht den errechneten Personalbedarf.', disabled=busy(st.session_state))
    minimum=b.number_input('Verbindliche Mindestbesetzung (Szenario)',min_value=2,value=2,step=1,
                           help='Mindestens benötigte Personen je geöffnetem Restaurant und Zeitabschnitt.', disabled=busy(st.session_state))
    strict=st.checkbox('Vertragliche Wochen-Untergrenzen zwingend erreichen',value=False,
                       help='Wenn aktiviert, muss jede Person ihre vertragliche Mindeststundenzahl erreichen. Das kann eine Lösung verhindern.', disabled=busy(st.session_state))
    st.caption('Standard: Vertragsstunden sind Sollziele, Obergrenzen bleiben zwingend. Unterplanung wird ausgewiesen. Strenger Modus kann aufgrund der Datenlage unlösbar sein.')
    with st.expander('Expertenbereich: Regelprofil und Einschränkungen'):
        shown=load_policy()
        if strategy!='Bisherige Strategie':
            from restaurant_planning.optimization.c10_rules import profile
            shown=profile(shown)
        st.json(shown)
        st.write('Je geöffneter Viertelstunde: eine eigenständig qualifizierte Person an Kasse und Küche, keine Doppelzählung einer Person in zwei Rollen. Dies sind ausdrücklich konfigurierbare Projektanforderungen. Minderjährige bleiben mangels individueller Freigaben standardmäßig ausgeschlossen. Standortwechsel bleiben ohne bestätigte Mobilität gesperrt.')
        st.write('Die bisherige Strategie behält 24 Stunden zwischen Schichtstarts. Die C10-Vorschau verwendet 11 Stunden Ruhe ohne zusätzliche Startsperre und einen Ersatzruheblock mit vollständigem freien Werktag. Volle Schultagssperren, Pausen und Stundenlimits bleiben zwingend.')
    with st.expander('Expertenbereich: zusätzliche Testszenarien'):
        test_enabled=st.checkbox('Separates, unbestätigtes Testszenario für Öffnungszeiten / Pflichtrollen',value=False, disabled=busy(st.session_state))
        test_json='{}'
        if test_enabled:
            st.warning('Unbestätigter Test: Die Originalkonfiguration bleibt erhalten. Verfügbarkeiten und Personalregeln können hier nicht verändert werden. Abweichende Öffnungszeiten liegen außerhalb der bestätigten Prognosebedingungen.')
            test_json=st.text_area('Testparameter (JSON; Öffnungszeiten in Minuten ab Mitternacht)',value='{"opening_hours": {}, "role_requirements": {"KASSE": 1, "KUECHE": 1}}', disabled=busy(st.session_state))
            st.caption('Beispiel für einen ausdrücklich hypothetischen Öffnungstest: "opening_hours": {"F01": [360, 120]}. 360 = 06:00, 120 = 02:00 am Folgetag. Kein Nachweis tatsächlicher Öffnungszeiten.')
    from .planning_controls import horizon
    if start+timedelta(days=6)>horizon()[1] and not (database and week_bytes and document.get('forecast')):
        st.warning('Diese zusätzliche Testplanung benötigt eine vollständige Woche innerhalb des Modellhorizonts oder einen bestätigten datierten Prognosekontext. Für Zukunftssimulationen mit dem Original- oder erweiterten Personalbestand wählen Sie „Wochenplan erstellen“. Für den angepassten Bestand sind passende datierte Personaleingaben erforderlich.')
        return
    try:
        revision=input_revision(database)
    except OSError:
        st.session_state.pop('planning_result',None)
        st.info('Datenbasis oder Modell fehlt. Zuerst Import und Training ausführen.'); return
    signature=(restaurant,str(start),method,float(capacity),int(minimum),strict,test_enabled,test_json,strategy,database,replay,hashlib.sha256(week_bytes or b'').hexdigest(),revision)
    st.divider()
    st.subheader('Planung starten')
    st.caption('Die Berechnung verwendet die oben gewählten Eingaben und kann mehrere Minuten dauern.')
    pending_notice(st.session_state)
    if st.button('Wochenplan erstellen',type='primary',on_click=submit,args=('legacy',), disabled=busy(st.session_state)) or requested('legacy') or job_exists(st.session_state,('legacy',signature)):
        try:
            policy=load_policy(); policy['orders_per_employee_hour']=float(capacity); policy['minimum_staff']=int(minimum); policy['enforce_contract_minimum']=strict
            if strategy!='Bisherige Strategie':
                from restaurant_planning.optimization.c10_rules import profile
                policy=profile(policy)
            branches=['F01','F02','F03','F04'] if restaurant=='Alle vier Restaurants' else [restaurant]
            scenario=json.loads(test_json) if test_enabled else None
            problem,result,reference=run_with_progress(compute_plan,start,branches,method,policy,now,scenario,database,document if database else None,
                                                       job_key=('legacy',signature))
            if not remember_plan(st.session_state,'original173',(signature,problem,result,reference)):return
        except (ValueError,OSError,RuntimeError,sqlite3.Error) as error:
            if st.session_state.get('active_scenario','original173')!='original173':return
            st.session_state.pop('planning_result',None)
            show_error(error, 'Planung nicht möglich')
    cached=st.session_state.get('planning_result')
    if not cached: return
    if cached[0]!=signature:
        st.session_state.pop('planning_result',None)
        st.info('Parameter oder Datenbasis geändert. Schichtplan erneut erstellen.'); return
    _,problem,automatic,reference=cached
    result=selected_result(cached)
    from .planning_results import branch_filter,shortage_windows,show_shortages,roster_view,filtered_rows,source_notice
    source_notice(result)
    if result.get('metrics') and result.get('coverage'):
        show_c10_metrics(problem,result,legacy=True)
    if problem.get('personnel_basis'):
        if not problem['personnel_basis'].get('boundary_complete',False):
            st.warning('Nachbarwochen unvollständig. Ruhezeiten wurden nur gegen die angegebenen Randdienste geprüft.')
        st.caption(f"C10 gültig ab {problem['personnel_basis']['effective_from']}. Gehaltene Reserve: {number(problem['personnel_basis']['reserve_hours'],2,' h')}, in der Grunddeckung nicht mitgezählt.")
    st.subheader(f"Ergebnis: {label(result['status'])}")
    if result.get('manual_status'):
        if result['manual_hard_gaps']:
            st.warning('Offene Mindestbesetzungen oder Pflichtrollen. Die Freigabe ist gesperrt.')
        elif not result['complete']:
            st.warning('Prognostizierter Personalbedarf ist teilweise offen.')
    elif not result.get('complete',False):
        st.error('UNVOLLSTÄNDIG – NICHT FREIGABEFÄHIG. Der Teilplan hält die geprüften Personalregeln ein. Offene Mindestbesetzungen und Pflichtpositionen sperren die Freigabe.')
    else:
        st.info('Vollständige Abdeckung im gewählten Szenario. Die fachlichen und rechtlichen Freigabevorbehalte des Regelprofils bleiben bestehen.')
    branch = branch_filter(problem, 'legacy_result_branch')
    gaps = shortage_windows(problem,result,branch)
    roster_tab,gaps_tab,flow_tab=st.tabs(['Wochenplan','Abdeckung & Engpässe','Von der Prognose zum Schichtplan'])
    with flow_tab:
        from .planning_flow import render_flow
        render_flow(problem,result,'legacy')
    with roster_tab:
        st.subheader('Wochen-Dienstplan · Netto-Arbeitszeit ohne Pausen')
        from .roster import show_roster
        show_roster(roster_view(problem,result,branch,gaps))
        with st.expander('Einzeldienste und Arbeitsstunden je Mitarbeiter'):
            st.caption('Vollständige Nachweise für den gesamten Plan, unabhängig vom Ansichtsfilter.')
            show_table(pd.DataFrame(plan_rows(problem,result)),hide_index=True)
            show_table(pd.DataFrame(result['employee_hours']),hide_index=True)
    with gaps_tab:
        show_shortages(gaps,key='legacy_shortages')
        st.subheader('Besetzungsbedarf und tatsächliche Planbesetzung')
        coverage=filtered_rows(pd.DataFrame(result['coverage']),branch)
        if not coverage.empty:
            show_table(coverage.style.apply(lambda r:['background-color: #fce2de' if not r.get('complete',True) else '' for _ in r],axis=1),hide_index=True)
            view=coverage.copy(); view['start']=pd.to_datetime(view.start)
            view=view.groupby('start')[['required','assigned']].sum()
            view=view.reindex(pd.date_range(problem['start'],problem['end'],freq='15min',inclusive='left'),fill_value=0)
            chart(view,x_label='Planwoche',y_label='Benötigte / eingeplante Personen')
        if result['conflicts']:
            st.subheader('Ungedeckte Zeitfenster und fehlende Qualifikationen')
            show_table(filtered_rows(pd.DataFrame(result['conflicts']),branch),hide_index=True)
    st.subheader('Vergleich bei identischen Eingaben und Regeln')
    show_table(pd.DataFrame([dict(method=r['method'],status=r['status'],**r['metrics']) for r in (automatic,reference)]),hide_index=True)
    st.caption('0 Personalregelverstöße bedeutet keine Betriebsfreigabe: Fehlende Besetzung und Pflichtrollen werden zusätzlich ausgewiesen. Die Abdeckung hat Vorrang vor Rollenlücken und weichen Zielen. Ein Zeitlimit liefert den besten gefundenen Plan, keinen Optimalitätsnachweis.')
    name = 'schichtplanung_arbeitsversion.xlsx' if result.get('manual_status') else 'schichtplanung.xlsx'
    st.download_button('Excel-Export des Plans / Konfliktberichts',presentation(st.session_state,problem,result)['excel'],name,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


def open_settings():
    st.session_state['planning_area']='Einstellungen und Nachweise'


def close_settings():
    st.session_state['planning_area']='Wochenplan erstellen'


def render_planning(selected):
    from restaurant_planning.optimization.scenarios import compute_scenario, scenario_revision
    scenario_id = st.session_state.get('active_scenario', 'original173')
    preferences=st.session_state.setdefault('scenario_preferences',{}).setdefault(scenario_id,{})
    from .planning_controls import settings,week_issue,horizon
    # The settings view reuses existing supported inputs; no development modes here.
    if st.session_state.pop('_open_settings',False):
        st.session_state['planning_area']='Einstellungen und Nachweise'
    if st.session_state.get('planning_area')=='Einstellungen und Nachweise':
        st.button('Zurück zur Wochenplanung',on_click=close_settings,disabled=busy(st.session_state))
        settings(scenario_id,preferences)
        return
    left,right=st.columns([4,1])
    left.caption('Alle vier Restaurants werden gemeinsam geplant.')
    right.button('Einstellungen',on_click=open_settings,disabled=busy(st.session_state),width='stretch')
    execution=st.radio('Ausführung',['Neuen Plan berechnen','Schnell-Demo'],key=scenario_id+'_execution',
        index=1 if preferences.get('execution') in ('Schnell-Demo','Schnell-Demo (Referenzplan)') else 0,
        horizontal=True,disabled=busy(st.session_state))
    preferences['execution']=execution
    if execution=='Schnell-Demo':
        from .reference_planning import render_reference_planning
        if scenario_id=='demo199':
            from .saved_demo import SAVED_DEMO,load_verified_saved_demo,activate
            if not SAVED_DEMO.is_file():
                st.error('Der unabhängig geprüfte Wochenplan des erweiterten Personalbestands fehlt. Es wird kein anderer Plan als Ersatz verwendet.')
                return
            st.caption('Gespeicherter Wochenplan des erweiterten Personalbestands · Woche 23.–29.11.2026 · vor dem Laden erneut geprüft.')
            if st.button('Schnell-Demo laden',type='primary',disabled=busy(st.session_state),width='stretch'):
                try:
                    with st.spinner('Gespeicherten Lauf und vollständige Nachweise prüfen …'):
                        cached=load_verified_saved_demo()
                    activate(st.session_state,cached)
                except (ValueError,OSError) as error:
                    show_error(error,'Schnell-Demo konnte nicht geladen werden');return
            cached=st.session_state.get('manual_latest_plans',{}).get('demo199')
            if cached and cached[2].get('saved_demo_used'):
                try:
                    checked=load_verified_saved_demo()
                    from .reference_metadata import scenario_metadata
                    if scenario_metadata(cached[1])!=scenario_metadata(checked[1]) or cached[2]['assignments']!=checked[2]['assignments']:
                        raise ValueError('Der gespeicherte Wochenplan stimmt nicht mit den aktuellen Eingaben überein.')
                    render_result(cached)
                except (ValueError,OSError) as error: st.error(str(error))
            return
        cached=render_reference_planning(scenario_id,label='Schnell-Demo laden')
        if cached:render_result(cached)
        return
    demo = scenario_id == 'demo199'
    adjusted = scenario_id == 'c10_173'
    today=datetime.now(ZoneInfo('Europe/Berlin')).date()
    tomorrow=today+timedelta(days=1)
    monday=tomorrow+timedelta(days=(-tomorrow.weekday())%7)
    if adjusted:
        start=datetime(2026,11,23).date()
        st.write('Planwoche: 23.–29.11.2026 · geprüfte C10-Woche')
        method,capacity,minimum,strict,replay='random_forest',6,2,False,True
    else:
        start=st.date_input('Wochenbeginn (Montag)',value=preferences.get('week',datetime(2026,11,23).date() if demo else monday),min_value=horizon()[0],key=scenario_id+'_week',format='DD.MM.YYYY',disabled=busy(st.session_state))
        method=preferences.get('method','random_forest'); capacity=preferences.get('capacity',6)
        minimum=preferences.get('minimum',2); strict=preferences.get('strict',demo)
        replay=bool(preferences.get('replay',False) or start<=today)
    preferences.update(week=start,method=method,capacity=capacity,minimum=minimum,strict=strict)
    issue=week_issue(scenario_id,start)
    if issue:
        st.warning(issue)
        return
    now=datetime.combine(start-timedelta(days=5),datetime.min.time(),tzinfo=ZoneInfo('Europe/Berlin'))+timedelta(hours=12) if replay else datetime.now(ZoneInfo('Europe/Berlin'))
    if replay: st.caption(f'Testwoche mit simuliertem Planungszeitpunkt: {now:%d.%m.%Y %H:%M}.')
    st.caption(f'Annahmen: {capacity} Bestellungen pro Mitarbeiterstunde · Mindestbesetzung {minimum}.')
    if start+timedelta(days=6)>horizon()[1]:
        st.warning('Zukunftssimulation außerhalb des unterstützten Modellhorizonts. Nachfrage und vorhandene Personalannahmen werden fortgeschrieben; neue Abwesenheiten und vollständige Nachbarwochen sind nicht bestätigt.')
        if demo: st.caption('Der erweiterte Personalbestand nutzt synthetische Testkräfte und dokumentierte Wochenannahmen. Das sind keine neu bestätigten Personalangaben.')
    try:
        from restaurant_planning.optimization.scenarios import DATABASE
        revision = input_revision(DATABASE if adjusted else planning_database())
        signature = (scenario_id,str(start),method,capacity,minimum,strict,replay,scenario_revision(scenario_id),revision)
    except OSError as error:
        show_error(error, 'Szenario-Eingaben fehlen'); return
    cached = st.session_state.get('planning_result')
    if cached and cached[0] != signature:
        st.session_state.pop('planning_result',None)
        cached = None
    with st.container(border=True,key=f'card_action_{scenario_id}'):
        st.subheader('Schichtplan erstellen')
        st.write(f'{SCENARIO_LABELS[scenario_id]} · {start:%d.%m.%Y} bis {start+timedelta(days=6):%d.%m.%Y} · alle vier Restaurants')
        st.caption('Die Berechnung kann mehrere Minuten dauern. Anschließend sehen Sie den Wochenplan, die Personalabdeckung und mögliche Engpässe.')
        start_planning = st.button('Wochenplan erstellen',type='primary',on_click=submit,args=('planning',), disabled=busy(st.session_state),width='stretch')
    pending_notice(st.session_state)
    if start_planning or requested('planning') or job_exists(st.session_state,('planning',signature)):
        try:
            if not job_exists(st.session_state,('planning',signature)):
                from .planning_controls import preflight
                with st.spinner('Eingaben und Wochenkontext vor der Optimierung prüfen …'):
                    preflight(start,scenario_id,method=method,capacity=capacity,minimum=minimum,strict=strict,now=now)
            problem,result,reference = run_with_progress(compute_scenario,start,scenario_id,method=method,capacity=capacity,minimum=minimum,strict=strict,now=now,
                                                         job_key=('planning',signature))
            cached = (signature,problem,result,reference)
            if not remember_plan(st.session_state,scenario_id,cached):return
        except (ValueError,OSError,RuntimeError,sqlite3.Error) as error:
            if st.session_state.get('active_scenario',scenario_id)!=scenario_id:return
            st.session_state.pop('planning_result',None)
            st.session_state['_ui_calculation_error']=str(error)
            show_error(error, 'Planung nicht möglich'); return
    if not cached:
        st.caption('Es wurde noch kein Plan für diese Eingaben berechnet. Starten Sie mit „Wochenplan erstellen“.'); return
    render_result(cached)


def render_result(cached):
    _,problem,automatic,reference = cached
    scenario_id=problem['scenario_id']; start=problem['start'].date()
    st.subheader('Ergebnisse prüfen und exportieren')
    from .saved_plan_views import show_save_notice
    result = selected_result(cached)
    if not result.get('metrics'):
        from .planning_diagnostics import show_failure
        show_failure(problem,result)
        return
    from .planning_flow import validate_demand_link
    validate_demand_link(problem,result)
    from .planning_results import branch_filter,shortage_windows,show_shortages,roster_view,filtered_rows,source_notice
    source_notice(result)
    if result.get('reference_plan_used'):
        st.caption(f"Referenzwoche ab {start:%d.%m.%Y}")
    if problem['personnel_basis']['extrapolation']:
        st.warning('Die Planwoche liegt außerhalb des geprüften Prognosezeitraums von 31 Tagen. Die Nachfrage wurde aus Modellwerten fortgeschrieben; das Ergebnis ist eine Simulation.')
    show_c10_metrics(problem,result)
    st.caption('Stunden und Plankosten gelten für die gewählte Woche.')
    if result.get('saved_demo_used'):
        st.caption('Erweiterter Personalbestand mit synthetischen Testkräften. Die Auswirkungen eines Ausfalls werden für den konkreten Vorschlag geprüft.')
    if result.get('manual_status'):
        if result['manual_hard_gaps']:
            st.warning('Offene Mindestbesetzungen oder Pflichtrollen. Die Freigabe ist gesperrt.')
        elif not result['complete']:
            st.warning('Prognostizierter Personalbedarf ist teilweise offen.')
    elif result.get('saved_demo_used'):
        if result['complete']:
            st.success('Gespeicherter Wochenplan erneut geprüft · vollständige Abdeckung im Ausgangsplan.')
        else:
            st.error('Der gespeicherte Plan ist nicht ausreichend gepr?ft. Keine Abdeckungszusage.')
    elif result['complete']:
        st.success('100 % Abdeckung · Gesamtbedarf, Mindestbesetzung, Kasse und Küche vollständig gedeckt.')
    elif not result.get('reference_plan_used'):
        st.warning('UNVOLLSTÄNDIG – NICHT FREIGABEFÄHIG. Fehlende Stunden und Pflichtrollen bleiben sichtbar.')
    st.caption('Nachbarwochen sind nicht vollständig bestätigt. Plankosten sind nominale Lohnkosten, keine Lohnabrechnung.')
    branch = branch_filter(problem, f'{scenario_id}_result_branch')
    gaps = shortage_windows(problem,result,branch)
    display=presentation(st.session_state,problem,result)
    from .gap_overview import render as render_gap_overview
    coverage_tab, roster, flow = st.tabs(['Abdeckung & Engpässe','Wochenplan','Von der Prognose zum Schichtplan'])
    with flow:
        from .planning_flow import render_flow
        render_flow(problem,result,scenario_id)
    with roster:
        from .roster import show_roster
        st.caption('Manuell angepasster Wochenplan' if result.get('manual_status') else
                   'Gespeicherter Referenzplan der Schnell-Demo' if result.get('reference_plan_used') else
                   'Gespeicherter Wochenplan · erneut geprüft' if result.get('saved_demo_used') else 'Automatisch erstellter Wochenplan')
        show_roster(roster_view(problem,result,branch,gaps))
        st.caption('— = kein geplanter Dienst. Kasse und Küche bezeichnen die Aufgabe; (+1) steht für ein Ende am Folgetag.')
    with coverage_tab:
        render_gap_overview(problem,result,gaps,f'{scenario_id}_week_gaps',branch)
        frame = filtered_rows(display['coverage'],branch)
        if not frame.empty:
            series=frame.assign(start=pd.to_datetime(frame.start)).groupby('start',as_index=False).agg(
                Personalbedarf=('required','sum'),Planbesetzung=('assigned','sum'),
                Fehlende_Personen=('shortage','sum'),Fehlende_Mindestbesetzung=('minimum_shortage','sum'),
                Fehlende_Pflichtrollen=('role_shortage','sum'))
            line_data=series.melt(id_vars='start',value_vars=['Personalbedarf','Planbesetzung'],
                                  var_name='Reihe',value_name='Personen')
            lines=alt.Chart(line_data).mark_line(interpolate='step-after').encode(
                x=alt.X('start:T',title='Datum und Uhrzeit',axis=alt.Axis(format='%a %d.%m. %H:%M',labelAngle=-35)),
                y=alt.Y('Personen:Q',title='Personen je 15 Minuten',scale=alt.Scale(zero=True)),
                color=alt.Color('Reihe:N',scale=alt.Scale(domain=['Personalbedarf','Planbesetzung'],range=['#12304A','#00A6A6']),
                                legend=alt.Legend(title=None,orient='bottom')),
                strokeDash=alt.StrokeDash('Reihe:N',scale=alt.Scale(domain=['Personalbedarf','Planbesetzung'],range=[[1,0],[7,4]]),legend=None),
                size=alt.Size('Reihe:N',scale=alt.Scale(domain=['Personalbedarf','Planbesetzung'],range=[3.5,2.5]),legend=None),
                tooltip=[alt.Tooltip('start:T',title='Zeitpunkt',format='%d.%m.%Y %H:%M'),
                         alt.Tooltip('Reihe:N',title='Reihe'),alt.Tooltip('Personen:Q',title='Personen')])
            actual_gaps=series[(series.Fehlende_Personen>0)|(series.Fehlende_Mindestbesetzung>0)|(series.Fehlende_Pflichtrollen>0)]
            markers=alt.Chart(actual_gaps).mark_point(color='#E27A24',filled=True,shape='diamond',size=90).encode(
                x='start:T',y='Planbesetzung:Q',
                tooltip=[alt.Tooltip('start:T',title='Engpasszeitpunkt',format='%d.%m.%Y %H:%M'),
                         alt.Tooltip('Fehlende_Personen:Q',title='Fehlende Personen'),
                         alt.Tooltip('Fehlende_Mindestbesetzung:Q',title='Fehlende Mindestbesetzung'),
                         alt.Tooltip('Fehlende_Pflichtrollen:Q',title='Fehlende Pflichtrollen')])
            st.altair_chart(chart_style((lines+markers).properties(height=330)),width='stretch')
            st.caption('Orange Markierungen zeigen nur berechnete Personal-, Mindestbesetzungs- oder Pflichtrollenlücken.')
    suffix = '_arbeitsversion' if result.get('manual_status') else ''
    from .plan_versions import default_plan_name
    default_name=default_plan_name(scenario_id,start)
    name_key=f"saved_plan_name_{scenario_id}_{start:%Y%m%d}"
    plan_name=st.text_input('Name des Schichtplans',value=default_name,key=name_key,max_chars=100)
    if st.button('Planvorschlag speichern',type='primary',width='stretch'):
        try:
            from .plan_versions import save_named_visible_plan
            saved=save_named_visible_plan(st.session_state,cached,result,plan_name)
            st.session_state[f'_select_saved_plan_after_save_{scenario_id}']=saved.id
            st.success(f'{saved.label} wurde erfolgreich lokal gespeichert. Keine betriebliche Freigabe.')
        except (ValueError,OSError,sqlite3.Error) as error:
            show_error(error,'Planvorschlag nicht gespeichert')
    st.download_button('Excel-Export des Plans / Konfliktberichts',display['excel'],f'{scenario_id}_{start}{suffix}.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
