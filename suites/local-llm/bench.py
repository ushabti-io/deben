"""Local LLM speed benchmark: llama.cpp / mlx-lm / oMLX / Splash on Apple Silicon.

Metric definitions (same for every engine):
  prefill_tps : prompt tokens / time to process the prompt from an empty cache
  decode_tps  : generated tokens / generation time, with `ctx` tokens already in context
  ttft_s      : time to first token. Measured end-to-end for API engines (oMLX, Splash);
                derived as ctx / prefill_tps for llama-bench and mlx_lm.benchmark.
Results append to results.csv; finished (engine, model, ctx) rows are skipped on rerun.

Usage: python3 bench.py [--engines llama.cpp,mlx-lm,omlx,splash] [--models substr,...] [--ctx 2048,16384,32768]
"""
import argparse, csv, json, os, random, re, signal, subprocess, sys, time, urllib.request
from datetime import datetime
from models import MODELS, QWEN36_DRAFT, QWEN38_DRAFT, QWEN38_DRAFT_ST, engines_for

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results.csv")
LOGDIR = os.path.join(HERE, "logs"); os.makedirs(LOGDIR, exist_ok=True)
MLX_BENCH = os.path.expanduser("~/.pyenv/shims/mlx_lm.benchmark")
GEN = 128
REPS = 2
FIELDS = ["timestamp", "engine", "model", "family", "quant", "format", "ctx", "prompt_tokens",
          "prefill_tps", "decode_tps", "ttft_s", "gen_tokens", "peak_mem_gb", "reps", "status", "note"]

def log(*a):
    msg = f"[{datetime.now():%H:%M:%S}] " + " ".join(str(x) for x in a)
    print(msg, flush=True)
    with open(os.path.join(LOGDIR, "run.log"), "a") as f: f.write(msg + "\n")

def done_keys():
    if not os.path.exists(RESULTS): return set()
    with open(RESULTS) as f:
        return {(r["engine"], r["model"], r["ctx"]) for r in csv.DictReader(f)}

def write_row(row):
    new = not os.path.exists(RESULTS)
    with open(RESULTS, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new: w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDS})

def base(engine, m, ctx):
    mid, fam, _params, quant, fmt, *_ = m
    return dict(timestamp=datetime.now().isoformat(timespec="seconds"), engine=engine, model=mid,
                family=fam, quant=quant, format=fmt, ctx=ctx, reps=REPS)

def run(cmd, timeout, logname):
    with open(os.path.join(LOGDIR, logname), "a") as lf:
        lf.write(f"\n$ {' '.join(cmd)}\n"); lf.flush()
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        lf.write(p.stdout); lf.write(p.stderr)
    return p

# ---------------------------------------------------------------- llama.cpp
def bench_llama(m, ctxs):
    path = m[5]; tag = re.sub(r"[^\w.-]", "_", m[0])
    out = {c: {} for c in ctxs}
    try:
        cs = ",".join(map(str, ctxs))
        common = ["llama-bench", "-m", path, "-fa", "1", "-ngl", "99", "-r", str(REPS), "-o", "jsonl"]
        p1 = run(common + ["-p", cs, "-n", "0"], 3600, f"llama_{tag}.log")
        p2 = run(common + ["-p", "0", "-n", str(GEN), "-d", cs], 3600, f"llama_{tag}.log")
        for line in (p1.stdout + p2.stdout).splitlines():
            if not line.startswith("{"): continue
            j = json.loads(line)
            if j["n_prompt"] > 0: out[j["n_prompt"]]["prefill_tps"] = j["avg_ts"]
            else: out[j["n_depth"]]["decode_tps"] = j["avg_ts"]
        err = (p1.stderr + p2.stderr)[-300:] if (p1.returncode or p2.returncode) else ""
    except subprocess.TimeoutExpired:
        err = "timeout"
    for c in ctxs:
        r = base("llama.cpp", m, c) | out[c]
        r["prompt_tokens"] = c; r["gen_tokens"] = GEN
        if "prefill_tps" in r: r["ttft_s"] = round(c / r["prefill_tps"], 3)
        r["status"] = "ok" if "prefill_tps" in r and "decode_tps" in r else "fail"
        r["note"] = "" if r["status"] == "ok" else err.replace("\n", " ")
        write_row(r); log("llama.cpp", m[0], c, r["status"], r.get("prefill_tps"), r.get("decode_tps"))

