"""Use-case evaluation: run each candidate model on its fastest engine over the task sets, check answers automatically.

  python3 harness/run.py [--cands id,id] [--tasks usecase,usecase|id,id] [--limit N]

Outputs results/<candidate>.jsonl (one line per task, resumable). Judging happens later (judge_prep.py).
Engines: Splash, oMLX, mlx-lm server, llama-server (OpenAI-compatible APIs). Thinking is turned off and temperature is 0
for every model so runs are comparable and repeatable.
"""
import argparse, glob, json, os, random, re, shutil, signal, subprocess, sys, tempfile, time, urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TASKS = os.path.join(ROOT, "tasks")
RESULTS = os.path.join(ROOT, "results"); os.makedirs(RESULTS, exist_ok=True)
LOGS = os.path.join(ROOT, "logs"); os.makedirs(LOGS, exist_ok=True)
sys.path.insert(0, os.path.join(os.path.dirname(ROOT), "local-llm"))
import models as M                                   # model paths and drafts from the speed benchmark
import bench as B                                    # oMLX start/stop helpers (they back up and restore settings.json)

GODOT = "/Applications/Godot_mono.app/Contents/MacOS/Godot"
INKLECATE = os.path.expanduser("~/.local/bin/inklecate")
CTX = 65536

# candidate id -> (model id in local-llm/models.py, engine, extra)
CANDIDATES = {
    "qwen3.6-35b-a3b-q4km@splash":   ("qwen3.6-35b-a3b:UD-Q4_K_M", "splash", {}),
    "qwen3.6-35b-a3b-mlx8@splash":   ("qwen3.6-35b-a3b:mlx-8bit", "splash", {}),
    "qwen3.8-27b-mlx4@splash":       ("qwen3.8-27b:mlx-4bit", "splash", {}),
    "qwen3.8-27b-mlx8@splash":       ("qwen3.8-27b:mlx-8bit", "splash", {}),
    "qwen3-coder-next-q4kxl@llama":  ("qwen3-coder-next:UD-Q4_K_XL", "llama", {}),   # engine check: same model on llama.cpp (agentic only)
    "qwen3-coder-next-mlx4@mlx-lm":  ("qwen3-coder-next:mlx-4bit", "mlx-lm", {"text_tools": True}),   # mlx-lm 0.31.3 drops its tool calls (finish_reason tool_calls, empty delta)
    "qwen3-next-80b-mlx4@omlx":      ("qwen3-next-80b-a3b:mlx-4bit", "omlx", {}),
    "gemma-4-31b-oq4e@omlx":         ("gemma-4-31b-it:oQ4e-mtp", "omlx", {}),
    "gemma-4-26b-a4b-mlx8@mlx-lm":   ("gemma-4-26b-a4b-it:mlx-8bit", "mlx-lm", {}),
    "muse-glimmer-30b-mlx4@omlx":    ("muse-glimmer-30b:mlx-4bit", "omlx", {"template_kwargs": {"reasoning_strength": "low"}, "reasoning_budget": 2048}),   # Muse ignores enable_thinking; its template reads reasoning_strength (default high)
    "qwen3.5-4b@llama":              ("qwen3.5-4b-mtp:UD-Q4_K_XL", "llama", {"spec": "draft-mtp"}),
    "qwen2.5-coder-3b@llama":        ("qwen2.5-coder-3b:Q8_0", "llama", {}),
    "qwen3.5-0.8b@llama":            ("qwen3.5-0.8b:Q4_K_M", "llama", {}),
}
MAX_TOKENS = {"coding": 2048, "research": 1500, "devops": 2048, "sysadmin": 1500, "games": 1200}
PORT = {"splash": 8010, "llama": 8020, "mlx-lm": 8030, "omlx": B.OMLX_PORT}
# Requests go through the Grafana stack's metering proxy (~/git/ai-workspace/monitoring) when it is up, so every
# engine reports the same request/TTFT/tokens-per-second metrics. UC_DIRECT=1 talks to the engines directly.
PROXY = {"llama": 18080, "mlx-lm": 18081, "omlx": 18082, "splash": 18083}
def proxy_up():
    if os.environ.get("UC_DIRECT"): return False
    try: urllib.request.urlopen("http://127.0.0.1:9200/health", timeout=2); return True
    except Exception: return False

def log(*a):
    msg = f"[{datetime.now():%H:%M:%S}] " + " ".join(str(x) for x in a)
    print(msg, flush=True)
    with open(os.path.join(LOGS, "run.log"), "a") as f: f.write(msg + "\n")

