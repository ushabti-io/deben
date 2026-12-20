import csv, random, collections, sys
rows = list(csv.DictReader(open(sys.argv[1])))
by = collections.defaultdict(dict)
for r in rows: by[r["cand"]][r["task"]] = (r["usecase"], float(r["score"]))
tasks = sorted({r["task"] for r in rows}); uc = {r["task"]: r["usecase"] for r in rows}
USE = ["coding", "research", "games", "devops", "sysadmin"]
def overall(c, ts):
    m = collections.defaultdict(list)
    for t in ts: m[uc[t]].append(by[c][t][1])
    return sum(sum(v)/len(v) for v in m.values()) / len(m)
rnd = random.Random(1); B = 2000
strat = {u: [t for t in tasks if uc[t] == u] for u in USE}
samples = []
for _ in range(B):
    ts = [rnd.choice(strat[u]) for u in USE for _ in strat[u]]
    samples.append({c: overall(c, ts) for c in by})
cands = sorted(by, key=lambda c: -overall(c, tasks))
out = open(sys.argv[2], "w") if len(sys.argv) > 2 else None
if out: out.write("cand,overall,ci_low,ci_high,p_beats_top\n")
for c in cands:
    v = sorted(s[c] for s in samples); print(f"{c:34s} {overall(c,tasks):.3f}  95% CI {v[int(.025*B)]:.3f}-{v[int(.975*B)]:.3f}")
    if out: out.write(f"{c},{overall(c,tasks):.4f},{v[int(.025*B)]:.4f},{v[int(.975*B)]:.4f},{sum(x[c] > x[cands[0]] for x in samples)/B:.3f}\n")
if out: out.close()
top = cands[0]
print("\nP(model beats", top, ") on resampled task sets:")
for c in cands[1:8]: print(f"  {c:34s} {sum(s[c] > s[top] for s in samples)/B:.2f}")
