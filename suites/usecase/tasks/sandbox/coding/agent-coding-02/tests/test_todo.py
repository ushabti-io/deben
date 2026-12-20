import io, json
import todo
def run(tmp_path, *args):
    out = io.StringIO(); code = todo.main(["--file", str(tmp_path / "t.json"), *args], out=out); return code, out.getvalue()
def test_add_list(tmp_path):
    run(tmp_path, "add", "buy milk"); run(tmp_path, "add", "ship it")
    assert run(tmp_path, "list")[1] == "[ ] 1: buy milk\n[ ] 2: ship it\n"
def test_done_and_pending(tmp_path):
    run(tmp_path, "add", "a"); run(tmp_path, "add", "b"); run(tmp_path, "add", "c")
    code, out = run(tmp_path, "done", "2")
    assert code == 0 and out == "done 2\n"
    assert run(tmp_path, "list")[1] == "[ ] 1: a\n[x] 2: b\n[ ] 3: c\n"
    assert run(tmp_path, "list", "--pending")[1] == "[ ] 1: a\n[ ] 3: c\n"
def test_done_unknown_id(tmp_path):
    run(tmp_path, "add", "a")
    code, out = run(tmp_path, "done", "9")
    assert code == 1 and "no item 9" in out
    assert json.loads((tmp_path / "t.json").read_text())[0]["done"] is False
