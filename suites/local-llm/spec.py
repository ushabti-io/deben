"""Speculative-decoding pass: same models, with MTP / draft-model / DFlash / n-gram turned on.

Every config runs three workloads through the OpenAI API with the same timing code:
  prose    : filler context + "write a long essay"            (ctx 2048, 16384)
  codegen  : filler context + "write a complete Python module" (ctx 2048, 16384)
  codeedit : a real ~2k-token Python file + "return it with docstrings added, otherwise unchanged" (n-gram friendly)
Each engine also gets a no-speculation baseline through the same API, so speedups compare like with like.
Results -> spec_results.csv (resumable). oMLX model_settings.json is backed up to model_settings.json.pre-benchmark.bak.
"""
import csv, json, os, random, shutil, subprocess, sys, time, urllib.request
from datetime import datetime
from models import MODELS, QWEN36_DRAFT, QWEN38_DRAFT, QWEN38_DRAFT_ST, SPEC_DRAFTS, OMLX_DFLASH
from bench import LOGDIR, log, filler, wait_ready, stop, omlx_start, OMLX_PORT, OMLX_KEY, OMLX_SETTINGS, omlx_match
import bench

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "spec_results.csv")
GEN, REPS = 256, 2
H = os.path.expanduser("~")
DRAFT_GGUF = f"{H}/.lmstudio/models/lmstudio-community/Qwen3.5-0.8B-GGUF/Qwen3.5-0.8B-Q4_K_M.gguf"
DRAFT_MLX = f"{H}/.lmstudio/models/mlx-community/Qwen3.5-0.8B-draft-4bit"
OMLX_MS = f"{H}/.omlx/model_settings.json"
FIELDS = ["timestamp", "engine", "config", "model", "family", "quant", "workload", "ctx", "prompt_tokens",
          "prefill_tps", "decode_tps", "ttft_s", "gen_tokens", "draft_n", "draft_accepted", "accept_rate", "status", "note"]
QWEN_NEW = ("qwen3.5", "qwen3.6", "qwen3.8")          # share the 248k-token vocab with the 0.8B draft
MTP_GGUF = ("qwen3.6-35b-a3b-mtp", "qwen3.5-4b-mtp", "qwen3.8-27b")   # nextn_predict_layers present in GGUF

# ---- workloads
CODE_SRC = open(os.path.join(os.path.dirname(bench.__file__), "bench.py")).read()
def code_file(ntok):
    return CODE_SRC[: int(ntok * 3.2)]   # ~3.2 chars/token for Python
WORKLOADS = {
    "prose":    (lambda c, s: filler(int(c * 0.75), s) + bench.TASK, [2048, 16384]),
    "codegen":  (lambda c, s: filler(int(c * 0.75), s) + "\n\nIgnore the text above. Write a complete, well-structured Python "
                 "module implementing a thread-safe LRU cache with TTL expiry, full type hints, docstrings and pytest tests.", [2048, 16384]),
    "codeedit": (lambda c, s: "Here is a Python file:\n```python\n" + code_file(c) + "\n```\nReturn the whole file unchanged "
                 "except add a one-line docstring to every function that lacks one. Output only the code.", [2048]),
}

# 2026-11-06 12:45 (maintainer): decision models are skipped (they score options and never generate text in real use),
# and dense ~30B models run the 2k contexts only (each setting took ~13 min with 16k included).
DECISION_MODELS = ("kev-9b", "sieve-31b", "knowline-31b")
DENSE_2K_ONLY = ("qwen3.8-27b", "gemma-4-31b", "muse-glimmer-30b", "qwen3vl-32b", "minimax-h3")   # gemma-4-26b-a4b is MoE: full contexts
def ctxs_for(m, ctxs):
    return [c for c in ctxs if c == 2048] if m[0].startswith(DENSE_2K_ONLY) else ctxs

def done_keys():
    if not os.path.exists(OUT): return set()
    return {(r["engine"], r["config"], r["model"], r["workload"], r["ctx"]) for r in csv.DictReader(open(OUT))}

def write(row):
    new = not os.path.exists(OUT)
    with open(OUT, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new: w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDS})

def chat(port, model, prompt, key=None, extra=None):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": GEN, "temperature": 0,
            "stream": True, "stream_options": {"include_usage": True}, "chat_template_kwargs": {"enable_thinking": False}}
    body.update(extra or {})
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})})
    t0 = time.perf_counter(); tf = None; usage = {}; timings = {}; n = 0
    with urllib.request.urlopen(req, timeout=600) as resp:
        for raw in resp:
            line = raw.decode().strip()
            if not line.startswith("data:") or line[5:].strip() == "[DONE]": continue
            j = json.loads(line[5:])
            usage = j.get("usage") or usage; timings = j.get("timings") or timings
            for ch in j.get("choices", []):
                d = ch.get("delta", {})
                if d.get("content") or d.get("reasoning_content") or d.get("reasoning"):
                    n += 1; tf = tf or time.perf_counter()
    te = time.perf_counter()
    pt = usage.get("prompt_tokens"); gt = usage.get("completion_tokens") or n
    return dict(pt=pt, gt=gt, ttft=tf - t0, pre=pt / (tf - t0) if pt else None,
                dec=(gt - 1) / (te - tf) if gt > 1 and te > tf else None,
                dn=timings.get("draft_n"), da=timings.get("draft_n_accepted"))

