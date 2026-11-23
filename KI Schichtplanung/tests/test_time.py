from datetime import datetime
import pytest
from restaurant_planning.models.time import clock, interval, timezone_status, utc_candidates


@pytest.mark.parametrize('value', ['25:00','12:60','-1:00','12','24:01','08:00 text',None])
def test_bad_clock(value):
    with pytest.raises(ValueError): clock(value)


def test_midnight_month_boundary():
    start, end = interval('2025-12-31','19:00','02:00')
    assert start == datetime(2025,12,31,19)
    assert end == datetime(2026,1,1,2)
    assert (end-start).total_seconds() == 7*3600


def test_end_24():
    assert interval('2026-01-01','20:00','24:00')[1] == datetime(2026,1,2)


def test_equal_times_ambiguous():
    with pytest.raises(ValueError): interval('2026-01-01','00:00','00:00')
    assert (interval('2026-01-01','00:00','00:00',True)[1]-datetime(2026,1,1)).days == 1


def test_explicit_no_rollover():
    with pytest.raises(ValueError): interval('2026-01-01','22:00','02:00',False)


def test_dst_nonexistent():
    assert len(utc_candidates(datetime(2026,3,29,2,30))) == 0
    assert timezone_status(datetime(2026,3,29,1),datetime(2026,3,29,2,30)) == 'nonexistent'


def test_dst_ambiguous():
    assert len(utc_candidates(datetime(2026,10,25,2))) == 2


def test_overnight_valid_times():
    assert timezone_status(*interval('2026-01-01','22:00','02:00')) == 'valid'
