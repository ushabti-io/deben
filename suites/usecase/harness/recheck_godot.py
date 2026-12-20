"""Re-run chk_godot on stored outputs (after the script-error fix) and on the reference solutions; rewrite results in place.
Backs up each results file to logs/ first."""
import glob, json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run as R
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tasks = {t["id"]: t for t in R.load_tasks("") if t["check"]["type"] == "godot"}
for tid, t in sorted(tasks.items()):
    ref = t.get("reference_file") or t.get("reference")
    rp = os.path.join(ROOT, "refs", "godot", f"{tid}.gd")
    if os.path.exists(rp):
        c = R.chk_godot(t, "```gdscript\n" + open(rp).read() + "\n```"); print("REF", tid, c["passed"], flush=True)
for f in sorted(glob.glob(os.path.join(ROOT, "results", "*.jsonl"))):
    rows = [json.loads(l) for l in open(f) if l.strip()]; ch = 0
    for r in rows:
        if r["task"] in tasks and r.get("status") == "ok":
            old = r["check"]["passed"]; r["check"] = R.chk_godot(tasks[r["task"]], r["output"])
            if old != r["check"]["passed"]: ch += 1; print("CHANGED", r["cand"], r["task"], old, "->", r["check"]["passed"], flush=True)
    if ch:
        bak = os.path.join(ROOT, "logs", os.path.basename(f) + ".before-godot-fix.bak")
        if not os.path.exists(bak): shutil.copy(f, bak)
        open(f, "w").write("".join(json.dumps(r) + "\n" for r in rows))
print("DONE", flush=True)
