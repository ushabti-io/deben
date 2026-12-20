from solution import TTLCache
class Clock:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t
def test_lru_and_ttl():
    c = Clock(); cache = TTLCache(2, 10, clock=c)
    cache.set("a", 1); cache.set("b", 2)
    assert cache.get("a") == 1          # a is now most recent
    cache.set("c", 3)                   # evicts b
    assert "b" not in cache and cache.get("a") == 1 and cache.get("c") == 3
    c.t = 11
    assert cache.get("a") is None and len(cache) == 0
def test_expired_evicted_first():
    c = Clock(); cache = TTLCache(2, 5, clock=c)
    cache.set("old", 1); c.t = 3; cache.set("new", 2); c.t = 6   # old expired, new alive
    cache.get("new"); cache.set("x", 3)
    assert cache.get("new") == 2 and cache.get("x") == 3 and len(cache) == 2
def test_get_does_not_refresh_ttl():
    c = Clock(); cache = TTLCache(3, 5, clock=c)
    cache.set("k", 1); c.t = 4; assert cache.get("k") == 1; c.t = 5.5
    assert cache.get("k", "gone") == "gone"
