import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); os.environ["UC_DIRECT"] = "1"
import run as R
e = R.Engine("qwen3-coder-next-mlx4@mlx-lm"); print("native_tools", e.native_tools); e.start()
try:
    sysmsg = R.AGENT_SYS + "\n\nAvailable tools (JSON schema):\n" + json.dumps([t["function"] for t in R.TOOLS], indent=1)
    r = e.chat([{"role": "system", "content": sysmsg}, {"role": "user", "content": "List the files in /work, then read README.md."}], 300, tools=R.TOOLS)
    print("RAW:", r["raw"][:1500]); print("PARSED:", R.parse_text_call(r["content"]))
finally: e.stop()
