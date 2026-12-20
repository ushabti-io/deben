extends RefCounted
const MAX_STACK := 99
var _items: Dictionary = {}
func add_item(id: String, qty: int) -> int:
	var have: int = _items.get(id, 0)
	var can: int = mini(qty, MAX_STACK - have)
	if can > 0:
		_items[id] = have + can
	return qty - can
func remove_item(id: String, qty: int) -> bool:
	var have: int = _items.get(id, 0)
	if qty <= 0 or have < qty:
		return false
	if have == qty:
		_items.erase(id)
	else:
		_items[id] = have - qty
	return true
func count(id: String) -> int:
	return _items.get(id, 0)
func to_dict() -> Dictionary:
	return _items.duplicate()
