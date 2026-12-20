"""Decision-model test: accuracy, calibration and latency on a fixed multiple-choice set.

Set: decision_set.json, 100 MMLU-Pro (test split) + 100 RACE-high (test split) questions, seed 42.

Two ways of asking, both through llama-server so every model runs on the same engine:
  systemone : models whose GGUF carries decision metadata (Kev-9B). POST /v1/systemone with the passage as
              `state` and the options as `criteria`; the model's own head returns calibrated probabilities.
  letters   : every other model. The chat template is applied, the assistant turn is opened with "Answer: (",
              and the probability of each option letter as the next token is read (no text is generated).
              Each question is read twice, options as given and rotated by half, and the two log-probability
              vectors are averaged (a rotation, not the KnowLine/FlexDM "read twice", which repeats the input).
  unsloth   : a running Unsloth server (UNSLOTH_URL), POST /v1/systemone with "model" set per UNSLOTH below; Unsloth
              loads (or downloads) the model on the first request. Runs the original safetensors, not a GGUF, so its
              latency is not comparable with the llama-server rows.
  localrouter: LocalRouter gateway (LOCALROUTER_URL, key LOCALROUTER_KEY), POST /v1/systemone with "model" =
              "provider/model" as given by --localrouter. The x-localrouter-systemone-backend header (native,
              letter_logprobs or json) goes to the note column, so an emulated answer is never mistaken for a native one.
              Rows are stored under model "lr:<provider/model>".
  knowline  : KnowLine-31B's own front end (knowline/knowline_server.py, PelaAI Gen1.5 + a llama-server backend):
              its prompt layout, read twice (input written twice, up to 3,000 tokens), label-token readout and
              temperatures.json, on the same GGUF through llama-server. Asked through /v1/systemone like systemone.

Metrics per model and set: accuracy, multi-class Brier score, ECE (10 equal-width confidence bins),
and latency per question (wall time of all requests for that question).
Per-question rows -> decide_results.csv (resumable); per model/set summary -> decide_summary.csv.
"""
import csv, json, math, os, subprocess, sys, time, urllib.request
from collections import defaultdict
from datetime import datetime
from models import MODELS
from bench import LOGDIR, log, wait_ready, stop

HERE = os.path.dirname(os.path.abspath(__file__))
# --set FILE: another item file (a list, or {"items": [...]}, e.g. writ_checks/writ_set.json); results then go to
# <FILE stem>_results.csv / _summary.csv next to it, with a `probs` column (JSON, one probability per option).
# Items may have answer null (unlabelled: probabilities recorded, not scored) and "keys": true (the options are
# the answer words, sent as criteria keys, as writ's checks are).
_SETFILE = sys.argv[sys.argv.index("--set") + 1] if "--set" in sys.argv else os.path.join(HERE, "decision_set.json")
_raw = json.load(open(_SETFILE))
SET = _raw["items"] if isinstance(_raw, dict) else _raw
CUSTOM = "--set" in sys.argv
_stem = os.path.splitext(os.path.abspath(_SETFILE))[0]
OUT = _stem + "_results.csv" if CUSTOM else os.path.join(HERE, "decide_results.csv")
SUMMARY = _stem + "_summary.csv" if CUSTOM else os.path.join(HERE, "decide_summary.csv")
PORT = 8040
LET = "ABCDEFGHIJ"
# model id -> method; decision models first, then general models for comparison
PLAN = [
    ("kev-9b:Q8_0", "systemone"),
    ("kev-4b:unsloth", "unsloth"),
    ("nimble-9b-v3:unsloth", "unsloth"),
    ("clef:unsloth", "unsloth"),
    ("knowline-31b:Q4_K_S", "knowline"),
    ("knowline-31b:Q8_0", "knowline"),
    ("knowline-31b:Q4_K_S", "knowline-once"),
    ("knowline-31b:Q8_0", "letters"),
    ("sieve-31b-v3:Q4_K_M", "letters"),
    ("gemma-4-31b-it:UD-Q6_K_XL", "letters"),
    ("qwen3.6-35b-a3b:UD-Q4_K_M", "letters"),
]
# Unsloth: model id in this file -> "model" field of the request (names from GET /api/settings/systemone,
# 2026-11-10; laya-english is convaiinnovations/laya). UNSLOTH_TOKEN, if set, is sent as a Bearer token.
UNSLOTH_URL = os.environ.get("UNSLOTH_URL", "http://127.0.0.1:8888")
UNSLOTH_TOKEN = os.environ.get("UNSLOTH_TOKEN")
UNSLOTH = {"kev-4b:unsloth": "kev-4b", "clef:unsloth": "clef",
           "nimble-9b-v3:unsloth": "bespoke-nimble-9b-v3", "laya:unsloth": "laya-english"}
