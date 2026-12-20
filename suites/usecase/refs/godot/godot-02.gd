extends RefCounted
static func find_path(grid: Array, start: Vector2i, goal: Vector2i) -> Array[Vector2i]:
	var out: Array[Vector2i] = []
	var h := grid.size()
	if h == 0: return out
	var w: int = grid[0].size()
	var ok := func(p: Vector2i) -> bool: return p.x >= 0 and p.y >= 0 and p.x < w and p.y < h and grid[p.y][p.x] == 0
	if not ok.call(start) or not ok.call(goal): return out
	var prev := {start: start}
	var q: Array[Vector2i] = [start]
	while not q.is_empty():
		var c: Vector2i = q.pop_front()
		if c == goal: break
		for d in [Vector2i(1,0), Vector2i(-1,0), Vector2i(0,1), Vector2i(0,-1)]:
			var n: Vector2i = c + d
			if ok.call(n) and not prev.has(n):
				prev[n] = c
				q.append(n)
	if not prev.has(goal): return out
	var c2 := goal
	while c2 != start:
		out.push_front(c2)
		c2 = prev[c2]
	out.push_front(start)
	return out
