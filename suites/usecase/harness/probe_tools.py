"""Start mlx_lm.server for one candidate and dump the raw streamed SSE for a single tool-using request."""
import json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["UC_DIRECT"] = "1"
import run as R
cand = sys.argv[1] if len(sys.argv) > 1 else "qwen3-coder-next-mlx4@mlx-lm"
e = R.Engine(cand); e.start()
try:
    msgs = [{"role": "system", "content": "You are an agent. Use the tools."},
            {"role": "user", "content": "List the files in /work, using the list_files tool."}]
    for stream in (True, False):
        body = {"model": e.model_name, "messages": msgs, "max_tokens": 200, "temperature": 0, "stream": stream,
                "tools": R.TOOLS, "chat_template_kwargs": {"enable_thinking": False}}
        req = urllib.request.Request(f"http://127.0.0.1:{e.port}/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        raw = urllib.request.urlopen(req, timeout=600).read().decode(errors="replace")
        print(f"===== stream={stream} =====\n{raw[:4000]}\n")
    r = e.chat(msgs, 200, tools=R.TOOLS)
    print("===== harness chat() =====", json.dumps({k: r[k] for k in ("content", "raw", "tool_calls")})[:2000])
    print("parse_text_call ->", R.parse_text_call(r["raw"]))
finally:
    e.stop()