# ------------------------------------------------------------------ engines
class Engine:
    def __init__(self, cand):
        self.cand = cand; mid, self.kind, self.extra = CANDIDATES[cand]
        self.m = {m[0]: m for m in M.MODELS}[mid]; self.port = PORT[self.kind]; self.key = None; self.proc = None
        self.model_name = None; self.native_tools = not self.extra.get("text_tools")

    def start(self):
        m = self.m; lf = open(os.path.join(LOGS, f"server_{self.kind}.log"), "a")
        if self.kind == "splash":
            cmd = ["splash", "serve", "--model-dir", m[5], "--model", m[6], "--language-only", "--no-webui",
                   "--port", str(self.port), "--max-context", str(CTX), "--allowed-host", "host.docker.internal"]
            if m[0].startswith("qwen3.6") and M.QWEN36_DRAFT: cmd += ["--draft-model", M.QWEN36_DRAFT[0]]
            if m[0].startswith("qwen3.8") and M.QWEN38_DRAFT_ST: cmd += ["--draft-model", M.QWEN38_DRAFT_ST]
        elif self.kind == "llama":
            cmd = ["llama-server", "-m", m[5], "-ngl", "99", "-fa", "on", "-c", str(CTX), "--jinja", "-np", "1", "--metrics", "--port", str(self.port)]
            if self.extra.get("spec"): cmd += ["--spec-type", self.extra["spec"]]
        elif self.kind == "mlx-lm":
            cmd = [os.path.expanduser("~/.pyenv/shims/mlx_lm.server"), "--model", m[5], "--port", str(self.port),
                   "--chat-template-args", '{"enable_thinking": false}']
            self.model_name = m[5]
        elif self.kind == "omlx":
            self.proc = B.omlx_start(); self.key = B.OMLX_KEY
            info = B.wait_ready(self.port, self.key, self.proc)
            ids = [x["id"] for x in (info or {}).get("data", [])]
            self.model_name = B.omlx_match(m, ids)
            if not self.model_name: raise RuntimeError(f"oMLX does not list {m[0]}")
            self.api_port = PROXY[self.kind] if proxy_up() else self.port
            return
        lf.write(f"\n$ {' '.join(cmd)}\n"); lf.flush()
        self.proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
        info = B.wait_ready(self.port, None, self.proc, timeout=1200)
        if not info: raise RuntimeError(f"{self.kind} did not start for {m[0]}")
        self.model_name = self.model_name or info["data"][0]["id"]
        self.api_port = PROXY[self.kind] if proxy_up() else self.port
        log("requests via", "metering proxy" if self.api_port != self.port else "direct", self.api_port)

    def stop(self):
        B.stop(self.proc)
        if self.kind == "omlx":
            open(B.OMLX_SETTINGS, "w").write(B._omlx_settings_backup)

    def chat(self, messages, max_tokens, tools=None):
        """Streaming chat completion. Returns dict(content, tool_calls, ttft, total, completion_tokens, prompt_tokens)."""
        body = {"model": self.model_name, "messages": messages, "max_tokens": max_tokens, "temperature": 0, "stream": True,
                "stream_options": {"include_usage": True}, "chat_template_kwargs": {"enable_thinking": False, **self.extra.get("template_kwargs", {})}}
        if tools and self.native_tools: body["tools"] = tools
        req = urllib.request.Request(f"http://127.0.0.1:{getattr(self, 'api_port', self.port)}/v1/chat/completions", data=json.dumps(body).encode(),
              headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {self.key}"} if self.key else {})})
        t0 = time.perf_counter(); tf = None; content = []; reasoning = []; calls = {}; usage = {}
        with urllib.request.urlopen(req, timeout=900) as resp:
            for raw in resp:
                line = raw.decode(errors="replace").strip()
                if not line.startswith("data:") or line[5:].strip() == "[DONE]": continue
                try: j = json.loads(line[5:])
                except Exception: continue
                usage = j.get("usage") or usage
                for ch in j.get("choices", []):
                    d = ch.get("delta", {})
                    if d.get("content"): content.append(d["content"]); tf = tf or time.perf_counter()
                    if d.get("reasoning_content") or d.get("reasoning"): reasoning.append(d.get("reasoning_content") or d.get("reasoning")); tf = tf or time.perf_counter()
                    for tc in d.get("tool_calls") or []:
                        tf = tf or time.perf_counter()
                        c = calls.setdefault(tc.get("index", 0), {"id": tc.get("id") or f"call_{len(calls)}", "name": "", "arguments": ""})
                        fn = tc.get("function") or {}
                        if fn.get("name"): c["name"] += fn["name"]
                        a = fn.get("arguments")
                        if a: c["arguments"] += a if isinstance(a, str) else json.dumps(a)
        t1 = time.perf_counter()
        text = "".join(content)
        return {"content": strip_think(text), "raw": text, "reasoning_chars": sum(map(len, reasoning)),
                "tool_calls": [calls[k] for k in sorted(calls)], "ttft": (tf or t1) - t0, "total": t1 - t0,
                "completion_tokens": usage.get("completion_tokens"), "prompt_tokens": usage.get("prompt_tokens")}

def strip_think(t):
    return re.sub(r"<think>.*?</think>", "", t, flags=re.S).strip()

# ------------------------------------------------------------------ prompts
def build_messages(task):
    parts = []
    for c in task.get("context", []):
        p = os.path.join(TASKS, c)
        files = sorted(glob.glob(os.path.join(p, "**", "*"), recursive=True)) if os.path.isdir(p) else [p]
        for f in files:
            if os.path.isfile(f):
                parts.append(f'<document path="{os.path.relpath(f, TASKS)}">\n{open(f, errors="replace").read()}\n</document>')
    user = ("\n\n".join(parts) + "\n\n" if parts else "") + task["prompt"]
    msgs = []
    if task.get("system"): msgs.append({"role": "system", "content": task["system"]})
    msgs.append({"role": "user", "content": user})
    return msgs

FENCE = re.compile(r"```([\w+.-]*)[ \t]*\n(.*?)```", re.S)
def code_blocks(text, langs=None):
    out = [(l.lower(), b) for l, b in FENCE.findall(text)]
    tail = re.search(r"```([\w+.-]*)[ \t]*\n((?:(?!```).)*)$", FENCE.sub("", text), re.S)   # final block left open (hit max_tokens)
    if tail and tail.group(2).strip(): out.append((tail.group(1).lower(), tail.group(2)))
    if langs: out = [(l, b) for l, b in out if l in langs] or [(l, b) for l, b in out if l == ""]
    return [b for _, b in out]

# ------------------------------------------------------------------ checkers (each returns dict(passed: bool|None, score: 0..1|None, detail))
def sh(cmd, timeout=180, **kw):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)
        return p.returncode, (p.stdout + p.stderr)
    except subprocess.TimeoutExpired:
        return 124, "timeout"

