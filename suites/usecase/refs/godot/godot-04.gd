extends Node
signal damaged(amount: int, remaining: int)
signal died
@export var max_health: int = 100
var health: int
var _dead := false
func _init() -> void:
	health = max_health
func take_damage(amount: int) -> void:
	if amount <= 0 or _dead: return
	health = maxi(0, health - amount)
	damaged.emit(amount, health)
	if health == 0:
		_dead = true
		died.emit()
func heal(amount: int) -> void:
	if _dead or amount <= 0: return
	health = mini(max_health, health + amount)
