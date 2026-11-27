"""Read-only Phase-5 overview; measurements are run explicitly from the CLI."""
import json
import pandas as pd
import streamlit as st
from restaurant_planning.pipeline import ROOT


def available_runs(base=None):
    base = base or ROOT/'reports/phase5'
    return sorted([p.parent for p in base.glob('*/manifest.json')
                   if json.loads(p.read_text(encoding='utf-8')).get('complete')], reverse=True)


def render_evaluation(selected='Alle'):
    st.subheader('Phase 5 · Evaluation')
    st.caption('Gespeicherte Vergleichsläufe · gleiche Bedingungen · keine neue Planung beim Öffnen')
    runs = available_runs()
    if not runs:
        st.info('Noch kein vollständiger Evaluationslauf vorhanden. scripts/run_phase5.py erzeugt die Ergebnisse.')
        return
    path = st.selectbox('Evaluationslauf', runs, format_func=lambda p: p.name)
    manifest = json.loads((path/'manifest.json').read_text(encoding='utf-8'))
    st.warning('Synthetische Bestellzahlen mit modelliertem Nachfrageanstieg; hypothetische Produktivität. '
               'Teilpläne sind nicht freigabefähig. Vollständiger Nachbarwochenkontext fehlt.')
    st.write(f'{manifest["repeats"]} Wiederholungen je Verfahren · Woche 16.–22.11.2026 · ein Solver-Worker')
    forecast = pd.read_csv(path/'forecast_comparison.csv')
    planning = pd.read_csv(path/'planning_summary.csv')
    illness = pd.read_csv(path/'illness_summary.csv')
    branch = 'All' if selected == 'Alle' else selected
    st.markdown('**Prognose: Oktober-Test**')
    f = forecast[(forecast.split == 'test') & (forecast.branch_id == branch)]
    st.dataframe(f.rename(columns={'branch_id': 'Filiale', 'rf_mae': 'MAE Random Forest',
        'mean_mae': 'MAE Durchschnitt', 'rf_rmse': 'RMSE Random Forest', 'mean_rmse': 'RMSE Durchschnitt',
        'mae_improvement_percent': 'MAE-Verbesserung (%)'}), hide_index=True)
    st.caption('Training bis August, Auswahl im September, Test Oktober. Fehler je Filiale und 4h-Fenster. '
               'Nur vor dem Prognosestichtag bekannte Beobachtungen; rekursive Lags.')
    st.markdown('**Wochenplanung: gleiche Nachfrage und Personalregeln**')
    p = planning[planning.branch_id == branch]
    st.dataframe(p[['method', 'required_staff_hours_mean', 'covered_staff_hours_mean',
                   'uncovered_staff_hours_mean', 'coverage_ratio_mean', 'wage_cost_eur_mean']].rename(columns={
        'method': 'Verfahren', 'required_staff_hours_mean': 'Bedarf (h)', 'covered_staff_hours_mean': 'Gedeckt (h)',
        'uncovered_staff_hours_mean': 'Offen (h)', 'coverage_ratio_mean': 'Abdeckungsquote',
        'wage_cost_eur_mean': 'Nominale Kosten (EUR)'}), hide_index=True)
    st.markdown('**Krankheit: zusätzliche Lücken getrennt von bestehenden Lücken**')
    st.caption('Ausfallszenarien gelten für den gesamten gespeicherten Ausgangsplan; sie werden nicht nach dem Restaurantfilter aufgeteilt.')
    st.dataframe(illness[['scenario', 'method', 'original_uncovered_hours_mean', 'outage_restored_hours_mean',
                         'additional_gap_hours_mean', 'changed_assignments_mean', 'wage_cost_eur_mean',
                         'seconds_mean', 'seconds_std']].rename(columns={
        'scenario': 'Szenario', 'method': 'Verfahren', 'original_uncovered_hours_mean': 'Alte Lücke (h)',
        'outage_restored_hours_mean': 'Ausfall wiederhergestellt (h)', 'additional_gap_hours_mean': 'Zusätzliche Restlücke (h)',
        'changed_assignments_mean': 'Geänderte Zuweisungen', 'wage_cost_eur_mean': 'Nominale Wochenkosten (EUR)',
        'seconds_mean': 'Laufzeit Mittel (s)', 'seconds_std': 'Laufzeit Streuung (s)'}), hide_index=True)
    st.caption('Laufzeiten enthalten den frischen Greedy-Startplan. Kosten: Bruttostundenlohn × Nettoeinsatzzeit; '
               'keine vollständigen Arbeitgeberkosten oder Entgeltfortzahlungsberechnung. Mehr Deckung kann mehr Eingriffe kosten.')
    st.markdown('**Prüfung und Optimalitätsnachweise**')
    raw = pd.read_csv(path/'illness_runs.csv')
    st.dataframe(raw[['scenario', 'method', 'repeat', 'solver_status', 'primary_optimality_proven',
                     'assignment_changes_optimality_proven', 'lexicographic_optimality_proven']], hide_index=True)
    st.caption('FEASIBLE enthält keinen vollständigen Optimalitätsnachweis. Auch OPTIMAL gilt nur für das begrenzte Reparaturmodell. '
               'Unbesetzte Mindest-/Pflichtrollen bleiben Betriebsdefizite; alle Pläne haben legally_released=false.')
    qa = path/'quality_assurance.json'
    if qa.exists():
        checked = json.loads(qa.read_text(encoding='utf-8'))
        st.write(f'Gesamte Testsuite: {checked["tests"]["passed"]} bestanden, '
                 f'{checked["tests"]["failed"]} fehlgeschlagen; Integrität: {checked["integrity"]["unchanged"]}.')
    else:
        st.info('Der abschließende Nachweis zur vollständigen Testsuite liegt noch nicht vor.')
    with st.expander('Diagramme und vollständiger Bericht'):
        for name in ['forecast_errors.png', 'planning_coverage.png', 'illness_restoration.png', 'runtime.png']:
            st.image(str(path/name))
        # Relative image URLs are shown above using their local paths.
        report = (path/'report.md').read_text(encoding='utf-8')
        st.markdown('\n'.join(line for line in report.splitlines() if not line.startswith('![')))
    for name in ['report.md', 'forecast_comparison.csv', 'planning_runs.csv', 'planning_summary.csv',
                 'planning_runtime.csv', 'illness_runs.csv', 'illness_summary.csv', 'manifest.json']:
        st.download_button(name, (path/name).read_bytes(), file_name=name, key='phase5_'+name)
