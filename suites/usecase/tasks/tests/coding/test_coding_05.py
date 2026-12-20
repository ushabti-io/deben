from solution import top_paths
L = [
 '1.1.1.1 - - [06/Nov/2026:10:01:02 -0800] "GET /api/items?page=2 HTTP/1.1" 502 157 "-" "curl/8.4"',
 '1.1.1.2 - - [06/Nov/2026:10:01:03 -0800] "GET /api/items HTTP/1.1" 503 0 "-" "curl/8.4"',
 '1.1.1.3 - - [06/Nov/2026:10:01:04 -0800] "POST /login HTTP/1.1" 500 12 "-" "Mozilla"',
 '1.1.1.4 - - [06/Nov/2026:10:01:05 -0800] "GET / HTTP/1.1" 200 512 "-" "Mozilla"',
 'garbage line',
 '1.1.1.5 - - [06/Nov/2026:10:01:06 -0800] "GET /health HTTP/1.1" 504 0 "-" "kube-probe/1.32"',
 '1.1.1.6 - - [06/Nov/2026:10:01:07 -0800] "GET /login?next=/ HTTP/1.1" 500 0 "-" "Mozilla"',
]
def test_5xx():
    assert top_paths(L) == [("/api/items", 2), ("/login", 2), ("/health", 1)]
def test_other():
    assert top_paths(L, "2", 5) == [("/", 1)]
    assert top_paths(L, "4") == []
