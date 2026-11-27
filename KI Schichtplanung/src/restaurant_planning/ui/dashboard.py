from restaurant_planning.paths import planning_database
import json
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


def main():
    st.set_page_config(page_title='Restaurantplanung', page_icon='🍽️', layout='wide')
    st.markdown('''<style>
    .stApp {background: #f6f8fc; color: #15283f;}
    [data-testid="stSidebar"] {background: #eaf0f7;}
    .block-container {padding-top: 2.2rem; max-width: 1600px;}
    h1,h2,h3 {letter-spacing: -.025em;}
    [data-testid="stMetric"] {background:white; border:1px solid #dce4ee;
      padding:1.1rem; border-radius:16px; box-shadow:0 3px 12px #17314d06;}
    .stButton button,.stDownloadButton button {border-radius:10px;}
    [data-testid="stDataFrame"] {border-radius:12px;}
    [data-testid="stVerticalBlockBorderWrapper"] > div {border-color:#dce4ee; border-radius:12px;}
    [data-testid="stVerticalBlockBorderWrapper"] {margin-bottom:.6rem;}
    </style>''',unsafe_allow_html=True)
    st.sidebar.title('Restaurantplanung')
    section = st.sidebar.radio('Ansicht', ['Dashboard','Mitarbeitende','Historische Schichtpläne','Bestellzahlen','Nachfrageprognose','Automatische Schichtplanung','Ausfall-Neuplanung','Evaluation','Datenqualität'])
    st.sidebar.divider()
    st.sidebar.caption('Die Datenbasis wählen Sie im Hauptbereich unter „Planungsszenario“.')
    if section == 'Automatische Schichtplanung':
        st.title('Automatische Schichtplanung')
        st.write('Erstellen Sie einen Wochenplan auf Grundlage des gewählten Personalbestands und des erwarteten Personalbedarfs.')
        st.caption('Ablauf: 1. Planungsszenario wählen · 2. Planungsmodus wählen · 3. Woche und Eingaben festlegen · 4. Planung starten')
    else:
        st.title('Restaurantplanung')
        st.caption('Personalbestand, Nachfrageprognosen und Schichtpläne für vier Restaurants.')
    path = planning_database()
    if not path.exists():
        st.info('Demo-Datenbank fehlt. Bitte den vollständigen Repository-Stand beziehen; siehe README.')
        st.stop()
    try:
        with sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True) as db:
            def query(sql, params=()): return pd.read_sql_query(sql, db, params=params)
            branches = query('SELECT filiale_id,filialname FROM branches ORDER BY filiale_id')
            selected = st.sidebar.selectbox('Restaurant', ['Alle']+branches.filiale_id.tolist(),
                                           help='Filter für die Ansichten und die erweiterte Standardplanung. Die automatische Wochenplanung berücksichtigt immer alle vier Restaurants.')
            with st.container(border=True):
                st.subheader('1. Planungsszenario wählen' if section == 'Automatische Schichtplanung' else 'Planungsszenario · Datenbasis')
                st.caption('Das Szenario legt fest, mit welchen Personaldaten und wie vielen Mitarbeitenden geplant wird.')
                scenario_id = select_scenario(st)
            from restaurant_planning.optimization.scenarios import scenario_people
            st.caption('Hochschulprojekt mit synthetischen Personaldaten und Bestellzahlen.')
            if section in ('Historische Schichtpläne','Bestellzahlen','Evaluation','Datenqualität'):
                st.caption('Originalquellen und bisherige Auswertungen · gemeinsame Referenzbasis aller drei Szenarien. Diese Ansicht zeigt keine neu berechneten Szenariopläne.')
            if section == 'Dashboard':
                st.subheader('Planung im Überblick')
                a,b,c=st.columns(3)
                a.metric('Personalbestand',199 if scenario_id=='demo199' else 173)
                b.metric('Restaurants',4)
                cached=st.session_state.get('planning_result')
                c.metric('Aktueller Wochenplan','Berechnet' if cached else 'Noch offen')
                st.info('Öffnen Sie die Nachfrageprognose oder erstellen Sie unter „Automatische Schichtplanung“ einen Wochenplan. Personalabdeckung, Kosten und Engpässe werden nach der Berechnung angezeigt.')
                st.caption('Personalbestand des gewählten Szenarios; historische Schichten und Importbericht stammen aus den unveränderten Originalquellen.')
                from .scenario_overview import show_scenario_comparison
                show_scenario_comparison()
                for column, (_, branch) in zip(st.columns(max(1,len(branches))), branches.iterrows()):
                    with column:
                        st.subheader(branch.filialname)
                        count=int(query('SELECT COUNT(*) n FROM employees WHERE stammfiliale_id=?',(branch.filiale_id,)).iloc[0,0])
                        if scenario_id!='original173':
                            count=sum(p['attributes']['stammfiliale_id']==branch.filiale_id for p in scenario_people(scenario_id).values())
                        st.metric('Mitarbeitende', count)
                        st.metric('Geplante Schichten', int(query("SELECT COUNT(*) n FROM historical_entries WHERE branch_id=? AND kind='shift'",(branch.filiale_id,)).iloc[0,0]))
                st.info('Stammdaten: Stichtag 01.11.2026. Historische Schichten: November 2025 bis Oktober 2026. Rückwirkende Gültigkeit ist nicht belegt.')
                st.dataframe(query('SELECT name AS Kennzahl,value AS Wert FROM import_summary'), hide_index=True)
            elif section == 'Mitarbeitende':
                if scenario_id!='original173':
                    personnel=scenario_people(scenario_id)
                    st.subheader(SCENARIO_LABELS[scenario_id])
                    st.caption('Angepasste synthetische Personalbasis ausschließlich für dieses Szenario. Die historischen Ansichten zeigen weiterhin Originalquellen.')
                    people=[dict(v['attributes'],Testkraft=k.startswith('SYN_')) for k,v in personnel.items() if selected=='Alle' or v['attributes']['stammfiliale_id']==selected]
                    search=st.text_input('Name oder ID suchen')
                    frame=pd.DataFrame(people)
                    if search: frame=frame[frame.astype(str).apply(lambda col:col.str.contains(search,case=False,regex=False)).any(axis=1)]
                    st.dataframe(frame,hide_index=True)
                    if not frame.empty:
                        emp=st.selectbox('Mitarbeiterdetails',frame.mitarbeiter_id.tolist())
                        st.json(personnel[emp])
                    return
                frame = query('SELECT * FROM employees' + (' WHERE stammfiliale_id=?' if selected != 'Alle' else ''), () if selected=='Alle' else (selected,))
                st.subheader('Mitarbeitende und Verträge')
                search = st.text_input('Name oder ID suchen')
                if search:
                    frame = frame[frame[['mitarbeiter_id','vorname','nachname']].astype(str).apply(lambda c:c.str.contains(search,case=False,regex=False)).any(axis=1)]
                st.dataframe(frame.drop(columns=['attributes']), hide_index=True)
                if not frame.empty:
                    emp = st.selectbox('Mitarbeiterdetails', frame.mitarbeiter_id.tolist())
                    st.json(json.loads(frame.set_index('mitarbeiter_id').loc[emp,'attributes']))
                    details = query('SELECT category,attributes FROM employee_details WHERE mitarbeiter_id=?',(emp,))
                    for category in details.category.unique():
                        with st.expander(category):
                            st.dataframe(pd.DataFrame([json.loads(a) for a in details[details.category==category].attributes]),hide_index=True)
            elif section == 'Historische Schichtpläne':
                st.subheader('Historische synthetische Pläne')
                months = query('SELECT DISTINCT substr(date,1,7) month FROM historical_entries ORDER BY month').month.tolist()
                if not months: st.info('Keine historischen Einträge.'); return
                month = st.selectbox('Monat', months)
                sql = 'SELECT h.*, e.vorname,e.nachname FROM historical_entries h JOIN employees e ON e.mitarbeiter_id=h.employee_id WHERE substr(h.date,1,7)=?'
                params = [month]
                if selected!='Alle': sql += ' AND branch_id=?'; params.append(selected)
                frame = query(sql+' ORDER BY date,branch_id,employee_id',params)
                st.caption('shift = geplante Schicht · simulated_leave = modellierter U-Tag. Leerzellen bleiben nur im Rohdatenarchiv. Zeiten sind lokale Zeiten in Europe/Berlin, ohne abgeleitete Nettoarbeitszeit.')
                st.dataframe(frame,hide_index=True)
                st.download_button('Auswahl als CSV', frame.to_csv(index=False).encode('utf-8-sig'), 'historische_plaene.csv','text/csv')
            elif section == 'Bestellzahlen':
                st.subheader('Synthetische Nachfrageentwicklung')
                frame = query('SELECT date,branch_id,SUM(orders) orders FROM demand'+(' WHERE branch_id=?' if selected!='Alle' else '')+' GROUP BY date,branch_id ORDER BY date',() if selected=='Alle' else (selected,))
                if not frame.empty:
                    st.line_chart(frame.pivot(index='date',columns='branch_id',values='orders'))
                st.caption('Synthetische Bestellzahlen, keine tatsächlich gemessene Nachfrage. Keine Umrechnung in Personalbedarf. Bestellzahlen des Zielzeitraums sind künftig keine vorab bekannten Prognoseeingaben.')
                st.dataframe(query('SELECT * FROM demand'+(' WHERE branch_id=?' if selected!='Alle' else '')+' ORDER BY date,start_local',() if selected=='Alle' else (selected,)),hide_index=True)
            elif section == 'Nachfrageprognose':
                from restaurant_planning.ui.forecast import render_forecast
                render_forecast(selected)
            elif section == 'Automatische Schichtplanung':
                from restaurant_planning.ui.planning import render_planning
                render_planning(selected)
            elif section == 'Ausfall-Neuplanung':
                from restaurant_planning.ui.replanning import render_replanning
                render_replanning(selected)
            elif section == 'Evaluation':
                from restaurant_planning.ui.evaluation import render_evaluation
                render_evaluation(selected)
            else:
                st.subheader('Datenqualitätsbericht')
                if path == ROOT/'data/demo/planning.sqlite':
                    st.info('Die Demo enthält normalisierte synthetische Daten. Rohimport-Zeilen, '
                            'Fehlerprotokolle und PDF-Prüfseiten sind nicht enthalten. Leere Tabellen '
                            'in dieser Ansicht sind kein Nachweis eines fehlerfreien Originalimports.')
                st.dataframe(query('SELECT severity,code,COUNT(*) Anzahl FROM issues GROUP BY severity,code'),hide_index=True)
                level = st.selectbox('Schweregrad', ['Alle','error','warning','info'])
                st.dataframe(query('SELECT * FROM issues'+(' WHERE severity=?' if level!='Alle' else ''),() if level=='Alle' else (level,)),hide_index=True)
                with st.expander('Nicht übernommene Datensätze'):
                    st.dataframe(query('SELECT * FROM quarantine'),hide_index=True)
                with st.expander('Importierte Quellen und SHA-256'):
                    st.dataframe(query('SELECT * FROM sources'),hide_index=True)
                with st.expander('PDF-/Excel-Abgleich und Untersuchung'):
                    comparison=ROOT/'reports/reconciliation.json'
                    if comparison.exists():
                        result=json.loads(comparison.read_text(encoding='utf-8'))
                        st.write(result['policy'])
                        st.write(f"PDFs: {result['pdf_files']} · Seiten: {result['pdf_pages']} · identische Schichten: {result['matched_shifts']} · nur Excel/PDF: {result['excel_only']}/{result['pdf_only']}")
                    investigation=ROOT/'reports/investigation.md'
                    if investigation.exists(): st.markdown(investigation.read_text(encoding='utf-8'))
                for name in ('validation.md','validation.csv','validation.json','reconciliation.json','reconciliation_monthly.csv','reconciliation_differences.csv','pdf_pages.csv','investigation.md','investigation.csv','investigation.json'):
                    file = ROOT/'reports'/name
                    if file.exists(): st.download_button(name,file.read_bytes(),name)
    except (sqlite3.Error, OSError, ValueError) as error:
        st.error(f'Datenbank nicht lesbar: {error}. Import erneut ausführen.')
