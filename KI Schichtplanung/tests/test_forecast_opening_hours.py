"""Opening boundaries, four-hour totals, and UI regressions; no solver calls."""
from datetime import datetime, timedelta

import joblib
import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from restaurant_planning.paths import ROOT, planning_database
from restaurant_planning.forecasting.data import load_data, scheduled_hours
from restaurant_planning.forecasting.model import forecast
from restaurant_planning.capacity import derive_staff, CapacityAssumptions
from restaurant_planning.optimization.scenarios import forecast_week
from restaurant_planning.optimization.problem import build_problem
from restaurant_planning.optimization.domain import load_policy
from restaurant_planning.ui.forecast_windows import (
    window_data, staffing_data, staffing_points, order_chart, staffing_chart, RESTAURANT_COLORS,
)

SCHEDULE = {'F01': (0,0), 'F02': (360,120), 'F03': (420,1380), 'F04': (420,60)}
HOURS = {'F01': [4,4,4,4,4,4], 'F02': [2,2,4,4,4,4],
         'F03': [0,1,4,4,4,3], 'F04': [1,1,4,4,4,4]}


@pytest.fixture(scope='module')
def inputs():
    data,schedule = load_data(planning_database())
    bundle = joblib.load(ROOT/'models/demand_production.joblib')
    assert schedule == SCHEDULE == bundle['schedule']
    return data,schedule,bundle


@pytest.fixture(scope='module')
def week():
    frame,schedule,_ = forecast_week(datetime(2026,11,23))
    return derive_staff(frame,CapacityAssumptions(6,2)),schedule


