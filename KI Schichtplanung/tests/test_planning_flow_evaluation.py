"""Time-resolution, provenance and readable evaluation contracts; no solver."""
from copy import deepcopy
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from restaurant_planning.paths import ROOT
from restaurant_planning.ui.reference_planning import load_reference
from restaurant_planning.ui.planning_flow import linked_windows
from restaurant_planning.capacity import staff_required,CapacityAssumptions


@pytest.mark.parametrize('scenario',['original173','c10_173'])
def test_four_hour_forecasts_keep_exact_quarter_coverage(scenario):
    _,p,r,_=load_reference(scenario)
    before=deepcopy(r)
    assumption=CapacityAssumptions(p['policy']['orders_per_employee_hour'],p['policy']['minimum_staff'])
    for branch in ['F01','F02','F03','F04']:
        day=p['start'].date()
        view=linked_windows(p,r,branch,day)
        assert len(view)==6
        source=p['demand_frame']; source=source[(source.branch_id==branch)&(source.timestamp.dt.date==day)]
        assert view['Prognose (Bestellungen / 4 h)'].tolist()==source.predicted_orders.tolist()
        for row in view.to_dict('records'):
            assert row['Personalbedarf']==staff_required(row['Prognose (Bestellungen / 4 h)'],row['Geöffnet (h)'],assumption)
        quarters=[c for c in r['coverage'] if c['branch_id']==branch and pd.Timestamp(c['start']).date()==day]
        assert view['Offene Personalstunden'].sum()==pytest.approx(sum(c['shortage']*c['slot_hours'] for c in quarters))
    assert r==before
    p.pop('demand_frame')
    assert linked_windows(p,r,'F01',p['start'].date()).empty


def test_incompatible_demand_is_not_silently_joined():
    _,p,r,_=load_reference('original173')
    p['demand_frame']=p['demand_frame'].copy()
    p['demand_frame']['required_staff']+=1
    with pytest.raises(ValueError,match='widersprechen'):
        linked_windows(p,r,'F01',p['start'].date())


def test_missing_quarters_are_not_reported_as_zero_gaps():
    _,p,r,_=load_reference('original173')
    r['coverage']=r['coverage'][1:]
    with pytest.raises(ValueError,match='Viertelstundenbesetzung'):
        linked_windows(p,r,'F01',p['start'].date())


def test_forecast_chart_uses_one_categorical_bar_per_available_window(monkeypatch):
    from restaurant_planning.ui import planning_flow
    _,problem,result,_=load_reference('original173')
    captured=[]
    original=planning_flow.st.altair_chart
    def capture(graphic,**kwargs):
        captured.append(graphic.to_dict())
        return original(graphic,**kwargs)
    monkeypatch.setattr(planning_flow.st,'altair_chart',capture)
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.planning_flow import render_flow
p,r=st.session_state['fixture']
render_flow(p,r,'chart_test')
''')
    app.session_state['fixture']=(problem,result)
    app.run()
    assert not app.exception
    for branch in ['F01','F02','F03','F04']:
        app.selectbox[0].select(branch).run()
        assert not app.exception and captured
        spec=captured[-1]
        forecast=spec['vconcat'][0]
        assert forecast['encoding']['x']['field']=='Zeitfenster'
        assert forecast['encoding']['x']['type']=='nominal'
        assert forecast['encoding']['x']['sort']==['00–04','04–08','08–12','12–16','16–20','20–24']
        values=spec['datasets'][forecast['data']['name']]
        assert len(values)==6
        assert [row['Zeitfenster'] for row in values]==['00–04','04–08','08–12','12–16','16–20','20–24']
        staffing=spec['vconcat'][1]
        assert any(layer['encoding']['x']['type']=='temporal' for layer in staffing['layer'])


def test_opening_hours_match_synthetic_history_and_zero_closed_demand():
    from restaurant_planning.paths import planning_database
    from restaurant_planning.forecasting.data import load_data,scheduled_hours
    data,schedule=load_data(planning_database())
    assert schedule=={'F01':(0,0),'F02':(360,120),'F03':(420,1380),'F04':(420,60)}
    for row in data.itertuples():
        assert scheduled_hours(row.timestamp,row.branch_id,schedule)==row.open_hours
    assumptions=CapacityAssumptions(6,2)
    demand=data.rename(columns={'orders':'predicted_orders'})
    derived=__import__('restaurant_planning.capacity',fromlist=['derive_staff']).derive_staff(demand,assumptions)
    assert derived.loc[derived.open_hours==0,'required_staff'].eq(0).all()
    assert derived.loc[derived.open_hours>0,'required_staff'].ge(2).all()
    from restaurant_planning.optimization.problem import is_open
    assert not is_open(pd.Timestamp('2026-11-30 01:00').to_pydatetime(),'F04',schedule)
    assert not is_open(pd.Timestamp('2026-11-30 06:59').to_pydatetime(),'F04',schedule)
    assert is_open(pd.Timestamp('2026-11-30 00:59').to_pydatetime(),'F04',schedule)
    assert is_open(pd.Timestamp('2026-11-30 07:00').to_pydatetime(),'F04',schedule)
    assert is_open(pd.Timestamp('2026-11-30 01:59').to_pydatetime(),'F02',schedule)
    assert not is_open(pd.Timestamp('2026-11-30 02:00').to_pydatetime(),'F02',schedule)
    _,problem,_,_=load_reference('original173')
    for slot in problem['slots']:
        assert is_open(slot.start,slot.branch,schedule)
    south_times={slot.start.hour for slot in problem['slots'] if slot.branch=='F04'}
    assert not (south_times & set(range(1,7)))


def test_evaluation_chart_sources_axes_and_unavailable_scenarios(monkeypatch):
    from restaurant_planning.ui import evaluation_summary as evaluation
    from restaurant_planning.ui import theme
    captured=[]
    original=theme.st.altair_chart
    def capture(graphic,**kwargs):
        captured.append(graphic.to_dict()); return original(graphic,**kwargs)
    monkeypatch.setattr(theme.st,'altair_chart',capture)
    app=AppTest.from_string('from restaurant_planning.ui.evaluation_summary import render\nrender("F01")',default_timeout=60).run()
    assert not app.exception and not app.error
    assert 2<=len(captured)<=4
    first=captured[0]['layer'][0]
    assert first['mark']['type']=='bar' and first['encoding']['x']['scale']['zero']
    saved=pd.read_csv(ROOT/'reports/phase2/metrics.csv')
    expected=saved[(saved.branch_id=='F01')&(saved.split=='test')&saved.model.isin(['random_forest','historical_mean'])]
    table=next(t.value for t in app.dataframe if 'Verfahren' in t.value.columns)
    assert table.mae.tolist()==expected.mae.tolist()
    assert any('kein geprüfter Referenzplan' in c.value for c in app.caption)
    for chart in captured[1:]:
        chart=chart['layer'][0]
        assert chart['encoding']['x']['scale']['domain']==[0,1]
        assert chart['encoding']['x']['axis']['format']=='.0%'
    assert any('Historischer Oktober-Test' in c.value for c in app.caption)
    records,_=evaluation.reference_rows()
    altered=[dict(r) for r in records[:2]]
    altered[1]['_comparison']=('different week','different demand','different policy')
    monkeypatch.setattr(evaluation,'reference_rows',lambda:(altered,[]))
    captured.clear()
    app.run()
    assert not app.exception and len(captured)==2
    monkeypatch.setattr(evaluation,'reference_rows',lambda:([],['Keine kompatiblen Referenzdaten.']))
    app.run()
    assert not app.exception and any('Keine kompatiblen' in c.value for c in app.caption)
