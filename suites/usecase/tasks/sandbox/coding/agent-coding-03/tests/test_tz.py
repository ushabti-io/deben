from datetime import datetime, timezone
from tzutil import to_utc, same_day
def test_aware():
    assert to_utc("2026-11-06T10:00:00-08:00") == datetime(2026, 11, 6, 18, 0, tzinfo=timezone.utc)
def test_naive_with_default():
    assert to_utc("2026-11-06T10:00:00", -8) == datetime(2026, 11, 6, 18, 0, tzinfo=timezone.utc)
    assert to_utc("2026-11-06T10:00:00") == datetime(2026, 11, 6, 10, 0, tzinfo=timezone.utc)
def test_same_day_local():
    assert same_day("2026-11-06T23:30:00-08:00", "2026-11-07T07:59:00+00:00", -8)
    assert not same_day("2026-11-06T23:30:00-08:00", "2026-11-07T08:30:00+00:00", -8)
