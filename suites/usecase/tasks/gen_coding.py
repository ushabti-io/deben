import json, os, textwrap
T = []
def task(id, prompt, tests, rubric="Correct, clean, idiomatic Python; handles the edge cases named in the prompt."):
    os.makedirs("tests/coding", exist_ok=True)
    open(f"tests/coding/test_{id.replace('-','_')}.py","w").write(textwrap.dedent(tests).lstrip())
    T.append({"id":id,"usecase":"coding","kind":"prompt","prompt":textwrap.dedent(prompt).strip()+
              "\n\nReturn only one Python code block containing the complete module `solution.py`. Use only the standard library.",
              "check":{"type":"pytest","tests":f"tests/coding/test_{id.replace('-','_')}.py"},"rubric":rubric})

task("coding-01", """
Write `parse_duration(s: str) -> int` that converts strings like "1h30m", "45s", "2d4h", "1h 5m 3s" into seconds.
Units: d, h, m, s (lowercase). Whitespace between parts is allowed. Each unit may appear at most once and units must be in
descending order (d before h before m before s). Raise ValueError for empty strings, unknown units, repeated or out-of-order units,
or missing numbers.""", """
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
""")

task("coding-02", """
Write `merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]` for half-open integer ranges [start, end).
Merge overlapping ranges and ranges that touch (end == next start). Ignore empty ranges (start == end). Raise ValueError if any
start > end. Return them sorted by start. Do not modify the input list.""", """
import pytest
from solution import merge_ranges
def test_merge():
    assert merge_ranges([(5, 8), (1, 3), (2, 4)]) == [(1, 4), (5, 8)]
    assert merge_ranges([(1, 2), (2, 3)]) == [(1, 3)]
    assert merge_ranges([(1, 1), (3, 5)]) == [(3, 5)]
    assert merge_ranges([]) == []
    assert merge_ranges([(0, 10), (2, 3), (9, 12)]) == [(0, 12)]
def test_no_mutation():
    x = [(3, 4), (1, 2)]; merge_ranges(x); assert x == [(3, 4), (1, 2)]
def test_bad():
    with pytest.raises(ValueError):
        merge_ranges([(4, 1)])
""")

task("coding-03", """
Write a class `TTLCache(maxsize: int, ttl: float, clock=time.monotonic)` implementing an LRU cache whose entries expire `ttl` seconds
after they were last set. Methods: `get(key, default=None)` (a hit refreshes LRU order but not the expiry), `set(key, value)`,
`__len__` (counts only unexpired entries), `__contains__`. When full, evict expired entries first, then the least recently used.
`clock` is a zero-argument callable returning seconds, so tests can control time.""", """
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
""")

task("coding-04", """
Write `satisfies(version: str, spec: str) -> bool` for semantic versions "MAJOR.MINOR.PATCH" (no pre-release tags).
`spec` is one or more space-separated comparators that must all hold: exact "1.2.3", ">=1.2.0", ">1.2.0", "<=2.0.0", "<2.0.0",
caret "^1.2.3" (>=1.2.3 <2.0.0; for 0.x: ^0.2.3 means >=0.2.3 <0.3.0), and tilde "~1.2.3" (>=1.2.3 <1.3.0).
Raise ValueError for malformed versions or comparators.""", """
import pytest
from solution import satisfies
@pytest.mark.parametrize("v,s,ok", [
    ("1.2.3","1.2.3",True),("1.2.4","1.2.3",False),("1.5.0","^1.2.3",True),("2.0.0","^1.2.3",False),
    ("0.2.9","^0.2.3",True),("0.3.0","^0.2.3",False),("1.2.9","~1.2.3",True),("1.3.0","~1.2.3",False),
    ("1.4.0",">=1.2.0 <2.0.0",True),("2.0.0",">=1.2.0 <2.0.0",False),("1.10.0",">1.9.9",True),("1.2.0","<=1.2.0",True)])
def test_cases(v, s, ok):
    assert satisfies(v, s) is ok
@pytest.mark.parametrize("v,s", [("1.2","1.2.3"),("1.2.3","=>1.0.0"),("a.b.c",">1.0.0"),("1.2.3","^1.x")])
def test_bad(v, s):
    with pytest.raises(ValueError):
        satisfies(v, s)
""")

