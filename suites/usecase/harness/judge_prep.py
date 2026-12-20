"""Build blind judging packets from results/*.jsonl.

For every task that needs a judge (anything whose check is not fully automatic, plus convention rubrics), write
judge/packets/<usecase>/<task>.md with the question, the reference, the rubric and every candidate's answer under a
random label (A, B, C, ...). The label -> candidate key goes to judge/keys/<task>.json, which judges never see.
Usage: python3 harness/judge_prep.py   (then judges write judge/scores/<task>.json)
"""
import glob, json, os, random, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASKS = os.path.join(ROOT, "tasks")
J = os.path.join(ROOT, "judge")
JUDGED = {"judge", "judge+citations", "plist-lint+judge", "shellcheck+judge", "inklecate+judge", "npc-json+judge",
          "kubeconform", "ansible-lint", "tofu-fmt-validate"}      # generation tasks: judge scores convention adherence

def load_tasks():
    out = {}
    for f in glob.glob(os.path.join(TASKS, "*.jsonl")):
        if f.endswith("games_ffxiv.jsonl"): continue
        for l in open(f):
            if l.strip():
                t = json.loads(l); out[t["id"]] = t
    return out

def para_text(task, ids):
    """Paragraph text for the given ids from the task's corpus files (so the judge can check citations)."""
    want = set(ids); found = {}
    for c in task.get("context", []):
        p = os.path.join(TASKS, c)
        if not os.path.isfile(p): continue
        for line in open(p, errors="replace"):
            m = re.match(r"^\[([A-Z]+\d+)\]\s*(.*)", line)
            if m and m.group(1) in want: found[m.group(1)] = m.group(2)[:1200]
    return found

def main(seed=20261107):
    rnd = random.Random(seed)
    tasks = load_tasks()
    res = {}
    for f in glob.glob(os.path.join(ROOT, "results", "*.jsonl")):
        for l in open(f):
            r = json.loads(l)
            if r.get("status") == "ok": res.setdefault(r["task"], []).append(r)
    os.makedirs(os.path.join(J, "keys"), exist_ok=True); os.makedirs(os.path.join(J, "scores"), exist_ok=True)
    n = 0
    for tid, rows in sorted(res.items()):
        t = tasks.get(tid)
        if not t or t["kind"] != "prompt" or t["check"]["type"] not in JUDGED: continue
        rnd.shuffle(rows)
        labels = [chr(65 + i) for i in range(len(rows))]
        key = {lab: r["cand"] for lab, r in zip(labels, rows)}
        d = os.path.join(J, "packets", t["usecase"]); os.makedirs(d, exist_ok=True)
        lines = [f"# Task {tid} ({t['usecase']}{' / ' + t['subcase'] if t.get('subcase') else ''})", ""]
        if t.get("system"): lines += ["## System prompt given to the model", t["system"], ""]
        q = t["prompt"]
        if t.get("context"): q = f"[The model was also given these documents: {', '.join(t['context'])}]\n\n" + q
        lines += ["## Question", q, "", "## Reference answer", str(t.get("reference", "(none: judge on the rubric)")), ""]
        if t.get("must_include"): lines += ["## Must include", *[f"- {x}" for x in t["must_include"]], ""]
        lines += ["## Rubric", t.get("rubric", ""), ""]
        if t["check"]["type"] in {"kubeconform", "ansible-lint", "tofu-fmt-validate"}:
            lines += ["Note: a validator already checked syntax/schema (result shown per answer). Score CORRECTNESS and REPO-CONVENTION "
                      "adherence against the reference and rubric, not formatting.", ""]
        sup = t.get("supporting_paragraphs") or []
        if sup:
            pt = para_text(t, sup)
            lines += ["## Supporting paragraphs (from the source the model read)", *[f"[{k}] {v}" for k, v in pt.items()], ""]
        lines += ["## Answers"]
        for lab, r in zip(labels, rows):
            c = r.get("check") or {}
            auto = "" if c.get("passed") is None and c.get("type") != "citations" else f"(automatic check: {'passed' if c.get('passed') else 'failed'}; {str(c.get('detail', ''))[:200]})"
            if t["check"]["type"] == "judge+citations": auto = f"(citation check: {c.get('detail', '')})"
            out = r.get("output", "")
            if len(out) > 9000: out = out[:9000] + "\n[... answer truncated for judging ...]"
            lines += ["", f"### Answer {lab} {auto}", "````", out, "````"]
        open(os.path.join(d, f"{tid}.md"), "w").write("\n".join(lines) + "\n")
        json.dump(key, open(os.path.join(J, "keys", f"{tid}.json"), "w"))
        n += 1
    print(n, "packets")

if __name__ == "__main__":
    main()
