extends RefCounted
var _dur := 0.0
var _left := 0.0
func start(seconds: float) -> void:
	_dur = seconds
	_left = seconds
func update(delta: float) -> void:
	_left = maxf(0.0, _left - delta)
func is_ready() -> bool:
	return _left <= 0.0
func remaining() -> float:
	return _left
func progress() -> float:
	if _dur <= 0.0: return 1.0
	return 1.0 - _left / _dur
