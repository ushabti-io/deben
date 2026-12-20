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

var hits := []
var deaths := 0
func _on_damaged(a: int, r: int) -> void: hits.append([a, r])
func _on_died() -> void: deaths += 1
func run(S) -> void:
	var h = S.new()
	h.max_health = 50
	h.health = 50
	h.damaged.connect(_on_damaged)
	h.died.connect(_on_died)
	h.take_damage(20); h.take_damage(0); h.take_damage(-5)
	check(hits == [[20, 30]], "one damaged emit: %s" % [hits])
	h.heal(100)
	check(h.health == 50, "heal capped")
	h.take_damage(70)
	check(h.health == 0 and deaths == 1, "died once at 0")
	h.take_damage(10); h.heal(10)
	check(deaths == 1 and h.health == 0 and hits.size() == 2, "nothing after death")
	h.free()