def run_config(engine, config, m, port, model_name, key=None):
    done = done_keys()
    chat(port, model_name, filler(150, 7) + bench.TASK, key)      # warmup
    for wl, (mk, ctxs) in WORKLOADS.items():
        for c in ctxs_for(m, ctxs):
            if (engine, config, m[0], wl, str(c)) in done: continue
            r = dict(timestamp=datetime.now().isoformat(timespec="seconds"), engine=engine, config=config, model=m[0],
                     family=m[1], quant=m[3], workload=wl, ctx=c)
            try:
                rs = [chat(port, model_name, f"[run {random.getrandbits(64):x}]\n" + mk(c, 200 + i), key) for i in range(REPS)]
                av = lambda k: sum(x[k] for x in rs) / len(rs)
                r.update(prompt_tokens=rs[0]["pt"], gen_tokens=rs[0]["gt"], ttft_s=round(av("ttft"), 3),
                         prefill_tps=round(av("pre"), 2), decode_tps=round(av("dec"), 2), status="ok")
                if all(x["dn"] for x in rs):
                    dn = sum(x["dn"] for x in rs); da = sum(x["da"] or 0 for x in rs)
                    r.update(draft_n=dn, draft_accepted=da, accept_rate=round(da / dn, 3))
            except Exception as e:
                r.update(status="fail", note=repr(e)[:300])
            write(r); log("spec", engine, config, m[0], wl, c, r["status"], r.get("decode_tps"), r.get("accept_rate", ""))

def configs_needed(engine, config, m):
    d = done_keys()
    return any((engine, config, m[0], wl, str(c)) not in d for wl, (_, cs) in WORKLOADS.items() for c in ctxs_for(m, cs))

def mark(engine, config, m, status, note):
    for wl, (_, cs) in WORKLOADS.items():
        for c in cs: write(dict(engine=engine, config=config, model=m[0], family=m[1], quant=m[3], workload=wl, ctx=c, status=status, note=note[:300]))

def serve_and_bench(engine, config, m, cmd, port, logname, key=None, name=None):
    if not configs_needed(engine, config, m): return
    log("== spec", engine, config, m[0])
    lf = open(os.path.join(LOGDIR, logname), "a"); lf.write(f"\n$ {' '.join(cmd)}\n"); lf.flush()
    proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
    info = wait_ready(port, key, proc)
    if not info:
        stop(proc); tail = open(os.path.join(LOGDIR, logname)).read()[-300:].replace("\n", " ")
        mark(engine, config, m, "fail", "server did not start: " + tail); return
    try: run_config(engine, config, m, port, name or info["data"][0]["id"], key)
    except Exception as e:
        # an engine that rejects the setting (e.g. mlx-lm draft on a non-trimmable cache) is a result, not a crash
        tail = open(os.path.join(LOGDIR, logname)).read()[-400:].replace("\n", " ")
        mark(engine, config, m, "fail", f"{e!r} | server: {tail}")
    finally: stop(proc)

# ---- llama-server
def llama(m):
    base = ["llama-server", "-m", m[5], "-ngl", "99", "-fa", "on", "-c", "20480", "--port", "8020", "-np", "1"]
    serve_and_bench("llama-server", "none", m, base, 8020, "spec_llama.log")
    if m[0] in SPEC_DRAFTS:
        st, dp = SPEC_DRAFTS[m[0]]
        serve_and_bench("llama-server", st.replace("draft-", "") + "-file", m, base + ["--spec-type", st, "-md", dp, "-ngld", "99"], 8020, "spec_llama.log")
    if m[0].startswith(MTP_GGUF):
        serve_and_bench("llama-server", "mtp", m, base + ["--spec-type", "draft-mtp"], 8020, "spec_llama.log")
    if m[0].startswith(QWEN_NEW) and "0.8b" not in m[0]:
        serve_and_bench("llama-server", "draft-0.8b", m, base + ["--spec-type", "draft-simple", "-md", DRAFT_GGUF, "-ngld", "99"], 8020, "spec_llama.log")
    serve_and_bench("llama-server", "ngram", m, base + ["--spec-type", "ngram-mod"], 8020, "spec_llama.log")

# ---- mlx-lm server
def mlx_loads(m):
    """False when every baseline mlx_lm.benchmark row for this model failed (mlx-lm can't load it):
    mlx_lm.server would then answer /v1/models but hang on the first request."""
    rs = [r for r in csv.DictReader(open(os.path.join(HERE, "results.csv"))) if r["engine"] == "mlx-lm" and r["model"] == m[0]]
    return not rs or any(r["status"] == "ok" for r in rs)

