"""Labelling sheet for the maintainer's gold answers on original (unmutated) items.

    python3 labels.py make  [--n 50]   -> labels.xlsx (50 originals: 7 per A check, 3-4 per B check)
    python3 labels.py merge            -> writes each filled answer into writ_set.json as the item's answer
                                          (answer_source "owner"), so decide.py scores it

Only originals are sampled: mutants and set C already have answers. Deterministic: random.Random(7).
"""
import json, os, random, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
SET = os.path.join(HERE, "writ_set.json")
XLSX = os.path.join(HERE, "labels.xlsx")
QUOTA = {"A1-singular": 7, "A2-what-not-how": 7, "A3-verifiable-terms": 7, "A4-unambiguous-phrases": 7,
         "A5-testable": 7, "B1-expected-result": 3, "B2-destructive": 4, "B3-ambiguity": 4, "B4-measurable": 4}

def make():
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
    from openpyxl.worksheet.datavalidation import DataValidation
    d = json.load(open(SET)); rnd = random.Random(7)
    by = defaultdict(list)
    for it in d["items"]:
        if it["kind"] == "original": by[it["category"]].append(it)
    used, rows = set(), []
    for cid, n in QUOTA.items():
        pool = [i for i in by[cid] if i["source"] not in used]
        if len(pool) < n: pool = by[cid]          # few SOWs: the same text may be asked a different check
        for it in rnd.sample(pool, min(n, len(pool))):
            used.add(it["source"]); rows.append(it)
    rnd.shuffle(rows)

    F = "Arial"; head = Font(name=F, bold=True, color="FFFFFF"); body = Font(name=F, size=10)
    fill_head = PatternFill("solid", fgColor="44546A"); fill_in = PatternFill("solid", fgColor="FFFF00")
    thin = Side(style="thin", color="BFBFBF"); box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")
    wb = Workbook()

    ws0 = wb.active; ws0.title = "Instructions"
    lines = [
        ("Labelling sheet: writ checks", True),
        ("", False),
        ("Fill in the yellow cells on the Labels sheet only: column F (your answer, pick from the list) and, if useful, column G (a note).", False),
        ("Answer each check as writ would want a reviewer to answer it, judging only the text in column E.", False),
        ("Leave column F empty if you can't decide; an empty answer is skipped, not scored.", False),
        ("When done, save the file in place and run: python3 labels.py merge", False),
        ("", False),
        ("Why: the test's defect-injected copies already have answers. These 50 originals tell us how often each model raises a false alarm on real text.", False),
        ("Item IDs in column B tie each row back to writ_set.json; please don't edit columns A to E.", False),
        ("", False),
        ("Example of a filled row (not on the Labels sheet):", True),
    ]
    for r, (t, b) in enumerate(lines, 1):
        c = ws0.cell(row=r, column=1, value=t); c.font = Font(name=F, bold=b, size=12 if r == 1 else 10)
    ex_hdr = ["#", "Item ID", "Check", "Question", "Text to judge", "Your answer", "Note"]
    ex = ["0", "A:SRS-Q-04:A3-verifiable-terms:orig", "A3-verifiable-terms",
          'Is it free of unverifiable terms ("robust", "user-friendly", "easy", "fast", "minimize")?',
          "Each release binary shall be 20 MB or smaller.", "yes", "Has a number, no vague terms."]
    for j, (h, v) in enumerate(zip(ex_hdr, ex), 1):
        a = ws0.cell(row=12, column=j, value=h); a.font = head; a.fill = fill_head
        b = ws0.cell(row=13, column=j, value=v); b.font = body; b.alignment = wrap; b.border = box
    ws0.column_dimensions["A"].width = 6
    for col, w in zip("BCDEFG", (30, 22, 40, 50, 12, 30)): ws0.column_dimensions[col].width = w
    ws0.row_dimensions[13].height = 45

    ws = wb.create_sheet("Labels")
    hdr = ["#", "Item ID", "Check", "Question", "Text to judge", "Your answer", "Note"]
    for j, h in enumerate(hdr, 1):
        c = ws.cell(row=1, column=j, value=h); c.font = head; c.fill = fill_head; c.alignment = wrap
    ws.cell(row=1, column=9, value="Labelled").font = Font(name=F, bold=True)
    ws.cell(row=2, column=9, value=f"=COUNTA(F2:F{len(rows) + 1})&\" of {len(rows)}\"").font = body
    dvs = {}
    for r, it in enumerate(rows, 2):
        vals = [r - 1, it["id"], it["category"], it["question"], it["state"], None, None]
        for j, v in enumerate(vals, 1):
            c = ws.cell(row=r, column=j, value=v); c.font = body; c.alignment = wrap; c.border = box
        ws.cell(row=r, column=6).fill = fill_in; ws.cell(row=r, column=7).fill = fill_in
        key = ",".join(it["options"])
        if key not in dvs:
            dvs[key] = DataValidation(type="list", formula1=f'"{key}"', allow_blank=True,
                                      error="Pick one of: " + key, errorTitle="Not in the answer set")
            ws.add_data_validation(dvs[key])
        dvs[key].add(f"F{r}")
        ws.row_dimensions[r].height = max(30, min(200, 15 * (len(it["state"]) // 70 + 1)))
    for col, w in zip("ABCDEFGI", (5, 34, 22, 40, 70, 13, 30, 12)): ws.column_dimensions[col].width = w
    ws.freeze_panes = "C2"
    wb.active = 1
    wb.save(XLSX)
    print(f"{XLSX}: {len(rows)} rows")

def merge():
    from openpyxl import load_workbook
    ws = load_workbook(XLSX, data_only=True)["Labels"]
    d = json.load(open(SET)); by = {i["id"]: i for i in d["items"]}
    n = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        iid, ans, note = row[1], row[5], row[6]
        if not iid or ans in (None, ""): continue
        it = by[iid]; ans = str(ans).strip().lower()
        if ans not in it["options"]: sys.exit(f"{iid}: '{ans}' is not one of {it['options']}")
        it["answer"] = it["options"].index(ans); it["answer_source"] = "owner"
        if note: it["label_note"] = str(note)
        n += 1
    json.dump(d, open(SET, "w"), indent=1)
    print(f"merged {n} labels into {SET}")

if __name__ == "__main__":
    {"make": make, "merge": merge}[sys.argv[1] if len(sys.argv) > 1 else "make"]()
