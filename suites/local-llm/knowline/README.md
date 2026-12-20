# KnowLine-31B `/v1/systemone` on a GGUF (llama-server)

llama.cpp serves `/v1/systemone` natively only for GGUFs whose metadata declares a supported decision type
(`<arch>.decision.type`: kev, laya, clef, nimble, openjev, lev, d1, ...). KnowLine is not one of them, and the
mradermacher GGUF has no `gemma4.decision.*` keys, so llama-server, and LM Studio on top of llama.cpp, treat it as a
plain chat model. PelaAI's own front end does the decision part; this folder runs it on llama-server.

| File | What |
|---|---|
| `knowline_server.py` | PelaAI KnowLine-31B-Gen1.5 front end (MIT), unchanged except for `--backend llamacpp` (class `LlamaCpp`) |
| `knowline_layout.py`, `temperatures.json` | From the same release, unchanged |
| `serve_knowline_gguf.sh` | Starts llama-server (Metal) + the front end with PelaAI's serving settings |

```bash
bash serve_knowline_gguf.sh ~/.lmstudio/models/mradermacher/KnowLine-31B-Gen1-GGUF/KnowLine-31B-Gen1.Q4_K_S.gguf 8080
curl -s http://127.0.0.1:8080/v1/systemone -H 'Content-Type: application/json' -d '{
  "state": "Customer: my order arrived broken, I want my money back.",
  "questions": {"refund": {"type": "noul", "instructions": "Should the agent offer a refund?"},
                "tone": {"type": "choice", "instructions": "Customer tone?",
                         "criteria": {"angry": "Angry", "neutral": "Neutral", "happy": "Happy"}}}}'
```

Notes:
- Gen1.5 weights are byte-identical to Gen1 (PelaAI's Gen1.5 card); only the front end changed, so the Gen1 GGUF is right.
- The GGUF keeps the readout temperature folded into the weights: `gemma4.final_logit_softcapping = 20.833` (checked
  in the header of the Q4_K_M file, 2026-11-10). Do not override it.
- The prompt is sent as token ids from the HF tokenizer (`PelaAI/KnowLine-31B-Gen1`, downloaded on first run), so
  llama-server does not re-tokenize or add a second BOS.
- Label logprobs come from llama-server's top `--n-probs` (128) pre-sampling tokens; a label outside that list gets
  the lowest listed logprob and is logged ("labels outside the top 128 tokens").
- Quantization moves the probabilities; PelaAI ran bf16 only. Text only: no images or box questions.
- Tested 2026-11-10 against a mock llama-server (prompt layout, read twice, single BOS, label readout); not yet run
  on the real GGUF.
