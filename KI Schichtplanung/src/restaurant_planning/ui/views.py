"""Read-only views recovered from the last complete UI implementation."""
import json
import pandas as pd
import streamlit as st
from restaurant_planning.pipeline import ROOT
from restaurant_planning.paths import planning_database
from restaurant_planning.optimization.scenarios import SCENARIOS, scenario_people
from .tables import display_table as show_table
from .theme import chart

def render_dashboard(query, branches, scenario_id):
    from datetime import date, timedelta
    from .plan_sources import matching_plan
    from .scenario_overview import SCENARIO_LABELS
    from .theme import number
    from .dashboard import navigate
    preferences=st.session_state.setdefault('scenario_preferences',{}).setdefault(scenario_id,{})
    candidate=st.session_state.get('manual_latest_plans',{}).get(scenario_id) or st.session_state.get('planning_result')
    if candidate and candidate[1].get('scenario_id')!=scenario_id: candidate=None
    tomorrow=date.today()+timedelta(days=1)
    default_week=preferences.get('week',candidate[1]['start'].date() if candidate else tomorrow+timedelta(days=(-tomorrow.weekday())%7))
    a,b=st.columns([3,1])
    a.subheader(SCENARIO_LABELS[scenario_id])
    week=b.date_input('Planwoche',value=default_week,format='DD.MM.YYYY',key='dashboard_week_'+scenario_id)
    preferences['week']=week
    cached=matching_plan(st.session_state,scenario_id)
    people_count=int(query('SELECT COUNT(*) n FROM employees').iloc[0,0]) if scenario_id=='original173' else len(scenario_people(scenario_id))
    st.caption(f'{people_count} Mitarbeitende · {len(branches)} Restaurants · Woche ab {week:%d.%m.%Y}')
    if week.weekday(): st.warning('Bitte einen Montag als Wochenbeginn wählen.')
    if cached:
        p,r=cached[1:3]
        kind='Referenzplan' if r.get('reference_plan_used') else 'Automatischer Wochenplan'
        from .manual_state import for_plan
        draft=for_plan(st.session_state,scenario_id,cached)
        if draft and (draft.changes or draft.released):
            r=draft.result
            kind='Manuelle Arbeitsversion · '+draft.status
        is_proposal=bool(draft and (draft.changes or draft.released))
        status=('Rechnerisch gedeckt · organisatorisch unbestätigt' if is_proposal else 'Vollständig besetzt') if r.get('complete') else 'Offene Besetzungen'
        st.markdown(f'**{kind} · {p["start"]:%d.%m.%Y}–{p["end"]-timedelta(days=1):%d.%m.%Y} · {status}**')
        x,y,z=st.columns(3)
        coverage_ratio=r['metrics'].get('coverage_ratio')
        x.metric('Rechnerische Personalabdeckung' if is_proposal else 'Personalabdeckung',number(coverage_ratio*100 if coverage_ratio is not None else None,2,' %'))
        y.metric('Offene Personalstunden',number(r['metrics'].get('uncovered_staff_hours'),2,' h'))
        z.metric('Personalregelfehler',number(r['metrics'].get('personnel_rule_violations'),0))
    else:
        st.markdown('**Kein passender Wochenplan geladen**')
        st.caption('Vorhandene Pläne anderer Wochen werden hier nicht als aktuell angezeigt.')
    for column,target in zip(st.columns(3),['Nachfrageprognose','Schichtplanung','Plan anpassen & Ausfälle']):
        column.button(target,on_click=navigate,args=(target,),width='stretch',type='primary' if target=='Schichtplanung' else 'secondary')
    st.subheader('Restaurants')
    people=scenario_people(scenario_id) if scenario_id!='original173' else None
    from .ui_links import open_branch
    for column,(_,branch) in zip(st.columns(4),branches.iterrows()):
        with column.container(border=True):
            st.markdown('### '+branch.filialname)
            count=sum(p['attributes']['stammfiliale_id']==branch.filiale_id for p in people.values()) if people else int(query('SELECT COUNT(*) n FROM employees WHERE stammfiliale_id=?',(branch.filiale_id,)).iloc[0,0])
            st.write(f'{count} Mitarbeitende')
            if cached:
                coverage=[row for row in r['coverage'] if row['branch_id']==branch.filiale_id]
                if coverage:
                    hours=sum(row['shortage']*row['slot_hours'] for row in coverage)
                    role_hours=sum(row.get('role_shortage',0)*row['slot_hours'] for row in coverage)
                    st.write(number(hours,2,' h')+' Personalbedarf offen')
                    st.caption(number(role_hours,2,' h')+' Pflichtrollen offen')
                else: st.caption('Keine Besetzungsdaten für dieses Restaurant')
            else: st.caption('Kein Plan für diese Woche')
            st.button('Filialansicht öffnen',key='open_'+branch.filiale_id,on_click=open_branch,
                      args=(branch.filiale_id,scenario_id),width='stretch')
    with st.expander('Übersicht, Import und Datenstand'):
        st.caption('Stammdaten: 01.11.2026 · historische Dienste: November 2025 bis Oktober 2026. Rückwirkende Gültigkeit ist nicht belegt.')
        history=query("SELECT branch_id,COUNT(*) AS Dienste FROM historical_entries WHERE kind='shift' GROUP BY branch_id")
        show_table(history)
        show_table(query('SELECT name AS Kennzahl,value AS Wert FROM import_summary'),hide_index=True)
        st.button('Historische Schichtpläne öffnen',on_click=open_history)


