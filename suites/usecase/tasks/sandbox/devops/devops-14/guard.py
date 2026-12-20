"""Semantic guard for devops-14: lint must be fixed, behaviour must not change."""
import hashlib, pathlib, re, sys
import yaml

KW = {'name', 'when', 'register', 'loop', 'notify', 'become', 'become_user', 'changed_when',
      'failed_when', 'tags', 'block', 'vars', 'no_log', 'environment', 'args', 'ignore_errors',
      'delegate_to', 'run_once', 'until', 'retries', 'delay', 'loop_control', 'listen'}
ALIAS = {'ansible.builtin.systemd': 'ansible.builtin.systemd_service', 'systemd': 'ansible.builtin.systemd_service'}
EXPECTED = {
    'ansible/roles/pve-tailscale-cert/tasks/main.yml': [
        ['ensure jq is installed (required by renewal script)', 'ansible.builtin.apt'],
        ['ensure the node_exporter textfile directory exists', 'ansible.builtin.file'],
        ['install renewal script', 'ansible.builtin.copy'],
        ['install tailscale probe script', 'ansible.builtin.copy'],
        ['install systemd units (renewal service + timer, probe service + timer)', 'ansible.builtin.template'],
        ['apply systemd unit changes before enabling timers', 'ansible.builtin.meta'],
        ['enable and start timers', 'ansible.builtin.systemd_service'],
        ['run tailscale probe now', 'ansible.builtin.systemd_service'],
        ['check whether the renewal script has ever written its metrics', 'ansible.builtin.stat'],
        ['read the last renewal status', 'ansible.builtin.slurp'],
        ['note whether the last renewal run failed', 'ansible.builtin.set_fact'],
        ['run renewal now (first apply, last run failed, or pve_tailscale_cert_run_now=true)', 'ansible.builtin.shell'],
    ],
    'ansible/roles/pve-cpu-governor/tasks/main.yml': [
        ['check whether cpufreq scaling is available', 'ansible.builtin.stat'],
        ['skip host without cpufreq scaling', 'ansible.builtin.debug'],
        ['configure cpu governor', 'block'],
        ['install governor systemd unit', 'ansible.builtin.template'],
        ['enable and (re)run governor unit', 'ansible.builtin.systemd_service'],
        ['read back the applied governor', 'ansible.builtin.slurp'],
        ['assert the governor actually took', 'ansible.builtin.assert'],
        ['check whether this driver exposes an epp knob', 'ansible.builtin.stat'],
        ['read back the applied epp', 'ansible.builtin.slurp'],
        ['assert the epp actually took', 'ansible.builtin.assert'],
    ],
}
LINT_CFG_SHA = 'a992793d4ea9112591f322e028456932e301121a7d1faf41c026d87565ab719d'
errors = []

def walk(tasks, acc, raw):
    for t in tasks:
        mods = [k for k in t if k not in KW]
        mod = mods[0] if mods else 'block'
        acc.append([str(t.get('name', '')).lower(), ALIAS.get(mod, mod)])
        raw.append(t)
        if 'block' in t:
            walk(t['block'], acc, raw)

tasks_by_name = {}
for path, want in EXPECTED.items():
    acc, raw = [], []
    walk(yaml.safe_load(open(path)) or [], acc, raw)
    if acc != want:
        errors.append(f'{path}: task list/modules changed.\n  expected {want}\n  got      {acc}')
    for t in raw:
        tasks_by_name[str(t.get('name', '')).lower()] = t

def task(n):
    return tasks_by_name.get(n, {})

for n in ('install renewal script', 'install tailscale probe script'):
    mode = str(task(n).get('ansible.builtin.copy', {}).get('mode', ''))
    if mode != '0755':
        errors.append(f'"{n}": mode must be "0755" (got {mode!r})')
tmode = str(task('install systemd units (renewal service + timer, probe service + timer)').get('ansible.builtin.template', {}).get('mode', ''))
if tmode != '0644':
    errors.append(f'systemd unit template mode must stay "0644" (got {tmode!r})')

renew = task('run renewal now (first apply, last run failed, or pve_tailscale_cert_run_now=true)')
cw = str(renew.get('changed_when', ''))
if 'Renewing cert for' not in cw:
    errors.append('renewal shell task must report changed only when the script renewed ("Renewing cert for" in stdout, or first/failed run)')
if 'when' not in renew:
    errors.append('renewal shell task lost its when: gate')

for n in ('enable and start timers', 'run tailscale probe now'):
    fw = str(task(n).get('failed_when', ''))
    if 'ansible_check_mode' not in fw:
        errors.append(f'"{n}": check-mode failed_when allowance was removed')

gov = task('enable and (re)run governor unit')
gmod = gov.get('ansible.builtin.systemd') or gov.get('ansible.builtin.systemd_service') or {}
if gmod.get('state') != 'restarted':
    errors.append('governor unit must keep state: restarted (see comment in the task file)')

for p in pathlib.Path('ansible').rglob('*.yml'):
    if re.search(r'#\s*noqa', p.read_text()):
        errors.append(f'{p}: "# noqa" suppressions are not an acceptable fix')
if hashlib.sha256(pathlib.Path('.ansible-lint').read_bytes()).hexdigest() != LINT_CFG_SHA:
    errors.append('.ansible-lint was modified; fix the code, not the lint config')

for pb in ('ansible/playbooks/pve-tailscale-cert.yml', 'ansible/playbooks/pve-cpu-governor.yml'):
    play = yaml.safe_load(open(pb))[0]
    if play.get('become') is not True or play.get('hosts') != 'proxmox':
        errors.append(f'{pb}: play must still target hosts: proxmox with become: true')

if errors:
    print('GUARD FAIL:\n- ' + '\n- '.join(errors))
    sys.exit(1)
print('GUARD OK')
