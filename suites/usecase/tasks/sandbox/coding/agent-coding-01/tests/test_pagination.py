import pytest
from shop.pagination import paginate, total_pages
def test_total_pages():
    assert total_pages(0, 10) == 1
    assert total_pages(10, 10) == 1
    assert total_pages(11, 10) == 2
    assert total_pages(95, 10) == 10
def test_paginate():
    items = list(range(25))
    assert paginate(items, 1) == list(range(10))
    assert paginate(items, 3) == [20, 21, 22, 23, 24]
    assert paginate(items, 4) == []
def test_bad_page():
    with pytest.raises(ValueError):
        paginate([1, 2, 3], 0)
