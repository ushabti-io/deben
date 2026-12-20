import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); os.environ["UC_DIRECT"] = "1"
import run as R
tasks = {t["id"]: t for t in R.load_tasks("coding-01,research-01,npc-01")}
e = R.Engine("muse-glimmer-30b-mlx4@omlx"); e.start()
try:
    for strength in ["low", "high"]:
        e.extra = {"template_kwargs": {"reasoning_strength": strength}}
        for tid in ["coding-01", "npc-01"]:
            t = tasks[tid]; mt = t.get("max_tokens", R.MAX_TOKENS[t["usecase"]])
            r = e.chat(R.build_messages(t), mt)
            print(strength, tid, "max", mt, "tokens", r["completion_tokens"], "reasoning_chars", r["reasoning_chars"], "content_chars", len(r["content"]), f"{r['total']:.1f}s", repr(r["content"][:160]), flush=True)
finally: e.stop()
