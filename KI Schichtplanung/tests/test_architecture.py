from datetime import datetime, timezone, timedelta
import pytest
from restaurant_planning.forecasting import FeatureValue, validate_features


def test_future_information_rejected():
    now=datetime(2026,1,1,tzinfo=timezone.utc)
    with pytest.raises(ValueError, match='Datenleck'):
        validate_features([FeatureValue('orders_lag_1',25,now+timedelta(hours=1))],now)


@pytest.mark.parametrize('name',['orders_current_window','actual_orders_target','historical_staffing_target'])
def test_invalid_target_features(name):
    now=datetime(2026,1,1,tzinfo=timezone.utc)
    with pytest.raises(ValueError): validate_features([FeatureValue(name,1,now)],now)


def test_available_lag_allowed():
    now=datetime(2026,1,1,tzinfo=timezone.utc)
    validate_features([FeatureValue('orders_lag_7_days',25,now-timedelta(days=7))],now)
