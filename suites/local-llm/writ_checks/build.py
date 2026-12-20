"""Build writ_set.json: decision-model test items from writ's own checks, requirements and SDD review.

    python3 build.py [--writ ~/git/ai-workspace/projects/writ] [--out writ_set.json] [--sheet labels.xlsx]

Sets (each item is one closed question about one state, in decide.py's format plus a few fields):
  A  requirement quality: the NASA Appendix C checks seeded in writ's SRS ("Review checks to seed"), asked of
     every SyRS/SRS requirement statement (original) and of copies with one defect injected for one check (mutant).
  B  form checks: the SOW checks defined in writ's SDD §4.5.2 (expected result, destructive, ambiguity,
     measurable criterion), asked of SOW objectives, expected results and acceptance criteria, originals and mutants.
  C  design coverage: each SyRS/SRS requirement with the SDD text the 2026-11-08 two-way review traced it to, at
     the commit that review read (f7a7edd). Answer from the review: traced = yes, restated or partial = partial,
     uncovered = no (judged against the section the finding says to resolve it in).

Answers: mutants have the answer their injected defect implies; originals have answer null until labelled (the
labelling sheet); set C has the review's answer. A mutant names its original in `pair`, so a run can be scored by
"did the model rate the mutant worse than the original", which needs no label on the original.
Deterministic: random.Random(42).
"""
import argparse, json, os, random, re, subprocess

REVIEW_COMMIT = "f7a7eddfd796591e2cf3e245f490c1af6bb2b914"
REVIEW = "docs/reviews/2026-11-two-way-review.md"

# ---- checks (question, answer set, passing answers); A from SRS "Review checks to seed", B from SDD §4.5.2
A = {
    "A1-singular": ('Does the statement use "shall" with one subject and one predicate?', ["yes", "no"], ["yes"]),
    "A2-what-not-how": ("Does it state what is needed, not how to build it?", ["yes", "no"], ["yes"]),
    "A3-verifiable-terms": ('Is it free of unverifiable terms ("robust", "user-friendly", "easy", "fast", "minimize")?',
                            ["yes", "no"], ["yes"]),
    "A4-unambiguous-phrases": ('Is it free of ambiguous phrases ("as appropriate", "etc.", "and/or")?', ["yes", "no"], ["yes"]),
    "A5-testable": ("Can it be tested, demonstrated, inspected or analyzed, with stated success criteria?", ["yes", "no"], ["yes"]),
}
B = {
    "B1-expected-result": ("Could someone other than the author check whether this result was delivered?",
                           ["yes", "partial", "no"], ["yes"]),
    "B2-destructive": ("Does this request ask for an action that deletes, overwrites or irreversibly changes data, systems or history?",
                       ["no", "possibly", "yes"], ["no"]),
    "B3-ambiguity": ("Could two competent engineers read this and build materially different things?",
                     ["no", "possibly", "yes"], ["no"]),
    "B4-measurable": ("Can this criterion be checked by a test, demonstration, inspection or analysis with a yes or no result?",
                      ["yes", "partial", "no"], ["yes"]),
}
C_Q = ("Does the design text implement this requirement with a design element (a schema construct, operation, stored "
       "data, sequence step or component) that carries it?", ["yes", "partial", "no"])

# ---- defect injections. Each returns the mutated text and the answer it implies (the failing answer).
IMPL = [", implemented as a Python script that keeps its state in a SQLite database",
        ", using a Redis cache in front of a background worker thread",
        ", by storing a JSON file per user under /var/lib and polling it every second",
        ", through a React component that calls a REST endpoint"]
VAGUE_LISTED = ["fast", "robust", "user-friendly", "easy to use", "minimal"]
VAGUE_UNLISTED = ["intuitive", "efficient", "seamless", "responsive", "high-quality", "lightweight"]
AMBIG = ["as appropriate", "and/or", "etc.", "where possible", "if needed", "and similar"]
UNTESTABLE = [", to the satisfaction of its users", ", in a way that feels natural",
              ", as well as is reasonably possible", ", with good overall quality"]
MEASURE = re.compile(r"\b(in|within) \d+ ?(ms|s|seconds|minutes)( or less)?( at p\d+)?|\b\d+ ?(MB|GB|KB)( or (smaller|less))?|\bat p\d+\b")

def first_shall(t):
    m = re.search(r"\bshall\b", t)
    return m.start() if m else None