def chk_pytest(task, text):
    blocks = code_blocks(text, {"python", "py"})
    if not blocks: return {"passed": False, "score": 0.0, "detail": "no python code block"}
    d = tempfile.mkdtemp(prefix="uc_py_"); open(f"{d}/solution.py", "w").write(max(blocks, key=len))
    shutil.copy(os.path.join(TASKS, task["check"]["tests"]), d)
    name = f"uc-pytest-{random.getrandbits(32):x}"
    rc, out = sh(["docker", "run", "--rm", "--name", name, "--network", "none", "-v", f"{d}:/work", "-w", "/work", "usecase-py",
                  "timeout", "-k", "5", "100", "python", "-m", "pytest", "-q", "-p", "no:cacheprovider"], timeout=120)
    if rc == 124: sh(["docker", "rm", "-f", name])        # a hung solution must not leave its container spinning
    p = int((re.search(r"(\d+) passed", out) or [0, 0])[1]); f = int((re.search(r"(\d+) failed", out) or [0, 0])[1])
    e = int((re.search(r"(\d+) error", out) or [0, 0])[1])
    tot = p + f + e
    return {"passed": rc == 0, "score": (p / tot) if tot else 0.0, "detail": out[-600:]}

BANNED_GD = re.compile(r"\b(OS|FileAccess|DirAccess|JavaScriptBridge|HTTPRequest|HTTPClient|StreamPeerTCP|TCPServer|PacketPeerUDP|ProjectSettings|EditorInterface|Engine\.get_main_loop|ResourceSaver)\b")
def chk_godot(task, text):
    blocks = code_blocks(text, {"gdscript", "gd", "godot"})
    if not blocks: return {"passed": False, "score": 0.0, "detail": "no gdscript block"}
    src = max(blocks, key=len)
    if BANNED_GD.search(src): return {"passed": False, "score": 0.0, "detail": "uses a banned API: " + BANNED_GD.search(src).group(0)}
    d = tempfile.mkdtemp(prefix="uc_gd_"); open(f"{d}/project.godot", "w").write('config_version=5\n')
    open(f"{d}/solution.gd", "w").write(src); shutil.copy(os.path.join(TASKS, task["check"]["test"]), f"{d}/test.gd")
    rc, out = sh([GODOT, "--headless", "--path", d, "--script", "res://test.gd"], timeout=90)
    fails = len(re.findall(r"^FAIL", out, re.M))
    err = re.search(r"SCRIPT ERROR|Parse Error|Failed to load script", out)   # engine "ERROR:" logs (e.g. JSON.parse on bad input) are not failures
    # Godot exits 0 even when the script errors, and a runtime error aborts run() so _init still prints PASS: require the
    # marker AND no script error
    ok = "RESULT PASS" in out and not err
    return {"passed": ok, "score": 1.0 if ok else 0.0, "detail": out[-600:], "fails": fails}

