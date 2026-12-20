#!/bin/zsh
# Relaunch 2026-11-06 12:46 after trimming spec.py: finish the spec pass, then followup.sh.
cd "${0:A:h}"
caffeinate -dimsu python3 spec.py >> logs/spec.out 2>&1
./followup.sh >> logs/followup.chain.out 2>&1