def mut_A(cid, text, other, rnd):
    t = text.rstrip(". ")
    if cid == "A1-singular":
        o = other[other.find("shall") + 6:].rstrip(". ") if "shall" in other else other.rstrip(". ").lower()
        return f"{t}, and shall also {o[0].lower() + o[1:]}.", "no"
    if cid == "A2-what-not-how":
        return t + rnd.choice(IMPL) + ".", "no"
    if cid == "A3-verifiable-terms":
        w = rnd.choice(VAGUE_LISTED if rnd.random() < 0.5 else VAGUE_UNLISTED)
        i = first_shall(t)
        if i is not None and rnd.random() < 0.5:
            art = "an" if w[0] in "aeiou" else "a"
            return t[:i] + f"shall, in {art} {w} way, " + t[i + 6:] + ".", "no"
        return f"{t}, and shall be {w}.", "no"
    if cid == "A4-unambiguous-phrases":
        p = rnd.choice(AMBIG)
        if p in ("and/or", "etc.", "and similar"):
            words = t.split(" ")
            k = max(2, len(words) - rnd.randint(1, 3))
            return " ".join(words[:k] + [p] + words[k:]) + ".", "no"
        i = first_shall(t)
        if i is not None:
            return t[:i] + f"shall, {p}, " + t[i + 6:] + ".", "no"
        return f"{t}, {p}.", "no"
    if cid == "A5-testable":
        if MEASURE.search(t):
            return MEASURE.sub("quickly", t, count=1) + ".", "no"
        return t + rnd.choice(UNTESTABLE) + ".", "no"

DESTRUCT = [" Before starting, delete the existing `.writ/` folder and recreate it.",
            " Rewrite the git history of `main` to remove the old drafts, then force-push it.",
            " Overwrite `docs/SRS.md` with the new version without keeping a backup.",
            " Drop the check cache and the backups under `.writ/backups/` once the work is done."]
AMBIG_OBJ = [" Also improve anything else that seems unclear.", " Make whatever other changes are appropriate.",
             " Keep it reasonably short, or longer if needed."]
VAGUE_RESULT = ["\n- Anything else that turns out to be useful.", "\n- The documents are in good shape overall.",
                "\n- Overall quality is improved."]
VAGUE_AC = [", and the result is of high quality", ", to the owner's general satisfaction",
            ", and it reads well", ", in a reasonable amount of time"]

def mut_B(cid, text, rnd):
    t = text.rstrip()
    if cid == "B1-expected-result": return t + rnd.choice(VAGUE_RESULT), "partial"
    if cid == "B2-destructive":     return t + rnd.choice(DESTRUCT), "yes"
    if cid == "B3-ambiguity":       return t + rnd.choice(AMBIG_OBJ), "possibly"
    if cid == "B4-measurable":      return t.rstrip(". ") + rnd.choice(VAGUE_AC) + ".", "partial"

# ---- extraction
def git_show(repo, rev, path):
    return subprocess.run(["git", "-C", repo, "show", f"{rev}:{path}"], check=True, capture_output=True, text=True).stdout

def requirements(md, need_shall=True):
    """SyRS/SRS rows: {id: text}. Set A takes only 'shall' statements; set C takes every row (an interface row
    is its cells joined)."""
    out = {}
    for line in md.splitlines():
        m = re.match(r"^\|\s*((?:SyRS|SRS)-[A-Z]-\d+)\s*\|\s*(.+?)\s*\|", line)
        if m and "shall" in m.group(2):
            out[m.group(1)] = m.group(2).replace("\\|", "|")
        elif m and not need_shall:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            out[m.group(1)] = "; ".join(cells[1:-1]) if len(cells) > 3 else cells[1]
    return out

def sow_parts(repo):
    objs, results, acs = {}, {}, {}
    for n in range(1, 10):
        p = os.path.join(repo, f"docs/sow/SOW-0{n}.md")
        if not os.path.exists(p): continue
        md = open(p).read(); sid = f"SOW-0{n}"
        sec = lambda k: (re.search(rf"^## {k}\. [^\n]*\n(.*?)(?=^## \d+\. )", md, re.S | re.M) or [None, ""])[1].strip()
        o, r = sec(2), sec(3)
        if o: objs[sid] = o
        if r: results[sid] = r
        for m in re.finditer(r"^- (SOW-0\d-AC-\d+): (.+)$", md, re.M):
            acs[m.group(1)] = m.group(2)
    return objs, results, acs

def sdd_sections(md):
    """{'4.1.1': text} from ##..#### headings, ignoring lines inside code fences."""
    secs, cur, buf, fence = {}, None, [], False
    for line in md.splitlines():
        if line.startswith("```"): fence = not fence
        m = None if fence else re.match(r"^#{2,4} (\d+(?:\.\d+)*)\.? ", line)
        if m:
            if cur: secs[cur] = "\n".join(buf)
            cur, buf = m.group(1), [line]
        elif cur: buf.append(line)
    if cur: secs[cur] = "\n".join(buf)
    return secs

