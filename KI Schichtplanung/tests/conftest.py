import sqlite3
from math import ceil
import pandas as pd
import pytest
from restaurant_planning.pipeline import Importer, ROOT
from restaurant_planning.storage import SCHEMA


@pytest.fixture
def importer():
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    db.execute("INSERT INTO sources VALUES(1,'fixture','test','test')")
    db.execute("INSERT INTO branches VALUES('F01','Testrestaurant','{}',1)")
    db.execute("INSERT INTO employees VALUES('M0001','Ada','Test','F01',20,'2025-01-01',NULL,'{}',1)")
    yield Importer(db)
    db.close()


@pytest.fixture(scope='session')
def future_week():
    """Independent input to the downstream staffing/plan export checks."""
    source=pd.read_csv(ROOT/'reports/phase2/future_forecast_default_capacity.csv',parse_dates=['timestamp'])
    week=source[(source.timestamp>='2026-11-16')&(source.timestamp<'2026-11-23')].copy()
    expected=pd.MultiIndex.from_product([
        pd.date_range('2026-11-16','2026-11-22 20:00',freq='4h'),
        ['F01','F02','F03','F04']],names=['timestamp','branch_id'])
    actual=pd.MultiIndex.from_frame(week[['timestamp','branch_id']])
    assert len(week)==168 and actual.is_unique and set(actual)==set(expected)
    assert pd.to_datetime(week.origin).eq(pd.Timestamp('2026-11-01')).all()
    assert week.data_origin.eq('forecast_from_synthetic').all()
    return week.sort_values(['timestamp','branch_id']).reset_index(drop=True)


@pytest.fixture
def reference_staffing():
    """Check exports against the stated formula, without calling production code.

    Inputs come from the upstream RF forecast, never from the export under test.
    Separate row-wise math also checks the vectorized sensitivity implementation.
    """
    def calculate(frame,rate,minimum=2):
        result=frame.copy()
        assert (result.loc[result.open_hours==0,'predicted_orders']==0).all()
        result['expected_staff']=[0 if h==0 else max(minimum,ceil(q/(rate*h)))
                                  for q,h in zip(result.predicted_orders,result.open_hours)]
        result['expected_staff_hours']=result.expected_staff*result.open_hours
        return result
    return calculate