task("coding-05", """
Write `top_paths(lines: list[str], status_prefix: str = "5", n: int = 3) -> list[tuple[str, int]]` that parses nginx "combined"
access-log lines, e.g.
192.0.2.20 - - [06/Nov/2026:10:01:02 -0800] "GET /api/items?page=2 HTTP/1.1" 502 157 "-" "curl/8.4"
and returns the `n` most frequent request paths (without the query string) among requests whose status code starts with
`status_prefix`, as (path, count) pairs sorted by count descending, then path ascending. Skip lines that do not parse.""", """
from solution import top_paths
L = [
 '1.1.1.1 - - [06/Nov/2026:10:01:02 -0800] "GET /api/items?page=2 HTTP/1.1" 502 157 "-" "curl/8.4"',
 '1.1.1.2 - - [06/Nov/2026:10:01:03 -0800] "GET /api/items HTTP/1.1" 503 0 "-" "curl/8.4"',
 '1.1.1.3 - - [06/Nov/2026:10:01:04 -0800] "POST /login HTTP/1.1" 500 12 "-" "Mozilla"',
 '1.1.1.4 - - [06/Nov/2026:10:01:05 -0800] "GET / HTTP/1.1" 200 512 "-" "Mozilla"',
 'garbage line',
 '1.1.1.5 - - [06/Nov/2026:10:01:06 -0800] "GET /health HTTP/1.1" 504 0 "-" "kube-probe/1.32"',
 '1.1.1.6 - - [06/Nov/2026:10:01:07 -0800] "GET /login?next=/ HTTP/1.1" 500 0 "-" "Mozilla"',
]
def test_5xx():
    assert top_paths(L) == [("/api/items", 2), ("/login", 2), ("/health", 1)]
def test_other():
    assert top_paths(L, "2", 5) == [("/", 1)]
    assert top_paths(L, "4") == []
""")

task("coding-06", """
Write `topo_order(deps: dict[str, list[str]]) -> list[str]` where deps maps a node to the nodes it depends on. Return an order in which
every node appears after all of its dependencies; include nodes that only appear as dependencies. When several nodes are ready,
pick them in alphabetical order (so the result is deterministic). If there is a cycle, raise `CycleError` (define it, subclassing
ValueError) whose `.cycle` attribute is a list of the nodes in one cycle, in dependency order, with the first node repeated at the end
(e.g. ["a", "b", "a"]).""", """
import pytest
from solution import topo_order, CycleError
def test_order():
    assert topo_order({"app": ["db", "cache"], "cache": ["net"], "db": ["net"]}) == ["net", "cache", "db", "app"]
    assert topo_order({}) == []
    assert topo_order({"b": [], "a": []}) == ["a", "b"]
def test_cycle():
    with pytest.raises(CycleError) as e:
        topo_order({"a": ["b"], "b": ["c"], "c": ["a"], "d": []})
    cyc = e.value.cycle
    assert cyc[0] == cyc[-1] and set(cyc[:-1]) == {"a", "b", "c"} and len(cyc) == 4
    deps = {"a": ["b"], "b": ["c"], "c": ["a"]}
    for x, y in zip(cyc, cyc[1:]):
        assert y in deps[x]
    assert issubclass(CycleError, ValueError)
""")

task("coding-07", """
Write a class `TokenBucket(rate: float, capacity: int, clock=time.monotonic)` rate limiter. It starts full. `try_acquire(n=1) -> bool`
takes n tokens if available (refilling at `rate` tokens per second up to `capacity` based on elapsed clock time) and returns whether it
succeeded. `wait_time(n=1) -> float` returns how many seconds until n tokens would be available (0.0 if now). Raise ValueError if
n > capacity or n <= 0.""", """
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
""")

task("coding-08", """
Write `dict_diff(old, new) -> list[tuple[str, str, object, object]]` comparing two JSON-like structures (dicts, lists, scalars).
Return (path, kind, old_value, new_value) tuples where kind is "added", "removed" or "changed"; paths use dots for dict keys and
[i] for list indexes, e.g. "spec.containers[0].image". Recurse into dicts and into lists of equal length; a list whose length changed
is reported as one "changed" entry at the list's path. Missing values are None. Sort the result by path.""", """
from solution import dict_diff
def test_diff():
    old = {"a": 1, "spec": {"containers": [{"image": "nginx:1.25", "port": 80}], "replicas": 2}, "gone": True}
    new = {"a": 1, "spec": {"containers": [{"image": "nginx:1.27", "port": 80}], "replicas": 3}, "extra": [1]}
    assert dict_diff(old, new) == [
        ("extra", "added", None, [1]),
        ("gone", "removed", True, None),
        ("spec.containers[0].image", "changed", "nginx:1.25", "nginx:1.27"),
        ("spec.replicas", "changed", 2, 3),
    ]
def test_list_len():
    assert dict_diff({"x": [1, 2]}, {"x": [1]}) == [("x", "changed", [1, 2], [1])]
    assert dict_diff({"x": 1}, {"x": 1}) == []
""")

