"""Interaktive Wochenplanung; keine stillen Lockerungen bei Unlösbarkeit."""
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import json
import hashlib
import os
import sqlite3
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import streamlit as st
from restaurant_planning.optimization.domain import load_policy
from restaurant_planning.optimization.service import prepare,export_excel,plan_rows,week_rows
from restaurant_planning.optimization.solver import solve,baseline
from restaurant_planning.pipeline import ROOT
from .state import remember_result

REFERENCE_ROOT = ROOT / 'experiments/controlled_20261119'
REFERENCE_DATABASE = REFERENCE_ROOT / 'integration_20261121/run_final_30s/c10_test.sqlite'
REFERENCE_CONTEXT = REFERENCE_ROOT / 'reusable_weeks/context_23.json'


def show_c10_metrics(problem, result):
    metrics = result['metrics']
    first, second, third = st.columns(3)
    first.metric('Personalabdeckung', f"{metrics['coverage_ratio']:.2%}")
    second.metric('Gedeckte Personalstunden', f"{metrics['covered_staff_hours']:.2f}")
    third.metric('Plankosten (EUR)', f"{metrics['wage_cost_eur']:.2f}")
    columns = st.columns(4)
    columns[0].metric('Personallücke (h)', f"{metrics['uncovered_staff_hours']:.2f}")
    rows = result['coverage']
    minimum = sum(row['minimum_shortage'] * row['slot_hours'] for row in rows)
    columns[1].metric('Mindestbesetzungslücke (h)', f"{minimum:.2f}")
    for column, role, label in zip(columns[2:], ('KASSE', 'KUECHE'), ('Kassenlücke (h)', 'Küchenlücke (h)')):
        gap = sum(max(0, slot.roles.get(role, 0) - row.get(f'role_{role}', 0)) * row['slot_hours']
                  for slot, row in zip(problem['slots'], rows, strict=True))
        column.metric(label, f"{gap:.2f}")


def input_revision(database=None):
    """Invalidate in-memory plans after import, retraining or policy changes."""
    paths=[ROOT/'data/processed/planning.sqlite',ROOT/'models/demand_production.joblib',ROOT/'config/planning.json']
    if database: paths.append(Path(database))
    return tuple(hashlib.sha256(p.read_bytes()).hexdigest() for p in paths)


def compute_plan(start,branches,method,policy,now,scenario,database=None,week_document=None):
    """Pure computation outside Streamlit's instrumented script thread."""
    problem=prepare(start,branches,method,policy,now,test_scenario=scenario,database=database,week_document=week_document)
    if week_document is not None:
        from restaurant_planning.optimization.c10_week_search import plan_week
        result,reference=plan_week(problem)
        return problem,result,reference
    result=solve(problem)
    return problem,result,baseline(problem)


