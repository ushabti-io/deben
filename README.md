<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/header-dark.png">
  <img alt="deben: benchmarks local models on your own tasks before they get real work. An Ushabti tool." src="docs/brand/header-light.png" width="100%">
</picture>

# deben

A deben was the ancient Egyptian unit of weight, the stone set on the scale.

Where local models earn a job before LocalRouter routes work to them. One model manifest, one results table and
one runner for every local benchmark: speed, speculative decoding, knowledge, use-case tasks, code review and
System One (decision model) checks.

Status: the code and past results are copied in, past results are imported into one table, and `--dry-run` plans
the jobs. Nothing new has been run yet.

## Layout

| Path | What |
|---|---|
| `models.yaml` | Every text model build: format, path (globs over the HF cache), role (chat or decision), tier, draft files |
| `engines.yaml` | Serving engines and their default URLs; keys come from the env var named in `token_env` |
| `suites.yaml` | Which suite runs on which tiers, roles and engines |
| `deben/` | Manifest loader, results schema (`deben/results.py`), runner (`python -m deben.run --dry-run`) |
| `suites/local-llm/` | November speed, speculative-decoding and decision harness, unchanged (`bench.py`, `spec.py`, `decide.py`, `writ_checks/`) |
| `suites/usecase/` | The 90 use-case tasks and harness, unchanged; `harness/run.py` imports `../local-llm/models.py` |
| `suites/code_review/` | Eval harness and answer key for the local PR reviewer, which lives in its own project, [ammit](https://github.com/ushabti-io/ammit) |
| `suites/systemone/` | Decision models through systemone-gateway's `bench` CLI |
| `results/results.csv` | The one results table for new runs (created on first write) |
| `results/history.csv` | Past results in the same columns (Aug 2026 agent-bench, Nov 2026 runs and oMLX sweeps); frozen, the raw logs it was built from are not in this repository |
| `runs/<run_id>/` | Raw per-run output (git-ignored) |

## Quick start

```bash
uv sync
uv run python -m deben.run --dry-run            # every (suite, model, engine) job for models on disk
uv run python -m deben.run --dry-run --all      # include builds whose files are gone
```

## Where things came from

The suites and past results were collected from earlier local benchmark work (November 2026 speed, decision and
use-case runs; an August 2026 agent bench; November 2026 oMLX sweeps). Only the combined table,
`results/history.csv`, is kept here. The devops tasks are based on a real homelab repository with its addresses
and names replaced: `192.0.2.0/24` (RFC 5737) for the LAN, `tailnet-example.ts.net` for the tailnet, `lab` for the
cluster, and `node-N` for the Proxmox hosts.

## Rules

- Measure each model on its fastest engine and config; LocalRouter then fronts that config. Record engine version.
- Never benchmark through LocalRouter with model `auto`; it can fail over to another provider.
- One large model loaded at a time, under 70 GB; `suites/local-llm/stop_all.sh` between models.
- Imported rows are tagged `source=imported:<origin>` and are never overwritten by new runs.

## License

[Apache-2.0](LICENSE).