# ---------------------------------------------------------------- mlx-lm
def bench_mlx(m, ctxs):
    tag = re.sub(r"[^\w.-]", "_", m[0])
    for c in ctxs:
        r = base("mlx-lm", m, c); r["prompt_tokens"] = c; r["gen_tokens"] = GEN
        try:
            p = run([MLX_BENCH, "--model", m[5], "-p", str(c), "-g", str(GEN), "-n", str(REPS)], 3600, f"mlx_{tag}.log")
            a = re.search(r"Averages: prompt_tps=([\d.]+), generation_tps=([\d.]+), peak_memory=([\d.]+)", p.stdout + p.stderr)
            if a:
                r.update(prefill_tps=float(a[1]), decode_tps=float(a[2]), peak_mem_gb=float(a[3]),
                         ttft_s=round(c / float(a[1]), 3), status="ok")
            else:
                r.update(status="fail", note=(p.stderr or p.stdout)[-300:].replace("\n", " "))
        except subprocess.TimeoutExpired:
            r.update(status="fail", note="timeout")
        write_row(r); log("mlx-lm", m[0], c, r["status"], r.get("prefill_tps"), r.get("decode_tps"))

# ---------------------------------------------------------------- OpenAI-API engines
WORDS = ("the of and to in is was for on that with as by at from his her an were are which this be or "
         "had not but it have they one all their there been has when who will more no if out so said what "
         "up its about into than them can only other new some time could these two may then first any like "
         "river engine market theory garden signal winter harbor ledger canvas orbit lantern meadow copper "
         "quartz violin glacier archive compass beacon timber velvet thunder saddle prism falcon").split()

def filler(nwords, seed):
    rnd = random.Random(seed)
    return " ".join(rnd.choice(WORDS) for _ in range(nwords))

TASK = ("\n\nIgnore the text above. Write a long, detailed essay on the history of the printing press, "
        "with many paragraphs.")

def stream_chat(port, model, prompt, max_tokens, key=None, timeout=1800):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
            "temperature": 0, "stream": True, "stream_options": {"include_usage": True},
            "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})})
    t0 = time.perf_counter(); t_first = None; n_chunks = 0; usage = None
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode().strip()
            if not line.startswith("data:"): continue
            data = line[5:].strip()
            if data == "[DONE]": break
            j = json.loads(data)
            if j.get("usage"): usage = j["usage"]
            for ch in j.get("choices", []):
                d = ch.get("delta", {})
                if d.get("content") or d.get("reasoning_content") or d.get("reasoning"):
                    n_chunks += 1
                    if t_first is None: t_first = time.perf_counter()
    t_end = time.perf_counter()
    return dict(t0=t0, t_first=t_first, t_end=t_end, usage=usage or {}, chunks=n_chunks)

def wait_ready(port, key, proc, timeout=900):
    t = time.time()
    while time.time() - t < timeout:
        if proc.poll() is not None: return None
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/models",
                                         headers={"Authorization": f"Bearer {key}"} if key else {})
            return json.load(urllib.request.urlopen(req, timeout=5))
        except Exception:
            time.sleep(3)
    return None

def api_bench(engine, m, ctxs, port, model_name, key=None):
    # calibrate words->tokens with a small probe
    probe = stream_chat(port, model_name, filler(1000, 1) + TASK, 1, key)
    wpt = 1000 / max(1, probe["usage"].get("prompt_tokens", 1300) - 30)
    stream_chat(port, model_name, filler(200, 2) + TASK, 32, key)   # warmup
    for c in ctxs:
        r = base(engine, m, c); runs = []
        try:
            for rep in range(REPS):
                nonce = f"[run {random.getrandbits(64):x}] "   # unique prefix defeats prefix/SSD caches
                res = stream_chat(port, model_name, nonce + filler(int(c * wpt), 100 + rep) + TASK, GEN, key)
                u = res["usage"]; pt = u.get("prompt_tokens"); gt = u.get("completion_tokens") or res["chunks"]
                ttft = res["t_first"] - res["t0"]; dec_t = res["t_end"] - res["t_first"]
                runs.append(dict(pt=pt, gt=gt, ttft=ttft, pre=pt / ttft if pt else None,
                                 dec=(gt - 1) / dec_t if dec_t > 0 and gt > 1 else None))
            avg = lambda k: sum(x[k] for x in runs) / len(runs)
            r.update(prompt_tokens=runs[0]["pt"], gen_tokens=runs[0]["gt"], ttft_s=round(avg("ttft"), 3),
                     prefill_tps=round(avg("pre"), 2), decode_tps=round(avg("dec"), 2), status="ok")
            if runs[0]["gt"] < GEN * 0.8: r["note"] = f"short generation ({runs[0]['gt']} tok)"
        except Exception as e:
            r.update(status="fail", note=repr(e)[:300])
        write_row(r); log(engine, m[0], c, r["status"], r.get("prefill_tps"), r.get("decode_tps"), r.get("ttft_s"))

def stop(proc):
    if proc and proc.poll() is None:
        os.killpg(proc.pid, signal.SIGINT)
        try: proc.wait(60)
        except subprocess.TimeoutExpired: os.killpg(proc.pid, signal.SIGKILL)
    time.sleep(5)

