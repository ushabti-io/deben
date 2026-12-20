"""proving-ground runner. Phase 1 only implements --dry-run: the plan of (suite, model, engine) jobs.

  uv run python -m deben.run --dry-run            # every job, with missing models marked
  uv run python -m deben.run --dry-run --tier A   # one tier
"""
from __future__ import annotations

import argparse
import sys

from . import manifest


def plan(tiers: set[str] | None, include_missing: bool) -> list[tuple[str, manifest.Model, str]]:
    engines, suites = manifest.engines(), manifest.suites()
    jobs = []
    for sname, s in suites.items():
        for m in manifest.models():
            if m.tier not in s["tiers"] or m.role not in s["roles"]:
                continue
            if tiers and m.tier not in tiers:
                continue
            if not m.present and not include_missing:
                continue
            for e in manifest.engines_for(m, s, engines):
                jobs.append((sname, m, e))
    return jobs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="deben.run", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="list jobs; run nothing")
    ap.add_argument("--tier", action="append", help="only these tiers (repeatable)")
    ap.add_argument("--all", action="store_true", help="include models whose files are not on disk")
    a = ap.parse_args(argv)
    if not a.dry_run:
        print("Only --dry-run exists in phase 1; run suites with their own scripts for now.", file=sys.stderr)
        return 2
    jobs = plan(set(a.tier) if a.tier else None, a.all)
    width = max((len(m.id) for _, m, _ in jobs), default=10)
    for s, m, e in jobs:
        flag = "" if m.present else "  [missing]"
        print(f"{s:12} {m.tier:11} {m.id:{width}}  {e}{flag}")
    ms = manifest.models()
    print(f"\n{len(jobs)} jobs. Models: {sum(m.present for m in ms)} of {len(ms)} on disk "
          f"({sum(m.present and m.tier != 'archive' for m in ms)} in tiers A to C).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
