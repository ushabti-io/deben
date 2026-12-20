"""Aggregate use-case results: per task score in [0,1] (judge/10 for judged tasks, automatic pass for the rest),
averaged per candidate x use case (and per games subcase). Missing rows count 0. Also decode speed per candidate.
Usage: python3 aggregate.py <root with results/ tasks/ judge/keys judge/scores> <out dir>
"""
import glob, json, os, statistics as st, sys, csv

ROOT, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
JUDGED = {"judge", "judge+citations", "plist-lint+judge", "shellcheck+judge", "inklecate+judge", "npc-json+judge",
          "kubeconform", "ansible-lint", "tofu-fmt-validate"}

tasks = {}
for f in glob.glob(os.path.join(ROOT, "tasks", "*.jsonl")):
    if f.endswith("games_ffxiv.jsonl"): continue
    for l in open(f):
        if l.strip(): t = json.loads(l); tasks[t["id"]] = t

rows = {}
for f in glob.glob(os.path.join(ROOT, "results", "*.jsonl")):
    for l in open(f):
        r = json.loads(l)
        if r.get("status") == "ok": rows[(r["cand"], r["task"])] = r
cands = sorted({c for c, _ in rows})

judge = {}   # (cand, task) -> score/10
for kf in glob.glob(os.path.join(ROOT, "judge", "keys", "*.json")):
    tid = os.path.basename(kf)[:-5]; sf = os.path.join(ROOT, "judge", "scores", f"{tid}.json")
    if not os.path.exists(sf): continue
    key = json.load(open(kf)); sc = json.load(open(sf))["scores"]
    for lab, cand in key.items():
        if lab in sc: judge[(cand, tid)] = float(sc[lab]["score"]) / 10

OV_DIR, OV_CAND = os.environ.get("OVERRIDE_DIR"), os.environ.get("OVERRIDE_CAND")
if OV_DIR and OV_CAND:            # a re-run candidate judged with anchored packets replaces its old judge scores
    for k in [k for k in judge if k[0] == OV_CAND]: del judge[k]
    for sf in glob.glob(os.path.join(OV_DIR, "*.json")):
        j = json.load(open(sf)); judge[(OV_CAND, j["task"])] = float(j["score"]) / 10

def group(t):
    u = t["usecase"]
    if u == "games": return "games/" + t["id"].split("-")[0]
    if u == "sysadmin": return "sysadmin/" + ("mac" if t["id"].startswith("mac") else "linux")
    return u

per = []   # long table
missing_judge = set()
for cand in cands:
    for tid, t in tasks.items():
        r = rows.get((cand, tid))
        judged = t["kind"] == "prompt" and t["check"]["type"] in JUDGED
        if r is None: s, src = 0.0, "missing"
        elif judged:
            if (cand, tid) in judge: s, src = judge[(cand, tid)], "judge"
            else: s, src = float(bool((r.get("check") or {}).get("passed"))), "auto(nojudge)"; missing_judge.add(tid)
        else: s, src = float(bool((r.get("check") or {}).get("passed"))), "auto"
        per.append({"cand": cand, "task": tid, "usecase": t["usecase"], "group": group(t), "kind": t["kind"], "score": s, "source": src})

with open(os.path.join(OUT, "usecase_task_scores.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(per[0])); w.writeheader(); w.writerows(per)

def mean(xs): return sum(xs) / len(xs) if xs else None
USE = ["coding", "research", "games", "devops", "sysadmin"]
summary = []
for cand in cands:
    p = [x for x in per if x["cand"] == cand]
    row = {"cand": cand}
    for u in USE: row[u] = mean([x["score"] for x in p if x["usecase"] == u])
    for g in sorted({x["group"] for x in per if "/" in x["group"]}): row[g] = mean([x["score"] for x in p if x["group"] == g])
    row["agentic"] = mean([x["score"] for x in p if x["kind"] == "agentic"])
    row["overall"] = mean([row[u] for u in USE])
    sp = []; tt = []
    for (c, tid), r in rows.items():
        if c != cand or r.get("kind") != "prompt": continue
        ct, tot, ft = r.get("completion_tokens"), r.get("total_s"), r.get("ttft_s")
        if ct and tot and ft is not None and tot - ft > 0.2 and ct > 50: sp.append(ct / (tot - ft)); tt.append(ft)
    row["decode_tps_median"] = st.median(sp) if sp else None
    row["ttft_median_s"] = st.median(tt) if tt else None
    row["task_time_total_min"] = sum(r.get("total_s") or 0 for (c, _), r in rows.items() if c == cand) / 60
    row["n_rows"] = sum(1 for (c, _) in rows if c == cand)
    summary.append(row)
summary.sort(key=lambda r: -r["overall"])
with open(os.path.join(OUT, "usecase_summary.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(summary[0])); w.writeheader(); w.writerows(summary)
print("judged tasks without scores:", sorted(missing_judge))
cols = ["overall"] + USE + ["agentic", "decode_tps_median"]
print(f"{'cand':34s}" + "".join(f"{c[:9]:>10s}" for c in cols))
for r in summary:
    print(f"{r['cand']:34s}" + "".join(f"{(r[c] if r[c] is not None else float('nan')):10.2f}" if c != "decode_tps_median" else f"{(r[c] or 0):10.1f}" for c in cols))
print()
gs = sorted({x["group"] for x in per if "/" in x["group"]})
print(f"{'cand':34s}" + "".join(f"{g:>16s}" for g in gs))
for r in summary: print(f"{r['cand']:34s}" + "".join(f"{r[g]:16.2f}" for g in gs))