def chk_docker_script(task, text):
    blocks = code_blocks(text, {"bash", "sh", "shell", "zsh"})
    if not blocks: return {"passed": False, "score": 0.0, "detail": "no bash block"}
    d = tempfile.mkdtemp(prefix="uc_sh_"); c = task["check"]
    open(f"{d}/answer.sh", "w").write(max(blocks, key=len)); open(f"{d}/setup.sh", "w").write(c["setup"]); open(f"{d}/check.sh", "w").write(c["check"])
    rc, out = sh(["docker", "run", "--rm", "--network", "none", "-v", f"{d}:/task:ro", c["image"], "bash", "-c",
                  "bash /task/setup.sh >/dev/null 2>&1; timeout 60 bash /task/check.sh"], timeout=150)
    return {"passed": rc == 0, "score": 1.0 if rc == 0 else 0.0, "detail": out[-600:]}

HEAD_FILE = re.compile(r"^#{2,4}\s+`?([\w./-]+\.\w+)`?\s*$\n+```[\w+.-]*[ \t]*\n(.*?)```", re.S | re.M)
def files_from_answer(text):
    """Files given as '### path' headings followed by a fenced block."""
    return {p.strip("/"): body for p, body in HEAD_FILE.findall(text) if ".." not in p}

def write_files(d, files):
    for p, body in files.items():
        os.makedirs(os.path.dirname(os.path.join(d, p)) or d, exist_ok=True); open(os.path.join(d, p), "w").write(body)

def yaml_blocks(text):
    return code_blocks(text, {"yaml", "yml"})

def chk_kubeconform(task, text):
    b = yaml_blocks(text)
    if not b: return {"passed": False, "score": 0.0, "detail": "no yaml block"}
    d = tempfile.mkdtemp(prefix="uc_k8s_")
    for i, y in enumerate(b): open(f"{d}/m{i}.yaml", "w").write(y)
    flags = (task["check"].get("flags") or "-strict -ignore-missing-schemas").split()
    rc, out = sh(["kubeconform", *flags, "-summary", d], timeout=120)
    return {"passed": rc == 0, "score": 1.0 if rc == 0 else 0.0, "detail": out[-600:]}

def ansible_collections_path():
    hits = glob.glob("/opt/homebrew/Cellar/ansible/*/libexec/lib/python3*/site-packages/ansible_collections")
    return os.path.dirname(sorted(hits)[-1]) if hits else ""

def chk_ansible(task, text):
    c = task["check"]; d = tempfile.mkdtemp(prefix="uc_ans_")
    files = files_from_answer(text)
    if c.get("targets"):
        if not files: return {"passed": False, "score": 0.0, "detail": "no '### path' files in answer"}
        write_files(d, files); targets = c["targets"]
        missing = [t for t in targets if not os.path.exists(os.path.join(d, t))]
        if missing: return {"passed": False, "score": 0.0, "detail": f"missing target files {missing}; got {sorted(files)}"}
    else:
        b = yaml_blocks(text)
        if not b: return {"passed": False, "score": 0.0, "detail": "no yaml block"}
        open(f"{d}/answer.yml", "w").write(max(b, key=len)); targets = ["answer.yml"]
    if c.get("ansible_cfg"): open(f"{d}/ansible.cfg", "w").write(c["ansible_cfg"])
    env = dict(os.environ, ANSIBLE_COLLECTIONS_PATH=ansible_collections_path())
    cmd = [os.path.expanduser("~/.local/bin/ansible-lint"), "--offline", "-q"] + (["--profile", c["profile"]] if c.get("profile") else []) + targets
    rc, out = sh(cmd, timeout=240, cwd=d, env=env)
    return {"passed": rc == 0, "score": 1.0 if rc == 0 else 0.0, "detail": out[-800:], "files": sorted(files)}

