"""Explain measured benchmarks separately from freshly calculated results."""
import altair as alt
import pandas as pd
import streamlit as st
from .tables import display_table as show_table
from .theme import number, chart_style


SCENARIO_LABELS = {
    'original173': 'Originalbestand – 173 Mitarbeitende',
    'c10_173': 'Angepasster Personalbestand – 173 Mitarbeitende',
    'demo199': 'Erweiterter Personalbestand – 199 Mitarbeitende',
}

SCENARIO_DESCRIPTIONS = {
    'original173': 'Unveränderte Originalprofile, Qualifikationen und Verfügbarkeiten.',
    'c10_173': 'Angepasste Verfügbarkeiten, Qualifikationen und weitere dokumentierte Testannahmen.',
    'demo199': '173 bestehende Mitarbeitende und 26 synthetische Testkräfte mit weiteren dokumentierten Demo-Annahmen.',
}


def show_scenario_comparison():
    st.subheader('Historische Referenzmessungen der Personalbestände')
    st.warning('Unterschiedliche Eingangsdaten: Diese Szenarien variieren Personalprofile, Reserve, Zeitgutschriften und '
               'Vertragsuntergrenzen. Die Unterschiede belegen keinen Leistungsvergleich der Planungsverfahren.')
    st.caption('Geprüfte Referenzergebnisse für 23.–29.11.2026 · vier Restaurants · Random Forest · 6 Bestellungen je Mitarbeiterstunde · Mindestbesetzung 2.')
    frame=pd.DataFrame([
        {'Szenario':SCENARIO_LABELS['original173'],'Personen':173,'Geprüfte Personalabdeckung':'79,91 %',
         'Personalannahmen':'Unveränderte Originalprofile; keine Reserve oder Zeitgutschriften',
         'Vertragsuntergrenzen':'Weiche Sollziele'},
        {'Szenario':SCENARIO_LABELS['c10_173'],'Personen':173,'Geprüfte Personalabdeckung':'90,56 %',
         'Personalannahmen':'96 angepasste Profile; 57 h gehaltene Reserve, 110,25 h Zeitgutschriften; bekannte Vorwoche',
         'Vertragsuntergrenzen':'Weiche Sollziele'},
        {'Szenario':SCENARIO_LABELS['demo199'],'Personen':199,'Geprüfte Personalabdeckung':'100 %',
         'Personalannahmen':'Angepasste 173 + 26 Testkräfte; weitere dokumentierte Demo-Annahmen und vier eingehende Randdienste',
         'Vertragsuntergrenzen':'Zwingend'},
    ])
    coverage = frame['Geprüfte Personalabdeckung'].str.rstrip(' %').str.replace(',', '.').astype(float) / 100
    bars = frame[['Szenario']].assign(
        Personalabdeckung=coverage,
        Prozentwert=coverage.map(lambda value: number(value * 100, suffix=' %')),
    )
    text_color = '#122C34'
    rows = alt.Chart(bars).encode(
        y=alt.Y('Szenario:N', sort=bars['Szenario'].tolist(), axis=None),
    )
    percentage = alt.X(
        'Personalabdeckung:Q',
        scale=alt.Scale(domain=[0, 1], nice=False),
        axis=alt.Axis(
            title='Personalabdeckung',
            values=[0, 0.25, 0.5, 0.75, 1],
            format='.0%',
            labelExpr="replace(datum.label, '%', ' %')",
            labelFlush=True,
            labelColor=text_color,
            titleColor=text_color,
            grid=True,
            gridColor='#DCE3DD',
        ),
    )
    bar_marks = rows.mark_bar(color='#008078', size=26).encode(
        x=percentage,
        tooltip=[
            alt.Tooltip('Szenario:N', title='Personalbestand'),
            alt.Tooltip('Prozentwert:N', title='Personalabdeckung'),
        ],
    )
    scenario_labels = rows.mark_text(
        align='left', dy=-25, fontSize=13, fontWeight='bold', color=text_color,
    ).encode(x=alt.value(0), text='Szenario:N')
    value_labels = rows.mark_text(
        align='right', dy=24, fontSize=13, color=text_color,
    ).encode(x=percentage, text='Prozentwert:N')
    comparison = alt.layer(bar_marks, scenario_labels, value_labels).properties(height=270)
    st.altair_chart(chart_style(comparison), width='stretch')
    show_table(frame)
    st.info('Die Prozentwerte sind dokumentierte Ergebnisse unterschiedlicher Personalannahmen, keine Garantie für einen neuen Lauf. Die Planungsansicht zeigt Kennzahlen aus einer neuen Berechnung oder einem ausdrücklich gekennzeichneten Referenzplan der Schnell-Demo. Gehaltene Reserve und Zeitgutschriften zählen nicht als Grundbesetzung.')
    with st.expander('Herkunft und Grenzen des Vergleichs'):
        st.write('Original- und erweiterter Personalbestand: vollständige Streamlit-AppTests vom 26.11.2026. Angepasster Personalbestand: unabhängig geprüfter Versuch week2_native_s53. Alle drei nutzen dieselbe Nachfrage der Testwoche und unterscheiden sich bei Verfügbarkeit, Qualifikation, Freigaben, Stundenobergrenzen und Wochenkontext.')
        st.write('Der angepasste Personalbestand ist an seine datierte Personalversion und den Kontext für 23.–29.11.2026 gebunden. Original- und erweiterter Personalbestand behalten die freie Wochenwahl. Eine neue Planung übernimmt keinen gespeicherten Dienstplan; bekannte Dienste der Vorwoche dienen nur der Randprüfung.')
        st.caption('Nachweise: reports/dual_scenarios/*_e2e.json · experiments/controlled_20261119/week_context_20261123/runs/week2_native_s53/result.json · docs/dual_scenarios.md')
