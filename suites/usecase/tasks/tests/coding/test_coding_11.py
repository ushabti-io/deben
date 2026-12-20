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
        load_config("[a]\nthis is not valid\n", {})