def chk_tofu(task, text):
    root = tempfile.mkdtemp(prefix="uc_tf_"); files = files_from_answer(text); wd = task["check"].get("workdir", "")
    if files and wd:
        write_files(root, files); d = os.path.join(root, wd)
        if not glob.glob(os.path.join(d, "*.tf")): return {"passed": False, "score": 0.0, "detail": f"no .tf files in {wd}; got {sorted(files)}"}
    else:
        b = code_blocks(text, {"hcl", "terraform", "tf"})
        if not b: return {"passed": False, "score": 0.0, "detail": "no hcl/terraform block"}
        d = root; open(f"{d}/main.tf", "w").write("\n\n".join(b))
    rc1, o1 = sh(["tofu", "fmt", "-check", "-diff", "-recursive"], cwd=d)
    rc2, o2 = sh(["tofu", "init", "-backend=false", "-input=false"], cwd=d, timeout=180)
    rc3, o3 = sh(["tofu", "validate", "-no-color"], cwd=d) if rc2 == 0 else (None, "init failed: " + o2[-300:])
    score = (0.3 if rc1 == 0 else 0) + (0.7 if rc3 == 0 else 0)
    return {"passed": rc3 == 0, "score": score, "detail": f"fmt rc={rc1}\n{o1[-200:]}\nvalidate rc={rc3}\n{o3[-400:]}"}

def chk_plist(task, text):
    b = [x for x in code_blocks(text) if "<plist" in x]
    if not b: return {"passed": False, "score": 0.0, "detail": "no plist"}
    d = tempfile.mkdtemp(prefix="uc_pl_"); open(f"{d}/a.plist", "w").write(b[0])
    rc, out = sh(["plutil", "-lint", f"{d}/a.plist"])
    return {"passed": rc == 0, "score": 1.0 if rc == 0 else 0.0, "detail": out[-300:]}

def chk_shellcheck(task, text):
    b = code_blocks(text, {"bash", "sh", "shell", "zsh"})
    if not b: return {"passed": None, "score": None, "detail": "no shell block"}
    d = tempfile.mkdtemp(prefix="uc_sc_"); open(f"{d}/a.sh", "w").write(max(b, key=len))
    rc, out = sh(["shellcheck", "-s", "bash", "-S", "warning", "-f", "gcc", f"{d}/a.sh"])
    n = len([l for l in out.splitlines() if ": warning:" in l or ": error:" in l])
    return {"passed": n == 0, "score": 1.0 if n == 0 else max(0.0, 1 - 0.2 * n), "detail": out[-500:], "warnings": n}

def chk_ink(task, text):
    b = code_blocks(text, {"ink"}) or code_blocks(text)
    if not b: return {"passed": False, "score": 0.0, "detail": "no ink block"}
    d = tempfile.mkdtemp(prefix="uc_ink_"); open(f"{d}/a.ink", "w").write(max(b, key=len))
    rc, out = sh([INKLECATE, "-o", f"{d}/a.json", f"{d}/a.ink"])
    ok = rc == 0 and os.path.exists(f"{d}/a.json") and "ERROR" not in out
    return {"passed": ok, "score": 1.0 if ok else 0.0, "detail": out[-500:]}

NPC_EMO = {"neutral", "happy", "angry", "sad", "afraid", "suspicious"}; NPC_ACT = {"none", "give_item", "attack", "flee", "offer_quest"}
def chk_npc(task, text):
    t = text.strip()
    if t.startswith("```"): t = re.sub(r"^```\w*\n?|```$", "", t).strip()
    m = re.search(r"\{.*\}", t, re.S)
    try: j = json.loads(m.group(0) if m else t)
    except Exception: return {"passed": False, "score": 0.0, "detail": "not JSON"}
    probs = []
    if not isinstance(j.get("line"), str): probs.append("line")
    elif len(j["line"].split()) > task["check"].get("max_words", 40): probs.append(f"{len(j['line'].split())} words")
    if j.get("emotion") not in NPC_EMO: probs.append(f"emotion={j.get('emotion')}")
    if j.get("action") not in NPC_ACT: probs.append(f"action={j.get('action')}")
    extra = text.strip() != (m.group(0) if m else "").strip()
    return {"passed": not probs, "score": max(0.0, 1 - 0.34 * len(probs)), "detail": ", ".join(probs) or "ok", "extra_text": extra}

