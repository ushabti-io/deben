extends RefCounted
var _tree: Dictionary
func _init(tree: Dictionary) -> void:
	_tree = tree
func _available(node_id: String, flags: Dictionary) -> Array:
	var out := []
	if not _tree.has(node_id): return out
	for c in _tree[node_id].get("choices", []):
		var req: String = c.get("requires", "")
		var ok := true
		if req.begins_with("!"):
			ok = not flags.get(req.substr(1), false)
		elif req != "":
			ok = flags.get(req, false)
		if ok: out.append(c)
	return out
func available_choices(node_id: String, flags: Dictionary) -> Array[String]:
	var out: Array[String] = []
	for c in _available(node_id, flags): out.append(c["text"])
	return out
func choose(node_id: String, index: int, flags: Dictionary) -> String:
	var av := _available(node_id, flags)
	if index < 0 or index >= av.size(): return ""
	return av[index]["next"]