LOCALROUTER_URL = os.environ.get("LOCALROUTER_URL", "http://127.0.0.1:3625")
LOCALROUTER_KEY = os.environ.get("LOCALROUTER_KEY")
# llama-server -c per model (default 16384); "0" = the model's training context (Laya: 512 tokens)
CTX = {"laya:Q8_0": "0"}
KNOWLINE_DIR = os.path.join(HERE, "knowline")
KNOWLINE_ONCE = ["--no-read-twice"]   # method knowline-once: same front end, input read once (faster)
KNOWLINE_FRONT = ["uv", "run", "--no-project", "--with", "transformers==5.12.1", "--with", "requests", "--with", "jinja2",
                  "python", "knowline_server.py", "--model", "PelaAI/KnowLine-31B-Gen1", "--backend", "llamacpp",
                  "--served-model-name", "knowline-31b", "--temperature", "1", "--workers", "1",
                  "--temperatures", "temperatures.json", "--header-when-long", "32768"]
FIELDS = ["timestamp", "model", "method", "set", "id", "category", "n_options", "answer", "pred", "correct",
          "confidence", "p_correct", "brier", "latency_s", "prompt_tokens", "status", "note"] + (["probs"] if CUSTOM else [])

LAST_HEADERS = {}
def post(path, body, timeout=600, base=None):
    headers = {"Content-Type": "application/json"}
    if base == UNSLOTH_URL and UNSLOTH_TOKEN: headers["Authorization"] = f"Bearer {UNSLOTH_TOKEN}"
    if base == LOCALROUTER_URL and LOCALROUTER_KEY: headers["Authorization"] = f"Bearer {LOCALROUTER_KEY}"
    req = urllib.request.Request(f"{base or f'http://127.0.0.1:{PORT}'}{path}", data=json.dumps(body).encode(),
                                 headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        LAST_HEADERS.clear(); LAST_HEADERS.update({k.lower(): v for k, v in r.headers.items()})
        return json.load(r)

def user_text(item, opts):
    parts = []
    if item["state"]:
        parts.append("Read the passage and answer the question.\n\nPassage:\n" + item["state"].strip() + "\n")
    parts.append("Question: " + item["question"].strip())
    parts += [f"({LET[i]}) {o}" for i, o in enumerate(opts)]
    parts.append("\nReply with the letter of the correct option.")
    return "\n".join(parts)

def letter_logprobs(item, opts):
    """One read: log-probabilities over the option letters at the 'Answer: (' slot."""
    msgs = [{"role": "user", "content": user_text(item, opts)}]
    tpl = post("/apply-template", {"messages": msgs, "chat_template_kwargs": {"enable_thinking": False}})
    prompt = tpl["prompt"] + "Answer: ("
    r = post("/completion", {"prompt": prompt, "n_predict": 1, "n_probs": 64, "temperature": 0,
                             "cache_prompt": False, "return_tokens": False})
    cp = r.get("completion_probabilities") or []
    top = (cp[0].get("top_logprobs") or cp[0].get("probs") or []) if cp else []
    lp = {}
    for t in top:
        tok = (t.get("token") or t.get("tok_str") or "").strip()
        v = t["logprob"] if "logprob" in t else math.log(max(t.get("prob", 1e-12), 1e-12))
        if tok in LET[:len(opts)] and tok not in lp:
            lp[tok] = v
    floor = min(lp.values()) - 5 if lp else -20.0    # a letter outside the top list gets far less than any listed
    vec = [lp.get(LET[i], floor) for i in range(len(opts))]
    m = max(vec); z = math.log(sum(math.exp(v - m) for v in vec)) + m
    return [v - z for v in vec], r.get("timings", {}).get("prompt_n") or r.get("tokens_evaluated")

def ask_letters(item):
    opts = item["options"]; n = len(opts); k = n // 2
    a, pt = letter_logprobs(item, opts)
    rot = opts[k:] + opts[:k]                         # rotated[i] = original[(i + k) % n]
    b_rot, _ = letter_logprobs(item, rot)
    b = [0.0] * n
    for i in range(n): b[(i + k) % n] = b_rot[i]
    avg = [(x + y) / 2 for x, y in zip(a, b)]
    m = max(avg); s = sum(math.exp(v - m) for v in avg)
    return [math.exp(v - m) / s for v in avg], pt

def ask_systemone(item, base=None, model=None, timeout=600):
    state = item["state"].strip() or item["question"].strip()
    keys = list(item["options"]) if item.get("keys") else [LET[i] for i in range(len(item["options"]))]
    q = {"answer": {"type": "choice", "instructions": item["question"].strip(),
                    "criteria": {k: o for k, o in zip(keys, item["options"])}}}
    body = {"state": state, "questions": q}
    if model: body["model"] = model
    r = post("/v1/systemone", body, timeout=timeout, base=base)
    # llama-server returns {"answers": {name: {"choice", "probabilities": {key: p}, "confidence"}}, "usage": {"input_tokens"}}
    ch = (r.get("answers") or r.get("choices") or {}).get("answer") or {}
    if not ch.get("probabilities"):
        raise ValueError("no probabilities in /v1/systemone response: " + json.dumps(r)[:200])
    probs = ch.get("probabilities") or {}
    p = [float(probs.get(k, 0.0)) for k in keys]
    s = sum(p) or 1.0
    u = r.get("usage") or {}
    return [x / s for x in p], u.get("input_tokens") or u.get("prompt_tokens")

def done_ids():
    if not os.path.exists(OUT): return set()
    return {(r["model"], r["method"], r["id"]) for r in csv.DictReader(open(OUT)) if r["status"] == "ok"}

def write(row):
    new = not os.path.exists(OUT)
    with open(OUT, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new: w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDS})

