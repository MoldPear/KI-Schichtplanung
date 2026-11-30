"""Readable evaluation from verified references and held-out forecast scores."""
import pandas as pd
import altair as alt
import streamlit as st
from restaurant_planning.paths import ROOT
from .theme import number, chart_style
from .tables import display_table
from .scenario_overview import SCENARIO_LABELS


def horizontal(frame,label,value,title,percent=False):
    graphic=alt.Chart(frame).mark_bar(color='#148F91',cornerRadiusEnd=3).encode(
        y=alt.Y(label+':N',title=None,sort=None,axis=alt.Axis(labelLimit=400)),
        x=alt.X(value+':Q',title=title,scale=alt.Scale(domain=[0,1] if percent else alt.Undefined,zero=True),
                  axis=alt.Axis(format='.0%' if percent else ',.2f')),
        tooltip=[alt.Tooltip(label+':N'),alt.Tooltip(value+':Q',format='.2%' if percent else ',.2f')])
    labels=graphic.mark_text(align='right' if percent else 'left',dx=-6 if percent else 5,
                             color='white' if percent else '#122C34').encode(text=alt.Text(value+':Q',format='.2%' if percent else ',.2f'))
    st.altair_chart(chart_style((graphic+labels).properties(height=max(140,45*len(frame)))),width='stretch')


def reference_rows():
    from .reference_planning import load_reference
    from .reference_metadata import scenario_metadata
    records=[]; missing=[]
    for scenario in ('original173','c10_173','demo199'):
        path=ROOT/'data/demo/reference_plans'/f'{scenario}.json.gz'
        if not path.exists():
            missing.append(SCENARIO_LABELS[scenario]+': kein geprüfter Referenzplan vorhanden.'); continue
        try: _,p,r,_=load_reference(scenario)
        except (OSError,ValueError,KeyError,TypeError) as error:
            missing.append(SCENARIO_LABELS[scenario]+': '+str(error)); continue
        m=scenario_metadata(p)
        records.append(dict(_scenario=scenario,Szenario=SCENARIO_LABELS[scenario],Abdeckung=r['metrics']['coverage_ratio'],
            **{'Offene Personalstunden':r['metrics']['uncovered_staff_hours'],
               'Offene Kassenstunden':sum(max(0,s.roles.get('KASSE',0)-c['role_KASSE'])*c['slot_hours'] for s,c in zip(p['slots'],r['coverage'],strict=True)),
               'Offene Küchenstunden':sum(max(0,s.roles.get('KUECHE',0)-c['role_KUECHE'])*c['slot_hours'] for s,c in zip(p['slots'],r['coverage'],strict=True)),
               'Personalregelfehler':r['metrics']['personnel_rule_violations'],
               'Plankosten (€)':r['metrics'].get('wage_cost_eur'),
               'Ursprüngliche Berechnung (s)':r.get('reference_metadata',{}).get('computed_seconds'),
               'Woche':p['start'].strftime('%d.%m.%Y'),
               '_comparison':(m['week'],m['demand_sha256'],m['policy_sha256'])}))
    return records,missing


