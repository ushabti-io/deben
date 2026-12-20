#!/usr/bin/env python3
"""System One (decision model) suite: drive `systemone-gateway bench` and write results/results.csv rows.

The gateway owns serving (one large model at a time, launches, unloads). This script only picks item sets,
calls its bench CLI once per set, keeps the raw per-item CSV under runs/, and converts the per-model summaries.

  # gateway running on :8700 (see its README), then from the proving-ground root:
  uv run python suites/systemone/run.py                       # every set, every configured decision model
  uv run python suites/systemone/run.py --set mmlu-race --model kev-9b --limit 20

Item sets (all already in the gateway's item format: state, question, options, answer):
  mmlu-race  suites/local-llm/decision_set.json             200 public items (100 MMLU-Pro, 100 RACE)
  writ       suites/local-llm/writ_checks/writ_set.json      1,303 private requirement-quality items; originals
                                                             without a label have answer=null and are not scored.
Pair win rate for writ (mutant vs original) is computed by writ_checks/score.py from the per-item CSV; that
conversion is phase 3 work, not done here.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from deben import results  # noqa: E402

SETS = {
    "mmlu-race": ROOT / "suites/local-llm/decision_set.json",
    "writ": ROOT / "suites/local-llm/writ_checks/writ_set.json",
}
GATEWAY_REPO = os.environ.get("SYSTEMONE_GATEWAY_REPO", "~/git/ai-workspace/projects/unified-system-one-server")
METRICS = ["accuracy", "p_right", "brier", "cold_s", "median_s", "p90_s", "errors"]


def bench(set_path: Path, out_csv: Path, a: argparse.Namespace) -> list[dict]:
    cmd = ["uv", "run", "--project", os.path.expanduser(a.gateway_repo), "systemone-gateway", "bench",
           "--set", str(set_path), "--out", str(out_csv), "--json", "--url", a.url]
    for m in a.model or []:
        cmd += ["--model", m]
    if a.limit:
        cmd += ["--limit", str(a.limit)]
    print("+", " ".join(cmd), file=sys.stderr)
    p = subprocess.run(cmd, stdout=subprocess.PIPE, text=True)  # stderr streams progress to the terminal
    if p.returncode == 2:
        sys.exit("gateway bench could not start (is the gateway running? see message above)")
    return [json.loads(line) for line in p.stdout.splitlines() if line.startswith("{")]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", action="append", choices=sorted(SETS), help="item set (repeatable); default: all")
    ap.add_argument("--model", action="append", help="gateway model name (repeatable); default: all configured")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--url", default=os.environ.get("SYSTEMONE_GATEWAY_URL", "http://127.0.0.1:8700"))
    ap.add_argument("--gateway-repo", default=GATEWAY_REPO)
    a = ap.parse_args(argv)

    run_id = dt.datetime.now().strftime("%Y-%m-%dT%H%M%S") + "-systemone"
    run_dir = ROOT / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for name in a.set or sorted(SETS):
        for s in bench(SETS[name], run_dir / f"{name}.csv", a):
            for metric in METRICS:
                if s.get(metric) is not None:
                    rows.append({"run_id": run_id, "date": run_id[:10], "source": "run", "suite": "systemone",
                                 "task": name, "model": s["model"], "engine": "systemone-gateway",
                                 "metric": metric, "value": s[metric], "n": s["n"]})
    results.append(rows)
    print(f"{len(rows)} result rows; per-item answers in {run_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
