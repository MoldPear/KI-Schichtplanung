"""Forecast-first view using the existing recursive Random Forest implementation."""
from datetime import date,timedelta
import pandas as pd
import streamlit as st
from .presentation import show_error
from restaurant_planning.paths import ROOT,planning_database
from restaurant_planning.optimization.scenarios import forecast_week
from restaurant_planning.capacity import derive_staff,load_capacity_assumptions
from .forecast import load_bundle
from .theme import number
from .tables import display_table
from .forecast_windows import show_orders, show_staffing, show_schedule, window_data
from restaurant_planning.forecasting.data import load_data


def period_forecast(start,end):
    if end<start or (end-start).days>=31:
        raise ValueError('Bitte einen Zeitraum von einem bis 31 Tagen auswählen.')
    chunks=[]; cursor=start
    while cursor<=end:
        frame,_,_=forecast_week(cursor)
        chunks.append(frame[(frame.timestamp>=pd.Timestamp(cursor))&(frame.timestamp<=pd.Timestamp(end)+pd.Timedelta(hours=23,minutes=59))])
        cursor+=timedelta(days=7)
    result=pd.concat(chunks,ignore_index=True)
    artifact=ROOT/'models/demand_production.joblib'
    bundle=load_bundle(str(artifact),artifact.stat().st_mtime_ns)
    boundary=pd.Timestamp(bundle['forecast_origin'])+pd.Timedelta(days=bundle['max_horizon_days'])
    result['simulation_extrapolation']=result.timestamp>=boundary
    return result


def render(selected):
    st.markdown('**Random Forest → prognostizierte Bestellungen → Personalbedarfsberechnung → Schichtplanung mit CP-SAT und unterstützender Heuristik**')
    st.caption('Random Forest liefert Bestellmengen. Der Personalbedarf wird daraus berechnet; zulässige Dienste entstehen erst in der Schichtplanung. Dort gelten die ausgewählte Planwoche, Bedarfsmethode und Produktivität.')
    artifact=ROOT/'models/demand_production.joblib'
    if not artifact.is_file(): st.error('Das vorhandene Prognosemodell fehlt.'); return
    bundle=load_bundle(str(artifact),artifact.stat().st_mtime_ns)
    origin=pd.Timestamp(bundle['forecast_origin']).date()
    last=origin+timedelta(days=bundle['max_horizon_days']-1)
    tomorrow=date.today()+timedelta(days=1)
    monday=tomorrow+timedelta(days=(-tomorrow.weekday())%7)
    mode=st.radio('Prognosezeitraum',['Planwoche','Eigener Zeitraum'],horizontal=True)
    if mode=='Planwoche':
        owner=st.session_state.get('active_scenario','original173')
        plan_week=st.session_state.get('scenario_preferences',{}).get(owner,{}).get('week')
        context=(owner,str(plan_week))
        if st.session_state.get('_forecast_plan_context')!=context:
            st.session_state.pop('forecast_week',None)
            st.session_state['_forecast_plan_context']=context
        start=st.date_input('Prognosewoche (Montag)',value=plan_week or monday,min_value=origin,format='DD.MM.YYYY',key='forecast_week')
        end=start+timedelta(days=6)
    else:
        start=st.date_input('Erster Prognosetag',value=origin,min_value=origin,format='DD.MM.YYYY')
        end=st.date_input('Letzter Prognosetag',value=origin+timedelta(days=6),min_value=origin,format='DD.MM.YYYY')
    token=(str(start),str(end),mode,artifact.stat().st_mtime_ns,planning_database().stat().st_mtime_ns)
    if st.button('Wochenprognose berechnen' if mode=='Planwoche' else 'Prognose berechnen',type='primary'):
        try:
            if mode=='Planwoche' and start.weekday(): raise ValueError('Bitte einen Montag als Wochenbeginn wählen.')
            with st.spinner('Bestellungen prognostizieren …'): frame=period_forecast(start,end)
            st.session_state['weekly_forecast']=(token,frame)
        except (OSError,ValueError) as error: show_error(error, 'Prognose nicht möglich')
    cached=st.session_state.get('weekly_forecast')
    if cached and cached[0]==token:
        frame=cached[1].copy()
        if selected!='Alle': frame=frame[frame.branch_id==selected]
        assumptions=load_capacity_assumptions()
        frame=derive_staff(frame,assumptions)
        st.caption(f'Unterstützter Modellhorizont: {origin:%d.%m.%Y}–{last:%d.%m.%Y}.')
        if end>last: st.warning('Simulation / Extrapolation: Der ausgewählte Zeitraum reicht über den geprüften Modellhorizont hinaus.')
        else: st.caption('Modellprognose innerhalb des unterstützten 31-Tage-Horizonts · synthetische Daten. Die gemessene Testgüte gilt für Oktober 2026, nicht für diese neue Woche.')
        st.metric('Prognostizierte Bestellungen',number(frame.predicted_orders.sum(),0))
        st.metric('Abgeleiteter Personalbedarf',number(frame.staff_hours.sum(),2,' Personalstunden'))
        labels=st.session_state.get('_restaurant_labels',{})
        _,schedule=load_data(planning_database())
        show_schedule(schedule)
        show_orders(frame,schedule,labels)
        st.subheader('Benötigte Mitarbeitende während der Öffnung')
        show_staffing(frame,schedule,labels)
        st.write('Random Forest schätzt die Bestellmenge anhand historischer Muster. Aus der prognostizierten Nachfrage wird mit der festgelegten Produktivität der benötigte Personalbedarf abgeleitet.')
        st.caption(f'Kapazität: {number(assumptions.orders_per_employee_hour)} Bestellungen je Personalstunde · Mindestbesetzung: {assumptions.minimum_staff}.')
        st.caption('Bei Öffnung: Personalbedarf = aufgerundete Bestellungen ÷ (Produktivität × Öffnungsstunden), mindestens die Mindestbesetzung. Bei Schließung: kein Bedarf.')
        opened=frame[frame.open_hours>0]
        if not opened.empty:
            example=opened.iloc[0]
            st.caption(f"Beispiel {labels.get(example.branch_id,example.branch_id)}, {example.timestamp:%d.%m. %H:%M}: {number(example.predicted_orders,1)} Bestellungen ÷ ({number(assumptions.orders_per_employee_hour)} × {number(example.open_hours,2)} Öffnungsstunden) → aufgerundet, mindestens {assumptions.minimum_staff}: {int(example.required_staff)} Personen.")
        with st.expander('Tabelle und CSV-Export'):
            display=window_data(frame,schedule,labels)
            display_table(display[['timestamp','window_end','Restaurant','Öffnung','Schließzeit','Fensterstatus','predicted_orders','open_hours','required_staff','staff_hours']])
            st.download_button('Prognose & Bedarf als CSV',display.to_csv(index=False).encode('utf-8-sig'),'prognose_bedarf.csv','text/csv')
    else: st.caption('Zeitraum wählen und Prognose berechnen.')
