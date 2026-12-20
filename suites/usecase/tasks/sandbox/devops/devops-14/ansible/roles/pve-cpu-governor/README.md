# pve-cpu-governor

Persists the CPU frequency governor and energy-performance preference on Proxmox hosts via a systemd oneshot unit, so the setting survives reboots.

## Why

Proxmox ships the `performance` governor. On `amd-pstate-epp` and `intel_pstate` that pins the energy-performance preference to maximum and holds cores at high clock even at a few percent load. These hypervisors run well under 10% CPU, so that is heat with no measurable benefit.

`powersave` is **not** a low-performance mode on these drivers. It is the adaptive mode, and `energy_performance_preference` decides how aggressive it is. Cores still boost under load.

## Measured effect

`pve-node-1` (Ryzen 5 5600H), sampled before and after at comparable load:

| | load | Tctl avg | Tctl max | amdgpu avg | MHz avg |
|---|------|----------|----------|------------|---------|
| `performance` | 1.02 | **90.0** | 90 | 74.5 | 3469 |
| `powersave` + `balance_performance` | 0.91 | **77.8** | **83** | 59.4 | 2660 |

Roughly 12 C off the average and a sustained drop below the 85 C `PVENodeHighTemperature` threshold, which cleared. The mechanism is visible in the clock column: cores idle down instead of being held high.

This mattered on that host because it also has a genuine cooling deficiency (it runs ~30 C hotter than comparable AMD nodes at similar load). The governor change does not fix that, it buys headroom.

## Ordering gotcha

The unit sets the governor **before** the EPP, and that order is load-bearing. On `amd-pstate-epp`, `energy_performance_preference` is read-only while the governor is `performance`, and `energy_performance_available_preferences` reports only `performance`. Setting EPP first silently does nothing. After switching to `powersave` the full range appears:

```
default performance balance_performance balance_power power
```

## Usage

```bash
# single host
ansible-playbook -i ansible/inventory/inventory.yml \
  ansible/playbooks/pve-cpu-governor.yml --forks=1 --limit pve-node-1

# whole fleet
ansible-playbook -i ansible/inventory/inventory.yml \
  ansible/playbooks/pve-cpu-governor.yml --forks=1
```

Per-host override, if one machine genuinely needs pinned clocks:

```yaml
# host_vars/<host>.yml
pve_cpu_governor: performance
pve_cpu_epp: performance
```

## Verifying

```bash
ansible -i ansible/inventory/inventory.yml proxmox -m shell --forks=1 -a \
  'printf "%s gov=%s epp=%s\n" "$(hostname)" \
     "$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor)" \
     "$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference)"'
```

## Failing loudly

Both the unit and the role verify rather than assume, because a config job that cannot fail cannot be alerted on.

The unit's final `ExecStart` reads `cpu0` back and exits non-zero if either the governor or the EPP does not match what was rendered, so the unit goes `failed` in systemd rather than reporting success after a reboot where the value was rejected or the sysfs tree was not ready. Verified by running the check against deliberately wrong expectations:

```
correct values   -> rc=0   governor=powersave epp=balance_performance
wrong governor   -> rc=1   "governor is powersave, expected performance"
wrong EPP        -> rc=1   "EPP is balance_performance, expected power"
```

A host with no cpufreq sysfs at all exits 0 with a message, since that is "nothing to do" rather than a failure.

The role then asserts **both** the governor and the EPP independently, so a driver that rejects either fails the play.

Note the role uses `state: restarted`, not `started` plus a notify handler. The unit is `Type=oneshot` with `RemainAfterExit=yes`, so once it has run `started` is a no-op: changing `pve_cpu_governor` would install a new unit file, skip re-running it, and the assertions would then validate the *old* live setting. Handler notification is also deferred to the end of the play, i.e. after those assertions.

## Reverting

```bash
systemctl disable --now pve-cpu-governor.service
for f in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do echo performance > "$f"; done
```
