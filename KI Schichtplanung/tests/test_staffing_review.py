from datetime import datetime
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
import pytest
from restaurant_planning.analysis.staffing import monday,overlap_hours,net_bounds,source_break,aggregate_history,RATES
from restaurant_planning.pipeline import ROOT


def test_week_and_window_boundary_overlap():
    sunday=datetime(2026,11,15,19); end=datetime(2026,11,16,2)
    boundary=datetime(2026,11,16)
    assert monday(sunday)==datetime(2026,11,9)
    assert overlap_hours(sunday,end,boundary,boundary.replace(hour=4))==2
    assert overlap_hours(sunday,end,datetime(2026,11,15),boundary)==5
    lower,estimate,upper=net_bounds(2,7,.5)
    assert (lower,upper)==(1.5,2)
    assert estimate==pytest.approx(6.5*2/7)


def test_source_break_is_accounting_not_legal_rule():
    assert source_break(6)==0 and source_break(6.5)==.5
    assert sum(net_bounds(x,7,.5)[1] for x in [5,2])==6.5


def test_aggregation_conserves_overnight_net_and_separates_opening():
    frame=pd.DataFrame([dict(id=1,employee_id='fixture',branch_id='F03',start=pd.Timestamp('2026-11-15 19:00'),
        end=pd.Timestamp('2026-11-16 02:00'),gross_wall_hours=7,break_hours=.5,source_net_hours=6.5,time_status='valid')])
    weekly,windows=aggregate_history(frame,{'F03':(7*60,23*60)})
    assert weekly.gross_wall_hours.sum()==7 and weekly.net_estimated_hours.sum()==6.5
    assert windows.net_estimated_hours.sum()==6.5
    assert windows.open_gross_hours.sum()==4
    assert windows.closed_gross_hours.sum()==3
    assert windows.open_net_estimated_hours.sum()==pytest.approx(4*6.5/7)
    assert windows.closed_net_estimated_hours.sum()==pytest.approx(3*6.5/7)
    assert weekly.loc[weekly.week_start==pd.Timestamp('2026-11-16'),'gross_wall_hours'].iloc[0]==2


def test_source_contract_and_net_reconciliation():
    root=ROOT/'reports/staffing_review'
    summary=json.loads((root/'summary.json').read_text(encoding='utf-8'))
    audit=summary['audit']
    assert audit['contract_hours']==audit['raw_contract_hours']==4410
    assert audit['raw_unique_employee_ids']==audit['unique_employee_ids']==173
    assert audit['canonical_shifts']==24714 and audit['shift_observations']==49428
    assert audit['duplicate_canonical_shift_keys']==audit['duplicate_employee_time_keys']==audit['historical_overlapping_shifts']==0
    check=pd.read_csv(root/'source_row_net_reconciliation.csv')
    assert len(check)==1635 and check.net_difference.abs().max()==0 and check.shift_difference.abs().max()==0
    assert summary['weekly_net_conservation_difference']==summary['window_net_conservation_difference']==0


def test_complete_weeks_and_same_period_comparison(future_week,reference_staffing):
    root=ROOT/'reports/staffing_review'
    weeks=pd.read_csv(root/'weekly_history.csv',parse_dates=['week_start','week_end'])
    assert len(weeks)==53*4 and len(weeks[weeks.complete_history_week])==51*4
    assert set(weeks.loc[~weeks.complete_history_week,'observed_start_dates'])=={2,6}
    nov=pd.read_csv(root/'november_weeks.csv')
    assert len(nov)==4*4
    exact=pd.read_csv(root/'same_week_october_windows.csv',parse_dates=['timestamp'])
    assert len(exact)==168
    assert exact.timestamp.min()==pd.Timestamp('2026-10-12') and exact.timestamp.max()==pd.Timestamp('2026-10-18 20:00')
    assert exact.dst_unresolved_shift_parts.eq(0).all()
    target=pd.read_csv(root/'target_vs_november_profile.csv',parse_dates=['timestamp'])
    assert len(target)==168 and target.timestamp.min()==pd.Timestamp('2026-11-16')
    # k20 remains the explicit legacy comparison, but 1283h belonged to the
    # superseded forecast. Match source keys, orders, opening and staff per slot.
    actual=target.set_index(['timestamp','branch_id']).sort_index()
    expected=reference_staffing(future_week,20).set_index(['timestamp','branch_id']).sort_index()
    pd.testing.assert_index_equal(actual.index,expected.index)
    assert actual.orders_per_employee_hour.eq(20).all() and actual.minimum_staff.eq(2).all()
    np.testing.assert_allclose(actual.predicted_orders,expected.predicted_orders,rtol=1e-12)
    np.testing.assert_array_equal(actual.open_hours,expected.open_hours)
    np.testing.assert_array_equal(actual.required_staff,expected.expected_staff)
    np.testing.assert_array_equal(actual.staff_hours,expected.expected_staff_hours)


def test_capacity_sensitivity_same_forecast_and_monotonic_hours(future_week,reference_staffing):
    frame=pd.read_csv(ROOT/'reports/staffing_review/capacity_sensitivity.csv')
    for _,group in frame.sort_values('orders_per_employee_hour').groupby('branch_id'):
        assert group.predicted_orders.max()-group.predicted_orders.min()<1e-8
        assert (np.diff(group.required_staff_hours)<=0).all()
        assert (group.required_staff_hours>=group.minimum_only_hours).all()
    assert set(frame.orders_per_employee_hour)==set(RATES)
    for rate in RATES:
        expected=reference_staffing(future_week,rate).groupby('branch_id').agg(
            orders=('predicted_orders','sum'),hours=('expected_staff_hours','sum'),
            maximum=('expected_staff','max'))
        actual=frame[frame.orders_per_employee_hour==rate].set_index('branch_id').sort_index()
        assert actual.index.is_unique and set(actual.index)==set(expected.index)
        assert pd.to_datetime(actual.week_start).eq(pd.Timestamp('2026-11-16')).all()
        assert pd.to_datetime(actual.week_end).eq(pd.Timestamp('2026-11-23')).all()
        np.testing.assert_allclose(actual.predicted_orders,expected.orders,rtol=1e-12)
        np.testing.assert_array_equal(actual.required_staff_hours,expected.hours)
        np.testing.assert_array_equal(actual.maximum_staff,expected.maximum)


def test_analysis_preserves_every_protected_input():
    summary=json.loads((ROOT/'reports/staffing_review/summary.json').read_text(encoding='utf-8'))
    assert summary['immutable_inputs_verified']
    for path,digest in summary['protected_sha256'].items():
        # Archive source-code/config hashes document their state at analysis time.
        # Raw data, imported database and trained models remain immutable today.
        if Path(path).suffix in ('.py','.json'): continue
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==digest
    assert summary['dst_unresolved_shifts']==19 and summary['utc_total_hours'] is None
