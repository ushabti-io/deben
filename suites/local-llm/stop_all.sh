#!/bin/zsh
# Stops every benchmark process regardless of which Python launched it.
pkill -f "spec.py|bench.py|decide.py|run_rest.sh|run_all.sh|followup.sh"; sleep 3
pkill -f "mlx_lm.server|mlx_lm.benchmark|llama-bench|omlx serve|splash serve"; pkill -f "llama-server .*--port 80[0-9]0"
