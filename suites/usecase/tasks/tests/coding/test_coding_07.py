import pytest
from solution import TokenBucket
class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t
def test_bucket():
    c = Clock(); b = TokenBucket(2.0, 4, clock=c)
    assert all(b.try_acquire() for _ in range(4)) and not b.try_acquire()
    assert b.wait_time() == pytest.approx(0.5)
    c.t += 1.0
    assert b.try_acquire(2) and not b.try_acquire()
    c.t += 10
    assert b.try_acquire(4)
def test_bad():
    b = TokenBucket(1, 3)
    for n in (0, -1, 4):
        with pytest.raises(ValueError):
            b.try_acquire(n)
