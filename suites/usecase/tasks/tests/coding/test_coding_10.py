import pytest
from datetime import datetime
from solution import next_run
def test_cases():
    assert next_run("30 2 * * 1-5", datetime(2026, 11, 6, 3, 0)) == datetime(2026, 11, 9, 2, 30)   # Fri -> Mon
    assert next_run("*/15 * * * *", datetime(2026, 11, 6, 10, 7, 30)) == datetime(2026, 11, 6, 10, 15)
    assert next_run("0 0 1 * *", datetime(2026, 12, 15)) == datetime(2027, 1, 1)
    assert next_run("0 12 13 * 5", datetime(2026, 11, 6, 13, 0)) == datetime(2026, 11, 13, 12, 0)
    assert next_run("0 9 * * 7", datetime(2026, 11, 6)) == datetime(2026, 11, 8, 9, 0)
    assert next_run("5 4 29 2 *", datetime(2026, 3, 1)) == datetime(2028, 2, 29, 4, 5)
@pytest.mark.parametrize("bad", ["* * *", "60 * * * *", "*/0 * * * *", "a * * * *", "1-70 * * * *"])
def test_bad(bad):
    with pytest.raises(ValueError):
        next_run(bad, datetime(2026, 1, 1))
