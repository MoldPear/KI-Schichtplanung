from restaurant_planning.paths import planning_database
from contextlib import ExitStack, closing
import sqlite3
import pandas as pd
import streamlit as st
from restaurant_planning.pipeline import ROOT
from .scenario_overview import SCENARIO_LABELS, SCENARIO_DESCRIPTIONS


def select_scenario(location=None):
    from restaurant_planning.optimization.scenarios import SCENARIOS
    location = st.sidebar if location is None else location
    chosen = location.selectbox('Planungsszenario',list(SCENARIOS),format_func=SCENARIO_LABELS.get,key='scenario_selector',
                                help='Legt die Datenbasis und den Personalbestand fest. Die gewünschte Planungsfunktion wählen Sie anschließend im Planungsmodus.')
    previous = st.session_state.get('active_scenario')
    if previous != chosen:
        states = st.session_state.setdefault('scenario_workspaces',{})
        keys = ['planning_result','phase4_loaded','phase4_result']
        if previous:
            workspace=states.setdefault(previous,{})
            for key in keys:
                if key in st.session_state:
                    workspace[key]=st.session_state[key]
                else:
                    workspace.pop(key,None)
            for k in st.session_state:
                if k.startswith('p4_'):workspace[k]=st.session_state[k]
        for key in list(st.session_state):
            if key in keys or key.startswith('p4_'):
                st.session_state.pop(key,None)
        for key,value in states.get(chosen,{}).items():
            st.session_state[key] = value
        st.session_state['active_scenario'] = chosen
    location.caption(SCENARIO_DESCRIPTIONS[chosen])
    return chosen


@st.cache_data(show_spinner=False)
def restaurant_rows(path, revision):
    with closing(sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True)) as db:
        return pd.read_sql_query('SELECT filiale_id,filialname FROM branches ORDER BY filiale_id', db)


def main():
    from .theme import apply_theme,page_intro
    from .views import render_dashboard,render_people,render_history,render_orders,render_quality
    st.set_page_config(page_title='Personal- und Schichtplanung',page_icon=':material/calendar_month:',layout='wide')
    apply_theme()
    st.sidebar.caption('GRUPPE 9 / KI & MANAGEMENT')
    st.sidebar.title('Personal- und Schichtplanung')
    st.sidebar.caption('Vier Restaurants · ein Planungsbereich')
    pages={
        'Dashboard':'Restaurants, Personalbestand und aktueller Plan im Überblick.',
        'Mitarbeitende':'Personalbestand durchsuchen und Vertragsdaten bei Bedarf einsehen.',
        'Historische Schichtpläne':'Vorhandene Dienste und Abwesenheiten aus den Originalquellen ansehen.',
        'Bestellzahlen':'Historische Bestellzahlen nach Restaurant, Wochentag und Uhrzeit vergleichen.',
        'Nachfrageprognose':'Erwartete Bestellzahlen und den daraus abgeleiteten Personalbedarf prüfen.',
        'Automatische Schichtplanung':'Einen Wochenplan erstellen, Besetzung prüfen und Ergebnisse exportieren.',
        'Manuelle Anpassung':'Offene Besetzungen prüfen, Dienste bearbeiten und den Wochenplan freigeben.',
        'Ausfall-Neuplanung':'Personalausfälle simulieren und regelkonformen Ersatz berechnen.',
        'Evaluation':'Vorhandene Messungen zu Prognose, Planung und Ersatzsuche vergleichen.',
        'Datenqualität':'Datengrundlage, bekannte Auffälligkeiten und Grenzen des Prototyps prüfen.'}
    section=st.sidebar.radio('Ansicht',list(pages),label_visibility='collapsed',key='navigation',width='stretch')
    from .state import preserve_page_inputs
    preserve_page_inputs(st.session_state,section)
    st.sidebar.divider()
    path=planning_database()
    if not path.exists():
        st.info('Die Demo-Datenbank fehlt. Hinweise zum vollständigen Projektstand stehen in der README.');st.stop()
    page_intro(section,pages[section])
    try:
        with ExitStack() as connections:
            db = None

            def query(sql, params=()):
                nonlocal db
                if db is None:
                    db = connections.enter_context(closing(sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True)))
                return pd.read_sql_query(sql, db, params=params)

            branches=restaurant_rows(path, path.stat().st_mtime_ns)
            branch_names=dict(zip(branches.filiale_id,branches.filialname))
            st.session_state['_restaurant_labels']=branch_names
            selected=st.sidebar.selectbox('Restaurant',['Alle']+branches.filiale_id.tolist(),format_func=lambda k:'Alle Restaurants' if k=='Alle' else branch_names[k],help='Ansichtsfilter. Die automatische Wochenplanung berechnet weiterhin alle vier Restaurants gemeinsam.')
            st.sidebar.caption('Synthetischer Hochschulprototyp. Keine reale Betriebsfreigabe.')
            with st.container(border=True,key='card_scenario'):
                st.subheader('1. Planungsszenario auswählen' if section=='Automatische Schichtplanung' else 'Planungsszenario · Personalbasis')
                scenario=select_scenario(st)
            if section=='Dashboard':render_dashboard(query,branches,scenario)
            elif section=='Mitarbeitende':render_people(query,selected,scenario)
            elif section=='Historische Schichtpläne':render_history(query,selected)
            elif section=='Bestellzahlen':render_orders(query,selected)
            elif section=='Nachfrageprognose':
                from .forecast import render_forecast
                render_forecast(selected)
            elif section=='Automatische Schichtplanung':
                from .planning import render_planning
                render_planning(selected)
            elif section=='Manuelle Anpassung':
                from .manual import render_manual
                render_manual(selected, branch_names)
            elif section=='Ausfall-Neuplanung':
                from .replanning import render_replanning
                render_replanning(selected)
            elif section=='Evaluation':
                from .evaluation import render_evaluation
                render_evaluation(selected)
            else:render_quality(query,path)
    except (sqlite3.Error,OSError,ValueError) as error:
        st.error(f'Die Ansicht konnte nicht geladen werden: {error}')
