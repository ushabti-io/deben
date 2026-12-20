#!/bin/zsh
# 2026-11-06 15:00: after the current spec.py and the Qwen3.8 downloads finish, retry Splash on Qwen3.8 with the
# safetensors draft and run the new Qwen3.8 MLX / oQ4e builds through bench.py (baseline) and spec.py.
cd "${0:A:h}"
while pgrep -f "spec.py" >/dev/null || ! grep -q "ALL DOWNLOADS DONE" logs/downloads-qwen38.log; do sleep 30; done
python3 - <<'PY'
import csv
for f in ("results.csv", "spec_results.csv"):
    rows = list(csv.DictReader(open(f)))
    keep = [r for r in rows if not (r["engine"] == "splash" and r["model"].startswith("qwen3.8-27b") and r["status"] != "ok")]
    with open(f, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(keep)
    print(f, "cleared", len(rows) - len(keep), "failed Splash Qwen3.8 rows")
PY
echo "[$(date +%H:%M:%S)] == qwen3.8 follow-on start" >> logs/run.log
caffeinate -dimsu python3 spec.py >> logs/spec.out 2>&1
echo "[$(date +%H:%M:%S)] QWEN38 DONE" >> logs/run.log
