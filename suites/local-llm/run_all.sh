#!/bin/zsh
# Waits for the baseline run (bench.py) to finish, then runs the speculative-decoding pass.
cd "${0:A:h}"
while pgrep -f "python3 bench.py" >/dev/null; do sleep 30; done
caffeinate -dimsu python3 spec.py >> logs/spec.out 2>&1
