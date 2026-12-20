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
	var c = S.new()
	check(c.is_ready() and is_equal_approx(c.progress(), 1.0), "ready initially")
	c.start(2.0)
	check(not c.is_ready() and is_equal_approx(c.progress(), 0.0), "just started")
	c.update(0.5)
	check(is_equal_approx(c.remaining(), 1.5) and is_equal_approx(c.progress(), 0.25), "quarter")
	c.update(5.0)
	check(c.is_ready() and is_equal_approx(c.remaining(), 0.0) and is_equal_approx(c.progress(), 1.0), "done, clamped")
	c.start(1.0); c.update(0.4); c.start(1.0)
	check(is_equal_approx(c.remaining(), 1.0), "restart")
