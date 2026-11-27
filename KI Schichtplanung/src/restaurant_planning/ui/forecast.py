"""Phase-2-Oberfläche ohne Training während einer Browseranfrage."""
from restaurant_planning.paths import planning_database
from datetime import timedelta
import json
import joblib
import pandas as pd
import streamlit as st
from .tables import show_table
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


def render_forecast(selected):
    st.warning('Kapazität und Mindestbesetzung sind hypothetische Szenarioparameter. Sie wurden nicht anhand realer Produktivitätsdaten validiert.')
    with st.expander('Wochenprognose für die Planung', expanded=True):
        from datetime import date
        from restaurant_planning.optimization.scenarios import forecast_week
        tomorrow=date.today()+timedelta(days=1)
        monday=tomorrow+timedelta(days=(-tomorrow.weekday())%7)
        week=st.date_input('Prognosewoche (Montag)',value=monday,format='DD.MM.YYYY')
        st.caption('Alle drei Personalbestände verwenden dieselbe Nachfragebasis. Nach mehr als 31 Tagen ab Modellstichtag werden Prognosewerte als Simulation fortgeschrieben.')
        paths=[ROOT/'models/demand_production.joblib',planning_database()]
        token=(str(week),tuple(p.stat().st_mtime_ns if p.exists() else None for p in paths))
        if st.button('Wochenprognose berechnen',type='primary'):
            try:
                if week.weekday(): raise ValueError('Bitte einen Montag wählen')
                with st.spinner('Nachfrage für die gewählte Woche berechnen …'):
                    frame,_,_=forecast_week(week)
                st.session_state['weekly_forecast']=(token,frame)
            except (ValueError,OSError) as error:
                st.session_state.pop('weekly_forecast',None)
                st.error(f'Wochenprognose nicht möglich: {error}')
        cached=st.session_state.get('weekly_forecast')
        if cached and cached[0]==token:
            frame=cached[1]
            if selected!='Alle': frame=frame[frame.branch_id==selected]
            if frame.simulation_extrapolation.any(): st.warning('Simulation außerhalb des validierten Prognosehorizonts.')
            chart(frame.pivot(index='timestamp',columns='branch_id',values='predicted_orders'))
            with st.expander('Prognosewerte als Tabelle'):
                show_table(frame[['timestamp','branch_id','predicted_orders','open_hours','simulation_extrapolation']],hide_index=True)
            st.download_button('Wochenprognose als CSV',frame.to_csv(index=False).encode('utf-8-sig'),f'prognose_{week}.csv','text/csv')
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
        st.caption('Synthetische Bestellzahlen · Evaluation: Training bis August, Validierung September, Test Oktober 2026 · Betriebsmodell separat bis 31.10.2026 trainiert.')
        cap,mincol=st.columns(2)
        rate=cap.number_input('Bestellungen pro Mitarbeiterstunde (Annahme)',min_value=0.1,max_value=1000.0,value=6.0,step=1.0)
        minimum=mincol.number_input('Mindestbesetzung während Öffnung (Annahme)',min_value=0,max_value=100,value=2,step=1)
        assumptions=CapacityAssumptions(float(rate),int(minimum))
        quality,future,analysis,comparison=st.tabs(['Modellqualität','Zukunft & Personalbedarf','Nachfrageanalyse','Planvergleich'])
        with quality:
            scores=pd.read_csv(output/'metrics.csv')
            selected_scores=scores[scores.branch_id==('All' if selected=='Alle' else selected)]
            chart(selected_scores.pivot(index='split',columns='model',values='mae'),kind='bar',x_label='Prüfzeitraum',y_label='Mittlerer absoluter Prognosefehler (Bestellungen)')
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
            month=st.selectbox('Evaluationszeitraum',['test','validation'],format_func=lambda x:'Oktober 2026 · Test' if x=='test' else 'September 2026 · Validierung')
            predictions=pd.read_csv(output/'evaluation_predictions.csv',parse_dates=['timestamp'])
            plot=predictions[predictions.split==month]
            if selected!='Alle': plot=plot[plot.branch_id==selected]
            curves=plot.groupby(['timestamp','model']).predicted_orders.sum().unstack()
            curves['synthetisch_beobachtet']=plot[plot.model=='random_forest'].groupby('timestamp').orders.sum()
            chart(curves)
            st.caption('Bei „Alle“ zeigt die Grafik die Summe der vier Restaurants je Zeitfenster; die Metriken oben bleiben je Restaurant/Fenster.')
            with st.expander('Technische Modellmerkmale und Einflussgrößen'):
                importance=pd.read_csv(output/'feature_importance.csv')
                chart(importance.head(10).set_index('feature')[['validation_permutation_mae_increase']],kind='bar',x_label='Modellmerkmal',y_label='Anstieg des Prognosefehlers (MAE)')
                st.caption('Permutation auf September-Merkmalen: Fehleranstieg bei Vertauschung. Keine kausalen Effekte.')
                show_table(importance,hide_index=True)
        with future:
            origin=pd.Timestamp(bundle['forecast_origin']).date()
            last=origin+timedelta(days=bundle['max_horizon_days']-1)
            st.info(f'Letztes bekanntes Fenster endet am {origin}. Stichtag fest: {origin}; maximal 31 Tage bis einschließlich {last}. Für spätere Ausgabestichtage fehlen neue Beobachtungen. Alle Lücken ab dem Stichtag werden rekursiv überbrückt.')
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
                st.image(str(output/'analysis/demand_analysis.png'))
                st.json(json.loads((output/'analysis/quality.json').read_text(encoding='utf-8')))
        with comparison:
            frame=derive_staff(pd.read_csv(output/'staffing_vs_historical_plan.csv',parse_dates=['timestamp']),assumptions)
            frame['difference_equivalent_4h']=frame.staff_equivalent_4h-frame.historical_plan_equivalent_4h
            if selected!='Alle': frame=frame[frame.branch_id==selected]
            st.caption('Oktober-Testprognose vs. historische Planreferenz. Beide Besetzungen werden als Personalstunden / 4h verglichen. Planbesetzung ist kein optimaler Personalbedarf. Bruttozeiten ohne Pausen; Fenster mit ungeklärten Zeitumstellungen bleiben im Stundenvergleich leer.')
            chart(frame.groupby('timestamp')[['staff_equivalent_4h','historical_plan_equivalent_4h']].sum(min_count=1),x_label='Datum',y_label='Besetzung je 4-Stunden-Fenster')
            show_table(frame[['timestamp','branch_id','predicted_orders','required_staff','staff_equivalent_4h','historical_plan_equivalent_4h','difference_equivalent_4h','historical_time_uncertain']],hide_index=True)
        with st.expander('Modellparameter und Reproduktion'):
            st.json(meta)
    except (ValueError,OSError,KeyError) as error:
        st.error(f'Prognoseartefakte nicht verwendbar: {error}. Training erneut ausführen.')