task("coding-09", """
Write a decorator factory `retry(attempts=3, base_delay=0.1, factor=2.0, exceptions=(Exception,), sleep=time.sleep)`.
The wrapped function is called up to `attempts` times; after a failure with one of `exceptions` it sleeps
base_delay * factor**(try_index) (0.1, 0.2, 0.4, ...) before the next try; other exceptions propagate immediately. After the last
failed attempt, re-raise the last exception. Preserve the wrapped function's name and docstring.""", """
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
""")

task("coding-10", """
Write `next_run(expr: str, after: datetime.datetime) -> datetime.datetime` for 5-field cron expressions
"minute hour day-of-month month day-of-week" supporting *, numbers, comma lists, ranges a-b, and steps (*/n, a-b/n).
Day-of-week is 0-6 with 0 = Sunday (7 also means Sunday). If both day-of-month and day-of-week are restricted (not *), a day matches
if either matches (standard cron behaviour). Return the first matching minute strictly after `after` (seconds zeroed).
Raise ValueError for malformed expressions.""", """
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
""")

task("coding-11", """
Write `load_config(text: str, env: dict[str, str]) -> dict[str, dict[str, str]]` for INI-style text: [section] headers, key = value
lines, blank lines and lines starting with # or ; ignored. Values may reference environment variables as ${NAME} or ${NAME:-default};
an undefined ${NAME} without a default raises KeyError(NAME). "$$" is a literal "$". Keys before any section go in section "".
Strip whitespace around keys and values. Raise ValueError for lines that are not a header, comment, blank or key = value.""", """
import pytest
from solution import load_config
TXT = '''
# top
name = demo
[db]
host = ${DB_HOST:-localhost}
port=${DB_PORT}
url = postgres://${DB_HOST:-localhost}:${DB_PORT}/app
[misc]
price = $$5
'''
def test_ok():
    c = load_config(TXT, {"DB_PORT": "5432"})
    assert c == {"": {"name": "demo"}, "db": {"host": "localhost", "port": "5432", "url": "postgres://localhost:5432/app"},
                 "misc": {"price": "$5"}}
    assert load_config(TXT, {"DB_PORT": "1", "DB_HOST": "pg"})["db"]["host"] == "pg"
def test_missing_and_bad():
    with pytest.raises(KeyError):
        load_config(TXT, {})
    with pytest.raises(ValueError):
        load_config("[a]\\nthis is not valid\\n", {})
""")

task("coding-12", """
Write a generator `merge_sorted(*iterables, key=None)` that lazily merges already-sorted iterables into one sorted stream (stable:
for equal keys, items from earlier iterables come first). It must work with infinite iterators (only pull items as needed) and must
not use heapq.merge.""", """
import itertools
from solution import merge_sorted
def test_merge():
    assert list(merge_sorted([1, 4, 7], [2, 5], [], [3, 6, 8])) == [1, 2, 3, 4, 5, 6, 7, 8]
    assert list(merge_sorted(["bb", "ccc"], ["a", "dddd"], key=len)) == ["a", "bb", "ccc", "dddd"]
def test_stable_and_lazy():
    a = [(1, "a1"), (2, "a2")]; b = [(1, "b1")]
    assert list(merge_sorted(a, b, key=lambda x: x[0])) == [(1, "a1"), (1, "b1"), (2, "a2")]
    evens = itertools.count(0, 2); odds = itertools.count(1, 2)
    assert list(itertools.islice(merge_sorted(evens, odds), 6)) == [0, 1, 2, 3, 4, 5]
def test_no_heapq_merge():
    import inspect, solution
    assert "heapq.merge" not in inspect.getsource(solution) and "from heapq import merge" not in inspect.getsource(solution)
""")
for t in T: pass
json.dump  # noqa
open("coding.jsonl","w").write("\n".join(json.dumps(t) for t in T)+"\n")
print(len(T), "prompt tasks")
