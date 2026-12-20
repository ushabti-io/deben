#!/bin/sh
# Validation for devops-14. Run inside pipelinecomponents/ansible-lint with the
# sandbox mounted at /work. Gate 1: ansible-lint (production profile, offline,
# config in .ansible-lint) on both playbooks, which pulls in their roles.
# Gate 2: guard.py — the fix must not delete/rename tasks, change modules,
# drop the check-mode failed_when logic, weaken file modes, or suppress rules.
set -eu
cd "${WORK:-/work}"
rc=0
ansible-lint ansible/playbooks/pve-tailscale-cert.yml ansible/playbooks/pve-cpu-governor.yml || rc=1
python3 guard.py || rc=1
[ "$rc" -eq 0 ] && echo "RESULT: PASS" || echo "RESULT: FAIL"
exit "$rc"
