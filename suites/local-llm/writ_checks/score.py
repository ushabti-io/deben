"""Score a writ_set run: python3 score.py  ->  prints a table and writes writ_score.csv

Per model, method and check:
  pairs      originals with a mutant that both have an answer from this run
  pair_win   share of pairs where the mutant's probability of a failing answer is higher than the original's
             (the main measure: needs no label on the original)
  mut_recall share of mutants whose top answer is a failing answer (the defect was flagged)
  gold_n / gold_acc / false_alarm   on originals the maintainer labelled: accuracy, and the share of originals they judged
             passing that the model failed
Set C (design coverage): accuracy, recall per answer (yes / partial / no), and macro F1.
A failing answer is any answer outside the check's pass list (writ_set.json meta.pass_answers).
"""
import csv, json, os
from collections import defaultdict
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
S = json.load(open(os.path.join(HERE, "writ_set.json")))
ITEMS = {i["id"]: i for i in S["items"]}
PASS = S["meta"]["pass_answers"]
rows = [r for r in csv.DictReader(open(os.path.join(HERE, "writ_set_results.csv"))) if r["status"] == "ok" and r.get("probs")]

def p_fail(it, probs):
    ok = PASS[it["category"]]
    return 1.0 - sum(p for o, p in zip(it["options"], probs) if o in ok)

R = defaultdict(dict)      # (model, method) -> id -> (probs, latency)
for r in rows:
    R[(r["model"], r["method"])][r["id"]] = (json.loads(r["probs"]), float(r["latency_s"]))

out = []
for (model, method), got in sorted(R.items()):
    by = defaultdict(lambda: defaultdict(list))
    for iid, (probs, lat) in got.items():
        it = ITEMS.get(iid)
        if not it: continue
        cat = it["category"]; by[cat]["lat"].append(lat)
        top = it["options"][max(range(len(probs)), key=lambda k: probs[k])]
        if it["kind"] == "mutant":
            by[cat]["mut_flag"].append(top not in PASS[cat])
            if it["pair"] in got:
                po = p_fail(ITEMS[it["pair"]], got[it["pair"]][0]); pm = p_fail(it, probs)
                by[cat]["win"].append(1.0 if pm > po else 0.5 if pm == po else 0.0)
        elif it["kind"] == "original" and it["answer"] is not None:
            truth = it["options"][it["answer"]]
            by[cat]["gold"].append(top == truth)
            if truth in PASS[cat]: by[cat]["fa"].append(top not in PASS[cat])
        elif it["kind"] == "trace":
            truth = it["options"][it["answer"]]
            by[cat]["c"].append((truth, top))
    for cat, d in sorted(by.items()):
        row = dict(model=model, method=method, check=cat, n=len(d["lat"]), latency_median_s=round(median(d["lat"]), 3))
        if d["win"]:
            row.update(pairs=len(d["win"]), pair_win=round(sum(d["win"]) / len(d["win"]), 3),
                       mut_recall=round(sum(d["mut_flag"]) / len(d["mut_flag"]), 3))
        if d["gold"]:
            row.update(gold_n=len(d["gold"]), gold_acc=round(sum(d["gold"]) / len(d["gold"]), 3))
        if d["fa"]:
            row.update(false_alarm=round(sum(d["fa"]) / len(d["fa"]), 3), gold_pass_n=len(d["fa"]))
        if d["c"]:
            labels = ["yes", "partial", "no"]; f1s = []
            for lab in labels:
                tp = sum(1 for t, p in d["c"] if t == lab and p == lab)
                fn = sum(1 for t, p in d["c"] if t == lab and p != lab)
                fp = sum(1 for t, p in d["c"] if t != lab and p == lab)
                rec = tp / (tp + fn) if tp + fn else None
                prec = tp / (tp + fp) if tp + fp else 0.0
                f1s.append(0.0 if not rec or not prec else 2 * prec * rec / (prec + rec))
                row[f"recall_{lab}"] = None if rec is None else round(rec, 3)
            row.update(accuracy=round(sum(t == p for t, p in d["c"]) / len(d["c"]), 3), macro_f1=round(sum(f1s) / 3, 3))
        out.append(row)

cols = ["model", "method", "check", "n", "pairs", "pair_win", "mut_recall", "gold_n", "gold_acc", "gold_pass_n",
        "false_alarm", "accuracy", "recall_yes", "recall_partial", "recall_no", "macro_f1", "latency_median_s"]
with open(os.path.join(HERE, "writ_score.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(out)
for r in out:
    print(" | ".join(f"{c}={r[c]}" for c in cols if r.get(c) not in (None, "")))