def mlx(m):
    if not mlx_loads(m):
        log("== spec mlx-lm skip", m[0], "(mlx-lm could not load it in the baseline)"); return
    base = [os.path.expanduser("~/.pyenv/shims/mlx_lm.server"), "--model", m[5], "--port", "8030", "--chat-template-args", '{"enable_thinking": false}']
    serve_and_bench("mlx-lm", "none", m, base, 8030, "spec_mlx.log", name=m[5])
    if m[0].startswith(QWEN_NEW) and "0.8b" not in m[0]:
        serve_and_bench("mlx-lm", "draft-0.8b", m, base + ["--draft-model", DRAFT_MLX, "--num-draft-tokens", "4"], 8030, "spec_mlx.log", name=m[5])

# ---- Splash (DFlash2 is always on)
def splash(m):
    cmd = ["splash", "serve", "--model-dir", m[5], "--model", m[6], "--language-only", "--no-webui", "--port", "8010", "--max-context", "24576"]
    if "qwen3.6-35b-a3b" in m[0] and QWEN36_DRAFT: cmd += ["--draft-model", QWEN36_DRAFT[0]]
    if m[0].startswith("qwen3.8-27b"):
        d = QWEN38_DRAFT_ST or (QWEN38_DRAFT[0] if QWEN38_DRAFT else None)   # prefer the safetensors draft Splash names
        if d: cmd += ["--draft-model", d]
    serve_and_bench("splash", "dflash2", m, cmd, 8010, "spec_splash.log")

# ---- oMLX: toggle per-model flags in model_settings.json, restart server per config
OMLX_FLAGS = {"none": {}, "mtp": {"mtp_enabled": True}, "dflash": {"dflash_enabled": True}}
MTP_OMLX = ("qwen3.6", "qwen3.8", "qwen3.5-4b", "gemma-4-31b-it:oQ4e-mtp")
def omlx_all(models):
    bak = OMLX_MS + ".pre-benchmark.bak"
    if not os.path.exists(bak): shutil.copy2(OMLX_MS, bak)
    orig = json.load(open(bak))
    for cfg, flags in OMLX_FLAGS.items():
        todo = [m for m in models if configs_needed("omlx", cfg, m)]
        if cfg == "mtp": todo = [m for m in todo if m[0].startswith(MTP_OMLX)]
        if cfg == "dflash": todo = [m for m in todo if OMLX_DFLASH.get(m[0])]
        if not todo: continue
        ms = json.loads(json.dumps(orig))
        proc = None
        ids = []
        # model_settings.json is keyed by oMLX's model id: start once to learn ids, then write flags and restart
        proc = omlx_start(); info = wait_ready(OMLX_PORT, OMLX_KEY, proc); ids = [x["id"] for x in (info or {}).get("data", [])]
        stop(proc); open(OMLX_SETTINGS, "w").write(bench._omlx_settings_backup)
        for v in ms["models"].values():
            v.update({"mtp_enabled": False, "dflash_enabled": False})
        for m in todo:
            mid = omlx_match(m, ids)
            if not mid: continue
            entry = ms["models"].setdefault(mid, {})
            entry.update({"mtp_enabled": False, "dflash_enabled": False}); entry.update(flags)
            if cfg == "dflash": entry["dflash_draft_model"] = OMLX_DFLASH[m[0]]
        json.dump(ms, open(OMLX_MS, "w"), indent=2)
        proc = omlx_start(); info = wait_ready(OMLX_PORT, OMLX_KEY, proc)
        ids = [x["id"] for x in (info or {}).get("data", [])]
        for m in todo:
            mid = omlx_match(m, ids)
            if not mid: continue
            log("== spec omlx", cfg, m[0], "->", mid, OMLX_DFLASH.get(m[0]) if cfg == "dflash" else "")
            try: run_config("omlx", cfg, m, OMLX_PORT, mid, OMLX_KEY)
            except Exception as e: mark("omlx", cfg, m, "fail", repr(e))
            try: urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{OMLX_PORT}/v1/models/{mid}/unload",
                     method="POST", headers={"Authorization": f"Bearer {OMLX_KEY}"}), timeout=60)
            except Exception: pass
        stop(proc); open(OMLX_SETTINGS, "w").write(bench._omlx_settings_backup)
    shutil.copy2(bak, OMLX_MS); log("restored model_settings.json (best flags applied separately)")

if __name__ == "__main__":
    # 1) baseline for any model added to models.py after bench.py started (bench.py skips finished rows)
    subprocess.run([sys.executable, "bench.py"], cwd=HERE)
    # 2) decision-model accuracy / calibration / latency
    subprocess.run([sys.executable, "decide.py"], cwd=HERE)
    sel = [m for m in MODELS if not sys.argv[1:] or any(s in m[0] for s in sys.argv[1].split(","))]
    sel = [m for m in sel if not m[0].startswith(DECISION_MODELS) and m[5] and os.path.exists(m[5])]
    for m in sel:
        if m[4] == "gguf": llama(m)
    for m in sel:
        if m[4] == "mlx": mlx(m)
    for m in sel:
        if m[0].startswith(("qwen3.6-35b-a3b", "qwen3.8-27b")): splash(m)
    omlx_all(sel)
    log("SPEC DONE")
