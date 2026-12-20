# Local LLM benchmark (M5 Max, 128 GB), 2026-11-06

Speed of every downloaded text LLM on llama.cpp, mlx-lm, oMLX and Splash; speculative decoding (MTP, draft
models, DFlash/DFlash2, n-gram); and a decision-model test (accuracy, calibration, latency).

| File | What |
|---|---|
| `models.py` | Model manifest, draft files, oMLX DFlash drafts (searches `~/.cache/huggingface` and `/Users/Shared/huggingface`) |
| `bench.py` → `results.csv` | Baseline: prefill/decode tok/s at 2k/16k/32k (llama-bench, mlx_lm.benchmark, oMLX and Splash APIs) |
| `spec.py` → `spec_results.csv` | Speculative decoding through each engine's API: prose, code gen, code edit; 256 tokens |
| `decide.py` → `decide_results.csv`, `decide_summary.csv` | 200 test-split questions (`decision_set.json`: 100 MMLU-Pro, 100 RACE) |
| `speculative-decoding-plan.xlsx`, `decision-test-plan.xlsx` | Results and plans with formulas |
| `stop_all.sh` | Stops every benchmark process (use this, not `pkill python3 ...`) |

Rerun: `python3 bench.py`, `python3 decide.py`, `python3 spec.py` (each skips finished rows).

Notes:
- oMLX serves GGUF files by launching Splash, so oMLX rows on GGUF files measure Splash DFlash2.
- oMLX turns MTP on by itself for `-mtp` builds; spec.py turns it off explicitly for its "none" runs.
- mlx-lm cannot do draft-model speculation on Qwen3.5/3.6/3.8 (non-trimmable cache), and cannot load the oQ4e Gemma build or Muse Glimmer.
- n-gram gains on prose/code generation at 2k likely reflect repetitive greedy output; code-edit gains are real (100% acceptance).
- After the run, the fastest oMLX setting per MLX model was written to `~/.omlx/model_settings.json`
  (backup: `~/.omlx/model_settings.json.before-winners.bak`).
