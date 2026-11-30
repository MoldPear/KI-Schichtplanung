"""Phase-2-Oberfläche ohne Training während einer Browseranfrage."""
from restaurant_planning.paths import planning_database
from datetime import timedelta
import json
import joblib
import pandas as pd
import streamlit as st
from .tables import display_table as show_table
from .theme import chart,number,notice
from restaurant_planning.pipeline import ROOT
from restaurant_planning.forecasting.data import load_data,fingerprint
from restaurant_planning.forecasting.model import forecast
from restaurant_planning.capacity import CapacityAssumptions,derive_staff


@st.cache_resource
def load_bundle(path,modified):
    return joblib.load(path)


@st.cache_data
def future_frame(path,modified,days):
    bundle=load_bundle(path,modified)
    return forecast(bundle['model'],bundle['history'],bundle['schedule'],bundle['forecast_origin'],days)


def render_forecast_experts(selected):
    quality_period=st.selectbox('Historischer Prüfzeitraum',['test','validation'],format_func=lambda v: 'Oktober 2026' if v=='test' else 'September 2026')
    artifact=ROOT/'models/demand_production.joblib'
    output=ROOT/'reports/phase2'
    if not artifact.exists() or not (output/'metadata.json').exists():
        st.info('Demo-Dateien fehlen. Bitte den vollständigen Repository-Stand beziehen; siehe README.')
        return
    try:
        bundle=load_bundle(str(artifact),artifact.stat().st_mtime_ns)
        current,schedule=load_data(planning_database())
        if fingerprint(current,schedule)!=bundle['data_fingerprint']:
            st.error('Datenbasis seit dem Training verändert. Modell und Evaluation erneut erstellen.'); return
        meta=json.loads((output/'metadata.json').read_text(encoding='utf-8'))
        quality,future,analysis,comparison=st.tabs(['Prognosequalität','Personalbedarf','Nachfrageanalyse','Historischer Planvergleich'])
        with quality:
            scores=pd.read_csv(output/'metrics.csv')
            selected_scores=scores[scores.branch_id==('All' if selected=='Alle' else selected)]
            chart(selected_scores[selected_scores.model.isin(['random_forest','historical_mean'])].pivot(index='split',columns='model',values='mae'),
                  kind='bar',x_label='Historischer Prüfzeitraum',y_label='Mittlere Abweichung (Bestellungen pro 4 Stunden)')
            with st.expander('Fehlerkennzahlen nach Restaurant'):
                show_table(scores if selected=='Alle' else scores[scores.branch_id==selected],hide_index=True)
            st.caption('MAE und RMSE: Bestellungen je Restaurant und 4h-Fenster. All ist über alle Fenster gewichtet. Monatsprognose ohne Nachladen beobachteter Zielwerte.')
            all_scores=scores[scores.branch_id=='All'].set_index(['split','model'])
            differences=[]
            for split,label in [('validation','September'),('test','Oktober')]:
                rf=all_scores.loc[(split,'random_forest'),'mae']
                mean=all_scores.loc[(split,'historical_mean'),'mae']
                differences.append(f'{label}: Random Forest {number(rf,2)}, Durchschnitt {number(mean,2)} Bestellungen mittlerer Fehler.')
            st.info(' '.join(differences)+' Das Nachfragewachstum bleibt eine synthetische Annahme; reale Prognosevorteile sind damit nicht belegt.')
            month=quality_period
            predictions=pd.read_csv(output/'evaluation_predictions.csv',parse_dates=['timestamp'])
            plot=predictions[predictions.split==month]
            if selected!='Alle': plot=plot[plot.branch_id==selected]
            curves=plot.groupby(['timestamp','model']).predicted_orders.sum().unstack()
            curves['synthetisch_beobachtet']=plot[plot.model=='random_forest'].groupby('timestamp').orders.sum()
            chart(curves)
            st.caption('Bei „Alle“ zeigt die Grafik die Summe der vier Restaurants je Zeitfenster; die Metriken oben bleiben je Restaurant/Fenster.')
            with st.expander('Technische Modellmerkmale und Einflussgrößen'):
                importance=pd.read_csv(output/'feature_importance.csv')
                chart(importance.head(10).set_index('feature')[['validation_permutation_mae_increase']],kind='bar',
                      horizontal=True, height=420, x_label='Modellmerkmal',y_label='Zusätzliche Abweichung (Bestellungen)')
                st.caption('Permutation auf September-Merkmalen: Fehleranstieg bei Vertauschung. Keine kausalen Effekte.')
                show_table(importance,hide_index=True)
        with future:
            st.subheader('Von Bestellungen zu Personalbedarf')
            st.caption('Produktivität und Mindestbesetzung sind hypothetische Annahmen, keine gemessene reale Leistung.')
            cap,mincol=st.columns(2)
            rate=cap.number_input('Bestellungen pro Mitarbeiterstunde (Annahme)',min_value=0.1,max_value=1000.0,value=6.0,step=1.0)
            minimum=mincol.number_input('Mindestbesetzung während Öffnung (Annahme)',min_value=0,max_value=100,value=2,step=1)
            assumptions=CapacityAssumptions(float(rate),int(minimum))
            origin=pd.Timestamp(bundle['forecast_origin']).date()
            last=origin+timedelta(days=bundle['max_horizon_days']-1)
            st.caption(f'Modellstichtag {origin:%d.%m.%Y} · verfügbarer Prognosehorizont bis {last:%d.%m.%Y}.')
            with st.expander('Modellhorizont und fehlende neue Beobachtungen'):
                st.write('Der Stichtag ist fest. Innerhalb des Horizonts werden unbekannte Vorwerte rekursiv geschätzt. '
                         'Die separate Wochenprognose kann Werte darüber hinaus als Simulation fortschreiben; neue Beobachtungen fehlen.')
            c1,c2=st.columns(2)
            start=c1.date_input('Prognose ab',value=origin,min_value=origin,max_value=last,format='DD.MM.YYYY')
            end=c2.date_input('Prognose bis einschließlich',value=origin+timedelta(days=6),min_value=origin,max_value=last,format='DD.MM.YYYY')
            if end<start:
                st.error('Enddatum muss nach dem Startdatum liegen.')
            else:
                frame=future_frame(str(artifact),artifact.stat().st_mtime_ns,(end-origin).days+1)
                frame=frame[frame.timestamp>=pd.Timestamp(start)]
                if selected!='Alle': frame=frame[frame.branch_id==selected]
                frame=derive_staff(frame,assumptions)
                chart(frame.pivot(index='timestamp',columns='branch_id',values='predicted_orders'))
                st.subheader('Abgeleiteter Personalbedarf')
                st.caption('Aus Bestellprognose, angenommener Produktivität und Mindestbesetzung berechnet. Dies ist noch kein Dienstplan.')
                chart(frame.pivot(index='timestamp',columns='branch_id',values='required_staff'),x_label='Datum',y_label='Benötigte Personen je Restaurant')
                visible=['timestamp','branch_id','predicted_orders','open_hours','required_staff','staff_hours','horizon_day','predicted_lag_count']
                with st.expander('Prognose und Personalbedarf als Tabelle'):
                    show_table(frame[visible],hide_index=True)
                st.caption('Besetzung = max(Mindestbesetzung, aufgerundete Bestellungen / (Kapazität × offene Stunden)); geschlossen = 0. Berechnung verwendet ungerundete Prognosen. Besetzung gilt konstant für den geöffneten Teil des Fensters. Öffnungszeiten stammen aus den importierten synthetischen Annahmen.')
                st.download_button('Prognose & Bedarf als CSV',frame.to_csv(index=False).encode('utf-8-sig'),'nachfrage_bedarf_szenario.csv','text/csv')
                observed=current if selected=='Alle' else current[current.branch_id==selected]
                historical=observed.groupby('timestamp').orders.sum().rename('synthetisch_beobachtet')
                prediction=frame.groupby('timestamp').predicted_orders.sum().rename('prognostiziert')
                st.subheader('Historie und Zukunft')
                chart(pd.concat([historical,prediction],axis=1))
        with analysis:
            st.subheader('Nachfrageprofile aus vorhandenen Auswertungen')
            for filename in ('restaurants','weekend','monthly','weekday_hour','peaks'):
                with st.expander({'restaurants':'Bestellaufkommen nach Restaurant','weekend':'Werktage und Wochenende','monthly':'Monatsverlauf','weekday_hour':'Wochentage und Tageszeiten','peaks':'Nachfragespitzen'}[filename]):
                    table=pd.read_csv(output/f'analysis/{filename}.csv')
                    if selected!='Alle': table=table[table.branch_id==selected]
                    show_table(table,hide_index=True)
            with st.expander('Technische Nachfrageanalyse und Originaldiagramm'):
                st.caption('Archivierte Originalgrafik der historischen Auswertung; unverändert als Download verfügbar.')
                st.download_button('Originalgrafik der Nachfrageanalyse',
                                   (output/'analysis/demand_analysis.png').read_bytes(), 'nachfrageanalyse.png', 'image/png')
                st.json(json.loads((output/'analysis/quality.json').read_text(encoding='utf-8')))
        with comparison:
            assumptions=CapacityAssumptions(float(rate),int(minimum))
            frame=derive_staff(pd.read_csv(output/'staffing_vs_historical_plan.csv',parse_dates=['timestamp']),assumptions)
            frame['difference_equivalent_4h']=frame.staff_equivalent_4h-frame.historical_plan_equivalent_4h
            if selected!='Alle': frame=frame[frame.branch_id==selected]
            st.caption('Oktober-Testprognose vs. historische Planreferenz. Beide Besetzungen werden als Personalstunden / 4h verglichen. Planbesetzung ist kein optimaler Personalbedarf. Bruttozeiten ohne Pausen; Fenster mit ungeklärten Zeitumstellungen bleiben im Stundenvergleich leer.')
            chart(frame.groupby('timestamp')[['staff_equivalent_4h','historical_plan_equivalent_4h']].sum(min_count=1),x_label='Datum',y_label='Besetzung je 4-Stunden-Fenster')
            show_table(frame[['timestamp','branch_id','predicted_orders','required_staff','staff_equivalent_4h','historical_plan_equivalent_4h','difference_equivalent_4h','historical_time_uncertain']],hide_index=True)
        with st.expander('Modellparameter und Reproduktion'):
            st.caption('Training bis August, Validierung September, Test Oktober 2026. '
                       'Das Betriebsmodell wurde separat bis 31.10.2026 trainiert.')
            st.json(meta)
    except (ValueError,OSError,KeyError) as error:
        st.error(f'Prognoseartefakte nicht verwendbar: {error}. Training erneut ausführen.')


def render_forecast(selected):
    from .forecast_current import render
    render(selected)