def chk_citations(task, text):
    ids = set()
    for c in task.get("context", []):
        ids |= set(re.findall(r"^\[([A-Z]+\d+)\]", open(os.path.join(TASKS, c), errors="replace").read(), re.M))
    cited = set()
    for grp in re.findall(r"\[([A-Z]+\d+(?:\s*(?:[,;]|[-\u2013\u2014]|to)\s*[A-Z]*\d+)*)\]", text):   # [P3], [P3, P7], [A2-A7]
        for part in re.split(r"\s*[,;]\s*", grp):
            m = re.fullmatch(r"([A-Z]+)(\d+)\s*(?:[-\u2013\u2014]|to)\s*([A-Z]*)(\d+)", part)
            if m and (not m.group(3) or m.group(3) == m.group(1)) and int(m.group(4)) - int(m.group(2)) <= 60:
                cited |= {f"{m.group(1)}{i}" for i in range(int(m.group(2)), int(m.group(4)) + 1)}
            else:
                cited |= set(re.findall(r"[A-Z]+\d+", part))
    bad = sorted(cited - ids)
    sup = set(task.get("supporting_paragraphs", []))
    return {"passed": None, "score": None, "detail": f"cited {len(cited)}, invalid {bad[:10]}, supporting hit {len(cited & sup)}/{len(sup)}",
            "cited": sorted(cited), "invalid": bad, "support_recall": (len(cited & sup) / len(sup)) if sup else None}

CHECKS = {"pytest": chk_pytest, "godot": chk_godot, "docker-script": chk_docker_script, "kubeconform": chk_kubeconform,
          "ansible-lint": chk_ansible, "tofu-validate": chk_tofu, "tofu-fmt-validate": chk_tofu, "plist-lint+judge": chk_plist,
          "shellcheck+judge": chk_shellcheck, "inklecate+judge": chk_ink, "npc-json+judge": chk_npc, "judge+citations": chk_citations}

