"""Explain measured benchmarks separately from freshly calculated results."""
import pandas as pd
import streamlit as st


SCENARIO_LABELS = {
    'original173': 'Original173 · 173 Mitarbeitende',
    'c10_173': 'Angepasstes C10 · 173 Mitarbeitende',
    'demo199': 'Demo199 · 199 Mitarbeitende',
}

SCENARIO_DESCRIPTIONS = {
    'original173': 'Unveränderte Original-Personaldaten mit 173 Mitarbeitenden.',
    'c10_173': 'Angepasstes Szenario mit 173 Mitarbeitenden. Verfügbarkeiten, Qualifikationen und weitere Personalangaben wurden für den Test angepasst.',
    'demo199': 'Erweitertes Demo-Szenario mit 199 Mitarbeitenden: 173 bestehende Mitarbeitende und 26 zusätzliche Testkräfte.',
}


def show_scenario_comparison():
    st.subheader('Drei Personalannahmen im Vergleich')
    st.caption('Geprüfte Referenzergebnisse für 23.–29.11.2026 · vier Restaurants · Random Forest · 6 Bestellungen je Mitarbeiterstunde · Mindestbesetzung 2.')
    st.dataframe(pd.DataFrame([
        {'Szenario':'Original173','Personen':173,'Geprüfte Personalabdeckung':'79,91 %',
         'Personalannahmen':'Unveränderte Originalprofile; keine Reserve oder Zeitgutschriften',
         'Vertragsuntergrenzen':'Weiche Sollziele'},
        {'Szenario':'Angepasstes C10','Personen':173,'Geprüfte Personalabdeckung':'90,56 %',
         'Personalannahmen':'96 angepasste Profile; 57 h gehaltene Reserve, 110,25 h Zeitgutschriften; bekannte Vorwoche',
         'Vertragsuntergrenzen':'Weiche Sollziele'},
        {'Szenario':'Demo199','Personen':199,'Geprüfte Personalabdeckung':'100 %',
         'Personalannahmen':'Angepasste 173 + 26 Testkräfte; weitere dokumentierte Demo-Annahmen und vier eingehende Randdienste',
         'Vertragsuntergrenzen':'Zwingend'},
    ]),hide_index=True)
    st.info('Die Prozentwerte sind dokumentierte Ergebnisse unterschiedlicher Personalannahmen, keine Garantie für einen neuen Lauf. Aktuelle Kennzahlen erscheinen erst nach einer neuen Berechnung. Gehaltene Reserve und Zeitgutschriften zählen nicht als Grundbesetzung.')
    with st.expander('Herkunft und Grenzen des Vergleichs'):
        st.write('Original173 und 199: vollständige Streamlit-AppTests vom 26.11.2026. Angepasstes C10: unabhängig geprüfter Versuch week2_native_s53. Alle drei verwenden dieselbe Nachfrage der Testwoche. Die Varianten unterscheiden sich bei Verfügbarkeit, Qualifikation, Freigaben, Stundenobergrenzen und Wochenkontext.')
        st.write('Das angepasste C10-Szenario ist an seine vorhandene datierte Personalversion und den Kontext für 23.–29.11.2026 gebunden. Original173 und 199 behalten die freie Wochenwahl. Historische Ansichten bleiben gemeinsame Originalquellen. Eine neue Planung übernimmt keinen gespeicherten Referenzdienstplan; bekannte Dienste der Vorwoche dienen ausschließlich der Randprüfung.')
        st.caption('Nachweise: reports/dual_scenarios/*_e2e.json · experiments/controlled_20261119/week_context_20261123/runs/week2_native_s53/result.json · docs/dual_scenarios.md')
