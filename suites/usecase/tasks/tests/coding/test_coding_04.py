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
