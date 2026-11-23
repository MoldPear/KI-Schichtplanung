import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from restaurant_planning.analysis.capacity_sensitivity import decompose,RATES
from restaurant_planning.capacity import staff_required,CapacityAssumptions
from restaurant_planning.pipeline import ROOT


def test_decomposition_matches_production_for_all_rates():
    q=np.arange(0,301,dtype=float)
    h=np.resize(np.array([1.,2.,3.,4.]),len(q))
    q=np.concatenate([q,[0.]]); h=np.concatenate([h,[0.]])
    for rate in RATES:
        for minimum in [0,1,2,3]:
            data=decompose(q,h,rate,minimum)
            expected=[staff_required(x,y,CapacityAssumptions(float(rate),minimum)) for x,y in zip(q,h)]
            np.testing.assert_array_equal(data.staff,expected)
            np.testing.assert_allclose(data.staff_hours,data.volume_hours+data.rounding_hours+data.minimum_increment_hours,rtol=1e-12,atol=1e-10)
            assert (data[['rounding_hours','minimum_increment_hours']]>=0).all().all()


def test_minimum_rounding_interaction_and_partial_opening():
    data=decompose([41.,0.],[4.,0.],6,2)
    assert data.staff.iloc[0]==2
    assert data.at_minimum.iloc[0] and not data.floor_adds_after_rounding.iloc[0]
    assert data.rounding_hours.iloc[0]>0 and data.minimum_increment_hours.iloc[0]==0
    assert data.staff_hours.iloc[1]==0
    correct=decompose([12.],[1.],6,2)
    wrong=decompose([12.],[4.],6,2)
    assert correct.staff_hours.iloc[0]==2 and wrong.staff_hours.iloc[0]==8
    assert correct.volume_hours.iloc[0]==wrong.volume_hours.iloc[0]==2


@pytest.mark.parametrize('q,h,rate,minimum',[
    ([1],[0],6,2),([-1],[4],6,2),([1],[5],6,2),([np.nan],[4],6,2),
    ([1],[4],0,2),([1],[4],6,-1),([1],[4],6,True),([1],[4],True,2)])
def test_invalid_scenarios_rejected(q,h,rate,minimum):
    with pytest.raises(ValueError): decompose(q,h,rate,minimum)


def test_all_scenarios_use_same_historical_windows_and_orders():
    root=ROOT/'reports/capacity_sensitivity'
    data=pd.read_csv(root/'window_scenarios.csv')
    assert len(data)==8760*6 and set(data.rate)==set(RATES)
    assert not data.duplicated(['branch_id','timestamp','rate']).any()
    keys=['branch_id','timestamp']
    for column in ['orders','open_hours','open_net_estimated_hours']:
        assert data.groupby(keys)[column].nunique().eq(1).all()
    assert data.groupby('rate').complete_week.sum().eq(8568).all()
    monthly=pd.read_csv(root/'monthly_comparison.csv')
    assert len(monthly)==12*4*6
    profile=pd.read_csv(root/'weekday_hour_comparison.csv')
    assert len(profile)==4*7*6*6


def test_scenario_hours_monotone_and_additive():
    root=ROOT/'reports/capacity_sensitivity'
    annual=pd.read_csv(root/'annual_comparison.csv')
    for _,group in annual.sort_values('rate').groupby('branch_id'):
        assert (np.diff(group.scenario_hours)<=0).all()
        assert group.historical_open_net_hours.nunique()==1
    np.testing.assert_allclose(annual.scenario_hours,annual.volume_hours+annual.rounding_hours+annual.minimum_increment_hours)
    floor=pd.read_csv(root/'minimum_staff_sensitivity.csv')
    for _,group in floor.sort_values('minimum').groupby(['branch_id','rate']):
        assert (np.diff(group.weekly_hours)>=0).all()
    correct=annual.set_index(['branch_id','rate']).scenario_hours
    floor2=floor[floor.minimum==2].set_index(['branch_id','rate']).staff_hours
    np.testing.assert_allclose(correct.sort_index(),floor2.sort_index())


def test_no_branch_specific_fit_selection_or_production_changes(future_week,reference_staffing):
    root=ROOT/'reports/capacity_sensitivity'
    summary=json.loads((root/'summary.json').read_text(encoding='utf-8'))
    assert summary['base_recommendation']=={b:6 for b in ['F01','F02','F03','F04']}
    assert not summary['models_retrained'] and not summary['cp_sat_executed']
    assert summary['unchanged']
    for path,digest in summary['protected_sha256'].items():
        if '/src/' in Path(path).as_posix() or Path(path).name=='planning.json': continue
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==digest
    future=pd.read_csv(root/'future_week_comparison.csv')
    assert future.groupby('branch_id').forecast_orders.nunique().eq(1).all()
    # 2246h was the old demand snapshot. Verify every new scenario against
    # the upstream forecast instead of replacing it with another fixed total.
    for rate in RATES:
        expected=reference_staffing(future_week,rate).groupby('branch_id').agg(
            orders=('predicted_orders','sum'),hours=('expected_staff_hours','sum'))
        actual=future[future.rate==rate].set_index('branch_id').sort_index()
        assert actual.index.is_unique and set(actual.index)==set(expected.index)
        np.testing.assert_allclose(actual.forecast_orders,expected.orders,rtol=1e-12)
        np.testing.assert_allclose(actual.scenario_hours,expected.hours,rtol=1e-12)
        np.testing.assert_allclose(actual.volume_hours,expected.orders/rate,rtol=1e-12)
        np.testing.assert_allclose(actual.scenario_hours,
            actual.volume_hours+actual.rounding_hours+actual.minimum_increment_hours,rtol=1e-12)
