from restaurant_planning.paths import planning_database
from contextlib import ExitStack, closing
import sqlite3
import pandas as pd
import streamlit as st
from restaurant_planning.pipeline import ROOT
from .scenario_overview import SCENARIO_LABELS, SCENARIO_DESCRIPTIONS

PAGES = {
    'Dashboard': 'Personalbasis, aktueller Plan und nächste Schritte im Überblick.',
    'Daten & Personal': 'Mitarbeitende, historische Dienste, Bestellungen und Datenqualität erkunden.',
    'Nachfrageprognose': 'Bestellprognose verstehen und den daraus abgeleiteten Personalbedarf prüfen.',
    'Schichtplanung': 'Einen Wochenplan erstellen, offene Besetzung prüfen und Ergebnisse exportieren.',
    'Plan anpassen & Ausfälle': 'Dienste manuell bearbeiten oder bei Krankheit passenden Ersatz suchen.',
}
DATA_VIEWS = ['Mitarbeitende', 'Historische Schichtpläne', 'Bestellzahlen', 'Datenqualität']
EDIT_VIEWS = ['Manuelle Anpassung', 'Ausfall-Neuplanung']
EDIT_LABELS = {'Manuelle Anpassung':'Offene Schicht besetzen','Ausfall-Neuplanung':'Krankheitsausfall bearbeiten'}


def navigate(page):
    st.session_state['navigation'] = page


def select_scenario(location=None):
    from restaurant_planning.optimization.scenarios import SCENARIOS
    location = st.sidebar if location is None else location
    from .progress import busy
    locking = {'disabled': True} if busy(st.session_state) else {}
    chosen = location.selectbox('Planungsszenario',list(SCENARIOS),format_func=SCENARIO_LABELS.get,key='scenario_selector',
                                help='Legt die Datenbasis und den Personalbestand fest. Die gewünschte Planungsfunktion wählen Sie anschließend im Planungsmodus.', **locking)
    previous = st.session_state.get('active_scenario')
    if previous != chosen:
        for notice_key in list(st.session_state):
            if notice_key.startswith("_saved_plan_notice_"):
                st.session_state.pop(notice_key,None)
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
    from .progress import busy, restore_navigation, clear_submission
    restore_navigation(st.session_state)
    locked = busy()
    st.sidebar.title('KI-Schichtplanung')
    st.sidebar.caption('Vier Restaurants · ein Planungsbereich')
    if st.session_state.get('navigation') not in PAGES:
        st.session_state['navigation']='Dashboard'
    section=st.sidebar.radio('Ansicht',list(PAGES),label_visibility='collapsed',key='navigation',width='stretch',disabled=locked)
    st.sidebar.divider()
    path=planning_database()
    if not path.exists():
        st.info('Die Demo-Datenbank fehlt. Hinweise zum vollständigen Projektstand stehen in der README.');st.stop()
    page_intro(section,PAGES[section])
    if locked:
        st.info('Während der Berechnung bleiben Navigation und Eingaben gesperrt. '
                'Bitte den Tab nicht neu laden oder schließen. Ergebnisse bleiben innerhalb dieser Sitzung erhalten; '
                'ein sicherer Seitenwechsel während der Optimierung wird hier nicht angeboten.')
    error = st.session_state.pop('_ui_calculation_error', None)
    if error:
        st.error('Planung nicht möglich: '+error)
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
            focus=st.session_state.pop('_restaurant_focus',None)
            if focus in branch_names: st.session_state['restaurant_filter']=focus
            selected=st.sidebar.selectbox('Restaurant',['Alle']+branches.filiale_id.tolist(),format_func=lambda k:'Alle Restaurants' if k=='Alle' else branch_names[k],key='restaurant_filter',help='Ansichtsfilter. Die Wochenplanung berechnet alle vier Restaurants gemeinsam.',disabled=locked)
            st.sidebar.caption('Synthetischer Prototyp. Keine reale Betriebsfreigabe.')
            if section=='Nachfrageprognose':
                scenario=st.session_state.get('active_scenario','original173')
                st.session_state['scenario_selector']=scenario
            else:
                scenario=select_scenario(st if section=='Schichtplanung' else st.sidebar)
            route = section
            if section == 'Daten & Personal':
                route = st.selectbox('Datenansicht', DATA_VIEWS, key='data_view',disabled=locked)
            elif section == 'Plan anpassen & Ausfälle':
                route = st.radio('Bearbeitung', EDIT_VIEWS, format_func=EDIT_LABELS.get,horizontal=True, key='edit_view',disabled=locked)
            from .state import preserve_page_inputs
            preserve_page_inputs(st.session_state,route)
            if route!='Datenqualität': st.session_state.pop('_technical_evaluation',None)
            if route=='Dashboard':render_dashboard(query,branches,scenario)
            elif route=='Mitarbeitende':render_people(query,selected,scenario)
            elif route=='Historische Schichtpläne':render_history(query,selected)
            elif route=='Bestellzahlen':render_orders(query,selected)
            elif route=='Nachfrageprognose':
                from .forecast import render_forecast
                render_forecast(selected)
            elif route=='Schichtplanung':
                from .planning import render_planning
                render_planning(selected)
                from .planning_results import show_previous_plan
                show_previous_plan()
            elif route=='Manuelle Anpassung':
                from .manual import render_manual
                render_manual(selected, branch_names)
            elif route=='Ausfall-Neuplanung':
                from .replanning import render_replanning
                render_replanning(selected)
            else:
                if st.session_state.get('_technical_evaluation'):
                    if st.button('Zurück zur Datenqualität'):
                        st.session_state.pop('_technical_evaluation',None); st.rerun()
                    from .evaluation import render_evaluation
                    render_evaluation(selected)
                else:
                    if st.button('Evaluation und wissenschaftliche Nachweise öffnen'):
                        st.session_state['_technical_evaluation']=True; st.rerun()
                    render_quality(query,path)
    except (sqlite3.Error,OSError,ValueError) as error:
        st.error('Die Ansicht konnte nicht geladen werden. Bitte die Auswahl prüfen oder den passenden Plan erneut öffnen.')
        with st.expander('Technischer Fehlerbericht'): st.code(str(error))
    if locked and not st.session_state.get('_ui_jobs'):
        clear_submission(st.session_state)
        st.rerun()
