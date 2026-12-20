from solution import dict_diff
def test_diff():
    old = {"a": 1, "spec": {"containers": [{"image": "nginx:1.25", "port": 80}], "replicas": 2}, "gone": True}
    new = {"a": 1, "spec": {"containers": [{"image": "nginx:1.27", "port": 80}], "replicas": 3}, "extra": [1]}
    assert dict_diff(old, new) == [
        ("extra", "added", None, [1]),
        ("gone", "removed", True, None),
        ("spec.containers[0].image", "changed", "nginx:1.25", "nginx:1.27"),
        ("spec.replicas", "changed", 2, 3),
    ]
def test_list_len():
    assert dict_diff({"x": [1, 2]}, {"x": [1]}) == [("x", "changed", [1, 2], [1])]
    assert dict_diff({"x": 1}, {"x": 1}) == []
