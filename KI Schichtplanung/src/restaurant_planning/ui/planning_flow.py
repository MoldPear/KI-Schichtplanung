"""Explain authoritative demand windows without inventing quarter-hour forecasts."""
import pandas as pd
import altair as alt
import streamlit as st
from restaurant_planning.capacity import CapacityAssumptions, staff_required
from .theme import chart_style, number
from .planning_results import branch_name, shortage_windows, shortage_table
from .tables import show_table


def validate_demand_link(problem,result):
    """Verify existing forecast windows against this week's slots and coverage."""
    demand=problem.get('demand_frame')
    if demand is None or demand.empty: return False
    if demand.duplicated(['branch_id','timestamp']).any():
        raise ValueError('Die Prognose enthält mehrfach zugeordnete Zeitfenster.')
    timestamps=pd.to_datetime(demand.timestamp)
    if not ((timestamps>=problem['start'])&(timestamps<problem['end'])).all():
        raise ValueError('Prognose und Schichtplan gehören zu unterschiedlichen Planwochen.')
    keys={(r.branch_id,pd.Timestamp(r.timestamp)) for r in demand.itertuples()}
    if any((s.branch,pd.Timestamp(s.start).floor('4h')) not in keys for s in problem['slots']):
        raise ValueError('Für einen Teil des Personalbedarfs fehlen zugeordnete Prognosewerte.')
    for branch in {s.branch for s in problem['slots']}:
        for day in sorted(set(timestamps.dt.date)):
            linked_windows(problem,result,branch,day)
    return True


def source_label(problem):
    return {'random_forest':'Random Forest','historical_mean':'Durchschnittsprognose'}.get(
        problem.get('forecast_method'),'Prognosemethode nicht ausgewiesen')


def linked_windows(problem,result,branch,day):
    demand=problem.get('demand_frame')
    if demand is None or demand.empty:
        return pd.DataFrame()
    rows=[]
    coverage=result.get('coverage',[])
    assumptions=CapacityAssumptions(problem['policy']['orders_per_employee_hour'],problem['policy']['minimum_staff'])
    for r in demand.itertuples():
        start=pd.Timestamp(r.timestamp); end=start+pd.Timedelta(hours=4)
        if r.branch_id!=branch or start.date()!=day: continue
        required=staff_required(float(r.predicted_orders),float(r.open_hours),assumptions)
        if required!=r.required_staff:
            raise ValueError('Bedarfsdaten widersprechen der gespeicherten Kapazitätsannahme.')
        slots=[c for c in coverage if c['branch_id']==branch and start<=pd.Timestamp(c['start'])<end]
        expected={(s.start,s.end) for s in problem['slots'] if s.branch==branch and start<=s.start<end}
        actual={(pd.Timestamp(c['start']).to_pydatetime(),pd.Timestamp(c['end']).to_pydatetime()) for c in slots}
        if actual!=expected or len(actual)!=len(slots):
            raise ValueError('Keine vollständige, eindeutig zugeordnete Viertelstundenbesetzung für dieses Prognosefenster.')
        if any(c['required']!=required for c in slots):
            raise ValueError('Bedarfsfenster und Planbesetzung passen fachlich nicht zusammen.')
        rows.append({'Beginn':start,'Ende':end,'Prognose (Bestellungen / 4 h)':r.predicted_orders,
                     'Geöffnet (h)':r.open_hours,'Personalbedarf':required,
                     'Besetzung mindestens':min((c['assigned'] for c in slots),default=None),
                     'Besetzung höchstens':max((c['assigned'] for c in slots),default=None),
                     'Offene Personalstunden':sum(c['shortage']*c['slot_hours'] for c in slots)})
    return pd.DataFrame(rows)


