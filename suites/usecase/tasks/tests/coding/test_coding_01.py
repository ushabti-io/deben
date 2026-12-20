import pytest
from solution import parse_duration
def test_basic():
    assert parse_duration("1h30m") == 5400
    assert parse_duration("45s") == 45
    assert parse_duration("2d4h") == 187200
    assert parse_duration("1h 5m 3s") == 3903
    assert parse_duration("0s") == 0
@pytest.mark.parametrize("bad", ["", "h", "5x", "1m1h", "1h1h", "10", "1.5h", " "])
def test_bad(bad):
    with pytest.raises(ValueError):
        parse_duration(bad)
