from ui_navigation import visit
"""Phase 2: echte Daten, gezielte Informationslecks, Modell- und UI-Verträge."""
import json
from datetime import date
import joblib
import numpy as np
import pandas as pd
import pytest
from restaurant_planning.pipeline import ROOT
from restaurant_planning.paths import planning_database
from restaurant_planning.forecasting.data import load_data,validate_data,scheduled_hours,fingerprint
from restaurant_planning.forecasting.model import training_matrix,forecast
from restaurant_planning.forecasting.training import split_data,metrics
from restaurant_planning.capacity import CapacityAssumptions,staff_required,derive_staff,compare_plan


@pytest.fixture(scope='module')
def demand():
    return load_data(planning_database().resolve())


@pytest.fixture(scope='module')
def bundle():
    return joblib.load(ROOT/'models/demand_evaluation.joblib')


def test_preparation_and_schedule(demand):
    data,schedule=demand
    assert len(data)==8760 and set(data.branch_id)=={'F01','F02','F03','F04'}
    assert all(r.open_hours==scheduled_hours(r.timestamp,r.branch_id,schedule) for r in data.itertuples())


@pytest.mark.parametrize('mutation',['missing','negative','fraction','infinite','duplicate','gap','closed','origin','duration','raster'])
def test_invalid_demand_rejected(demand,mutation):
    data=demand[0].copy()
    if mutation=='missing': data.loc[0,'orders']=np.nan
    if mutation=='negative': data.loc[0,'orders']=-1
    if mutation=='fraction': data['orders']=data.orders.astype(float); data.loc[0,'orders']=1.2
    if mutation=='infinite': data['orders']=data.orders.astype(float); data.loc[0,'orders']=np.inf
    if mutation=='duplicate': data=pd.concat([data,data.iloc[:1]])
    if mutation=='gap': data=data.iloc[1:]
    if mutation=='closed': data.loc[0,'open_hours']=0; data.loc[0,'orders']=1
    if mutation=='origin': data.loc[0,'data_origin']='actual'
    if mutation=='duration': data.loc[0,'available_at']+=pd.Timedelta(hours=1)
    if mutation=='raster': data.loc[0,'timestamp']+=pd.Timedelta(minutes=1); data.loc[0,'available_at']+=pd.Timedelta(minutes=1)
    with pytest.raises(ValueError): validate_data(data)


def test_temporal_split(demand):
    parts=split_data(demand[0])
    assert {k:len(v) for k,v in parts.items()}=={'train':7296,'validation':720,'test':744}
    assert parts['train'].timestamp.max()<parts['validation'].timestamp.min()<parts['test'].timestamp.min()
    assert parts['train'].timestamp.min()==pd.Timestamp('2025-11-01')
    assert parts['train'].timestamp.max()==pd.Timestamp('2026-08-31 20:00')
    x,y,dates=training_matrix(parts['train'],demand[1])
    assert len(x)==len(y)==7296-28*24
    assert dates.min()==pd.Timestamp('2025-11-29') and dates.max()<pd.Timestamp('2026-09-01')
    assert np.isfinite(x.to_numpy()).all()


def test_training_features_do_not_see_same_target(demand):
    data,schedule=demand
    train=split_data(data)['train']
    changed=train.copy()
    target=pd.Timestamp('2026-05-01')
    changed.loc[changed.timestamp>=target,'orders']=999999
    x,_,dates=training_matrix(train,schedule)
    altered,_,dates2=training_matrix(changed,schedule)
    pd.testing.assert_frame_equal(x[dates<=target],altered[dates2<=target])


@pytest.mark.parametrize('method',['random_forest','historical_mean','seasonal_naive'])
def test_horizon_target_values_cannot_leak(demand,bundle,method):
    data,schedule=demand
    changed=data.copy()
    changed.loc[changed.timestamp>='2026-09-01','orders']=999999
    a=forecast(bundle['model'],data,schedule,'2026-09-01',31,method)
    b=forecast(bundle['model'],changed,schedule,'2026-09-01',31,method)
    pd.testing.assert_frame_equal(a,b)
    assert len(a)==31*24 and np.isfinite(a.predicted_orders).all() and (a.predicted_orders>=0).all()
    assert (a.loc[a.open_hours==0,'predicted_orders']==0).all()


def test_recursive_lag_uses_forecast(demand,bundle):
    frame=forecast(bundle['model'],demand[0],demand[1],'2026-09-01',15)
    later=frame[(frame.branch_id=='F01')&(frame.timestamp=='2026-09-08')].iloc[0]
    first=frame[(frame.branch_id=='F01')&(frame.timestamp=='2026-09-01')].iloc[0]
    assert later['feature__lag_7d']==first.predicted_orders
    assert later.predicted_lag_count==1
    assert frame[frame.horizon_day==15].predicted_lag_count.eq(2).all()


@pytest.mark.parametrize('days',[0,-1,32,True,1.5])
def test_horizon_guard(demand,bundle,days):
    with pytest.raises(ValueError,match='horizont'): forecast(bundle['model'],*demand,'2026-11-01',days)