# ------------------------------------------------------------------ agent loop
TOOLS = [
    {"type": "function", "function": {"name": "bash", "description": "Run a shell command in the sandbox (working directory /work). Returns exit code and output.",
     "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}},
    {"type": "function", "function": {"name": "read_file", "description": "Read a text file.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "Create or overwrite a text file with the given content.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "list_files", "description": "List files under a directory (recursive).",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "finish", "description": "Call when the task is done, with a short summary of what you changed and why.",
     "parameters": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}}},
]
AGENT_SYS = ("You are an autonomous engineer working in a sandboxed Linux environment through tools. Inspect before changing things, "
             "make the smallest correct change, verify it (run tests or the relevant check), then call finish. If your engine cannot emit "
             "native tool calls, reply with exactly one JSON object per turn like {\"tool\": \"bash\", \"args\": {\"command\": \"ls\"}}.")
MAX_TURNS = 20

XML_CALL = re.compile(r"<function=([\w.-]+)>(.*?)</function>", re.S)
XML_PARAM = re.compile(r"<parameter=([\w.-]+)>\s*\n?(.*?)\n?\s*</parameter>", re.S)
def parse_text_call(content):
    m = XML_CALL.search(content or "")                    # Qwen3-Coder style: <tool_call><function=bash><parameter=command>ls</parameter>...
    if m and m.group(1) in {t["function"]["name"] for t in TOOLS}:
        return m.group(1), {k: v for k, v in XML_PARAM.findall(m.group(2))}
    for m in re.finditer(r"\{[^{}]*\"(?:tool|name)\"\s*:\s*\"(\w+)\"[^{}]*(?:\{.*?\})?[^{}]*\}", content, re.S):
        try:
            j = json.loads(m.group(0))
            name = j.get("tool") or j.get("name"); args = j.get("args") or j.get("arguments") or j.get("parameters") or {}
            if isinstance(args, str): args = json.loads(args)
            if name in {t["function"]["name"] for t in TOOLS}: return name, args
        except Exception:
            continue
    return None

class Sandbox:
    def __init__(self, task):
        self.task = task; c = task["check"]; self.name = f"uc-{task['id']}-{random.getrandbits(24):x}"
        self.dir = None
        if task.get("sandbox"):
            self.dir = tempfile.mkdtemp(prefix="uc_sb_"); shutil.copytree(os.path.join(TASKS, task["sandbox"]), self.dir, dirs_exist_ok=True)
        image = c.get("agent_image") or ("usecase-ubuntu" if c["type"] == "docker-session" else c.get("image", "usecase-ubuntu"))
        vol = ["-v", f"{self.dir}:/work"] if self.dir else []
        sh(["docker", "run", "-d", "--name", self.name, "--network", "none", "--entrypoint", "sleep", *vol, "-w", "/work" if self.dir else "/root", image, "infinity"])
        rc, _ = sh(["docker", "exec", self.name, "sh", "-c", "command -v bash"])
        self.shell = ["bash", "-lc"] if rc == 0 else ["sh", "-c"]
        if c["type"] == "docker-session":
            self.exec(c["setup"], timeout=120)
    def exec(self, cmd, timeout=60):
        rc, out = sh(["docker", "exec", self.name, *self.shell, cmd], timeout=timeout)
        return rc, out
    def tool(self, name, args):
        if name == "bash":
            rc, out = self.exec(args.get("command", ""), timeout=90)
            return f"exit={rc}\n{out[-6000:]}"
        if name == "read_file":
            rc, out = self.exec(f"cat -- {quote(args.get('path', ''))}")
            return out[-12000:] if rc == 0 else f"error: {out[-500:]}"
        if name == "write_file":
            p = args.get("path", ""); tmp = tempfile.mktemp(); open(tmp, "w").write(args.get("content", ""))
            self.exec(f"mkdir -p \"$(dirname -- {quote(p)})\"")
            rc, out = sh(["docker", "cp", tmp, f"{self.name}:{p if p.startswith('/') else '/work/' + p if self.dir else '/root/' + p}"])
            return "ok" if rc == 0 else f"error: {out[-300:]}"
        if name == "list_files":
            rc, out = self.exec(f"find {quote(args.get('path', '.') or '.')} -type f -not -path '*/.git/*' | head -200")
            return out[-6000:]
        return "unknown tool"
    def check(self):
        c = self.task["check"]
        if c["type"] == "docker-session":
            rc, out = self.exec(c["check"], timeout=120)
        else:
            src = os.path.join(TASKS, self.task["sandbox"])
            for prot in ("tests", "check.sh", "guard.py", ".ansible-lint", "schemas"):   # the agent may not change the checks
                o = os.path.join(src, prot); w = os.path.join(self.dir, prot)
                if os.path.isdir(o): shutil.rmtree(w, ignore_errors=True); shutil.copytree(o, w)
                elif os.path.isfile(o): shutil.copy(o, w)
            rc, out = sh(["docker", "run", "--rm", "--network", "none", "--entrypoint", "sh", "-v", f"{self.dir}:/work", "-w", "/work", c["image"], "-c", c["cmd"]], timeout=300)
        return {"passed": rc == 0, "score": 1.0 if rc == 0 else 0.0, "detail": out[-800:]}
    def close(self):
        sh(["docker", "rm", "-f", self.name])

def quote(s):
    return "'" + str(s).replace("'", "'\\''") + "'"

def run_agentic(eng, task):
    sysmsg = AGENT_SYS if eng.native_tools else AGENT_SYS + "\n\nAvailable tools (JSON schema):\n" + json.dumps([t["function"] for t in TOOLS], indent=1)
    sb = Sandbox(task); msgs = [{"role": "system", "content": sysmsg}, {"role": "user", "content": task["prompt"]}]
    steps = []; t0 = time.perf_counter(); tokens = 0; finished = False; summary = ""; errors = 0
    try:
        for turn in range(MAX_TURNS):
            try: r = eng.chat(msgs, 2048 + eng.extra.get("reasoning_budget", 0), tools=TOOLS)
            except Exception as e:
                if eng.native_tools and turn == 0:          # engine rejected the tools field: fall back to the JSON text protocol
                    eng.native_tools = False; r = eng.chat(msgs, 2048)
                else: raise
            tokens += r["completion_tokens"] or 0
            calls = [(c["name"], json.loads(c["arguments"] or "{}")) for c in r["tool_calls"] if c["name"]] if r["tool_calls"] else []
            native = bool(calls)
            if not calls:
                tc = parse_text_call(r["content"])
                if tc: calls = [tc]
            if not calls:
                steps.append({"turn": turn, "text": r["content"][:400]}); errors += 1
                msgs.append({"role": "assistant", "content": r["raw"]})
                msgs.append({"role": "user", "content": "Use a tool call to continue, or call finish when done."})
                if errors >= 3: break
                continue
            if native:
                msgs.append({"role": "assistant", "content": r["raw"] or None, "tool_calls": [
                    {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}} for c in r["tool_calls"] if c["name"]]})
            else:
                msgs.append({"role": "assistant", "content": r["raw"]})
            for i, (name, args) in enumerate(calls):
                if name == "finish":
                    finished = True; summary = str(args.get("summary", ""))[:1000]; out = "done"
                else:
                    out = sb.tool(name, args)
                steps.append({"turn": turn, "tool": name, "args": {k: (str(v)[:300]) for k, v in args.items()}, "out": out[:300]})
                if native: msgs.append({"role": "tool", "tool_call_id": r["tool_calls"][i]["id"], "content": out})
                else: msgs.append({"role": "user", "content": f"Tool result ({name}):\n{out}"})
            if finished: break
        res = sb.check()
    finally:
        sb.close()
    return {"output": summary, "steps": steps, "turns": len(steps), "finished": finished, "total_s": time.perf_counter() - t0,
            "completion_tokens": tokens, "native_tools": eng.native_tools, "check": res}

