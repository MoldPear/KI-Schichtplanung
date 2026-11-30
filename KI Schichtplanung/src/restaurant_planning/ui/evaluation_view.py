"""Historical evaluation and current session results with explicit provenance."""
from datetime import datetime
import json

import pandas as pd
import streamlit as st

from .theme import number
from .tables import display_table


def current_result():
    cached = st.session_state.get('planning_result')
    if not cached or not cached[2].get('metrics'):
        st.info('Noch kein aktueller Wochenplan im gewählten Szenario. Unter „Schichtplanung“ einen Plan erstellen.')
        return
    _, problem, result, _ = cached
    source = 'Geladener Referenzplan' if result.get('reference_plan_used') else 'In dieser Sitzung berechneter Wochenplan'
    st.subheader(source)
    st.caption(f"Planwoche ab {problem['start']:%d.%m.%Y} · Personalbasis des gewählten Szenarios.")
    from .planning import show_c10_metrics
    show_c10_metrics(problem, result)
    st.info('Dies sind die Kennzahlen des aktuellen automatischen Ausgangsplans, kein neuer Evaluationslauf. '
            'Manuelle Arbeitsversionen werden unter „Plan anpassen & Ausfälle“ und in der Planansicht gewählt. '
            'Die archivierten Testläufe verwenden eigene Eingangsdaten und werden getrennt dargestellt.')


def render_archive(selected='Alle'):
    from .evaluation import available_runs
    with st.container():
        runs = available_runs()
        if not runs:
            st.info('Noch kein vollständiger historischer Evaluationslauf vorhanden.')
            return
        path = st.selectbox('Evaluationslauf', runs, format_func=lambda p:
                            'Historischer Test · ' + datetime.fromisoformat(
                                json.loads((p/'manifest.json').read_text(encoding='utf8'))['started_at_utc']).strftime('%d.%m.%Y'))
        manifest = json.loads((path/'manifest.json').read_text(encoding='utf8'))
        st.subheader('Historische Auswertung · synthetische Daten')
        test_week = manifest.get('test_week', 'siehe Laufdetails')
        if isinstance(test_week, list) and len(test_week)==2:
            test_week = ' bis '.join(datetime.fromisoformat(day).strftime('%d.%m.%Y') for day in test_week)
        st.caption(f"{manifest['repeats']} Wiederholungen je Verfahren · archivierte Planwoche {test_week}")
        st.warning('Archivierter Testlauf, keine aktuellen Ergebnisse. Vergleiche gelten ausschließlich innerhalb '
                   'dieses Laufs und desselben Ausfallszenarios. Andere Personalbestände oder heutige Pläne '
                   'haben andere Eingangsdaten und sind nicht unmittelbar vergleichbar.')
        forecast = pd.read_csv(path/'forecast_comparison.csv')
        planning = pd.read_csv(path/'planning_summary.csv')
        illness = pd.read_csv(path/'illness_summary.csv')
        branch = 'All' if selected=='Alle' else selected
        st.subheader('Nachfrageprognose · historischer Oktober-Test')
        f = forecast[(forecast.split=='test') & (forecast.branch_id==branch)]
        st.caption('MAE ist die mittlere absolute Abweichung; kleiner ist besser. Beide Verfahren werden '
                   'auf denselben synthetischen Oktober-Bestellungen bewertet. Training bis August, Auswahl im September.')
        display_table(f)
        st.subheader('Schichtplanung · Verfahren innerhalb dieses Testlaufs')
        p = planning[planning.branch_id==branch]
        display_table(p[['method','required_staff_hours_mean','covered_staff_hours_mean',
                         'uncovered_staff_hours_mean','coverage_ratio_mean','wage_cost_eur_mean']])
        st.caption('Mittelwerte der gespeicherten Wiederholungen. Diese Tabellen verwenden die archivierte '
                   'Datengrundlage; die aktuelle Szenarioauswahl ersetzt diese Eingaben nicht.')
        st.subheader('Krankheits-Neuplanung · gleiche Ausfälle vergleichen')
        from .presentation import label
        incident = st.selectbox('Historisches Ausfallszenario', list(illness.scenario.unique()), format_func=label)
        one = illness[illness.scenario==incident]
        display_table(one[['scenario','method','original_uncovered_hours_mean','outage_restored_hours_mean',
                           'additional_gap_hours_mean','changed_assignments_mean','wage_cost_eur_mean','seconds_mean','seconds_std']])
        st.caption('Ursprüngliche Besetzungslücken und zusätzliche Ausfalllücken bleiben getrennt. '
                   'Der Restaurantfilter gilt nicht für diese Ausfälle im gesamten Ausgangsplan. '
                   'Kosten sind nominale Planlohnkosten, keine vollständigen Arbeitgeberkosten.')
        with st.expander('Alle archivierten Ausfallszenarien und Streuungen'):
            display_table(illness)
        with st.expander('Datengrundlage, Regelprofil und unabhängige Prüfung'):
            st.json({key: manifest[key] for key in ['started_at_utc','ended_at_utc','test_week','forecast_method',
                     'employees','repeats','workers','original_provenance','policy','integrity'] if key in manifest})
            raw = pd.read_csv(path/'illness_runs.csv')
            display_table(raw[['scenario','method','repeat','solver_status','primary_optimality_proven',
                               'assignment_changes_optimality_proven','lexicographic_optimality_proven']])
            st.caption('Suchstatus und Optimalitätsnachweise gelten nur für das damals geprüfte Modell. '
                       'Vollständiger bestätigter Nachbarwochenkontext fehlt; keine rechtliche Betriebsfreigabe.')
            qa = path/'quality_assurance.json'
            if qa.exists():
                checked = json.loads(qa.read_text(encoding='utf8'))
                st.write(f"Historischer Testnachweis: {number(checked['tests']['passed'])} bestanden.")
                st.write(f"{number(checked['tests']['failed'])} fehlgeschlagen. Dies ist kein aktueller Teststatus.")
        with st.expander('Archivbericht und Downloads'):
            report = (path/'report.md').read_text(encoding='utf8')
            st.markdown('\n'.join(line for line in report.splitlines() if not line.startswith('![')))
            # Preserve original graphics as downloads; redraw visible plots from their unchanged CSV values.
            for name, title in [('forecast_errors.png','Prognosefehler'), ('planning_coverage.png','Personalabdeckung'),
                                ('illness_restoration.png','Ausfallreparatur'), ('runtime.png','Berechnungszeiten')]:
                st.download_button(f'Historische Originalgrafik: {title}', (path/name).read_bytes(),
                                   file_name=name, key='archive_'+name)
            for name in ['report.md','forecast_comparison.csv','planning_runs.csv','planning_summary.csv',
                         'planning_runtime.csv','illness_runs.csv','illness_summary.csv','manifest.json']:
                st.download_button('Archivdatei: '+name, (path/name).read_bytes(), file_name=name, key='phase5_'+name)


def render_evaluation(selected='Alle'):
    from .evaluation_summary import render
    render(selected)
