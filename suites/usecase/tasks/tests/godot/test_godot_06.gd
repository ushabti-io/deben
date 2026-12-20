extends SceneTree
var fails := 0
func check(cond: bool, msg: String) -> void:
	if not cond:
		fails += 1
		print("FAIL: " + msg)
func _init() -> void:
	var S = load("res://solution.gd")
	if S == null:
		print("FAIL: solution.gd did not load"); quit(1); return
	run(S)
	print("RESULT " + ("PASS" if fails == 0 else "FAIL"))
	quit(0 if fails == 0 else 1)

func run(S) -> void:
	var s: String = S.encode({"b": 1, "a": "x"})
	check(s.find('"a"') < s.find('"b"') and s.find('"version"') > -1, "sorted keys: " + s)
	check(S.decode(s) == {"a": "x", "b": 1} or S.decode(s) == {"a": "x", "b": 1.0}, "round trip")
	check(S.decode("not json") == {}, "bad json")
	check(S.decode("[1,2]") == {}, "not object")
	check(S.decode('{"version": 3, "data": {}}') == {}, "wrong version")
	var m: Dictionary = S.decode('{"version": 1, "data": {"hp": 7, "name": "Ada"}}')
	check(m.has("health") and int(m["health"]) == 7 and not m.has("hp") and m["name"] == "Ada", "migrate v1: %s" % [m])
