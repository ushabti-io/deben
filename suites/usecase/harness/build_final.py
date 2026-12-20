"""Merge summary + bootstrap CI + disk size into usecase.csv; write disk_plan.csv from the PLAN table below."""
import csv, sys
OUT = sys.argv[1]
DISK = {  # GB on disk of the folder each candidate ran from (unique bytes, logs/model_inventory.tsv)
    "qwen3.6-35b-a3b-q4km@splash": 21.5, "qwen3.6-35b-a3b-mlx8@splash": 35.2, "qwen3.8-27b-mlx4@splash": 15.0,
    "qwen3.8-27b-mlx8@splash": 27.5, "qwen3-coder-next-mlx4@mlx-lm": 41.8, "qwen3-coder-next-q4kxl@llama": 46.2,
    "qwen3-next-80b-mlx4@omlx": 41.8, "gemma-4-31b-oq4e@omlx": 19.1, "gemma-4-26b-a4b-mlx8@mlx-lm": 26.1,
    "muse-glimmer-30b-mlx4@omlx": 18.1, "qwen3.5-4b@llama": 2.8, "qwen2.5-coder-3b@llama": 3.1, "qwen3.5-0.8b@llama": 0.5,
}
ci = {r["cand"]: r for r in csv.DictReader(open(f"{OUT}/ci.csv"))}
rows = list(csv.DictReader(open(f"{OUT}/usecase_summary.csv")))
for r in rows:
    c = ci.get(r["cand"], {})
    r["ci_low"], r["ci_high"], r["p_beats_top"] = c.get("ci_low"), c.get("ci_high"), c.get("p_beats_top")
    r["disk_gb"] = DISK.get(r["cand"])
with open(f"{OUT}/usecase.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print("usecase.csv", len(rows))