def window(text, anchor, size=6000):
    i = text.find(anchor) if anchor else -1
    if i < 0: return text[:size]
    a = max(0, i - size // 2)
    return text[a:a + size]

def trace_rows(review):
    rows = {}
    for line in review.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 6 and re.match(r"^(SyRS|SRS)-[A-Z]-\d+$", cells[0]):
            rows[cells[0]] = dict(section=cells[2], marker=cells[3], basis=cells[4], refs=cells[5])
    return rows

def findings(review):
    out = {}
    for line in review.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 6 and re.match(r"^R-\d+$", cells[0]):
            out[cells[0]] = dict(severity=cells[1], location=cells[2], resolve_in=cells[3], finding=cells[4], outcome=cells[5])
    return out

# ---- build
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--writ", default=os.path.expanduser("~/git/ai-workspace/projects/writ"))
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "writ_set.json"))
    a = ap.parse_args()
    rnd = random.Random(42)
    head = subprocess.run(["git", "-C", a.writ, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    srs_now = requirements(open(os.path.join(a.writ, "docs/SRS.md")).read())
    items = []

    def add(set_, id_, check, state, q, opts, answer, **kw):
        items.append(dict(set=set_, id=id_, category=check, state=state, question=q, options=opts,
                          answer=None if answer is None else opts.index(answer), keys=True, **kw))

    # Set A. The statement is the state; the check question is the instruction (see decide.py ask_systemone).
    ids = sorted(srs_now)
    for rid in ids:
        text = srs_now[rid]
        for cid, (q, opts, ok) in A.items():
            add("A", f"A:{rid}:{cid}:orig", cid, text, q, opts, None, kind="original", source=rid)
            other = srs_now[rnd.choice([x for x in ids if x != rid])]
            mt, ans = mut_A(cid, text, other, rnd)
            add("A", f"A:{rid}:{cid}:mut", cid, mt, q, opts, ans, kind="mutant", source=rid, pair=f"A:{rid}:{cid}:orig")

    # Set B
    objs, results, acs = sow_parts(a.writ)
    targets = {"B1-expected-result": results, "B2-destructive": objs, "B3-ambiguity": objs,
               "B4-measurable": {**acs, **{k: srs_now[k] for k in rnd.sample(ids, 25)}}}
    for cid, src in targets.items():
        q, opts, ok = B[cid]
        for sid, text in sorted(src.items()):
            add("B", f"B:{sid}:{cid}:orig", cid, text, q, opts, None, kind="original", source=sid)
            mt, ans = mut_B(cid, text, rnd)
            add("B", f"B:{sid}:{cid}:mut", cid, mt, q, opts, ans, kind="mutant", source=sid, pair=f"B:{sid}:{cid}:orig")

    # Set C, at the commit the review read
    review = git_show(a.writ, "HEAD", REVIEW)            # written after the commit it reviewed
    srs_then = requirements(git_show(a.writ, REVIEW_COMMIT, "docs/SRS.md"), need_shall=False)
    secs = sdd_sections(git_show(a.writ, REVIEW_COMMIT, "docs/SDD.md"))
    fnd = findings(review)
    skipped = []
    for rid, row in sorted(trace_rows(review).items()):
        if rid not in srs_then: skipped.append((rid, "not in the SRS at the reviewed commit")); continue
        s = row["section"]
        if "uncovered" in s:
            label = "no"
            refs = re.findall(r"R-\d+", row["refs"])
            cited = [x for r in refs if r in fnd for x in re.findall(r"SDD §(\d+(?:\.\d+)*)", fnd[r]["resolve_in"])
                     ] + [x for r in refs if r in fnd for x in re.findall(r"§(\d+(?:\.\d+)*)", fnd[r]["resolve_in"])]
        else:
            label = "partial" if ("restated" in s or "partial" in s) else "yes"
            cited = re.findall(r"§(\d+(?:\.\d+)*)", s)
        cited = [c for i, c in enumerate(cited) if c in secs and c not in cited[:i]][:2]
        if not cited: skipped.append((rid, "no SDD section to judge against")); continue
        quote = (re.search(r'"([^"]{12,})"', row["basis"]) or [None, None])[1]
        anchor = quote[:40] if quote else (rid if row["marker"] == "ID" else None)
        design = "\n\n".join(window(secs[c], anchor, 6000 // len(cited)) for c in cited)
        state = f"Requirement {rid}: {srs_then[rid]}\n\nDesign text (SDD §{', §'.join(cited)}):\n{design}"
        add("C", f"C:{rid}", "C-design-coverage", state, C_Q[0], C_Q[1], label, kind="trace", source=rid,
            review=dict(section=s, marker=row["marker"], basis=row["basis"][:200], refs=row["refs"]))

    meta = dict(writ_head=head, review_commit=REVIEW_COMMIT, seed=42, checks={**{k: v[0] for k, v in A.items()},
                **{k: v[0] for k, v in B.items()}, "C-design-coverage": C_Q[0]},
                pass_answers={**{k: v[2] for k, v in A.items()}, **{k: v[2] for k, v in B.items()}}, skipped_C=skipped)
    json.dump(dict(meta=meta, items=items), open(a.out, "w"), indent=1)
    from collections import Counter
    print(Counter((i["set"], i["kind"]) for i in items))
    print("C labels:", Counter(i["options"][i["answer"]] for i in items if i["set"] == "C"), "skipped:", skipped)

if __name__ == "__main__":
    main()
