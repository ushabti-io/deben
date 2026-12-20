#!/bin/bash
# KnowLine-31B behind /v1/systemone on a Mac: llama-server (Metal) for the GGUF + the PelaAI front end with
# --backend llamacpp. Same front-end settings as PelaAI's serve_knowline.sh (Gen1.5): temperature 1, read twice up
# to 3,000 tokens, temperatures.json (score / 0.6944), header when long 32768. One llama-server slot, so --workers 1.
#
#   bash serve_knowline_gguf.sh <path to KnowLine GGUF> [port=8080]
#   curl -s http://127.0.0.1:8080/v1/systemone -H 'Content-Type: application/json' -d '{"state": "...", "questions": {...}}'
#
# llama-server listens on port + 1000. The tokenizer and chat template come from TOKENIZER (default
# PelaAI/KnowLine-31B-Gen1; transformers downloads only the tokenizer files, a few MB). Ctrl-C stops both.
set -euo pipefail
GGUF=${1:?usage: serve_knowline_gguf.sh <KnowLine GGUF> [port]}
PORT=${2:-8080}; LLAMA_PORT=$((PORT + 1000)); HOST=${HOST:-127.0.0.1}
CTX=${CTX:-16384}; TOKENIZER=${TOKENIZER:-PelaAI/KnowLine-31B-Gen1}
HERE=$(cd "$(dirname "$0")" && pwd)

llama-server -m "$GGUF" -ngl 99 -fa on -c "$CTX" -b 8192 -ub 8192 -np 1 --port "$LLAMA_PORT" \
  > "$HERE/llama-server.log" 2>&1 &
LLAMA=$!
trap 'kill "$LLAMA" 2>/dev/null || true' EXIT
until curl -sf -m 3 "http://127.0.0.1:$LLAMA_PORT/health" > /dev/null; do
  sleep 3; kill -0 "$LLAMA" 2>/dev/null || { echo "llama-server exited, see $HERE/llama-server.log" >&2; exit 1; }
done

uv run --no-project --with "transformers==5.12.1" --with requests --with jinja2 \
  python "$HERE/knowline_server.py" --model "$TOKENIZER" --backend llamacpp --url "http://127.0.0.1:$LLAMA_PORT" \
  --served-model-name knowline-31b --temperature 1 --workers 1 --host "$HOST" --port "$PORT" \
  --temperatures "$HERE/temperatures.json" --header-when-long 32768 ${EXTRA_ARGS:-}
