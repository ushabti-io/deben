extends RefCounted
static func encode(data: Dictionary) -> String:
	return JSON.stringify({"version": 2, "data": data}, "", true)
static func decode(text: String) -> Dictionary:
	var j := JSON.new()
	if j.parse(text) != OK: return {}
	var v = j.data
	if typeof(v) != TYPE_DICTIONARY or not v.has("data") or typeof(v["data"]) != TYPE_DICTIONARY: return {}
	var ver := int(v.get("version", 0))
	var d: Dictionary = v["data"]
	if ver == 2: return d
	if ver == 1:
		if d.has("hp"):
			d["health"] = d["hp"]
			d.erase("hp")
		return d
	return {}
