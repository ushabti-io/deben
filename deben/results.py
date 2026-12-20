"""The one results table. Every suite and importer writes rows with these columns (long format)."""
from __future__ import annotations

import csv
from pathlib import Path

COLUMNS = [
    "run_id", "date", "source",            # source: "run" or "imported:<origin>"
    "suite", "task", "subset",
    "model", "build", "quant", "format",
    "model_id",                            # models.yaml id when the build could be matched, e.g. qwen3.8-27b:UD-Q8_K_XL
    "engine", "engine_version", "config",  # config: e.g. "dflash2=on;thinking=off;ctx=65536"
    "metric", "value", "n", "ci_low", "ci_high",
    "harness_version", "notes",
]
RESULTS = Path(__file__).resolve().parent.parent / "results" / "results.csv"


def append(rows: list[dict], path: Path = RESULTS) -> None:
    """Append rows; unknown keys are an error so a typo cannot create a silent new column."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="raise")
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in COLUMNS} | {k: v for k, v in r.items()})
