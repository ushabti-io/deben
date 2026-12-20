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