def open_history():
    st.session_state['navigation']='Daten & Personal'
    st.session_state['data_view']='Historische Schichtpläne'


def render_people(query, selected, scenario_id):
    from .people_view import render
    render(query,selected,scenario_id)

def render_history(query, selected):
    st.subheader('Historische synthetische Pläne')
    months = query('SELECT DISTINCT substr(date,1,7) month FROM historical_entries ORDER BY month').month.tolist()
    if not months:
        st.info('Keine historischen Einträge.')
        return
    month = st.selectbox('Monat', months)
    sql = 'SELECT h.*, e.vorname,e.nachname FROM historical_entries h JOIN employees e ON e.mitarbeiter_id=h.employee_id WHERE substr(h.date,1,7)=?'
    params = [month]
    if selected != 'Alle':
        sql += ' AND branch_id=?'
        params.append(selected)
    frame = query(sql + ' ORDER BY date,branch_id,employee_id', params)
    st.caption('Dienste und modellierte Urlaubstage aus den historischen Quellen. Ortszeit: Europe/Berlin; keine abgeleitete Nettoarbeitszeit.')
    visible = [c for c in ['date','branch_id','employee_id','vorname','nachname','kind',
                           'start_local','end_local','time_status'] if c in frame]
    show_table(frame[visible], hide_index=True)
    with st.expander('Historische Quelldetails'):
        show_table(frame, hide_index=True)
    st.download_button('Auswahl als CSV', frame.to_csv(index=False).encode('utf-8-sig'), 'historische_plaene.csv', 'text/csv')

def render_orders(query, selected):
    st.subheader('Synthetische Nachfrageentwicklung')
    frame = query('SELECT date,branch_id,SUM(orders) orders FROM demand' + (' WHERE branch_id=?' if selected != 'Alle' else '') + ' GROUP BY date,branch_id ORDER BY date', () if selected == 'Alle' else (selected,))
    if not frame.empty:
        frame['date'] = pd.to_datetime(frame['date'])
        chart(frame.pivot(index='date', columns='branch_id', values='orders'), y_label='Bestellungen pro Tag')
    st.caption('Synthetische Bestellzahlen · keine gemessene Nachfrage.')
    with st.expander('Bestellfenster und Quelldetails'):
        show_table(query('SELECT * FROM demand' + (' WHERE branch_id=?' if selected != 'Alle' else '') + ' ORDER BY date,start_local', () if selected == 'Alle' else (selected,)), hide_index=True)

def render_quality(query, path=None):
    path = planning_database() if path is None else path
    st.subheader('Datenqualitätsbericht')
    if path == ROOT / 'data/demo/planning.sqlite':
        st.info('Die Demo enthält normalisierte synthetische Daten. Rohimport-Zeilen, Fehlerprotokolle und PDF-Prüfseiten sind nicht enthalten. Leere Tabellen in dieser Ansicht sind kein Nachweis eines fehlerfreien Originalimports.')
    show_table(query('SELECT severity,code,COUNT(*) Anzahl FROM issues GROUP BY severity,code'), hide_index=True)
    level = st.selectbox('Schweregrad', ['Alle', 'error', 'warning', 'info'])
    show_table(query('SELECT * FROM issues' + (' WHERE severity=?' if level != 'Alle' else ''), () if level == 'Alle' else (level,)), hide_index=True)
    with st.expander('Nicht übernommene Datensätze'):
        show_table(query('SELECT * FROM quarantine'), hide_index=True)
    with st.expander('Importierte Quellen und SHA-256'):
        show_table(query('SELECT * FROM sources'), hide_index=True)
    with st.expander('PDF-/Excel-Abgleich und Untersuchung'):
        comparison = ROOT / 'reports/reconciliation.json'
        if comparison.exists():
            result = json.loads(comparison.read_text(encoding='utf-8'))
            st.write(result['policy'])
            st.write(f"PDFs: {result['pdf_files']} · Seiten: {result['pdf_pages']} · identische Schichten: {result['matched_shifts']} · nur Excel/PDF: {result['excel_only']}/{result['pdf_only']}")
        investigation = ROOT / 'reports/investigation.md'
        if investigation.exists():
            st.markdown(investigation.read_text(encoding='utf-8'))
    for name in ('validation.md', 'validation.csv', 'validation.json', 'reconciliation.json', 'reconciliation_monthly.csv', 'reconciliation_differences.csv', 'pdf_pages.csv', 'investigation.md', 'investigation.csv', 'investigation.json'):
        file = ROOT / 'reports' / name
        if file.exists():
            st.download_button(name, file.read_bytes(), name)

