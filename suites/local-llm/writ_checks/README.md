# writ checks: decision-model test for writ's System One runner

What I tried: test System One models on the checks writ will actually ask (SRS §3.11, SDD §4.5.2), using writ's
own requirements and its 2026-11-08 two-way review. Results: pending (see "Run").

| File | What |
|---|---|
| `build.py` → `writ_set.json` | Builds the items from the writ repo (deterministic, seed 42) |
| `labels.py`, `labels.xlsx` | 50 originals for the maintainer to label; `labels.py merge` writes the answers into `writ_set.json` |
| `score.py` → `writ_score.csv` | Pair win rate, mutant recall, false alarms on labelled originals, set C accuracy and macro F1 |
| `latency.py` → `latency_results.csv` | Field-level timing: one request with all 5 A checks, new / edited / repeated statement |

## Sets (1,303 items)

| Set | Check(s) | Items | Answers from |
|---|---|---|---|
| A | NASA Appendix C checks seeded in the SRS: A1 singular, A2 what-not-how, A3 verifiable terms, A4 ambiguous phrases, A5 testable | 107 SyRS/SRS "shall" statements × 5 checks, original + one mutant each (1,070) | Mutant: the injected defect. Original: the maintainer's labels (35 of them) |
| B | SDD §4.5.2 SOW checks: B1 expected result, B2 destructive, B3 ambiguity, B4 measurable criterion | 5 objectives, 5 expected results, 15 SOW acceptance criteria + 25 SRS rows as criteria, original + mutant (110) | As A (15 labels) |
| C | Design coverage: does the SDD text implement the requirement (yes / partial / no) | 123 SyRS/SRS rows with the SDD section(s) the review traced them to, at commit `f7a7edd` | The review: traced = yes (98), restated or partial = partial (15), uncovered = no (10) |

Main measure for A and B: **pair win rate**, the share of pairs where the model gives the mutant a higher
probability of failing than the original. It needs no label on the original, so the 50 labels only add the
false-alarm rate. Caveats: B2 and B3 have 5 pairs each (writ has 5 SOWs), too few to compare models on; the
mutations are templated, so a model can learn their surface; set C's answers are one reviewer's (a Claude session,
with the maintainer's recorded outcomes), and 10 "no" rows is a small class.

## Run (on the Mac)

```bash
cd ~/git/ai-education/benchmarks/local-llm
python3 writ_checks/build.py                       # only if writ's docs changed; labels must be merged again
python3 writ_checks/labels.py merge                # after filling labels.xlsx
# Unsloth running:
python3 decide.py --set writ_checks/writ_set.json --only clef:unsloth,kev-4b:unsloth
# Unsloth stopped:
python3 decide.py --set writ_checks/writ_set.json --only knowline-31b:Q4_K_S     # knowline + knowline-once
python3 writ_checks/score.py
# timing (start the server first):
bash knowline/serve_knowline_gguf.sh <KnowLine GGUF> 8080 &
python3 writ_checks/latency.py --url http://127.0.0.1:8080 --label knowline-q4
EXTRA_ARGS=--no-read-twice bash knowline/serve_knowline_gguf.sh <KnowLine GGUF> 8080 &
python3 writ_checks/latency.py --url http://127.0.0.1:8080 --label knowline-q4-once
python3 writ_checks/latency.py --url http://127.0.0.1:8888 --model clef --token "$UNSLOTH_TOKEN" --label clef-unsloth
```

Ceiling: 2 s per field after the 500 ms debounce (maintainer, 2026-11-10).