# ---------------------------------------------------------------- oMLX
OMLX_PORT, OMLX_KEY = 9112, "bench-local"
OMLX_SETTINGS = os.path.expanduser("~/.omlx/settings.json")
def omlx_start():
    # `omlx serve` persists its CLI flags into settings.json; keep the user's copy and restore it in stop()
    global _omlx_settings_backup
    _omlx_settings_backup = open(OMLX_SETTINGS).read()
    lf = open(os.path.join(LOGDIR, "omlx_server.log"), "a")
    return subprocess.Popen(["omlx", "serve", "--port", str(OMLX_PORT), "--api-key", OMLX_KEY, "--no-cache",
                             "--memory-guard", "safe", "--headless"],
                            stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)

def omlx_match(m, ids):
    """Find the oMLX model id for a manifest entry: by file/dir stem, or by HF repo name (HF-cache dirs are commit hashes)."""
    stems = [os.path.basename(m[5]).removesuffix(".gguf").lower(), m[6].split("/")[-1].lower(), m[6].replace("/", "--").lower()]
    for stem in stems:
        for i in ids:
            if i.lower() == stem: return i
    for stem in stems[:1] if m[4] == "gguf" else stems:
        for i in ids:
            if i.lower().startswith(stem) or stem in i.lower(): return i
    return None

# ---------------------------------------------------------------- Splash
SPLASH_PORT = 8010
def splash_start(m):
    cmd = ["splash", "serve", "--model-dir", m[5], "--model", m[6], "--language-only", "--no-webui",
           "--port", str(SPLASH_PORT), "--max-context", "40960"]
    if "qwen3.6-35b-a3b" in m[0] and QWEN36_DRAFT: cmd += ["--draft-model", QWEN36_DRAFT[0]]
    if m[0].startswith("qwen3.8-27b"):
        d = QWEN38_DRAFT_ST or (QWEN38_DRAFT[0] if QWEN38_DRAFT else None)   # prefer the safetensors draft Splash names
        if d: cmd += ["--draft-model", d]
    lf = open(os.path.join(LOGDIR, "splash_server.log"), "a"); lf.write(f"\n$ {' '.join(cmd)}\n"); lf.flush()
    return subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)

# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engines", default="llama.cpp,mlx-lm,omlx,splash")
    ap.add_argument("--models", default="")
    ap.add_argument("--ctx", default="2048,16384,32768")
    a = ap.parse_args()
    engines = a.engines.split(","); ctxs = [int(x) for x in a.ctx.split(",")]
    sel = [m for m in MODELS if (not a.models or any(s in m[0] for s in a.models.split(","))) and m[5] and os.path.exists(m[5])]
    done = done_keys()
    todo = lambda e, m: [c for c in ctxs if (e, m[0], str(c)) not in done and e in engines_for(m[4])]

    if "llama.cpp" in engines:
        for m in sel:
            if c := todo("llama.cpp", m): log("== llama.cpp", m[0]); bench_llama(m, c)
    if "mlx-lm" in engines:
        for m in sel:
            if c := todo("mlx-lm", m): log("== mlx-lm", m[0]); bench_mlx(m, c)
    if "omlx" in engines and any(todo("omlx", m) for m in sel):
        proc = omlx_start(); info = wait_ready(OMLX_PORT, OMLX_KEY, proc)
        ids = [x["id"] for x in (info or {}).get("data", [])]
        log("oMLX models:", ids)
        for m in sel:
            if not (c := todo("omlx", m)): continue
            mid = omlx_match(m, ids)
            if not mid:
                for x in c: write_row(base("omlx", m, x) | dict(status="unsupported", note="not listed by oMLX"))
                continue
            log("== omlx", m[0], "->", mid)
            try: api_bench("omlx", m, c, OMLX_PORT, mid, OMLX_KEY)
            except Exception as e:
                for x in c: write_row(base("omlx", m, x) | dict(status="fail", note=repr(e)[:300]))
            # unload between models so each starts from the same memory state
            try: urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{OMLX_PORT}/v1/models/{mid}/unload",
                     method="POST", headers={"Authorization": f"Bearer {OMLX_KEY}"}), timeout=60)
            except Exception: pass
        stop(proc)
        open(OMLX_SETTINGS, "w").write(_omlx_settings_backup); log("restored ~/.omlx/settings.json")
    if "splash" in engines:
        for m in sel:
            if not (c := todo("splash", m)): continue
            log("== splash", m[0]); proc = splash_start(m)
            info = wait_ready(SPLASH_PORT, None, proc)
            if not info:
                stop(proc)
                tail = open(os.path.join(LOGDIR, "splash_server.log")).read()[-300:].replace("\n", " ")
                for x in c: write_row(base("splash", m, x) | dict(status="unsupported", note=tail))
                continue
            try: api_bench("splash", m, c, SPLASH_PORT, info["data"][0]["id"])
            except Exception as e:
                for x in c: write_row(base("splash", m, x) | dict(status="fail", note=repr(e)[:300]))
            stop(proc)
    log("ALL DONE")

if __name__ == "__main__":
    main()