def test_history_must_be_known_and_complete(demand,bundle):
    data,schedule=demand
    data=data.copy()
    data.loc[data.timestamp=='2026-10-25','available_at']=pd.Timestamp('2026-11-02')
    with pytest.raises(ValueError,match='28'): forecast(bundle['model'],data,schedule,'2026-11-01',7)


def test_seasonal_naive_repeats_week(demand,bundle):
    frame=forecast(bundle['model'],*demand,'2026-09-01',14,'seasonal_naive')
    np.testing.assert_array_equal(frame.predicted_orders[:168],frame.predicted_orders[168:])


@pytest.mark.parametrize('rate,minimum',[(0,2),(-1,2),(float('inf'),2),(float('nan'),2),(20,-1),(20,1.5),(20,True)])
def test_bad_capacity(rate,minimum):
    with pytest.raises(ValueError): CapacityAssumptions(rate,minimum)


@pytest.mark.parametrize('orders,hours,expected',[(0,0,0),(0,4,2),(160,4,2),(160.01,4,3),(200,2,5),(81,4,2)])
def test_capacity_rounding_and_minimum(orders,hours,expected):
    # Retain the explicit phase-2 legacy scenario; phase 3.2 default is tested separately.
    assert staff_required(orders,hours,CapacityAssumptions(20,2))==expected


@pytest.mark.parametrize('orders,hours',[(1,0),(-1,4),(1,5),(np.inf,4),(1,np.nan)])
def test_bad_capacity_input(orders,hours):
    with pytest.raises(ValueError): staff_required(orders,hours,CapacityAssumptions())


def test_plan_reference_uses_overlap_and_marks_uncertainty():
    forecast_frame=pd.DataFrame(dict(timestamp=pd.to_datetime(['2026-01-02 00:00','2026-01-02 04:00']),branch_id=['F01','F01'],predicted_orders=[80,0],open_hours=[4,4]))
    shifts=pd.DataFrame([dict(branch_id='F01',start_local='2026-01-01T22:00:00',end_local='2026-01-02T02:00:00',time_status='valid')])
    derived=derive_staff(forecast_frame,CapacityAssumptions())
    result=compare_plan(derived,shifts)
    assert list(result.historical_plan_staff_hours)==[2,0]
    assert list(result.historical_plan_equivalent_4h)==[.5,0]
    shifts['time_status']='ambiguous'
    assert np.isnan(compare_plan(derived,shifts).iloc[0].historical_plan_staff_hours)


def test_known_metrics():
    frame=pd.DataFrame(dict(branch_id=['F01','F01'],orders=[0,4],predicted_orders=[0,0]))
    row=metrics(frame,'test','test')[0]
    assert row['mae']==2 and row['rmse']==np.sqrt(8)


def test_saved_model_and_metadata(demand):
    saved=joblib.load(ROOT/'models/demand_production.joblib')
    meta=json.loads((ROOT/'reports/phase2/metadata.json').read_text())
    assert saved['data_fingerprint']==fingerprint(*demand)==meta['data_fingerprint']
    assert meta['training_target_max']=='2026-08-31 20:00:00'
    assert meta['max_horizon_days']==31 and saved['model'].random_state==42
    frame=forecast(saved['model'],saved['history'],saved['schedule'],saved['forecast_origin'],1)
    assert len(frame)==24
    assert frame.loc[frame.open_hours==0,'predicted_orders'].eq(0).all()


def test_optional_local_forecast_export():
    path=ROOT/'reports/phase2/future_forecast_default_capacity.csv'
    if not path.is_file():
        pytest.skip('Optionaler lokaler Trainingsexport ist nicht Teil der kuratierten Demo-Dateien')
    saved=joblib.load(ROOT/'models/demand_production.joblib')
    frame=forecast(saved['model'],saved['history'],saved['schedule'],saved['forecast_origin'],1)
    exported=pd.read_csv(path)
    np.testing.assert_allclose(frame.predicted_orders,exported.predicted_orders[:24],rtol=1e-12)


def test_new_ui_capacity_and_future_dates():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
    visit(app, 'Nachfrageprognose')
    assert not app.exception and not app.error
    mode=next(x for x in app.radio if x.label=='Prognosezeitraum')
    assert mode.options==['Planwoche','Eigener Zeitraum']
    assert not app.number_input
    mode.set_value('Eigener Zeitraum').run()
    assert len(app.date_input)==2
    next(x for x in app.date_input if x.label=='Erster Prognosetag').set_value(date(2026,12,2))
    next(x for x in app.date_input if x.label=='Letzter Prognosetag').set_value(date(2026,12,4))
    next(x for x in app.button if x.label=='Prognose berechnen').click().run()
    assert not app.exception and not app.error
    assert any('Simulation / Extrapolation' in item.value for item in app.warning)
    next(x for x in app.date_input if x.label=='Erster Prognosetag').set_value(date(2026,11,10))
    next(x for x in app.date_input if x.label=='Letzter Prognosetag').set_value(date(2026,11,1))
    next(x for x in app.button if x.label=='Prognose berechnen').click().run()
    assert not app.exception and app.error