def render_flow(problem,result,key):
    st.subheader('Bestellungen → Personalbedarf → Dienstplan → Abdeckung')
    a,b=st.columns(2)
    branches=sorted({s.branch for s in problem['slots']})
    names={branch:branch_name(branch) for branch in branches}
    branch=a.selectbox('Restaurant für den Planungsweg',branches,format_func=names.get,key=key+'_flow_branch')
    days=[(problem['start']+pd.Timedelta(days=i)).date() for i in range(7)]
    day=b.selectbox('Tag für den Planungsweg',days,format_func=lambda d:d.strftime('%d.%m.%Y'),key=key+'_flow_day')
    try: windows=linked_windows(problem,result,branch,day)
    except ValueError as error:
        st.error(str(error)); return
    quarters=pd.DataFrame([c for c in result.get('coverage',[]) if c['branch_id']==branch and pd.Timestamp(c['start']).date()==day])
    if windows.empty or quarters.empty:
        st.info('Keine vollständig zugeordneten Prognose- und Besetzungswerte für diese Auswahl.'); return
    title=source_label(problem)
    demand=sum(r['required']*r['slot_hours'] for r in quarters.to_dict('records'))
    covered=sum(min(r['required'],r['assigned'])*r['slot_hours'] for r in quarters.to_dict('records'))
    cols=st.columns(4)
    cols[0].metric(title,number(windows['Prognose (Bestellungen / 4 h)'].sum(),0,' Bestellungen'))
    cols[1].metric('Benötigte Personalstunden',number(demand,2,' h'))
    cols[2].metric('Gedeckter Bedarf',number(covered,2,' h'))
    cols[3].metric('Abdeckung',number(covered/demand*100 if demand else 100,2,' %'))
    st.caption(title+' → prognostizierte Bestellungen → berechneter Personalbedarf → Dienstplan mit CP-SAT und unterstützender Heuristik. Die Prognose liefert Bestellmengen; Personalbedarf und Abdeckung werden anschließend berechnet.')
    policy=problem['policy']
    st.caption(f"Bedarf = aufgerundete Bestellungen ÷ ({number(policy['orders_per_employee_hour'])} Bestellungen je Personalstunde × Öffnungsstunden), mindestens {policy['minimum_staff']} Personen bei Öffnung.")
    if result.get('reference_plan_used'):
        st.caption('Referenzplan: Die Bestellprognose wurde mit dem vorhandenen Modell rekonstruiert; der daraus berechnete Personalbedarf stimmt mit dem geprüften Plan überein.')
    windows=windows.copy()
    window_labels=['00–04','04–08','08–12','12–16','16–20','20–24']
    windows['Zeitfenster']=windows['Beginn'].map(lambda value:
        f"{pd.Timestamp(value).hour:02d}–{pd.Timestamp(value).hour+4:02d}")
    if windows['Zeitfenster'].duplicated().any():
        st.error('Mehrere Prognosewerte liegen im selben Vierstundenfenster. Die Darstellung wurde abgebrochen.')
        return
    forecast=alt.Chart(windows).mark_bar(color='#176B78',size=34).encode(
        x=alt.X('Zeitfenster:N',title='Zeitfenster',sort=window_labels,
                axis=alt.Axis(labelAngle=0, labelLimit=100)),
        y=alt.Y('Prognose (Bestellungen / 4 h):Q',title='Bestellungen / 4 h',scale=alt.Scale(zero=True)),
        tooltip=[alt.Tooltip('Zeitfenster:N',title='Zeitfenster'),
                 alt.Tooltip('Beginn:T',title='Beginn',format='%H:%M'),
                 alt.Tooltip('Ende:T',title='Ende',format='%H:%M'),
                 alt.Tooltip('Prognose (Bestellungen / 4 h):Q',format=',.2f')]).properties(height=150)
    quarters['Zeit']=pd.to_datetime(quarters['start'])
    lines=alt.Chart(quarters).transform_fold(['required','assigned'],as_=['Reihe','Personen']).mark_line(interpolate='step-after').encode(
        x=alt.X('Zeit:T',title='Uhrzeit',axis=alt.Axis(format='%H:%M')),
        y=alt.Y('Personen:Q',title='Personen',scale=alt.Scale(zero=True)),
        color=alt.Color('Reihe:N',scale=alt.Scale(domain=['required','assigned'],range=['#12304A','#00A6A6']),
                        legend=alt.Legend(labelExpr="datum.label === 'required' ? 'Personalbedarf' : 'Planbesetzung'")),
        strokeDash=alt.StrokeDash('Reihe:N',scale=alt.Scale(domain=['required','assigned'],range=[[1,0],[7,4]]),legend=None),
        size=alt.Size('Reihe:N',scale=alt.Scale(domain=['required','assigned'],range=[3,2]),legend=None))
    gaps=quarters[(quarters.shortage>0)|(quarters.role_shortage>0)|(quarters.minimum_shortage>0)]
    warning=alt.Chart(gaps).mark_rect(color='#CC7735',opacity=.2).encode(x='Zeit:T',x2='end:T')
    st.altair_chart(chart_style(alt.vconcat(forecast,(warning+lines).properties(height=220))),width='stretch')
    st.caption('Orange: offener Personalbedarf oder Pflichtrolle. Pausen zählen nicht als Besetzung. Die Heuristik erstellt und verbessert Startpläne; CP-SAT unterstützt die kombinatorische Suche unter den Personalregeln.')
    if problem.get('personnel_basis',{}).get('extrapolation'):
        st.warning('Simulation: Nachfrage außerhalb des unterstützten Modellhorizonts fortgeschrieben.')
    with st.expander('Zugeordnete Daten und Herkunft'):
        show_table(windows)
        if result.get('reference_plan_used'):
            st.caption('Die Prognose wurde mit dem vorhandenen Modell rekonstruiert; ihr Bedarf stimmt mit dem geprüften Referenzplan überein. Die ursprünglichen Bestellprognosen sind nicht separat archiviert. Ihre wertgenaue historische Identität ist daher nicht belegt.')
        st.caption('Prognosen liegen in Vierstundenfenstern vor. Der Dienstplan prüft die tatsächliche Besetzung je geöffneter Viertelstunde, ohne Bestellungen auf Viertelstunden zu interpolieren.')
