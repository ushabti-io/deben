# code_review suite

Benchmarks the local reviewer against a labelled answer key. The reviewer itself (`local_review.py`,
`review_prompts.py`, `docs_checks.py`) is its own project, [ammit](https://github.com/ushabti-io/ammit) (formerly
local-review). `eval_harness.py` imports it from a clone, by default `~/git/ai-workspace/projects/local-review`;
set `LOCAL_REVIEW_HOME` to your ammit clone if it lives elsewhere. The prompt version a run
used is whatever that checkout holds, so note its commit with each result.

The old copies are in `_moved_to_local_review/` and can be deleted.

## Eval harness (A/B on your own PRs)

```bash
# 1. Draft an answer key from comments reviewers already left
python eval_harness.py harvest 12 15 23 --repo ~/src/myrepo --authors copilot,codex

# 2. Edit cases.json: set "valid": true for real defects, false for noise. This step is the benchmark.

# 3. Describe the models (copy models.example.json to models.json), then run
python eval_harness.py run --pause                 # --pause waits so you can swap the model loaded in Unsloth Studio
python eval_harness.py run --judge qwen3.8-27b-8bit  # semantic matching instead of line proximity
```

Each case reviews the commit a comment was originally written on, so later fixes in the PR do not hide it.
Outputs in `eval-results/<timestamp>/`: `summary.md`, per-model JSON, and `<model>-unmatched.md`.

Reading the numbers:
- Recall is against your labelled defects only.
- Precision is a lower bound; unmatched findings may be real bugs the key missed. Skim the unmatched file.
- Without `--judge`, a match means same file within 5 lines, which can over-count.
- With `--judge`, a local model grades local models. Spot-check its matches.
- 15 to 20 cases gives a direction, not a statistically tight ranking. Run twice to see variance.

## The proving-ground answer key (harvested 2026-12-13)

`cases.json` holds 53 cases from 23 merged PRs across ffxiv-live-map, locus, homelab-iac, systemone-gateway, writ
and dotfiles: 228 inline comments by gemini-code-assist (99), Copilot (73) and Codex (56). Replies and comments
without a line anchor are left out. Each case's `repo` is the local checkout path on the Mac.

1. Label: `uv run --with openpyxl python labels.py export cases.json labels.xlsx` (already done once), fill the
   `valid` column with yes / no / skip, then `uv run --with openpyxl python labels.py merge cases.json labels.xlsx`.
   The `hint` column (reply said fixed, or the file changed later in the PR) is a guess to speed you up, not a label.
2. Copy `models.example.json` to `models.json`, set the model ids, and run
   `python eval_harness.py run --cases cases.json --pause`.

## Running the Tier A benchmark on this Mac

`models.json` holds the two Tier A reviewers; `models-round2.json` holds extra builds to compare later.

| Entry | Served by | Route | Model id |
|---|---|---|---|
| `qwen3.8-27b-q8kxl-splash` | oMLX → Splash (DFlash2 draft always on) | straight to oMLX, `:9111`, streamed | `Qwen3.8-27B-UD-Q8_K_XL` |
| `qwen4-35b-a3b-q4kxl` | Unsloth Studio (llama-server) | straight to Studio, `:8888`, streamed | `unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL` |

Benchmarks call the engines directly, not LocalRouter (see the 300 s cutoff below). Endpoints and keys per engine
are in `../../engines.yaml`.

Two keys, both read from 1Password at run time and never written to a file (the LocalRouter key is only
needed for entries that still go through LocalRouter):

```bash
cd ~/git/deben/suites/code_review && \
OMLX_API_KEY="$(op read 'op://Homelab/sp4appc67cj5u32r4vvkdrxf7m/credential')" \
UNSLOTH_API_KEY="$(op read 'op://Homelab/Unsloth Desktop/api-token')" \
python3 eval_harness.py run --cases smoke-cases.json --out eval-results/smoke
```

Swap `smoke-cases.json` for `cases.json` for the full run, or `--models models-round2.json` for round 2.
Run it from Terminal or iTerm: `op` cannot reach 1Password from inside the Claude app.

Things learned getting this to work (2026-12-14):

- **Stop and resume.** Results are saved after every case, so Ctrl-C loses only the case in progress. Add `--resume`
  to the same command to continue the newest run under `--out` (or `--resume DIR`). Finished cases are kept; partial
  and failed ones are reviewed again unless you add `--resume-keep-partial`. The old results file is copied aside first.
- **Load/unload hooks.** Each entry has optional `load` / `unload` blocks (`url`, `body`, `api_key_env`, `timeout`,
  `ok_status`). The harness loads a model before its cases and unloads it after, so only one is in memory.
  oMLX: `POST /v1/models/{id}/load|unload`. Unsloth Studio: `POST /models/load|unload` with `{"model": id}`.
  Both block until done. A failed load skips that model and shows `load failed` in the summary.
  `--no-lifecycle` ignores the hooks; `--pause` is still there for manual swaps.
- **LocalRouter cuts provider requests at 300 s, streamed or not**, and 0.0.207 has no setting for it. A pass that
  runs longer fails (retried once, then the case is marked partial). `probe_stream.py` showed a stream still sending
  cut at 303 s with "operation timed out". The 27B thinks for 13k to 21k tokens on hard passes, so even on Splash
  (about 55 tok/s) many passes run past 300 s. For the benchmark it talks to oMLX directly.
- **Open issue for real reviews:** the reviewer has to go through LocalRouter in normal use, so with the 27B any
  pass longer than 5 minutes fails there. Options: a LocalRouter release with a configurable timeout, a lower
  thinking budget for the 27B, or the reviewer talking to oMLX directly.
- **Streaming** is on by default (`stream`, `idle_timeout` per model; `--no-stream`). The idle limit has to cover
  prompt reading: an 83k-token prompt took Splash 158 s before the first token, so the 27B uses 600 s.
- **Unsloth Studio "auto" context on a Mac** stops at 65,536 for most models (Qwen4 gets 262,144 with
  `--kv-unified`, shared by its 4 slots). Set the context explicitly for long-context runs.
- **Unsloth ids need the provider prefix.** LocalRouter reads the part before the first `/` as the provider, so
  `unsloth/...` looked for a provider called `unsloth`. Prefix with the provider name (`Unsloth/unsloth/...`).
  oMLX ids use `--` and need no prefix.
- **oMLX only advertises GGUFs Splash can run.** Splash supports Qwen3.8-27B, Qwen3.6-35B-A3B, Qwen3.8-Flash-Next,
  Qwen3.5-122B-A10B and Flint. Qwen4 GGUFs show in oMLX's Manager but not in its API, so not in LocalRouter.
  Qwen4 on oMLX means the MLX build (`unsloth--Qwen4-35B-A3B-MLX-4bit`, a mixed 4/5/8-bit quant, 34 GB).
- **max_tokens 32768.** Both models think before answering; at 8192 many passes ran out and returned no JSON.
  A pass like that now counts as a failed pass, so it shows up in the summary.
- **`config`** in each entry records the launch settings and is copied into every result.