def run_remote(mid, method, base, name):
    """No server to start: Unsloth / LocalRouter must already be running at `base`."""
    done = done_ids()
    todo = [it for it in SET if (mid, method, it["id"]) not in done]
    if not todo: return
    log("== decide", mid, method, name, f"{len(todo)} questions")
    try:   # first request loads (or downloads) the model: long timeout, not recorded
        ask_systemone(SET[0], base, name, timeout=3600)
    except Exception as e:
        log(f"decide: {method} warmup failed for", mid, name, repr(e)[:300]); return
    if method == "localrouter":
        log("decide:", mid, "backend =", LAST_HEADERS.get("x-localrouter-systemone-backend", "?"))
    run_questions(mid, method, todo, lambda it: ask_systemone(it, base, name))
    log("decide done", mid)

def run_unsloth(mid):
    run_remote(mid, "unsloth", UNSLOTH_URL, UNSLOTH[mid])

def run_questions(mid, method, todo, ask):
    fails = 0                                       # consecutive failures (Laya refuses inputs over its window)
    for it in todo:
        lab = it["answer"]
        row = dict(timestamp=datetime.now().isoformat(timespec="seconds"), model=mid, method=method, set=it["set"],
                   id=it["id"], category=it["category"], n_options=len(it["options"]),
                   answer="" if lab is None else LET[lab])
        t0 = time.perf_counter()
        try:
            p, pt = ask(it)
            lat = time.perf_counter() - t0
            pred = max(range(len(p)), key=lambda i: p[i])
            row.update(pred=LET[pred], confidence=round(p[pred], 5), latency_s=round(lat, 4),
                       prompt_tokens=pt or "", status="ok")
            if lab is not None:
                y = [1.0 if i == lab else 0.0 for i in range(len(p))]
                row.update(correct=int(pred == lab), p_correct=round(p[lab], 5),
                           brier=round(sum((a - b) ** 2 for a, b in zip(p, y)), 5))
            if CUSTOM: row["probs"] = json.dumps([round(x, 6) for x in p])
            if method == "localrouter":
                row["note"] = "backend=" + LAST_HEADERS.get("x-localrouter-systemone-backend", "?")
            fails = 0
        except Exception as e:
            fails += 1; row.update(status="fail", note=repr(e)[:300])
        write(row)
        if fails >= 10: log("decide: 10 failures in a row, skipping rest of", mid); break

