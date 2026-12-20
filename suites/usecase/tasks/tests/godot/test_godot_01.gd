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
	var inv = S.new()
	check(inv.add_item("potion", 50) == 0, "add 50")
	check(inv.add_item("potion", 60) == 11, "overflow returns 11")
	check(inv.count("potion") == 99, "count 99")
	check(not inv.remove_item("potion", 100), "remove too many")
	check(inv.count("potion") == 99, "unchanged after failed remove")
	check(inv.remove_item("potion", 99), "remove all")
	check(inv.count("potion") == 0 and not inv.to_dict().has("potion"), "erased at 0")
	inv.add_item("ether", 3)
	check(inv.to_dict() == {"ether": 3}, "to_dict")
	check(inv.count("missing") == 0, "missing is 0")
