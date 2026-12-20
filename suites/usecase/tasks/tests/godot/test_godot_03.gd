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
	var tree := {"start": {"text": "Halt!", "choices": [
		{"text": "Bribe", "next": "bribe", "requires": "has_gold"},
		{"text": "Fight", "next": "fight", "requires": "!pacifist"},
		{"text": "Leave", "next": "end"}]}}
	var d = S.new(tree)
	check(d.available_choices("start", {}) == ["Fight", "Leave"], "no flags")
	check(d.available_choices("start", {"has_gold": true, "pacifist": true}) == ["Bribe", "Leave"], "flags")
	check(d.choose("start", 0, {"has_gold": true}) == "bribe", "choose bribe")
	check(d.choose("start", 1, {}) == "end", "index counts available only")
	check(d.choose("start", 5, {}) == "", "bad index")
	check(d.available_choices("nope", {}) == [] and d.choose("nope", 0, {}) == "", "unknown node")