def run_model(m, method):
    done = done_ids()
    todo = [it for it in SET if (m[0], method, it["id"]) not in done]
    if not todo: return
    # knowline: llama-server on PORT + 1000 behind the KnowLine front end on PORT; otherwise llama-server on PORT
    llama_port = PORT + 1000 if method.startswith("knowline") else PORT
    ctx = CTX.get(m[0], "16384")
    cmd = ["llama-server", "-m", m[5], "-ngl", "99", "-fa", "on", "-c", ctx, "-b", "8192", "-ub", "8192",
           "-np", "1", "--cache-ram", "0", "--port", str(llama_port)]
    log("== decide", m[0], method, f"{len(todo)} questions")
    lf = open(os.path.join(LOGDIR, "decide_server.log"), "a"); lf.write(f"\n$ {' '.join(cmd)}\n"); lf.flush()
    proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
    front = None
    try:
        if not wait_ready(llama_port, None, proc):
            log("decide: server did not start for", m[0]); return
        if method in ("knowline", "knowline-once"):
            fcmd = KNOWLINE_FRONT + (KNOWLINE_ONCE if method == "knowline-once" else []) + \
                ["--url", f"http://127.0.0.1:{llama_port}", "--port", str(PORT)]
            lf.write(f"\n$ {' '.join(fcmd)}\n"); lf.flush()
            front = subprocess.Popen(fcmd, cwd=KNOWLINE_DIR, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
            if not wait_ready(PORT, None, front):
                log("decide: KnowLine front end did not start for", m[0]); return
        ask = ask_letters if method == "letters" else ask_systemone
        try: ask(SET[0])                                # warmup, not recorded
        except Exception as e: log("decide warmup error", m[0], repr(e)[:300])
        run_questions(m[0], method, todo, ask)
        log("decide done", m[0])
    finally:
        stop(front)
        stop(proc)

def summarize():
    rows = [r for r in csv.DictReader(open(OUT)) if r["status"] == "ok" and r["correct"] != ""]
    g = defaultdict(list)
    for r in rows:
        g[(r["model"], r["method"], r["set"])].append(r); g[(r["model"], r["method"], "all")].append(r)
    out = []
    for (mdl, meth, st), rs in sorted(g.items()):
        n = len(rs); acc = sum(int(r["correct"]) for r in rs) / n
        bins = defaultdict(list)
        for r in rs: bins[min(9, int(float(r["confidence"]) * 10))].append(r)
        ece = sum(len(b) / n * abs(sum(int(r["correct"]) for r in b) / len(b) - sum(float(r["confidence"]) for r in b) / len(b)) for b in bins.values())
        lats = sorted(float(r["latency_s"]) for r in rs)
        out.append(dict(model=mdl, method=meth, set=st, n=n, accuracy=round(acc, 4),
                        brier=round(sum(float(r["brier"]) for r in rs) / n, 4), ece=round(ece, 4),
                        mean_confidence=round(sum(float(r["confidence"]) for r in rs) / n, 4),
                        latency_median_s=round(lats[n // 2], 3), latency_p90_s=round(lats[min(n - 1, int(n * 0.9))], 3)))
    with open(SUMMARY, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
    for o in out: log("decide summary", o)

if __name__ == "__main__":
    # --redo MODEL_ID [--method METHOD]: drop that model's rows (all methods, or only METHOD) and run only it
    # (run only when nothing else writes the file). --only MODEL_ID[,MODEL_ID]: run only these, keep finished rows.
    redo = sys.argv[sys.argv.index("--redo") + 1] if "--redo" in sys.argv else None
    redo_method = sys.argv[sys.argv.index("--method") + 1] if "--method" in sys.argv else None
    only = set(sys.argv[sys.argv.index("--only") + 1].split(",")) if "--only" in sys.argv else None
    # --localrouter provider/model[,provider/model]: run these through LocalRouter only (e.g. kev/kev-4b,unsloth/clef)
    lr = sys.argv[sys.argv.index("--localrouter") + 1].split(",") if "--localrouter" in sys.argv else []
    for name in lr:
        run_remote("lr:" + name, "localrouter", LOCALROUTER_URL, name)
    if lr:
        summarize(); log("DECIDE DONE"); sys.exit(0)
    if redo and os.path.exists(OUT):
        keep = [r for r in csv.DictReader(open(OUT)) if not (r["model"] == redo and (redo_method is None or r["method"] == redo_method))]
        with open(OUT, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(keep)
        log("decide: removed rows of", redo)
    by_id = {m[0]: m for m in MODELS}
    for mid, method in PLAN:
        if redo and (mid != redo or (redo_method and method != redo_method)): continue
        if only and mid not in only: continue
        if method == "unsloth":
            run_unsloth(mid); continue
        if mid in by_id and by_id[mid][5] and os.path.exists(by_id[mid][5]):
            run_model(by_id[mid], method)
        else:
            log("decide: model not found", mid)
    if os.path.exists(OUT): summarize()
    log("DECIDE DONE")
