#!/usr/bin/env python3
"""One long streamed request through LocalRouter, to see whether its 300 s provider cutoff applies to streams.

Asks the model to count far past what max_tokens allows, so the reply has to run for several minutes
(about 30000 tokens at 50 to 60 tok/s is 8 to 10 minutes). Thinking is switched off where the chat
template supports it, so tokens arrive as visible content.

    REVIEW_API_KEY=... python3 probe_stream.py

Reads the key from REVIEW_API_KEY only. Prints progress every 60 s and a verdict at the end.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base-url", default="http://localhost:3625/v1")
ap.add_argument("--model", default="Qwen3.8-27B-UD-Q8_K_XL")
ap.add_argument("--max-tokens", type=int, default=30000)
ap.add_argument("--idle-timeout", type=int, default=120)
a = ap.parse_args()

key = os.environ.get("REVIEW_API_KEY")
if not key:
    sys.exit("REVIEW_API_KEY is not set")

payload = {
    "model": a.model,
    "messages": [{"role": "user", "content":
                  "Write every integer from 1 to 20000 in order, one per line, digits only. "
                  "No other text, no code, no ranges, no skipping. Start now."}],
    "max_tokens": a.max_tokens,
    "temperature": 0,
    "stream": True,
    "stream_options": {"include_usage": True},
    "chat_template_kwargs": {"enable_thinking": False},
}
req = urllib.request.Request(a.base_url.rstrip("/") + "/chat/completions", data=json.dumps(payload).encode(),
                             headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})

t0 = time.time()
chunks = reasoning = 0
last_line, finish, usage, served, error, first = "", None, {}, "", None, None
next_report = 60
try:
    with urllib.request.urlopen(req, timeout=a.idle_timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if body == "[DONE]":
                break
            try:
                ch = json.loads(body)
            except json.JSONDecodeError:
                continue
            if ch.get("error"):
                error = f"error event in stream: {ch['error']}"
                break
            served = served or str(ch.get("model") or "")
            usage = ch.get("usage") or usage
            for c in ch.get("choices") or []:
                d = c.get("delta") or {}
                if d.get("content"):
                    chunks += 1
                    first = first or time.time() - t0
                    last_line = (last_line + d["content"]).splitlines()[-1] if (last_line + d["content"]).strip() else last_line
                if d.get("reasoning_content") or d.get("reasoning"):
                    reasoning += 1
                finish = c.get("finish_reason") or finish
            el = time.time() - t0
            if el >= next_report:
                print(f"  {el:4.0f}s  {chunks} content chunks, {reasoning} reasoning chunks, last line: {last_line[-20:]!r}",
                      flush=True)
                next_report += 60
except urllib.error.HTTPError as e:
    error = f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}"
except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
    error = f"connection: {e!r}"

el = time.time() - t0
print(f"\nelapsed        {el:.0f}s")
print(f"served by      {served or '?'}")
print(f"first token    {first:.1f}s" if first else "first token    none")
print(f"chunks         {chunks} content, {reasoning} reasoning")
print(f"usage          {usage or 'not sent'}")
print(f"finish_reason  {finish}")
print(f"last line      {last_line[-30:]!r}")
print(f"error          {error or 'none'}")
if finish and not error and el > 300:
    print(f"\nVERDICT: streaming got past LocalRouter's 300 s cutoff ({el:.0f}s, finished with '{finish}').")
elif finish and not error:
    print(f"\nVERDICT: inconclusive, the reply finished in {el:.0f}s, under 300 s.")
else:
    print(f"\nVERDICT: the stream was cut at {el:.0f}s without finishing"
          f"{' (about 300 s: LocalRouter cuts streams too)' if 290 <= el <= 320 else ''}.")