@pytest.mark.parametrize('branch',SCHEDULE)
def test_actual_schedule_and_historical_open_hours(inputs,branch):
    data,schedule,_ = inputs
    rows = data[data.branch_id == branch]
    assert rows.open_hours.tolist() == [HOURS[branch][t.hour//4] for t in rows.timestamp]
    assert rows.loc[rows.open_hours == 0,'orders'].eq(0).all()
    for day in ['2026-11-22','2026-11-23','2026-11-30','2026-12-01']:
        assert [scheduled_hours(pd.Timestamp(day)+pd.Timedelta(hours=h),branch,schedule)
                for h in range(0,24,4)] == HOURS[branch]


@pytest.mark.parametrize('method',['random_forest','historical_mean','seasonal_naive'])
def test_all_forecast_methods_zero_closed_and_preserve_partial_windows(inputs,method):
    data,schedule,bundle = inputs
    frame = forecast(bundle['model'],data,schedule,bundle['forecast_origin'],8,method)
    assert len(frame) == 8*6*4
    assert frame.loc[frame.open_hours == 0,'predicted_orders'].eq(0).all()
    assert frame.loc[(frame.open_hours > 0)&(frame.open_hours < 4),'predicted_orders'].gt(0).all()
    assert frame['feature__scheduled_open_hours'].equals(frame.open_hours)
    assert frame.loc[frame.branch_id == 'F01','open_hours'].eq(4).all()


def test_random_forest_output_is_window_total_not_scaled_twice(inputs):
    class ConstantModel:
        def predict(self,features):
            return np.full(len(features),137.5)
    data,schedule,bundle = inputs
    frame = forecast(ConstantModel(),data,schedule,bundle['forecast_origin'],1)
    assert frame.loc[frame.open_hours > 0,'predicted_orders'].eq(137.5).all()
    assert frame.loc[frame.open_hours == 0,'predicted_orders'].eq(0).all()


@pytest.mark.parametrize('branch,quarter_count', [('F01',672),('F02',560),('F03',448),('F04',504)])
def test_weekly_personnel_grid_contains_only_open_quarters(week,branch,quarter_count):
    frame,schedule = week
    start = datetime(2026,11,23)
    policy = load_policy()
    problem = build_problem(frame,schedule,{},policy,start,start+timedelta(days=7),
                            datetime(2026,11,18,12),_build_candidates=False)
    slots = [s for s in problem['slots'] if s.branch == branch]
    assert len(slots) == quarter_count
    for slot in slots:
        minute = slot.start.hour*60+slot.start.minute
        # Explicit independent boundaries, including exact closing instants.
        expected = {'F01': True, 'F02': minute < 120 or minute >= 360,
                    'F03': 420 <= minute < 1380, 'F04': minute < 60 or minute >= 420}[branch]
        assert expected
        row = frame[(frame.branch_id == branch)&(frame.timestamp == pd.Timestamp(slot.start).floor('4h'))].iloc[0]
        assert slot.demand == row.required_staff
    assert sum(s.demand*.25 for s in slots) == pytest.approx(frame.loc[frame.branch_id == branch,'staff_hours'].sum())


@pytest.mark.parametrize('branch,hour,opened,closed',[
    ('F01',0,'00:00–04:00','keine'),
    ('F02',0,'00:00–02:00','02:00–04:00'),
    ('F02',4,'06:00–08:00','04:00–06:00'),
    ('F03',0,'geschlossen','00:00–04:00'),
    ('F03',4,'07:00–08:00','04:00–07:00'),
    ('F03',20,'20:00–23:00','23:00–24:00'),
    ('F04',0,'00:00–01:00','01:00–04:00'),
    ('F04',4,'07:00–08:00','04:00–07:00'),
])
def test_display_open_and_closed_parts_at_midnight(week,branch,hour,opened,closed):
    frame,schedule = week
    sample = frame[(frame.branch_id == branch)&(frame.timestamp == pd.Timestamp('2026-11-23')+pd.Timedelta(hours=hour))]
    display = window_data(sample,schedule)
    assert len(display) == 1
    assert display.iloc[0]['Öffnung'] == opened
    assert display.iloc[0]['Schließzeit'] == closed
    assert display.predicted_orders.iloc[0] == sample.predicted_orders.iloc[0]


def test_staffing_chart_has_zero_closed_and_conserves_personnel_hours(week):
    frame,schedule = week
    data = staffing_data(frame,schedule)
    assert data.loc[data.Status == 'Geschlossen','Personen'].eq(0).all()
    assert data.loc[data.Status == 'Geöffnet','Personen'].ge(2).all()
    assert ((data.Ende-data.Beginn).dt.total_seconds()/3600*data.Personen).sum() == pytest.approx(frame.staff_hours.sum())
    # This is segmented staffing, never an hourly/quarter-hour order series.
    assert 'predicted_orders' not in data


def test_shared_line_charts_preserve_totals_colors_and_day_axes(week):
    frame,schedule = week
    before = frame.copy(deep=True)
    for chart in [order_chart(frame,schedule),staffing_chart(frame,schedule)]:
        spec = chart.to_dict()
        assert spec['mark']['type'] == 'line'
        assert 'facet' not in spec and 'layer' not in spec
        assert spec['encoding']['color']['field'] == 'Restaurant'
        assert spec['encoding']['color']['scale']['domain'] == [
            'Restaurant Nord','Restaurant Ost','Restaurant Mitte','Restaurant Süd']
        assert spec['encoding']['color']['scale']['range'] == list(RESTAURANT_COLORS.values())
        assert spec['encoding']['color']['legend']['orient'] == 'bottom'
        axis=spec['encoding']['x']['axis']
        assert axis['format'] == '%d.%m.'
        assert all(pd.Timestamp(t).hour == 0 for t in axis['values'])
    spec = order_chart(frame,schedule).to_dict()
    assert spec['encoding']['x']['type'] == 'temporal'
    assert spec['mark']['interpolate'] == 'linear'
    assert {t['field'] for t in spec['encoding']['tooltip']} >= {'timestamp','window_end','open_hours'}
    values = next(iter(spec['datasets'].values()))
    assert len(values) == len(frame)
    assert sum(r['predicted_orders'] for r in values) == pytest.approx(frame.predicted_orders.sum())
    pd.testing.assert_frame_equal(frame,before)


@pytest.mark.parametrize('branch',SCHEDULE)
def test_single_restaurant_keeps_its_color_and_original_four_hour_values(week,branch):
    frame,schedule = week
    subset=frame[frame.branch_id == branch]
    for chart in [order_chart(subset,schedule),staffing_chart(subset,schedule)]:
        spec=chart.to_dict()
        assert spec['encoding']['color']['scale']['range'] == [RESTAURANT_COLORS[branch]]
        assert 'facet' not in spec
    points=next(iter(order_chart(subset,schedule).to_dict()['datasets'].values()))
    assert len(points) == 7*6
    assert [r['predicted_orders'] for r in points] == subset.sort_values('timestamp').predicted_orders.tolist()


def test_staff_steps_change_exactly_at_midnight_opening_and_closing(week):
    frame,schedule=week
    spec=staffing_chart(frame,schedule).to_dict()
    assert spec['mark']['interpolate'] == 'step-after'
    assert spec['encoding']['y']['title'] == 'Benötigte Mitarbeitende'
    points=staffing_points(frame,schedule)
    total=0
    for _,group in points.groupby('Verlauf'):
        group=group.sort_values('Beginn')
        for left,right in zip(group.to_dict('records'),group.iloc[1:].to_dict('records')):
            assert right['Beginn'] == left['Ende']
            total += (right['Beginn']-left['Beginn']).total_seconds()/3600*left['Personen']
    assert total == pytest.approx(frame.staff_hours.sum())
    for branch in SCHEDULE:
        group=points[(points.branch_id==branch)&~points.Endpunkt]
        for minute in range(24*60):
            t=pd.Timestamp('2026-11-23')+pd.Timedelta(minutes=minute)
            actual=group[(group.Beginn<=t)&(t<group.Ende)]
            assert len(actual)==1
            opened={'F01':True,'F02':minute<120 or minute>=360,
                    'F03':420<=minute<1380,'F04':minute<60 or minute>=420}[branch]
            if not opened:
                assert actual.iloc[0].Personen==0
            else:
                window=frame[(frame.branch_id==branch)&(frame.timestamp==t.floor('4h'))].iloc[0]
                assert actual.iloc[0].Personen==window.required_staff


def test_missing_staffing_windows_are_not_bridged(week):
    frame,schedule=week
    sample=frame[(frame.branch_id=='F01')&(frame.timestamp.dt.date==datetime(2026,11,23).date())]
    sample=sample[sample.timestamp.dt.hour!=8]
    points=staffing_points(sample,schedule)
    assert points.Verlauf.nunique() == 2
    assert not ((points.Beginn<pd.Timestamp('2026-11-23 12:00')) &
                (points.Ende>pd.Timestamp('2026-11-23 08:00')) & ~points.Endpunkt).any()


def test_schedule_mismatch_is_not_silently_displayed(week):
    frame,schedule = week
    changed = frame.copy()
    changed.loc[changed.index[0],'open_hours'] = 3.5
    with pytest.raises(ValueError,match='Öffnungszeiten'):
        window_data(changed,schedule)


def test_demo199_keeps_its_verified_forecast_and_coverage(week):
    from restaurant_planning.ui.saved_demo import load_saved_demo
    _,problem,result,_ = load_saved_demo(build_candidates=False)
    assert result['metrics']['required_staff_hours'] == 4214
    assert result['metrics']['coverage_ratio'] == 1
    expected=week[0].sort_values(['branch_id','timestamp'])
    actual=problem['demand_frame'].sort_values(['branch_id','timestamp'])
    np.testing.assert_array_equal(actual.predicted_orders,expected.predicted_orders)
    np.testing.assert_array_equal(actual.required_staff,expected.required_staff)


@pytest.mark.parametrize('selected',['Alle','F01','F02','F03','F04'])
def test_streamlit_forecast_renders_opening_information_and_two_separate_charts(week,monkeypatch,selected):
    from restaurant_planning.ui import forecast_current,forecast_windows
    captured=[]
    original=forecast_windows.st.altair_chart
    def capture(chart,**kwargs):
        captured.append(chart.to_dict())
        return original(chart,**kwargs)
    monkeypatch.setattr(forecast_windows.st,'altair_chart',capture)
    monkeypatch.setattr(forecast_current,'period_forecast',lambda *_: week[0].copy())
    app = AppTest.from_string(f'from restaurant_planning.ui.forecast_current import render\nrender({selected!r})',default_timeout=60).run()
    next(b for b in app.button if 'berechnen' in b.label).click().run()
    assert not app.exception and not app.error
    assert len(captured) == 2
    assert any('Öffnungszeiten:' in c.value for c in app.caption)
    assert any('Gesamtmenge' in c.value for c in app.caption)
    assert any('Stufen wechseln' in c.value for c in app.caption)
    for spec in captured:
        assert spec['mark']['type'] == 'line'
        assert 'facet' not in spec


def test_expert_comparisons_and_full_history_render_as_shared_lines(monkeypatch):
    from restaurant_planning.ui import forecast_windows
    captured=[]
    original=forecast_windows.st.altair_chart
    def capture(chart,**kwargs):
        captured.append(chart.to_dict())
        return original(chart,**kwargs)
    monkeypatch.setattr(forecast_windows.st,'altair_chart',capture)
    app=AppTest.from_string('from restaurant_planning.ui.forecast import render_forecast_experts\nrender_forecast_experts("Alle")',default_timeout=90).run()
    assert not app.exception and not app.error
    # The expert view also contains separate error/feature-importance bars.
    forecasts=[spec for spec in captured if spec.get('encoding',{}).get('color',{}).get('field')=='Restaurant']
    assert len(forecasts) == 4
    assert all(spec['mark']['type']=='line' and 'facet' not in spec for spec in forecasts)
