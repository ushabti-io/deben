#!/bin/zsh
# Runs after the current spec.py pass: redo Kev decisions with the fixed parser, retry Splash on Qwen3.8-27B
# (draft downloaded 12:04), then let spec.py fill any configs that are new since it started.
cd "${0:A:h}"
while pgrep -f "python3 spec.py|run_all.sh" >/dev/null; do sleep 30; done
python3 - <<'PY'
import csv
rows = list(csv.DictReader(open("results.csv")))
keep = [r for r in rows if not (r["engine"] == "splash" and r["model"].startswith("qwen3.8-27b") and r["status"] != "ok")]
with open("results.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(keep)
print("removed", len(rows) - len(keep), "unsupported Splash Qwen3.8 rows from results.csv")
import os
if os.path.exists("spec_results.csv"):
    rows = list(csv.DictReader(open("spec_results.csv")))
    keep = [r for r in rows if not (r["engine"] == "splash" and r["model"].startswith("qwen3.8-27b") and r["status"] != "ok")]
    with open("spec_results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(keep)
    print("removed", len(rows) - len(keep), "failed Splash Qwen3.8 rows from spec_results.csv")
PY
caffeinate -dimsu python3 decide.py --redo kev-9b:Q8_0 >> logs/followup.out 2>&1
caffeinate -dimsu python3 spec.py >> logs/followup.out 2>&1
echo "[$(date +%H:%M:%S)] FOLLOWUP DONE" >> logs/run.log
