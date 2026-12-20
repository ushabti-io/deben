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
