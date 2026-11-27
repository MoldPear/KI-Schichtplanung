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
import streamlit as st
from .tables import show_table
from .theme import chart,number,notice
from restaurant_planning.optimization.domain import load_policy
from restaurant_planning.optimization.service import prepare,export_excel,plan_rows,week_rows
from restaurant_planning.optimization.solver import solve,baseline
from restaurant_planning.pipeline import ROOT
from .state import remember_plan
from .scenario_overview import SCENARIO_LABELS
from .progress import run_with_progress,job_exists,pending_notice
from .plan_display import presentation
from .manual_state import for_plan
from restaurant_planning.optimization.progress import PhaseTracker,phase
from restaurant_planning.runtime_cache import revisions

REFERENCE_ROOT = ROOT / 'experiments/controlled_20261119'
REFERENCE_DATABASE = c10_database()
REFERENCE_CONTEXT = REFERENCE_ROOT / 'reusable_weeks/context_23.json'


def show_c10_metrics(problem, result, *, legacy=False):
    metrics = result['metrics']
    first, second, third = st.columns(3)
    coverage = f"{metrics['coverage_ratio']:.2%}" if legacy else number(metrics['coverage_ratio']*100,2,' %')
    first.metric('Personalabdeckung',coverage)
    second.metric('Gedeckte Personalstunden',f"{metrics['covered_staff_hours']:.2f}")
    third.metric('Plankosten (EUR)',f"{metrics['wage_cost_eur']:.2f}")
    columns = st.columns(4)
    columns[0].metric('Personallücke (h)',f"{metrics['uncovered_staff_hours']:.2f}")
    rows = result['coverage']
    minimum = sum(row['minimum_shortage'] * row['slot_hours'] for row in rows)
    columns[1].metric('Mindestbesetzungslücke (h)',f'{minimum:.2f}')
    for column, role, label in zip(columns[2:], ('KASSE', 'KUECHE'), ('Kassenlücke (h)', 'Küchenlücke (h)')):
        gap = sum(max(0, slot.roles.get(role, 0) - row.get(f'role_{role}', 0)) * row['slot_hours']
                  for slot, row in zip(problem['slots'], rows, strict=True))
        column.metric(label,f'{gap:.2f}')
    a,b,c=st.columns(3)
    a.metric('Geplante Arbeitsstunden',number(metrics['staff_hours'],2,' h'))
    b.metric('Personalregelfehler',number(metrics.get('personnel_rule_violations',metrics.get('rule_violations',0)),0))
    duration=result.get('performance',{}).get('total_seconds',metrics.get('seconds'))
    if result.get('reference_plan_used'):
        duration=result.get('reference_metadata',{}).get('computed_seconds',duration)
    if result.get('manual_status'):
        c.metric('Manuelle Änderungen', result['manual_changes'])
    else:
        c.metric('Ursprüngliche Berechnungsdauer' if result.get('reference_plan_used') else 'Berechnungsdauer',number(duration,1,' s'))
    if metrics.get('personnel_rule_violations',metrics.get('rule_violations',0)):
        st.error('Personalregelverstöße festgestellt. Der Plan darf nicht freigegeben werden.')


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
    st.subheader('3. Woche und Eingaben festlegen')
    st.caption('Erweiterte Einstellungen für die Standardplanung oder eine getrennte Personalvorschau.')
    st.warning('Synthetischer Planungstest, keine rechtlich freigegebene Einsatzplanung. Kapazität und Rollenbesetzung sind Szenarioannahmen. Fehlende Bestätigungen werden nicht erfunden.')
    strategy=st.selectbox('Planungsstrategie',['Bisherige Strategie','C10 – isolierte Vorschau'],
                          format_func=lambda value: 'Standardplanung' if value=='Bisherige Strategie' else 'Angepasste Personaldaten separat testen (C10)',
                          help='Die separate Vorschau benötigt eine eigene Testdatenbank und bestätigte Wochenangaben.')
    database=None; replay=False; week_bytes=None
    if strategy!='Bisherige Strategie':
        st.info('C10-Vorschau: keine Aktivierung der produktiven Datenbasis. 173 Mitarbeitende, getrennte Personalversion und gehaltene Reserve.')
        database=st.text_input('C10-Testdatenbank',value=os.environ.get('RESTAURANT_C10_PREVIEW_DATABASE',''),
                               key='c10_preview_database')
        if not database:
            st.session_state.pop('planning_result',None)
            if REFERENCE_DATABASE.is_file():
                st.button('Geprüfte Referenzdatenbank auswählen', on_click=st.session_state.update,
                          args=({'c10_preview_database': str(REFERENCE_DATABASE)},))
            st.info('Zuerst die C10-Excel und ihre Metadaten mit dem isolierten Import prüfen. Pfad der Testdatenbank angeben.'); return
        if not Path(database).is_file():
            st.session_state.pop('planning_result',None)
            st.error('C10-Testdatenbank nicht gefunden. Bitte den Pfad zur isolierten SQLite-Datei prüfen.')
            return
        replay=st.checkbox('Testwoche mit simuliertem Planungszeitpunkt wiederholen',value=False)
    if not database:
        replay=st.checkbox('Testwoche mit simuliertem Planungszeitpunkt wiederholen',value=False)
    now=datetime.now(ZoneInfo('Europe/Berlin'))
    if replay:
        now=datetime(2026,11,11,12,tzinfo=ZoneInfo('Europe/Berlin'))
        st.warning('Simulation mit Planungszeitpunkt fünf Tage vor dem ausgewählten Montag.')
    tomorrow=now.date()+timedelta(days=1)
    first_monday=tomorrow+timedelta(days=(-tomorrow.weekday())%7)
    restaurant=st.selectbox('Planungsrestaurant',['Alle vier Restaurants','F01','F02','F03','F04'],index=0 if database or selected=='Alle' else int(selected[-1]),disabled=bool(database))
    start=st.date_input('Wochenbeginn (Montag)',value=first_monday,min_value=first_monday if replay else tomorrow,format='DD.MM.YYYY')
    if database:
        if replay:
            now=datetime.combine(start-timedelta(days=5),datetime.min.time(),tzinfo=ZoneInfo('Europe/Berlin'))+timedelta(hours=12)
        upload=st.file_uploader('Bestätigter Wochenkontext (JSON)',type=['json'])
        try:
            if upload is not None:
                week_bytes=upload.getvalue()
            elif os.environ.get('RESTAURANT_C10_WEEKS'):
                path=Path(os.environ['RESTAURANT_C10_WEEKS'])/(start.isoformat()+'.json')
                if path.is_file(): week_bytes=path.read_bytes()
            elif start.isoformat()=='2026-11-23' and st.checkbox('Bestätigten Referenzkontext für 23.–29.11.2026 laden'):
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
                            help='Verfahren zur Schätzung der erwarteten Bestellungen. Daraus wird der Personalbedarf berechnet.')
    a,b=st.columns(2)
    capacity=a.selectbox('Bestellungen pro Mitarbeiterstunde',[5,6,7,8],index=1,
                         help='Annahme: Wie viele Bestellungen bearbeitet eine Person pro Arbeitsstunde? Ein kleinerer Wert erhöht den errechneten Personalbedarf.')
    minimum=b.number_input('Verbindliche Mindestbesetzung (Szenario)',min_value=2,value=2,step=1,
                           help='Mindestens benötigte Personen je geöffnetem Restaurant und Zeitabschnitt.')
    strict=st.checkbox('Vertragliche Wochen-Untergrenzen zwingend erreichen',value=False,
                       help='Wenn aktiviert, muss jede Person ihre vertragliche Mindeststundenzahl erreichen. Das kann eine Lösung verhindern.')
    st.caption('Standard: Vertragsstunden sind Sollziele, Obergrenzen bleiben zwingend. Unterplanung wird ausgewiesen. Strenger Modus kann aufgrund der Datenlage unlösbar sein.')
    with st.expander('Regelprofil und Einschränkungen'):
        shown=load_policy()
        if strategy!='Bisherige Strategie':
            from restaurant_planning.optimization.c10_rules import profile
            shown=profile(shown)
        st.json(shown)
        st.write('Je geöffneter Viertelstunde: eine eigenständig qualifizierte Person an Kasse und Küche, keine Doppelzählung einer Person in zwei Rollen. Dies sind ausdrücklich konfigurierbare Projektanforderungen. Minderjährige bleiben mangels individueller Freigaben standardmäßig ausgeschlossen. Standortwechsel bleiben ohne bestätigte Mobilität gesperrt.')
        st.write('Die bisherige Strategie behält 24 Stunden zwischen Schichtstarts. Die C10-Vorschau verwendet 11 Stunden Ruhe ohne zusätzliche Startsperre und einen Ersatzruheblock mit vollständigem freien Werktag. Volle Schultagssperren, Pausen und Stundenlimits bleiben zwingend.')
    test_enabled=st.checkbox('Separates, unbestätigtes Testszenario für Öffnungszeiten / Pflichtrollen',value=False)
    test_json='{}'
    if test_enabled:
        st.warning('Unbestätigter Test: Die Originalkonfiguration bleibt erhalten. Verfügbarkeiten und Personalregeln können hier nicht verändert werden. Abweichende Öffnungszeiten liegen außerhalb der bestätigten Prognosebedingungen.')
        test_json=st.text_area('Testparameter (JSON; Öffnungszeiten in Minuten ab Mitternacht)',value='{"opening_hours": {}, "role_requirements": {"KASSE": 1, "KUECHE": 1}}')
        st.caption('Beispiel für einen ausdrücklich hypothetischen Öffnungstest: "opening_hours": {"F01": [360, 120]}. 360 = 06:00, 120 = 02:00 am Folgetag. Kein Nachweis tatsächlicher Öffnungszeiten.')
    try:
        revision=input_revision(database)
    except OSError:
        st.session_state.pop('planning_result',None)
        st.info('Datenbasis oder Modell fehlt. Zuerst Import und Training ausführen.'); return
    signature=(restaurant,str(start),method,float(capacity),int(minimum),strict,test_enabled,test_json,strategy,database,replay,hashlib.sha256(week_bytes or b'').hexdigest(),revision)
    st.divider()
    st.subheader('4. Planung starten')
    st.caption('Die Berechnung verwendet die oben gewählten Eingaben und kann mehrere Minuten dauern.')
    pending_notice(st.session_state)
    if st.button('Neuen Plan berechnen',type='primary') or job_exists(st.session_state,('legacy',signature)):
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
            st.error(f'Planung nicht möglich: {error}')
    cached=st.session_state.get('planning_result')
    if not cached: return
    if cached[0]!=signature:
        st.session_state.pop('planning_result',None)
        st.info('Parameter oder Datenbasis geändert. Schichtplan erneut erstellen.'); return
    _,problem,automatic,reference=cached
    result=selected_result(cached)
    if result.get('metrics') and result.get('coverage'):
        show_c10_metrics(problem,result,legacy=True)
    if problem.get('personnel_basis'):
        if not problem['personnel_basis'].get('boundary_complete',False):
            st.warning('Nachbarwochen unvollständig. Ruhezeiten wurden nur gegen die angegebenen Randdienste geprüft.')
        st.caption(f"C10 gültig ab {problem['personnel_basis']['effective_from']}. Gehaltene Reserve: {problem['personnel_basis']['reserve_hours']:g} Stunden, in der Grunddeckung nicht mitgezählt.")
    st.subheader(f"Ergebnis: {result['status']}")
    if result.get('manual_status'):
        if result['manual_hard_gaps']:
            st.warning('Offene Mindestbesetzungen oder Pflichtrollen. Die Freigabe ist gesperrt.')
        elif not result['complete']:
            st.warning('Prognostizierter Personalbedarf ist teilweise offen.')
    elif not result.get('complete',False):
        st.error('UNVOLLSTÄNDIG – NICHT FREIGABEFÄHIG. Der Teilplan hält die geprüften Personalregeln ein. Offene Mindestbesetzungen und Pflichtpositionen sperren die Freigabe.')
    else:
        st.info('Vollständige Abdeckung im gewählten Szenario. Die fachlichen und rechtlichen Freigabevorbehalte des Regelprofils bleiben bestehen.')
    st.subheader('Wochen-Dienstplan · Netto-Arbeitszeit ohne Pausen')
    show_table(pd.DataFrame(week_rows(problem,result)),hide_index=True,height=600)
    with st.expander('Einzeldienste und Arbeitsstunden je Mitarbeiter'):
        show_table(pd.DataFrame(plan_rows(problem,result)),hide_index=True)
        show_table(pd.DataFrame(result['employee_hours']),hide_index=True)
    st.subheader('Besetzungsbedarf und tatsächliche Planbesetzung')
    coverage=pd.DataFrame(result['coverage'])
    if not coverage.empty:
        show_table(coverage.style.apply(lambda r:['background-color: #fce2de' if not r.get('complete',True) else '' for _ in r],axis=1),hide_index=True)
        view=coverage.copy(); view['start']=pd.to_datetime(view.start)
        view=view.groupby('start')[['required','assigned']].sum()
        view=view.reindex(pd.date_range(problem['start'],problem['end'],freq='15min',inclusive='left'),fill_value=0)
        chart(view,x_label='Planwoche',y_label='Benötigte / eingeplante Personen')
    if result['conflicts']:
        st.subheader('Ungedeckte Zeitfenster und fehlende Qualifikationen')
        show_table(pd.DataFrame(result['conflicts']),hide_index=True)
    st.subheader('Vergleich bei identischen Eingaben und Regeln')
    show_table(pd.DataFrame([dict(method=r['method'],status=r['status'],**r['metrics']) for r in (automatic,reference)]),hide_index=True)
    st.caption('0 Personalregelverstöße bedeutet keine Betriebsfreigabe: Fehlende Besetzung und Pflichtrollen werden zusätzlich ausgewiesen. Die Abdeckung hat Vorrang vor Rollenlücken und weichen Zielen. Ein Zeitlimit liefert den besten gefundenen Plan, keinen Optimalitätsnachweis.')
    name = 'schichtplanung_arbeitsversion.xlsx' if result.get('manual_status') else 'schichtplanung.xlsx'
    st.download_button('Excel-Export des Plans / Konfliktberichts',presentation(st.session_state,problem,result)['excel'],name,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


def render_planning(selected):
    from restaurant_planning.optimization.scenarios import compute_scenario, scenario_revision
    scenario_id = st.session_state.get('active_scenario', 'original173')
    preferences=st.session_state.setdefault('scenario_preferences',{}).setdefault(scenario_id,{})
    modes=['C10 · automatische Wochenplanung', 'Erweiterte Planung / bisherige Funktionen']
    mode_labels = {modes[0]: 'Automatische Wochenplanung', modes[1]: 'Erweiterte Planung (Original173)'}
    with st.container(border=True,key=f'card_mode_{scenario_id}'):
        st.subheader('2. Restaurants und Planungsverfahren')
        restaurants=st.session_state.get('_restaurant_labels',dict.fromkeys(['F01','F02','F03','F04']))
        st.multiselect('Restaurants der automatischen Wochenplanung',list(restaurants),default=list(restaurants),disabled=True,
                       format_func=lambda k:restaurants[k] or k,key=f'{scenario_id}_restaurants',help='Die automatische Wochenplanung plant alle vier Restaurants gemeinsam. Einzelne Restaurants können über die erweiterte Planung ausgewählt werden.')
        st.caption('Der Modus legt fest, welche Planungsfunktion Sie nutzen möchten. Die gewählte Datenbasis bleibt oben sichtbar.')
        mode = st.selectbox('Planungsmodus',modes,index=modes.index(preferences.get('mode',modes[0])),
                            key=f'{scenario_id}_mode',format_func=mode_labels.get,
                            help='Automatische Wochenplanung: einen neuen Plan für das gewählte Szenario berechnen. Erweiterte Planung: zusätzliche Einstellungen und eine separate Personalvorschau; verfügbar unter Original173.')
        if mode == modes[0]:
            st.caption(f'Personalbasis: {SCENARIO_LABELS[scenario_id]}. Das Planungsverfahren ist für alle drei Bestände dieselbe automatische Suche (intern: C10).')
            executions=['Neuen Plan berechnen','Schnell-Demo (Referenzplan)']
            execution=st.radio('Ausführung',executions,index=executions.index(preferences.get('execution',executions[0])),
                               key=f'{scenario_id}_execution',horizontal=True,
                               help='Die Schnell-Demo lädt einen zuvor berechneten Plan für die feste Referenzwoche. Eine neue Berechnung führt die vollständige Planung mit Ihren Eingaben aus.')
            preferences['execution']=execution
        else:
            st.caption('Zusätzliche Planungs- und Vergleichseinstellungen; nur mit dem Planungsszenario Original173 verfügbar.')
    preferences['mode']=mode
    if mode != 'C10 · automatische Wochenplanung':
        if scenario_id != 'original173':
            st.info('Wählen Sie oben das Planungsszenario „Original173“, um die erweiterte Planung zu nutzen. Für das aktuell gewählte Szenario steht die „Automatische Wochenplanung“ zur Verfügung.')
            return
        render_legacy_planning(selected)
        return
    if execution=='Schnell-Demo (Referenzplan)':
        from .reference_planning import render_reference_planning
        cached=render_reference_planning(scenario_id)
        if cached:
            render_result(cached)
        return
    demo = scenario_id == 'demo199'
    adjusted = scenario_id == 'c10_173'
    with st.expander('Personaldaten und Annahmen des gewählten Szenarios'):
        if demo:
            st.write('Demo199 ergänzt die 173 bestehenden Mitarbeitenden um 26 Testkräfte. Für den Test sind Qualifikationen, Einwilligungen und freiwillige Verfügbarkeiten angepasst. Hinzu kommen bezahlte Freistellungen für ausgeschlossene Minderjährige, Zeitkonten und 57 Stunden Personalreserve. Vier Schichten aus der Vorwoche reichen in die Planwoche hinein. Die Wochenvorlage wird auf die gewählte Woche datiert.')
            doc = json.loads((ROOT/'config/demo199.json').read_text(encoding='utf8'))
            st.caption('Dokumentierte Vereinbarungen und Änderungen im Detail:')
            st.json(doc['agreements'])
            show_table(pd.DataFrame([{k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else str(v) for k,v in row.items()} for row in doc['changes']]), hide_index=True)
        elif adjusted:
            st.write('Angepasstes C10 verwendet dieselben 173 Mitarbeitenden wie Original173. Bei 96 Personen wurden Verfügbarkeiten, Qualifikationen, Freigaben für Nacht- und Wochenendarbeit oder Stundenobergrenzen angepasst. Berücksichtigt werden außerdem 57 Stunden Personalreserve, 110,25 Stunden Zeitgutschriften und bekannte Schichten der Vorwoche.')
            st.caption('Die dokumentierte Personalabdeckung von 90,56 % stammt aus einem früheren Prüflauf. „Neuen Plan berechnen“ führt eine neue Planung aus.')
        else:
            st.write('Original173 verwendet die unveränderten Qualifikationen und Verfügbarkeiten der Original-Personaldaten. Zusätzliche Testkräfte, Reserve und Zeitgutschriften werden nicht ergänzt. Eine separate Vorschau mit angepassten Personaldaten ist über die erweiterte Planung erreichbar.')
    with st.container(border=True,key=f'card_inputs_{scenario_id}'):
        st.subheader('3. Planungszeitraum auswählen')
        if adjusted:
            st.info('Für Angepasstes C10 sind die Woche 23.–29.11.2026 und die geprüften Eingaben fest vorgegeben. Deshalb sind diese Felder gesperrt.')
        else:
            st.caption('Wählen Sie die Planwoche und die Annahmen für den Personalbedarf.')
        replay = st.checkbox('Testwoche mit simuliertem Planungszeitpunkt wiederholen',value=True if adjusted else preferences.get('replay',demo),disabled=adjusted,key=f'{scenario_id}_replay',
                             help='Für einen wiederholbaren Test wird so geplant, als wäre es fünf Tage vor dem gewählten Montag, um 12 Uhr.')
        preferences['replay']=replay
        today = datetime.now(ZoneInfo('Europe/Berlin')).date()
        tomorrow = today+timedelta(days=1)
        monday = tomorrow+timedelta(days=(-tomorrow.weekday())%7)
        initial_week=preferences.get('week',datetime(2026,11,23).date() if replay else monday)
        start = st.date_input('Wochenbeginn (Montag)', value=initial_week,
                              min_value=datetime(2026,11,2).date() if replay else min(tomorrow,initial_week),disabled=adjusted,key=f'{scenario_id}_week',format='DD.MM.YYYY')
        preferences['week']=start
        if start.weekday():
            st.error('Bitte einen Montag als Wochenbeginn wählen.'); return
        now = datetime.combine(start-timedelta(days=5),datetime.min.time(),tzinfo=ZoneInfo('Europe/Berlin'))+timedelta(hours=12) if replay else datetime.now(ZoneInfo('Europe/Berlin'))
        if replay: st.caption(f'Simulierter Planungszeitpunkt: {now:%d.%m.%Y %H:%M}.')
        if not adjusted:
            st.caption('Original173 und Demo199 erlauben eine freie Wochenwahl. Für Zeiträume außerhalb des geprüften Prognosezeitraums von 31 Tagen werden Modellwerte fortgeschrieben; solche Ergebnisse gelten als Simulation.')
        st.markdown('**4. Planungseinstellungen festlegen**')
        a,b,c = st.columns(3)
        methods=['random_forest','historical_mean']; capacities=[5,6,7,8]
        method = a.selectbox('Bedarfsmethode',methods,index=methods.index(preferences.get('method','random_forest')), disabled=adjusted,format_func=lambda x: 'Modellprognose (Random Forest)' if x=='random_forest' else 'Historischer Durchschnitt', key=f'{scenario_id}_method',
                             help='Verfahren zur Schätzung der erwarteten Bestellungen. Daraus wird der Personalbedarf berechnet.')
        capacity = b.selectbox('Bestellungen pro Mitarbeiterstunde',capacities,index=capacities.index(preferences.get('capacity',6)),disabled=adjusted,key=f'{scenario_id}_capacity',
                               help='Annahme: Wie viele Bestellungen bearbeitet eine Person pro Arbeitsstunde? Ein kleinerer Wert erhöht den errechneten Personalbedarf.')
        minimum = c.number_input('Verbindliche Mindestbesetzung (Szenario)', min_value=2,value=preferences.get('minimum',2),step=1,disabled=adjusted,key=f'{scenario_id}_minimum',
                                 help='Mindestens benötigte Personen je geöffnetem Restaurant und Zeitabschnitt.')
        strict = st.checkbox('Vertragliche Wochen-Untergrenzen zwingend erreichen', value=preferences.get('strict',demo),disabled=adjusted,key=f'{scenario_id}_strict',
                             help='Wenn aktiviert, muss jede Person ihre vertragliche Mindeststundenzahl erreichen. Andernfalls sind diese Stunden ein Planungsziel. Stundenobergrenzen gelten immer.')
        preferences.update(method=method,capacity=capacity,minimum=minimum,strict=strict)
        with st.expander('Welche Regeln werden berücksichtigt?'):
            st.write('Stundenobergrenzen, Qualifikationen, Pausen, Ruhezeiten und gesperrte Schultage sind verbindlich. Bei der Verbesserung des Plans können Dienste auf andere Wochentage verschoben werden. Eine vollständige Besetzung ist nicht für jede Woche oder Eingabe garantiert.')
    try:
        from restaurant_planning.optimization.scenarios import DATABASE
        revision = input_revision(DATABASE if adjusted else planning_database())
        signature = (scenario_id,str(start),method,capacity,minimum,strict,replay,scenario_revision(scenario_id),revision)
    except OSError as error:
        st.error(f'Szenario-Eingaben fehlen: {error}'); return
    cached = st.session_state.get('planning_result')
    if cached and cached[0] != signature:
        st.session_state.pop('planning_result',None)
        cached = None
    with st.container(border=True,key=f'card_action_{scenario_id}'):
        st.subheader('5. Schichtplan erstellen')
        st.write(f'{SCENARIO_LABELS[scenario_id]} · {start:%d.%m.%Y} bis {start+timedelta(days=6):%d.%m.%Y} · alle vier Restaurants')
        st.caption('Die Berechnung kann mehrere Minuten dauern. Anschließend sehen Sie den Wochenplan, die Personalabdeckung und mögliche Engpässe.')
        start_planning = st.button('Neuen Plan berechnen',type='primary')
    pending_notice(st.session_state)
    if start_planning or job_exists(st.session_state,('planning',signature)):
        try:
            problem,result,reference = run_with_progress(compute_scenario,start,scenario_id,method=method,capacity=capacity,minimum=minimum,strict=strict,now=now,
                                                         job_key=('planning',signature))
            cached = (signature,problem,result,reference)
            if not remember_plan(st.session_state,scenario_id,cached):return
        except (ValueError,OSError,RuntimeError,sqlite3.Error) as error:
            if st.session_state.get('active_scenario',scenario_id)!=scenario_id:return
            st.session_state.pop('planning_result',None)
            st.error(f'Planung nicht möglich: {error}'); return
    if not cached:
        st.caption('Es wurde noch kein Plan für diese Eingaben berechnet. Starten Sie die Berechnung mit „Neuen Plan berechnen“.'); return
    render_result(cached)


def render_result(cached):
    _,problem,automatic,reference = cached
    scenario_id=problem['scenario_id']; start=problem['start'].date()
    st.subheader('6. Ergebnisse prüfen und exportieren')
    result = selected_result(cached)
    if result.get('reference_plan_used'):
        st.info('Geladener Referenzplan · Schnell-Demo · keine neue Wochenplanung. Die folgenden Kennzahlen stammen aus den gespeicherten und erneut geprüften Diensten.')
        st.caption(f"Laden und Prüfen: {result['load_performance']['total_seconds']:.2f} Sekunden · Referenzwoche {start:%d.%m.%Y} · ursprünglicher Planungszeitpunkt {problem['now']:%d.%m.%Y %H:%M}.")
    if problem['personnel_basis']['extrapolation']:
        st.warning('Die Planwoche liegt außerhalb des geprüften Prognosezeitraums von 31 Tagen. Die Nachfrage wurde aus Modellwerten fortgeschrieben; das Ergebnis ist eine Simulation.')
    if not result.get('metrics'):
        st.error(f"Kein gültiger Plan gefunden: {result['status']}. Vertragsuntergrenzen oder Eingaben prüfen.")
        return
    show_c10_metrics(problem,result)
    st.caption('Planung für alle vier Restaurants. Stunden und Plankosten zählen nur Arbeitsanteile innerhalb der gewählten Woche; eingehende Randdienste sind im Wochenplan gekennzeichnet.')
    if result.get('manual_status'):
        if result['manual_hard_gaps']:
            st.warning('Offene Mindestbesetzungen oder Pflichtrollen. Die Freigabe ist gesperrt.')
        elif not result['complete']:
            st.warning('Prognostizierter Personalbedarf ist teilweise offen.')
    elif result['complete']:
        st.success('100 % Abdeckung · Gesamtbedarf, Mindestbesetzung, Kasse und Küche vollständig gedeckt.')
    else:
        st.warning('UNVOLLSTÄNDIG – NICHT FREIGABEFÄHIG. Fehlende Stunden und Pflichtrollen bleiben sichtbar.')
    st.caption('Synthetischer Hochschulprototyp. Nachbarwochen sind nicht vollständig bestätigt; keine rechtliche Betriebsfreigabe. Kosten = nominale Planlohnkosten, keine Lohnabrechnung.')
    display=presentation(st.session_state,problem,result)
    roster, coverage_tab, detail = st.tabs(['Wochenplan','Abdeckung & Engpässe','Vergleich & Prüfung'])
    with roster:
        from .roster import show_roster
        st.caption('Manuell angepasster Wochenplan' if result.get('manual_status') else
                   'Gespeicherter Referenzplan der Schnell-Demo' if result.get('reference_plan_used') else 'Neu berechneter Wochenplan')
        show_roster(display['roster'])
        st.caption('— = kein geplanter Dienst. Kasse und Küche bezeichnen die Aufgabe; (+1) steht für ein Ende am Folgetag.')
    with coverage_tab:
        frame = display['coverage']
        labels=dict(branch_id='Filiale',start='Beginn',end='Ende',required='Personalbedarf',assigned='Planbesetzung',
                    shortage='Fehlende Personen',minimum='Mindestbesetzung',minimum_shortage='Offene Mindestbesetzung',
                    role_shortage='Offene Pflichtrollen',role_KASSE='Kasse',role_KUECHE='Küche',
                    complete='Vollständig',unfilled_roles='Fehlende Rollen',slot_hours='Intervall (h)')
        chart(frame.assign(start=pd.to_datetime(frame.start)).groupby('start')[['required','assigned']].sum().rename(columns=labels),x_label='Planwoche',y_label='Benötigte / eingeplante Personen')
        show_table(frame.rename(columns=labels),hide_index=True)
        show_table(display['conflicts'].rename(columns=labels),hide_index=True)
    with detail:
        show_table(display['employee_hours'],hide_index=True)
        if reference:
            st.caption('Vergleich der automatischen Planung mit dem Vergleichsplan')
            show_table(pd.DataFrame([dict(method=r['method'] if 'method' in r else 'Kein gültiger Start',status=r['status'],**r['metrics']) for r in (automatic,reference)]),hide_index=True)
        with st.expander('Unabhängige Regelprüfung und Suchprotokoll'):
            st.json({k:automatic[k] for k in ('weekday_refinement','weekly_pattern_completion','cp_witness','start_diagnostics','coverage_repair') if k in automatic})
        if automatic.get('performance'):
            with st.expander('Gemessene Berechnungsphasen'):
                st.caption('Reale Laufzeiten dieses Berechnungslaufs. Übergeordnete Phasen enthalten ihre Teilschritte und dürfen nicht mit ihnen addiert werden.')
                show_table(pd.DataFrame(automatic['performance']['phases']),hide_index=True)
                st.write(f"Gesamte Neuberechnung: {automatic['performance']['total_seconds']:.2f} Sekunden")
    suffix = '_arbeitsversion' if result.get('manual_status') else ''
    st.download_button('Excel-Export des Plans / Konfliktberichts',display['excel'],f'{scenario_id}_{start}{suffix}.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    st.info('Krankheits-Neuplanung: In der Seitenleiste „Ausfall-Neuplanung“ öffnen und den aktuellen Plan laden.')
