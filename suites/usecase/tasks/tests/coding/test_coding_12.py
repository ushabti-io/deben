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