# ------------------------------------------------------------------ main loop
def load_tasks(sel):
    tasks = []
    for f in sorted(glob.glob(os.path.join(TASKS, "*.jsonl"))):
        if os.path.basename(f) == "games_ffxiv.jsonl": continue          # included in games.jsonl
        for l in open(f):
            if l.strip(): tasks.append(json.loads(l))
    if sel:
        keys = sel.split(",")
        tasks = [t for t in tasks if t["usecase"] in keys or t["id"] in keys or t.get("subcase") in keys]
    return tasks

def done(cand):
    p = os.path.join(RESULTS, f"{cand}.jsonl")
    return {json.loads(l)["task"] for l in open(p)} if os.path.exists(p) else set()

def record(cand, row):
    with open(os.path.join(RESULTS, f"{cand}.jsonl"), "a") as f: f.write(json.dumps(row) + "\n")

def run_cand(cand, tasks):
    todo = [t for t in tasks if t["id"] not in done(cand)]
    if not todo: return
    eng = Engine(cand)
    if not os.path.exists(eng.m[5] or ""): log("missing model files for", cand); return
    log("== start", cand, f"{len(todo)} tasks")
    try: eng.start()
    except Exception as e:
        log("engine failed", cand, repr(e)); eng.stop(); return
    consecutive = 0
    try:
        for t in todo:
            row = {"cand": cand, "task": t["id"], "usecase": t["usecase"], "subcase": t.get("subcase"), "kind": t["kind"],
                   "ts": datetime.now().isoformat(timespec="seconds")}
            try:
                if t["kind"] == "agentic":
                    row.update(run_agentic(eng, t))
                else:
                    mt = t.get("max_tokens", MAX_TOKENS[t["usecase"]]) + eng.extra.get("reasoning_budget", 0)   # always-reasoning models get room to think
                    r = eng.chat(build_messages(t), mt)
                    row["truncated"] = bool(r["completion_tokens"] and r["completion_tokens"] >= mt - 2)
                    row.update({"output": r["content"], "ttft_s": r["ttft"], "total_s": r["total"], "completion_tokens": r["completion_tokens"],
                                "prompt_tokens": r["prompt_tokens"], "reasoning_chars": r["reasoning_chars"]})
                    fn = CHECKS.get(t["check"]["type"])
                    row["check"] = fn(t, r["content"]) if fn else {"passed": None, "score": None, "detail": "judge only"}
                row["status"] = "ok"
            except Exception as e:
                row.update({"status": "error", "error": repr(e)[:400]})
            if row["status"] == "error":                  # not recorded, so a rerun retries it
                consecutive += 1
                log(cand, t["id"], "ERROR (not recorded)", row["error"][:200])
                if consecutive >= 3:
                    log("3 errors in a row: skipping", cand); break
                continue
            consecutive = 0
            record(cand, row)
            c = row.get("check") or {}
            log(cand, t["id"], row["status"], "pass" if c.get("passed") else ("judge" if c.get("passed") is None else "fail"),
                f"{row.get('total_s', 0):.1f}s")
    finally:
        eng.stop()
        log("== stop", cand)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--cands", default=""); ap.add_argument("--tasks", default=""); ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    tasks = load_tasks(a.tasks)
    if a.limit: tasks = tasks[:a.limit]
    cands = a.cands.split(",") if a.cands else list(CANDIDATES)
    log(f"tasks={len(tasks)} cands={len(cands)}")
    for c in cands: run_cand(c, tasks)
    log("ALL DONE")

if __name__ == "__main__":
    main()
