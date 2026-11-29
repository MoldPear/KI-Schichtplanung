"""Read-only views recovered from the last complete UI implementation."""
import json
import pandas as pd
import streamlit as st
from restaurant_planning.pipeline import ROOT
from restaurant_planning.paths import planning_database
from restaurant_planning.optimization.scenarios import SCENARIOS, scenario_people
from .tables import show_table

def render_dashboard(query, branches, scenario_id):
    st.subheader('Planung im Überblick')
    a, b, c = st.columns(3)
    a.metric('Personalbestand', 199 if scenario_id == 'demo199' else 173)
    b.metric('Restaurants', 4)
    cached = st.session_state.get('planning_result')
    c.metric('Aktueller Wochenplan', 'Berechnet' if cached else 'Noch offen')
    st.info('Starten Sie mit der Nachfrageprognose oder erstellen Sie direkt einen C10-Wochenplan. Abdeckung, Kosten und Engpässe werden aus dem berechneten Plan ermittelt.')
    st.caption('Personalbestand des gewählten Szenarios; historische Schichten und Importbericht stammen aus den unveränderten Originalquellen.')
    from .scenario_overview import show_scenario_comparison
    show_scenario_comparison()
    for column, (_, branch) in zip(st.columns(max(1, len(branches))), branches.iterrows()):
        with column:
            st.subheader(branch.filialname)
            count = int(query('SELECT COUNT(*) n FROM employees WHERE stammfiliale_id=?', (branch.filiale_id,)).iloc[0, 0])
            if scenario_id != 'original173':
                count = sum((p['attributes']['stammfiliale_id'] == branch.filiale_id for p in scenario_people(scenario_id).values()))
            st.metric('Mitarbeitende', count)
            st.metric('Geplante Schichten', int(query("SELECT COUNT(*) n FROM historical_entries WHERE branch_id=? AND kind='shift'", (branch.filiale_id,)).iloc[0, 0]))
    st.info('Stammdaten: Stichtag 01.11.2026. Historische Schichten: November 2025 bis Oktober 2026. Rückwirkende Gültigkeit ist nicht belegt.')
    show_table(query('SELECT name AS Kennzahl,value AS Wert FROM import_summary'), hide_index=True)

def render_people(query, selected, scenario_id):
    if scenario_id != 'original173':
        personnel = scenario_people(scenario_id)
        st.subheader(SCENARIOS[scenario_id])
        st.caption('Angepasste synthetische Personalbasis ausschließlich für dieses Szenario. Die historischen Ansichten zeigen weiterhin Originalquellen.')
        people = [dict(v['attributes'], Testkraft=k.startswith('SYN_')) for k, v in personnel.items() if selected == 'Alle' or v['attributes']['stammfiliale_id'] == selected]
        search = st.text_input('Name oder ID suchen')
        frame = pd.DataFrame(people)
        if search:
            frame = frame[frame.astype(str).apply(lambda col: col.str.contains(search, case=False, regex=False)).any(axis=1)]
        show_table(frame, hide_index=True)
        if not frame.empty:
            emp = st.selectbox('Mitarbeiterdetails', frame.mitarbeiter_id.tolist())
            st.json(personnel[emp])
        return
    frame = query('SELECT * FROM employees' + (' WHERE stammfiliale_id=?' if selected != 'Alle' else ''), () if selected == 'Alle' else (selected,))
    st.subheader('Mitarbeitende und Verträge')
    search = st.text_input('Name oder ID suchen')
    if search:
        frame = frame[frame[['mitarbeiter_id', 'vorname', 'nachname']].astype(str).apply(lambda c: c.str.contains(search, case=False, regex=False)).any(axis=1)]
    show_table(frame.drop(columns=['attributes']), hide_index=True)
    if not frame.empty:
        emp = st.selectbox('Mitarbeiterdetails', frame.mitarbeiter_id.tolist())
        st.json(json.loads(frame.set_index('mitarbeiter_id').loc[emp, 'attributes']))
        details = query('SELECT category,attributes FROM employee_details WHERE mitarbeiter_id=?', (emp,))
        for category in details.category.unique():
            with st.expander(category):
                show_table(pd.DataFrame([json.loads(a) for a in details[details.category == category].attributes]), hide_index=True)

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
    st.caption('shift = geplante Schicht · simulated_leave = modellierter U-Tag. Leerzellen bleiben nur im Rohdatenarchiv. Zeiten sind lokale Zeiten in Europe/Berlin, ohne abgeleitete Nettoarbeitszeit.')
    show_table(frame, hide_index=True)
    st.download_button('Auswahl als CSV', frame.to_csv(index=False).encode('utf-8-sig'), 'historische_plaene.csv', 'text/csv')

def render_orders(query, selected):
    st.subheader('Synthetische Nachfrageentwicklung')
    frame = query('SELECT date,branch_id,SUM(orders) orders FROM demand' + (' WHERE branch_id=?' if selected != 'Alle' else '') + ' GROUP BY date,branch_id ORDER BY date', () if selected == 'Alle' else (selected,))
    if not frame.empty:
        st.line_chart(frame.pivot(index='date', columns='branch_id', values='orders'))
    st.caption('Synthetische Bestellzahlen, keine tatsächlich gemessene Nachfrage. Keine Umrechnung in Personalbedarf. Bestellzahlen des Zielzeitraums sind künftig keine vorab bekannten Prognoseeingaben.')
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

