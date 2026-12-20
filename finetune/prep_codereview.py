# /// script
# requires-python = ">=3.10"
# dependencies = ["pyarrow>=15", "huggingface_hub>=0.24"]
# ///
"""Turn ronantakizawa/github-codereview into mlx_lm.lora chat JSONL in the code_review harness format.

Each training example looks like one "general" pass of local_review.py (projects/local-review): the same
system prompt, a user message built by review_prompts.user_prompt, and an assistant reply in the
harness's {"findings": [...]} JSON. Negative rows ("No issues found.") become {"findings": []}.

Variants:
  filtered    only comment types that point at defects (default: bug, security, performance,
              suggestion) at or above --min-quality, plus negatives. This follows the nit rule:
              nits, style, questions and praise are dropped.
  unfiltered  a random sample of every comment type, same size and negative share, as the control.

Usage (on the Mac, from the proving-ground root):
  uv run finetune/prep_codereview.py stats
  uv run finetune/prep_codereview.py build --variant filtered   --train-n 4000 --out finetune/data/filtered
  uv run finetune/prep_codereview.py build --variant unfiltered --train-n 4000 --out finetune/data/unfiltered

The output folder holds train.jsonl, valid.jsonl, test.jsonl (what mlx_lm.lora --data expects) and
manifest.json (filters, seed, counts). The dataset is downloaded once into the Hugging Face cache.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The reviewer lives in its own project; this benchmark imports it from there.
# LOCAL_REVIEW_HOME overrides the default checkout path.
LOCAL_REVIEW_HOME = Path(os.environ.get("LOCAL_REVIEW_HOME", Path.home() / "git/ai-workspace/projects/local-review"))
if not (LOCAL_REVIEW_HOME / "local_review.py").is_file():
    sys.exit(f"local-review not found at {LOCAL_REVIEW_HOME}; set LOCAL_REVIEW_HOME")
sys.path.insert(0, str(LOCAL_REVIEW_HOME))
import review_prompts as RP

DATASET = "ronantakizawa/github-codereview"
SPLITS = {"train": "train", "valid": "validation", "test": "test"}
DEFAULT_LANGS = "Python,Shell,JavaScript,TypeScript,Rust"
DEFAULT_TYPES = "bug,security,performance,suggestion"
# Repos whose PRs are in the proving-ground answer key. Never train on them.
EXCLUDE_OWNERS = {"edkarlsson", "ushabti-io"}

CATEGORY = {"bug": "correctness", "security": "security", "performance": "concurrency"}
SEVERITY = {"security": "high", "bug": "medium", "performance": "medium"}
COLUMNS = ["before_code", "reviewer_comment", "diff_context", "file_path", "comment_line", "language",
           "quality_score", "comment_type", "is_negative", "pr_title", "pr_number", "repo_name"]
DUPES: dict[str, int] = {}


def load_split(split: str, parquet_dir: str | None) -> list[dict]:
    import pyarrow.parquet as pq

    if parquet_dir:
        files = sorted(Path(parquet_dir).glob(f"**/{split}-*.parquet"))
    else:
        from huggingface_hub import snapshot_download

        local = snapshot_download(DATASET, repo_type="dataset", allow_patterns=[f"data/{split}/*.parquet"])
        files = sorted(Path(local).glob(f"data/{split}/*.parquet"))
    if not files:
        sys.exit(f"no parquet files for split {split!r}")
    # data/train holds two shard sets (-of-00003 and -of-00004) that overlap, so drop duplicate rows.
    rows: list[dict] = []
    seen: set[tuple] = set()
    for f in files:
        for r in pq.read_table(f, columns=COLUMNS).to_pylist():
            key = (r["repo_name"], r["pr_number"], r["file_path"], r["comment_line"], r["reviewer_comment"],
                   r["before_code"])
            if key not in seen:
                seen.add(key)
                rows.append(r)
    DUPES[split] = sum(pq.read_metadata(f).num_rows for f in files) - len(rows)
    return rows


def keep_row(r: dict, langs: set[str] | None) -> bool:
    owner = (r.get("repo_name") or "").split("/")[0].lower()
    if owner in EXCLUDE_OWNERS:
        return False
    if langs is not None and r.get("language") not in langs:
        return False
    return bool(r.get("before_code") and r.get("diff_context"))


def numbered(code: str) -> str:
    return "\n".join(f"{i}| {line}" for i, line in enumerate(code.split("\n"), 1))


def finding(r: dict) -> dict:
    lines = r["before_code"].split("\n")
    line = int(r["comment_line"] or 1)
    evidence = lines[line - 1].strip() if 1 <= line <= len(lines) else ""
    comment = r["reviewer_comment"].strip()
    first = comment.split("\n", 1)[0].strip().rstrip(".")
    title = first if 0 < len(first) <= 100 else (first[:97] + "...")
    ctype = r.get("comment_type") or ""
    return {
        "file": r["file_path"],
        "line": line,
        "severity": SEVERITY.get(ctype, "low"),
        "category": CATEGORY.get(ctype, "correctness"),
        "title": title or "Review comment",
        "body": comment,
        "evidence": evidence,
        "confidence": round(float(r.get("quality_score") or 0.5), 2),
    }


def example(r: dict) -> dict:
    files = f"--- {r['file_path']} (excerpt)\n{numbered(r['before_code'])}"
    diff = f"--- a/{r['file_path']}\n+++ b/{r['file_path']}\n{r['diff_context']}"
    user = RP.user_prompt(RP.PASSES["general"], r.get("pr_title") or "", "", diff, files, "")
    reply = {"findings": [] if r["is_negative"] else [finding(r)]}
    return {"messages": [
        {"role": "system", "content": RP.SYSTEM},
        {"role": "user", "content": user},
        {"role": "assistant", "content": json.dumps(reply, ensure_ascii=False)},
    ]}


def select(rows: list[dict], a: argparse.Namespace, n: int, rng: random.Random) -> list[dict]:
    langs = None if a.languages == "all" else set(a.languages.split(","))
    rows = [r for r in rows if keep_row(r, langs)]
    rows = [r for r in rows if len(r["before_code"]) + len(r["diff_context"]) <= a.max_chars]
    neg = [r for r in rows if r["is_negative"]]
    pos = [r for r in rows if not r["is_negative"]]
    if a.variant == "filtered":
        types = set(a.types.split(","))
        pos = [r for r in pos if r["comment_type"] in types and (r["quality_score"] or 0) >= a.min_quality]
    n_neg = round(n * a.neg_share)
    n_pos = n - n_neg
    if len(pos) < n_pos or len(neg) < n_neg:
        print(f"  warning: asked for {n_pos} positives and {n_neg} negatives, "
              f"have {len(pos)} and {len(neg)}; shrinking and keeping the negative share", file=sys.stderr)
        n_pos = min(n_pos, len(pos), round(len(neg) * (1 - a.neg_share) / max(a.neg_share, 1e-9)))
        n_neg = min(len(neg), round(n_pos * a.neg_share / (1 - a.neg_share)))
    rng.shuffle(pos)
    rng.shuffle(neg)
    out = pos[:n_pos] + neg[:n_neg]
    rng.shuffle(out)
    return out


def cmd_stats(a: argparse.Namespace) -> None:
    for name, split in SPLITS.items():
        rows = load_split(split, a.parquet_dir)
        langs = collections.Counter(r["language"] for r in rows)
        types = collections.Counter(r["comment_type"] for r in rows if not r["is_negative"])
        hq = collections.Counter(r["comment_type"] for r in rows
                                 if not r["is_negative"] and (r["quality_score"] or 0) >= a.min_quality)
        print(f"\n== {name} ({split}): {len(rows)} unique rows ({DUPES.get(split, 0)} duplicates dropped), "
              f"{sum(r['is_negative'] for r in rows)} negatives")
        print("  top languages:", ", ".join(f"{k} {v}" for k, v in langs.most_common(10)))
        print(f"  comment types (all / quality >= {a.min_quality}):")
        for t, v in types.most_common():
            print(f"    {t:12} {v:7} / {hq.get(t, 0)}")


def cmd_build(a: argparse.Namespace) -> None:
    rng = random.Random(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sizes = {"train": a.train_n, "valid": a.valid_n, "test": a.test_n}
    manifest: dict = {"dataset": DATASET, "variant": a.variant, "seed": a.seed, "languages": a.languages,
                      "types": a.types if a.variant == "filtered" else "all",
                      "min_quality": a.min_quality if a.variant == "filtered" else None,
                      "neg_share": a.neg_share, "max_chars": a.max_chars, "splits": {}}
    for name, split in SPLITS.items():
        chosen = select(load_split(split, a.parquet_dir), a, sizes[name], rng)
        with open(out / f"{name}.jsonl", "w", encoding="utf-8") as f:
            f.writelines(json.dumps(example(r), ensure_ascii=False) + "\n" for r in chosen)
        manifest["splits"][name] = {
            "rows": len(chosen),
            "duplicates_dropped_from_source": DUPES.get(split, 0),
            "negatives": sum(r["is_negative"] for r in chosen),
            "languages": dict(collections.Counter(r["language"] for r in chosen).most_common()),
            "types": dict(collections.Counter(r["comment_type"] for r in chosen).most_common()),
        }
        print(f"{name}: {len(chosen)} rows -> {out / (name + '.jsonl')}")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parquet-dir", help="read local parquet files instead of downloading")
    ap.add_argument("--min-quality", type=float, default=0.6)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats", help="counts by split, language and comment type")
    b = sub.add_parser("build", help="write train/valid/test JSONL")
    b.add_argument("--variant", choices=["filtered", "unfiltered"], required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--train-n", type=int, default=4000)
    b.add_argument("--valid-n", type=int, default=300)
    b.add_argument("--test-n", type=int, default=300)
    b.add_argument("--languages", default=DEFAULT_LANGS, help='comma list, or "all"')
    b.add_argument("--types", default=DEFAULT_TYPES, help="comment types kept by --variant filtered")
    b.add_argument("--neg-share", type=float, default=0.3, help="share of no-findings examples")
    b.add_argument("--max-chars", type=int, default=12000, help="skip rows whose code + diff is longer")
    b.add_argument("--seed", type=int, default=17)
    a = ap.parse_args()
    {"stats": cmd_stats, "build": cmd_build}[a.cmd](a)


if __name__ == "__main__":
    main()
