import pytest
from solution import retry
def test_retry():
    sleeps = []; calls = {"n": 0}
    @retry(attempts=4, base_delay=1, factor=3, exceptions=(KeyError,), sleep=sleeps.append)
    def f():
        "doc"
        calls["n"] += 1
        if calls["n"] < 3: raise KeyError("x")
        return "ok"
    assert f() == "ok" and sleeps == [1, 3] and f.__name__ == "f" and f.__doc__ == "doc"
def test_gives_up_and_other_exceptions():
    sleeps = []
    @retry(attempts=2, sleep=sleeps.append, exceptions=(ValueError,))
    def g(): raise ValueError("boom")
    with pytest.raises(ValueError): g()
    assert sleeps == [0.1]
    @retry(sleep=sleeps.append, exceptions=(ValueError,))
    def h(): raise TypeError("no")
    with pytest.raises(TypeError): h()
    assert sleeps == [0.1]
