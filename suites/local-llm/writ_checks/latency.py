"""Field-level timing, the way writ's VS Code panel would call a System One model (SDD §6.2, P-40): after a
field changes, one /v1/systemone request with every check that targets the field. Here the field is a
requirement statement and the checks are A1 to A5, so each request has 5 questions about one state.

    python3 latency.py --url http://127.0.0.1:8080 --label knowline-q4             # serve_knowline_gguf.sh
    python3 latency.py --url http://127.0.0.1:8888 --model clef --token $UNSLOTH_TOKEN --label clef-unsloth
    python3 latency.py --url http://127.0.0.1:3625 --model <provider>/clef --token $LOCALROUTER_KEY --label clef-lr

Per requirement (20, fixed sample) it times three requests, in order:
  new    the statement as written (nothing about it cached)
  edit   the same statement with one word changed near the end, as after a keystroke burst (prefix cached, if
         the server caches prompts)
  repeat the edited statement again (a server-side cache hit, if any; writ's own cache would answer this one
         without a model call, SRS-F-72)
Rows append to latency_results.csv; the summary prints p50/p90 and the share under --ceiling (2.0 s).
"""
import argparse, csv, json, os, random, time, urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
S = json.load(open(os.path.join(HERE, "writ_set.json")))
CHECKS = {k: v for k, v in S["meta"]["checks"].items() if k.startswith("A")}
OPTS = {k: next(i["options"] for i in S["items"] if i["category"] == k) for k in CHECKS}

def request(url, model, token, state, timeout=600):
    q = {k: {"type": "choice", "instructions": CHECKS[k], "criteria": {o: o for o in OPTS[k]}} for k in CHECKS}
    body = {"state": state, "questions": q}
    if model: body["model"] = model
    h = {"Content-Type": "application/json"}
    if token: h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url.rstrip("/") + "/v1/systemone", data=json.dumps(body).encode(), headers=h)
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.load(r); backend = r.headers.get("x-localrouter-systemone-backend", "")
    return time.perf_counter() - t0, out, backend

def edit(text, rnd):
    """A small change at the end of the statement, so everything before it is an unchanged prefix."""
    return text.rstrip(". ") + rnd.choice([", in every case.", ", each time.", " for every brief."])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True); ap.add_argument("--model"); ap.add_argument("--token")
    ap.add_argument("--label", required=True); ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--ceiling", type=float, default=2.0)
    a = ap.parse_args()
    rnd = random.Random(11)
    reqs = sorted({i["source"]: i["state"] for i in S["items"] if i["set"] == "A" and i["kind"] == "original"}.items())
    sample = rnd.sample(reqs, a.n)
    out_path = os.path.join(HERE, "latency_results.csv")
    new = not os.path.exists(out_path)
    f = open(out_path, "a", newline="")
    w = csv.DictWriter(f, fieldnames=["timestamp", "label", "model", "req", "kind", "latency_s", "questions", "backend", "status", "note"])
    if new: w.writeheader()
    request(a.url, a.model, a.token, "Warm-up: the tool shall start.")        # load the model; not recorded
    lat = {"new": [], "edit": [], "repeat": []}
    for rid, text in sample:
        e = edit(text, rnd)
        for kind, state in (("new", text), ("edit", e), ("repeat", e)):
            row = dict(timestamp=datetime.now().isoformat(timespec="seconds"), label=a.label, model=a.model or "",
                       req=rid, kind=kind, questions=len(CHECKS))
            try:
                t, out, backend = request(a.url, a.model, a.token, state)
                n = len(out.get("answers") or {})
                row.update(latency_s=round(t, 4), backend=backend, status="ok" if n == len(CHECKS) else "partial",
                           note="" if n == len(CHECKS) else json.dumps(out)[:200])
                lat[kind].append(t)
            except Exception as ex:
                row.update(status="fail", note=repr(ex)[:200])
            w.writerow(row); f.flush()
    for kind, v in lat.items():
        if not v: continue
        v = sorted(v); p = lambda q: v[min(len(v) - 1, int(q * len(v)))]
        print(f"{a.label:24} {kind:6} n={len(v):2}  p50={p(0.5):.2f}s  p90={p(0.9):.2f}s  max={v[-1]:.2f}s  "
              f"under {a.ceiling:g}s: {sum(x <= a.ceiling for x in v)}/{len(v)}")

if __name__ == "__main__":
    main()