def render_legacy_planning(selected):
    st.header('Automatische Schichtplanung')
    st.warning('Synthetischer Planungstest, keine rechtlich freigegebene Einsatzplanung. Kapazität und Rollenbesetzung sind Szenarioannahmen. Fehlende Bestätigungen werden nicht erfunden.')
    strategy=st.selectbox('Planungsstrategie',['Bisherige Strategie','C10 – isolierte Vorschau'])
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
    start=st.date_input('Wochenbeginn (Montag)',value=first_monday,min_value=first_monday if replay else tomorrow)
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
        method=st.selectbox('Bedarfsmethode',['random_forest','historical_mean'],format_func=lambda value:'Random Forest' if value=='random_forest' else 'Historischer Durchschnitt')
    a,b=st.columns(2)
    capacity=a.selectbox('Bestellungen pro Mitarbeiterstunde',[5,6,7,8],index=1)
    minimum=b.number_input('Verbindliche Mindestbesetzung (Szenario)',min_value=2,value=2,step=1)
    strict=st.checkbox('Vertragliche Wochen-Untergrenzen zwingend erreichen',value=False)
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
    if st.button('Schichtplan erstellen',type='primary'):
        try:
            policy=load_policy(); policy['orders_per_employee_hour']=float(capacity); policy['minimum_staff']=int(minimum); policy['enforce_contract_minimum']=strict
            if strategy!='Bisherige Strategie':
                from restaurant_planning.optimization.c10_rules import profile
                policy=profile(policy)
            branches=['F01','F02','F03','F04'] if restaurant=='Alle vier Restaurants' else [restaurant]
            with st.spinner('Kandidaten prüfen, CP-SAT lösen und Baseline vergleichen …'):
                scenario=json.loads(test_json) if test_enabled else None
                with ThreadPoolExecutor(max_workers=1,thread_name_prefix='restaurant-planner') as executor:
                    problem,result,reference=executor.submit(compute_plan,start,branches,method,policy,now,scenario,database,document if database else None).result()
            if not remember_result(st.session_state,'original173','planning_result',(signature,problem,result,reference)):return
        except (ValueError,OSError,RuntimeError,sqlite3.Error) as error:
            if st.session_state.get('active_scenario','original173')!='original173':return
            st.session_state.pop('planning_result',None)
            st.error(f'Planung nicht möglich: {error}')
    cached=st.session_state.get('planning_result')
    if not cached: return
    if cached[0]!=signature:
        st.session_state.pop('planning_result',None)
        st.info('Parameter oder Datenbasis geändert. Schichtplan erneut erstellen.'); return
    _,problem,result,reference=cached
    if result.get('metrics') and result.get('coverage'):
        show_c10_metrics(problem,result)
    if problem.get('personnel_basis'):
        if not problem['personnel_basis'].get('boundary_complete',False):
            st.warning('Nachbarwochen unvollständig. Ruhezeiten wurden nur gegen die angegebenen Randdienste geprüft.')
        st.caption(f"C10 gültig ab {problem['personnel_basis']['effective_from']}. Gehaltene Reserve: {problem['personnel_basis']['reserve_hours']:g} Stunden, in der Grunddeckung nicht mitgezählt.")
    st.subheader(f"Ergebnis: {result['status']}")
    if not result.get('complete',False):
        st.error('UNVOLLSTÄNDIG – NICHT FREIGABEFÄHIG. Der Teilplan hält die geprüften Personalregeln ein. Offene Mindestbesetzungen und Pflichtpositionen sperren die Freigabe.')
    else:
        st.info('Vollständige Abdeckung im gewählten Szenario. Die fachlichen und rechtlichen Freigabevorbehalte des Regelprofils bleiben bestehen.')
    st.subheader('Wochen-Dienstplan · Netto-Arbeitszeit ohne Pausen')
    st.dataframe(pd.DataFrame(week_rows(problem,result)),hide_index=True,height=600)
    with st.expander('Einzeldienste und Arbeitsstunden je Mitarbeiter'):
        st.dataframe(pd.DataFrame(plan_rows(problem,result)),hide_index=True)
        st.dataframe(pd.DataFrame(result['employee_hours']),hide_index=True)
    st.subheader('Besetzungsbedarf und tatsächliche Planbesetzung')
    coverage=pd.DataFrame(result['coverage'])
    if not coverage.empty:
        st.dataframe(coverage.style.apply(lambda r:['background-color: #fce2de' if not r.get('complete',True) else '' for _ in r],axis=1),hide_index=True)
        view=coverage.copy(); view['start']=pd.to_datetime(view.start)
        view=view.groupby('start')[['required','assigned']].sum()
        view=view.reindex(pd.date_range(problem['start'],problem['end'],freq='15min',inclusive='left'),fill_value=0)
        st.line_chart(view)
    if result['conflicts']:
        st.subheader('Ungedeckte Zeitfenster und fehlende Qualifikationen')
        st.dataframe(pd.DataFrame(result['conflicts']),hide_index=True)
    st.subheader('Vergleich bei identischen Eingaben und Regeln')
    st.dataframe(pd.DataFrame([dict(method=r['method'],status=r['status'],**r['metrics']) for r in (result,reference)]),hide_index=True)
    st.caption('0 Personalregelverstöße bedeutet keine Betriebsfreigabe: Fehlende Besetzung und Pflichtrollen werden zusätzlich ausgewiesen. Die Abdeckung hat Vorrang vor Rollenlücken und weichen Zielen. Ein Zeitlimit liefert den besten gefundenen Plan, keinen Optimalitätsnachweis.')
    st.download_button('Excel-Export des Plans / Konfliktberichts',export_excel(problem,result),'schichtplanung.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


def render_planning(selected):
    from restaurant_planning.optimization.scenarios import SCENARIOS, compute_scenario, scenario_revision
    scenario_id = st.session_state.get('active_scenario', 'original173')
    preferences=st.session_state.setdefault('scenario_preferences',{}).setdefault(scenario_id,{})
    modes=['C10 · automatische Wochenplanung', 'Erweiterte Planung / bisherige Funktionen']
    mode = st.selectbox('Planungsmodus',modes,index=modes.index(preferences.get('mode',modes[0])),key=f'{scenario_id}_mode')
    preferences['mode']=mode
    if mode != 'C10 · automatische Wochenplanung':
        if scenario_id != 'original173':
            st.info('Die erweiterten Import- und Vergleichsfunktionen stehen im Original-Szenario bereit.')
            return
        render_legacy_planning(selected)
        return
    st.header('Automatische Schichtplanung')
    st.caption(SCENARIOS[scenario_id] + ' · alle vier Restaurants · unabhängig berechneter C10-Plan')
    demo = scenario_id == 'demo199'
    adjusted = scenario_id == 'c10_173'
    if demo:
        st.info('Demo-Annahmen: 173 bestehende IDs mit den dokumentierten synthetischen C10-Qualifikationen und Einwilligungen + 26 Testkräfte. Dazu freiwillige Verfügbarkeiten, bezahlte Freistellung ausgeschlossener Minderjähriger, Zeitkonten, 57 h gehaltene Reserve und vier eingehende Randdienste. Diese Eingaben werden als synthetische Wochenvorlage neu datiert.')
        with st.expander('Dokumentierte Szenarioannahmen'):
            doc = json.loads((ROOT/'config/demo199.json').read_text(encoding='utf8'))
            st.json(doc['agreements'])
            st.dataframe(pd.DataFrame([{k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else str(v) for k,v in row.items()} for row in doc['changes']]), hide_index=True)
    elif adjusted:
        st.info('Angepasstes C10: dieselben 173 IDs, aber 96 dokumentiert veränderte Profile (Verfügbarkeit, Qualifikation, Nacht-/Wochenendfreigaben und Stundenobergrenzen). Datierter Kontext: 57 h gehaltene Reserve, 110,25 h Zeitgutschriften und bekannte Vorwoche. Keine zusätzlichen Mitarbeitenden. Die 90,56 % sind das frühere Prüfergebnis; der Button berechnet einen neuen Plan.')
        st.caption('Dieser Modus verwendet ausschließlich die vorhandene geprüfte Woche 23.–29.11.2026. Kontext und Personalversion werden nicht auf andere Wochen übertragen.')
    else:
        st.info('173 Mitarbeitende aus den unveränderten Original-Stammdaten. C10 plant mit diesen tatsächlichen Qualifikationen und Verfügbarkeiten. Keine zusätzlichen Kräfte, Demo-Freigaben oder erfundenen Reserve- und Zeitbuchungen. Die bisherige separate C10-Personalvorschau bleibt unter den erweiterten Funktionen verfügbar.')
    replay = st.checkbox('Testwoche mit simuliertem Planungszeitpunkt wiederholen',value=True if adjusted else preferences.get('replay',demo),disabled=adjusted,key=f'{scenario_id}_replay')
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
        st.caption('Freie Wochenwahl. Über den validierten 31-Tage-Horizont hinaus wird die Nachfrage rekursiv aus Modellwerten extrapoliert und als Simulation gekennzeichnet. Eine 100-%-Deckung wird ausschließlich aus den tatsächlich zugewiesenen Diensten ermittelt.')
    a,b,c = st.columns(3)
    methods=['random_forest','historical_mean']; capacities=[5,6,7,8]
    method = a.selectbox('Bedarfsmethode',methods,index=methods.index(preferences.get('method','random_forest')), disabled=adjusted,format_func=lambda x: 'Random Forest' if x=='random_forest' else 'Historischer Durchschnitt', key=f'{scenario_id}_method')
    capacity = b.selectbox('Bestellungen pro Mitarbeiterstunde',capacities,index=capacities.index(preferences.get('capacity',6)),disabled=adjusted,key=f'{scenario_id}_capacity')
    minimum = c.number_input('Verbindliche Mindestbesetzung (Szenario)', min_value=2,value=preferences.get('minimum',2),step=1,disabled=adjusted,key=f'{scenario_id}_minimum')
    strict = st.checkbox('Vertragliche Wochen-Untergrenzen zwingend erreichen', value=preferences.get('strict',demo),disabled=adjusted,key=f'{scenario_id}_strict')
    preferences.update(method=method,capacity=capacity,minimum=minimum,strict=strict)
    st.caption('Obergrenzen, Qualifikationen, Pausen, Ruhezeiten und Schultagssperren gelten zwingend. Die Nachoptimierung darf Dienste auf andere Wochentage verschieben. Zeitlimits garantieren keine Vollbesetzung für jede Woche oder Parameterwahl.')
    st.caption('Die erste Berechnung kann mehrere Minuten dauern. Angepasstes C10 bleibt an seine geprüften Eingaben gebunden; Original173 und 199 behalten die freie Wochenwahl.')
    try:
        from restaurant_planning.optimization.scenarios import DATABASE
        revision = input_revision(DATABASE if adjusted else ROOT/'data/processed/planning.sqlite')
        signature = (scenario_id,str(start),method,capacity,minimum,strict,replay,scenario_revision(scenario_id),revision)
    except OSError as error:
        st.error(f'Szenario-Eingaben fehlen: {error}'); return
    cached = st.session_state.get('planning_result')
    if cached and cached[0] != signature:
        st.session_state.pop('planning_result',None)
        cached = None
    if st.button('Schichtplan erstellen',type='primary'):
        try:
            with st.spinner('Nachfrage prognostizieren, C10 planen und Wochentage nachoptimieren …'):
                with ThreadPoolExecutor(max_workers=1) as executor:
                    problem,result,reference = executor.submit(compute_scenario,start,scenario_id,method=method,capacity=capacity,minimum=minimum,strict=strict,now=now).result()
            cached = (signature,problem,result,reference)
            if not remember_result(st.session_state,scenario_id,'planning_result',cached):return
        except (ValueError,OSError,RuntimeError,sqlite3.Error) as error:
            if st.session_state.get('active_scenario',scenario_id)!=scenario_id:return
            st.session_state.pop('planning_result',None)
            st.error(f'Planung nicht möglich: {error}'); return
    if not cached:
        st.info('Woche und Parameter wählen, anschließend Schichtplan erstellen.'); return
    _,problem,result,reference = cached
    if problem['personnel_basis']['extrapolation']:
        st.warning('Nachfrage außerhalb des validierten 31-Tage-Horizonts: rekursive synthetische Extrapolation, keine validierte Zukunftsprognose.')
    if not result.get('metrics'):
        st.error(f"Kein gültiger Plan gefunden: {result['status']}. Vertragsuntergrenzen oder Eingaben prüfen.")
        return
    show_c10_metrics(problem,result)
    st.caption('Planung für alle vier Restaurants. Stunden und Plankosten zählen nur Arbeitsanteile innerhalb der gewählten Woche; eingehende Randdienste sind im Wochenplan gekennzeichnet.')
    if result['complete']:
        st.success('100 % Abdeckung · Gesamtbedarf, Mindestbesetzung, Kasse und Küche vollständig gedeckt.')
    else:
        st.error('UNVOLLSTÄNDIG – NICHT FREIGABEFÄHIG. Fehlende Stunden und Pflichtrollen bleiben sichtbar.')
    st.caption('Synthetischer Hochschulprototyp. Nachbarwochen sind nicht vollständig bestätigt; keine rechtliche Betriebsfreigabe. Kosten = nominale Planlohnkosten, keine Lohnabrechnung.')
    roster, coverage_tab, detail = st.tabs(['Wochenplan','Abdeckung & Engpässe','Vergleich & Prüfung'])
    with roster:
        st.dataframe(pd.DataFrame(week_rows(problem,result)),hide_index=True,height=560)
    with coverage_tab:
        frame = pd.DataFrame(result['coverage'])
        labels=dict(branch_id='Filiale',start='Beginn',end='Ende',required='Personalbedarf',assigned='Planbesetzung',
                    shortage='Fehlende Personen',minimum='Mindestbesetzung',minimum_shortage='Offene Mindestbesetzung',
                    role_shortage='Offene Pflichtrollen',role_KASSE='Kasse',role_KUECHE='Küche',
                    complete='Vollständig',unfilled_roles='Fehlende Rollen',slot_hours='Intervall (h)')
        st.line_chart(frame.assign(start=pd.to_datetime(frame.start)).groupby('start')[['required','assigned']].sum().rename(columns=labels))
        st.dataframe(frame.rename(columns=labels),hide_index=True)
        st.dataframe(pd.DataFrame(result['conflicts']).rename(columns=labels),hide_index=True)
    with detail:
        st.dataframe(pd.DataFrame(result['employee_hours']),hide_index=True)
        st.dataframe(pd.DataFrame([dict(method=r['method'] if 'method' in r else 'Kein gültiger Start',status=r['status'],**r['metrics']) for r in (result,reference)]),hide_index=True)
        with st.expander('Unabhängige Regelprüfung und Suchprotokoll'):
            st.json({k:result[k] for k in ('weekday_refinement','weekly_pattern_completion','cp_witness','start_diagnostics','coverage_repair') if k in result})
    st.download_button('Excel-Export des Plans / Konfliktberichts',export_excel(problem,result),f'{scenario_id}_{start}.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    st.info('Krankheits-Neuplanung: In der Seitenleiste „Ausfall-Neuplanung“ öffnen und den aktuellen Plan laden.')
