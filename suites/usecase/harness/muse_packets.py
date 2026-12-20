"""Anchored re-judging for one re-run candidate.

For every judged task, build a packet with the original question/reference/rubric (copied from the full packet), three
anonymized anchor answers from the original packet with the scores the first judge gave them (lowest, median, highest),
and the new answer of the re-run candidate as "Answer NEW". The judge scores only NEW, calibrated against the anchors.
Usage: python3 muse_packets.py <packets dir> <scores dir> <new results jsonl> <cand> <out dir>
"""
import glob, json, os, re, sys

PK, SC, RES, CAND, OUT = sys.argv[1:6]
new = {}
for l in open(RES):
    r = json.loads(l)
    if r.get("status") == "ok" and r["cand"] == CAND: new[r["task"]] = r
n = 0
for p in sorted(glob.glob(os.path.join(PK, "*", "*.md"))):
    tid = os.path.basename(p)[:-3]
    if tid not in new: continue
    txt = open(p).read()
    head, _, answers = txt.partition("## Answers\n")
    blocks = re.split(r"\n(?=### Answer [A-Z] )", "\n" + answers)
    blocks = {re.match(r"### Answer ([A-Z]) ", b.strip()).group(1): b.strip() for b in blocks if b.strip().startswith("### Answer")}
    sc = json.load(open(os.path.join(SC, f"{tid}.json")))["scores"]
    order = sorted((v["score"], k) for k, v in sc.items() if k in blocks)
    picks = [order[0], order[len(order) // 2], order[-1]]
    lines = [head.rstrip(), "", "## Anchor answers (already scored by an earlier grader; for calibration only)"]
    for i, (s, k) in enumerate(picks):
        b = re.sub(r"^### Answer [A-Z] ", f"### Anchor {i + 1} (score {s}) ", blocks[k])
        lines += ["", b]
    r = new[tid]; c = r.get("check") or {}
    auto = "" if c.get("passed") is None else f"(automatic check: {'passed' if c.get('passed') else 'failed'}; {str(c.get('detail', ''))[:200]})"
    if str(c.get("detail", "")).startswith("cited"): auto = f"(citation check: {c.get('detail', '')})"
    out = r.get("output", "")
    if len(out) > 9000: out = out[:9000] + "\n[... answer truncated for judging ...]"
    lines += ["", "## Answer to grade", "", f"### Answer NEW {auto}", "````", out, "````", ""]
    d = os.path.join(OUT, os.path.basename(os.path.dirname(p))); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, f"{tid}.md"), "w").write("\n".join(lines))
    n += 1
print(n, "anchored packets")
