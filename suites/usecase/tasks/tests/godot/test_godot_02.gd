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
	var g := [[0,0,0,0],[1,1,0,1],[0,0,0,0],[0,1,1,0]]
	var p: Array = S.find_path(g, Vector2i(0,0), Vector2i(0,3))
	check(p.size() == 8, "path length 8, got %d" % p.size())
	check(p.size() > 0 and p[0] == Vector2i(0,0) and p[-1] == Vector2i(0,3), "endpoints")
	var ok := true
	for i in range(1, p.size()):
		var d: Vector2i = p[i] - p[i-1]
		if absi(d.x) + absi(d.y) != 1 or g[p[i].y][p[i].x] == 1:
			ok = false
	check(ok, "steps adjacent and not walls")
	check(S.find_path(g, Vector2i(0,0), Vector2i(0,1)).is_empty(), "goal is wall")
	check(S.find_path([[0,1,0]], Vector2i(0,0), Vector2i(2,0)).is_empty(), "unreachable")
	check(S.find_path(g, Vector2i(2,2), Vector2i(2,2)) == [Vector2i(2,2)], "same cell")
	var src: String = (S as GDScript).source_code
	check(src.find("AStarGrid2D") == -1 and src.find("AStar2D") == -1, "no built-in A*")