def render(selected='Alle'):
    st.subheader('Wie gut prognostiziert Random Forest?')
    path=ROOT/'reports/phase2/metrics.csv'
    if path.is_file():
        scores=pd.read_csv(path)
        subset=scores[(scores.split=='test')&(scores.branch_id==('All' if selected=='Alle' else selected))]
        subset=subset[subset.model.isin(['random_forest','historical_mean'])].copy()
        subset['Verfahren']=subset.model.map({'random_forest':'Random Forest','historical_mean':'Durchschnittsprognose'})
        st.caption('Historischer Oktober-Test · 01.–31.10.2026 · synthetische Bestellungen · gewählte Restaurants')
        if subset.model.nunique()==2:
            horizontal(subset,'Verfahren','mae','MAE · Bestellungen je Vierstundenfenster')
            values=subset.set_index('model').mae
            better=values['random_forest']<values['historical_mean']
            st.write('MAE ist die mittlere Abweichung in Bestellungen; kleiner ist besser. '
                     + ('Random Forest prognostiziert in diesem Test genauer.' if better else
                        'Random Forest hat in diesem Test keinen geringeren Fehler als die Durchschnittsprognose.'))
        else: st.info('Kein vollständiger Prognosevergleich für dieses Restaurant verfügbar.')
        with st.expander('Technische Prognosenachweise'):
            display_table(subset)
            st.caption('Training bis August, Modellauswahl im September, Test im Oktober 2026.')
    else: st.info('Gespeicherte Prognosebewertung fehlt.')
    st.subheader('Wie gut funktioniert die Schichtplanung?')
    records,missing=reference_rows()
    primary=[r for r in records if r['_scenario'] in ('original173','c10_173')]
    demo=[r for r in records if r['_scenario']=='demo199' and primary
          and all(r['_comparison']==p['_comparison'] for p in primary)]
    shown=primary+demo
    if shown:
        frame=pd.DataFrame(shown)
        periods=list(dict.fromkeys(r['Woche'] for r in shown))
        st.caption('Geprüfte Referenzpläne · alle vier Restaurants · Woche ab '+' / '.join(periods))
        horizontal(frame,'Szenario','Abdeckung','Personalabdeckung',percent=True)
        from .tables import show_table
        compact=frame[['Szenario','Offene Personalstunden','Offene Kassenstunden','Offene Küchenstunden','Personalregelfehler']].copy()
        for c in ['Offene Personalstunden','Offene Kassenstunden','Offene Küchenstunden']:
            compact[c]=compact[c].map(lambda v:number(v,2,' h'))
        show_table(compact)
        st.caption('Der Originalbestand nutzt unveränderte Profile. Der angepasste Personalbestand berücksichtigt veränderte Verfügbarkeiten und Qualifikationen, Reserve und Zeitgutschriften. Die Abdeckung beschreibt diese Personalannahmen; sie ist kein isolierter Vergleich der Planungsverfahren.')
    else: st.info('Keine geprüften Referenzpläne verfügbar.')
    st.subheader('Was sind Nutzen und Grenzen?')
    if shown:
        costs=pd.DataFrame(shown)[['Szenario','Plankosten (€)','Ursprüngliche Berechnung (s)']].copy()
        costs['Plankosten (€)']=costs['Plankosten (€)'].map(lambda v:number(v,2,' €'))
        costs['Ursprüngliche Berechnung (s)']=costs['Ursprüngliche Berechnung (s)'].map(lambda v:number(v,1,' s'))
        from .tables import show_table
        show_table(costs)
    st.write('Die Referenzpläne sind innerhalb der implementierten Personalregeln nachgeprüft. Verbleibende Personallücken sind oben ausgewiesen; Plankosten sind nominale Lohnkosten, keine nachgewiesenen Einsparungen.')
    st.caption('Synthetische Daten und unsichere Prognosen begrenzen die Aussagekraft. Spätere Zeiträume sind Simulationen. Wirtschaftliche und rechtliche Optimalität sind nicht garantiert; vollständige Nachbarwochen und betriebliche Freigabe fehlen.')
    with st.expander('Weitere Prüfergebnisse und Vergleichsbedingungen'):
        for message in missing: st.caption(message)
        if not demo: st.caption('Für den erweiterten Personalbestand liegt kein vergleichbarer geprüfter Referenzplan vor.')
        st.write('Geprüft werden Verfügbarkeit, Qualifikation, Vertragslaufzeiten, Arbeitszeitgrenzen, Pausen, Ruhezeiten, '
                 'Schulzeiten, Mobilität, Abwesenheiten und bekannte Randdienste. Vertragliche Untergrenzen gelten je Szenario als Sollziel oder feste Bedingung.')
        if records:
            display_table(pd.DataFrame(records).drop(columns=['_comparison','_scenario']))
        st.caption('Unterschiede in Woche, Nachfrage und Regelbasis erlauben keine Aussage über die Überlegenheit eines Planungsverfahrens.')
    current=st.session_state.get('planning_result')
    if current and current[1].get('scenario_id')==st.session_state.get('active_scenario','original173'):
        with st.expander('Aktueller automatischer Ausgangsplan'):
            from .evaluation_view import current_result
            current_result()
    with st.expander('Weitere historische Testläufe und vollständige Nachweise'):
        from .evaluation_view import render_archive
        render_archive(selected)
