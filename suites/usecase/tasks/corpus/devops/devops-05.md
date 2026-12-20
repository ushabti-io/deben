<!-- Source: homelab-iac/docs/reference/k3s-upgrade-procedure.md -->

---
title: K3s Upgrade Procedure
description: Rolling upgrade procedure for the K3s cluster including version skew policy compliance and the Ansible playbook pattern
published: true
date: 2026-02-18
tags:
  - k3s
  - kubernetes
  - upgrade
  - ansible
  - rolling-update
type: Reference
---

Rolling upgrade procedure for the K3s cluster, including version skew policy compliance and the Ansible playbook pattern.

## Version Skew Policy

Kubernetes enforces a version skew policy: the control plane and kubelets may differ by at most one minor version. Multi-minor upgrades must be performed as sequential single-minor hops.

For the homelab cluster, the current arc runs from v1.32.12 to v1.35.x as 3 sequential hops (the arc then holds at 1.35 pending an ingress migration):

```
v1.32.12+k3s1 -> v1.33.13+k3s2 (done) -> v1.34.x -> v1.35.x
```

Each hop targets the latest patch release of the next minor version. Using the latest patch within each minor version ensures security fixes are included. Re-check the release channel at hop time rather than trusting a version written into a plan earlier: the served patch suffix can move (the 1.33 hop was planned as `+k3s1` but the channel served `+k3s2`).

## Rolling Upgrade Pattern

The upgrade playbook (`ansible/playbooks/k3s-upgrade.yml`) follows a 5-phase pattern:

### Phase 1: Pre-flight Checks

- Record the current K3s version across all nodes
- Verify all nodes report `Ready` status
- Check for `CrashLoopBackOff` pods (warning, not blocking)

### Phase 2: PostgreSQL Backup

- Dump the K3s database on the PostgreSQL VM before any changes
- Backups stored at `/var/backups/k3s-upgrade/` with version and timestamp

### Phase 2b: Server Token Backup

- Reads `/var/lib/rancher/k3s/server/token` from server 1 and stores it next to the PG dumps on the database host
- A datastore restore is unreadable without the matching token (K3s derives the bootstrap-data encryption key from it); dump + token together are the rollback anchor

### Phase 3: Upgrade Servers (serial: 1)

For each server node, one at a time:

1. **Drain** the node (`kubectl drain --ignore-daemonsets --delete-emptydir-data --timeout=300s`)
2. **Install** the target K3s version using the official installer script
3. **Wait** for the K3s service to be active and the node to report Ready
4. **Uncordon** the node
5. **Pause** 30 seconds before proceeding to the next server

Drain and uncordon commands are delegated to the first server node (which runs kubectl).

### Phase 4: Upgrade Agents (serial: 1)

Same drain/install/uncordon pattern as servers, but:

- Uses `K3S_URL` and `K3S_TOKEN` environment variables for the installer
- The K3s agent service name is `k3s-agent` (not `k3s`)
- Node readiness checks are delegated to a server node (agents do not run kubectl)

### Phase 5: Post-upgrade Verification

- Verify all nodes report the target version
- Confirm all nodes are Ready
- Check system pod health in `kube-system` namespace

## Usage

Run the playbook once per hop, passing the target version as an extra variable:

```bash
export SSH_AUTH_SOCK=~/.1password/agent.sock

# --forks=1 is required with the 1Password SSH agent
export SSH_AUTH_SOCK=~/.1password/agent.sock

# Hop 1: v1.32 -> v1.33 (done; the channel served +k3s2)
ansible-playbook -i inventory/k3s.yml playbooks/k3s-upgrade.yml \
  -e k3s_version=v1.33.13+k3s2 --forks=1

# Hop 2: v1.33 -> v1.34 (channel re-checked 2026-08-19: v1.34.10+k3s1)
ansible-playbook -i inventory/k3s.yml playbooks/k3s-upgrade.yml \
  -e k3s_version=v1.34.10+k3s1 --forks=1

# Hop 3: v1.34 -> v1.35 (channel re-checked 2026-08-19: v1.35.7+k3s1; the arc holds here)
ansible-playbook -i inventory/k3s.yml playbooks/k3s-upgrade.yml \
  -e k3s_version=v1.35.7+k3s1 --forks=1
```

The `k3s_version` variable must be passed at runtime via `-e` for each hop. Do not rely on the `group_vars` default: it pins the version the cluster was PROVISIONED at (currently older than the running version once the arc starts), so a bare run would serially reinstall every node at that older version, a cluster-wide downgrade under a newer datastore. A pre-flight guard for this is tracked in issue #366.

## Idempotency

Each task checks whether the node is already at the target version and skips if so. This means:

- Re-running the playbook after a partial failure resumes where it left off
- Nodes already upgraded are not drained or reinstalled
- The playbook is safe to run multiple times for the same version hop

## Flux Compatibility

K3s and Flux versions must be compatible, and the constraint is two-sided (corrected 2026-08-09, PR #362): Flux v2.7.5 supports K8s 1.32-1.34 but NOT 1.35, while Flux v2.8.x/v2.9.x declare `>=1.33.0-0` (enforced only by `flux check --pre`; the GitOps self-upgrade path has no gate). That pins the Flux upgrade to exactly one slot in the arc: after the 1.34 hop, before the 1.35 hop. Full detail: `project_flux-k8s-version-floor.md`.

## Key Files

| File | Purpose |
|------|---------|
| `ansible/playbooks/k3s-upgrade.yml` | Rolling upgrade playbook |
| `ansible/inventory/k3s.yml` | Cluster inventory (node IPs, SSH config) |
| `ansible/inventory/group_vars/k3s_cluster.yml` | Default K3s version and cluster variables |

## Operational findings (2026-08 arc)

Findings from the v1.32.12 -> v1.33.13+k3s2 hop:

- **The 120s drain timeout was too tight for slow-terminating pods.** A jupyterlab pod ignored termination and consumed the entire drain window, failing the drain step; a manual force-delete unstuck it. Fixed in PR #365: both drain tasks now use `--timeout=300s`. Scaling down known slow terminators pre-drain remains a useful belt-and-suspenders.
- **The installer task's `no_log` censors real failures.** The install task carries `K3S_TOKEN` in its environment, so `no_log: true` suppresses all output, including the actual error text when the installer fails (this applies to the Phase 4 AGENT installer only; the Phase 3 server installer carries no token and prints full output). A transient installer failure therefore surfaced as an opaque "censored" result. Fixed in PR #365: the agent installer's output now lands in `/var/log/k3s-install-last.log` on the node and a rescue block surfaces the last 40 lines on failure.
- **Transient installer failures resolve on re-run.** Because the playbook is idempotent per node via its version guard, re-running it after a failure skips nodes already at the target version and retries only the failed node. A transient installer failure needs nothing more than a re-run.

## Hop 2 pre-flight (completed 2026-08-19, window held)

Pre-flight was run and passed; the maintenance window itself was deliberately **not** started. Target confirmed against the channel server on the day: **`v1.34.10+k3s1`** (the plan's `v1.34.9` is stale; `v1.35` now serves `v1.35.7+k3s1`, and `stable` is already `v1.36.3+k3s1`).

### Gate results

| Gate | Result |
|------|--------|
| Nodes | 9/9 `Ready` on `v1.33.13+k3s2` |
| `k3s-verify.sh --quick` | 33 PASS, 0 WARN, 0 FAIL |
| HelmReleases | 26/26 Ready |
| Flux Kustomizations | 7/7 Ready |
| ExternalSecrets | 37/37 synced |
| Longhorn | single volume `attached` / `healthy`, engine `v1.12.0` (see caveat below) |
| Velero rollback anchor | `pre-k3s-hop2-20260819`, phase `Completed`, **0 errors**, 3490/3490 items, dataupload `Completed`, TTL 720h |
| Playbook drain fix (PR #365) | present, `--timeout=300s` on both drain tasks |

Caveat on the Longhorn row: the chart is pinned to **1.12.1** but the `valheim` volume still runs the **v1.12.0** engine, with the v1.12.1 engine image deployed at refCount 0. That is a version skew of exactly the kind the pre-flight's Longhorn step exists to clear before a drain cycle. It is recorded as passing here because the volume is `attached` and `healthy` and the skew is one patch, but the engine live-upgrade is still outstanding and the pre-flight runbook's Step 1 still carries its hop-1 `[DONE]` marker. **Re-run that step for hop 2 rather than trusting the marker**; the runbook header already says every DONE block is to be cleared per hop.

### The backup gate nearly shipped a stale rollback anchor

Every Velero run from 2026-08-14 through 2026-08-19 was `PartiallyFailed`. The cause was the Longhorn CSI deadlock (see [Longhorn upgrade deadlock](project_longhorn-upgrade-deadlock-dead-node.md)): with `driver.longhorn.io` unregistered, CSI snapshots could not be taken, so `snapshotMoveData` produced no `DataUpload` objects at all. The distinguishing check is not the backup phase but the presence of a completed DataUpload:

```bash
ANCHOR=pre-k3s-hop2-20260819
kubectl -n velero get datauploads -l velero.io/backup-name="$ANCHOR"   # failing backups return NO rows
```

Select on the label, not a `grep` of `get` output: the label is authoritative, while a name grep depends on the generateName prefix surviving the 63-character name limit and can match unrelated objects.

Failing backups in that window have **no** DataUpload rows. The last genuinely clean backup before the fix was `velero-daily-backup-20260813120058`, which by hop-2 time was 6 days stale and predated the fix entirely.

Be precise about what this incident does and does not demonstrate: all seven runs reported `PartiallyFailed`, so a phase check alone would have caught every one of them. What it shows is that a `PartiallyFailed` backup with **every API object backed up** still reads as survivable while being useless for restore. The DataUpload clause exists for the strictly harder case, a backup reporting `Completed` whose CSI snapshots silently produced nothing, which this window did not produce but the same broken driver could.

Running a K3s hop against that anchor would have meant a rollback target missing six days of state, with no CSI volume data. Always verify the anchor backup by phase **and** DataUpload completion, never by age or by the schedule appearing to run.

Note also that `kubectl get backups` resolves to Longhorn's CRD, not Velero's. Use `backups.velero.io` explicitly.

### Deferred decision: node-1 thermal soak

Host `pve-node-1` hosts two of the nine K3s nodes, one of them a control-plane server. It had been hard-down for 8 days and was power-cycled back roughly an hour before pre-flight.

At pre-flight it read **76.5 C CPU with 1 h uptime** (the filtered series below; an earlier unfiltered reading of 75.4 C was taken minutes before and is superseded), below the 85 C warning threshold, but that number is not yet meaningful: the box is fanless, its recorded idle is ~85 C, and it had not heat-soaked. For contrast `pve-node-3` sits at 83 C with 145 days uptime, which is a genuinely stable reading rather than a mid-climb one.

Re-check immediately before opening the window. Treat a sustained approach to 85 C as a reason to exclude both node-1 nodes from the run.

**A `kubectl cordon` does not do this.** The playbook targets `hosts: k3s_servers` and `hosts: k3s_agents` and drains each host itself, gated only on the node's current version, so a cordoned node is still upgraded. Exclusion has to happen at the Ansible layer:

```bash
ansible-playbook -i inventory/k3s.yml playbooks/k3s-upgrade.yml \
  -e k3s_version=v1.34.10+k3s1 --forks=1 \
  --limit 'all:!lab-kcs-vm-pve-node-1:!lab-kca-vm-pve-node-1'
```

Note what that leaves behind: `lab-kcs-vm-pve-node-1` is a **control-plane server**, so skipping it means running mixed K3s minor versions across the control plane until it is caught up. That is tolerable briefly but is not a resting state; the plan's one-window-per-hop rule assumes all nine nodes move together. Decide up front whether you are deferring those two nodes to a short follow-up run or postponing the hop entirely.

Queries to run first:

Query the **same series the alert evaluates**, not a bare `max` over the instance.
`PVENodeHighTemperature` filters to the CPU chips
(`chip=~"pci0000:00_0000:00:18_3|platform_coretemp_0"`, job `pve-node-exporter`); an
unfiltered max also sweeps NVMe, GPU and wifi sensors, so it can read higher than the
CPU and trigger a needless abort, or compare a different series entirely:

```bash
# 19090 by repo convention, to dodge a collision with anything already on 9090.
# Do not discard stderr: a dead tunnel makes curl print nothing, which reads as
# "the sensor series is gone" rather than "the port-forward failed".
kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 19090:9090 &
sleep 3

# CPU temperature, matching PVENodeHighTemperature's series and its 85 C threshold
curl -s --get http://localhost:19090/api/v1/query --data-urlencode \
  'query=max by(pve_node)(node_hwmon_temp_celsius{job="pve-node-exporter",chip=~"pci0000:00_0000:00:18_3|platform_coretemp_0",pve_node="pve-node-1"})'

# uptime, to judge whether the thermal reading has stabilised at all
curl -s --get http://localhost:19090/api/v1/query --data-urlencode \
  'query=time() - node_boot_time_seconds{job="pve-node-exporter",instance="192.0.2.10:9100"}'

kill %1
```

At the 2026-08-19 pre-flight both forms happened to return the same value on this
host, because its CPU chip was also its hottest sensor. That coincidence is not
guaranteed on other nodes or under load, which is why the filtered form is the one
to run.

A relapse partway through a serial control-plane restart is the worst possible timing, which is why this is a window-time decision rather than a pre-flight one.

### Alertmanager silence: do not pre-arm

Silence the alerting plane only once the window actually begins, and scope it to the
window length. Arming a silence during a hold blinds the cluster for the whole hold.

That is not what caused the 2026-08 Longhorn outage to run 8 days undetected: there
no silence was involved, the single-replica Alertmanager was simply scheduled on the
node that died, so `NodeNotReady` and `PVENodeDown` fired in Prometheus the entire
time with nothing running to route them (fixed in PR #373, see
[Alertmanager single point of failure](project_alertmanager-single-replica-spof.md)).
The two have the same effect, alerts reaching nobody, by different mechanisms. A
pre-armed silence would reproduce that effect deliberately, which is why it waits
for the window.

**Use the validated procedure in the pre-flight runbook**, Step 5.2 of
[k3s-hop-pre-flight.md](../runbooks/k3s-hop-pre-flight.md): it carries the working
port-forward-plus-curl POST path (corrected during hop 1, after `kubectl get --raw`
proved GET-only and `kubectl create --raw` returned HTTP 415), the `isRegex` field,
the backgrounded port-forward so the block survives paste, and the caveat that
`alertname=~".+"` also matches `Watchdog`. Do not restate it here; a second copy
drifts from the tested one.

Two notes now that Alertmanager runs 2 replicas (PR #373):

- `kubectl port-forward svc/...` resolves the Service to **one** backing pod; it does
  not fan out. A silence POSTed through it lands on a single replica and reaches the
  other over the :9094 gossip mesh. After the node churn a hop causes, confirm the
  silence is present on both replicas rather than assuming the Service distributed it.
  There is no Service-level way to do that; address each pod directly:

  ```bash
  for p in alertmanager-kube-prometheus-stack-alertmanager-0 \
           alertmanager-kube-prometheus-stack-alertmanager-1; do
    echo "== $p"
    kubectl -n monitoring exec "$p" -c alertmanager -- \
      wget -qO- http://localhost:9093/api/v2/silences | grep -o '"state":"[a-z]*"' | sort | uniq -c
  done
  ```

  Both should report an `active` silence. If only one does, gossip has not converged;
  re-POST through the other pod rather than waiting.
- Delete the silence when the window closes; do not wait for expiry.

## Hop 2 result (2026-08-20)

Executed `v1.33.13+k3s2` to `v1.34.10+k3s1` across 3 servers and 6 agents. Playbook exited 0 with zero `fatal:` or `FAILED!` lines and `failed=0 unreachable=0 rescued=0` on all 10 hosts.

| Check | Result |
|-------|--------|
| Nodes | 9/9 Ready on `v1.34.10+k3s1` |
| `k3s-verify.sh --quick` | 33 PASS, 0 WARN, 0 FAIL |
| HelmReleases / Kustomizations / ExternalSecrets | 26/26, 7/7, 37/37 |
| Longhorn | volume `attached`/`healthy`, migrated `node-5` to `node-2` during that drain; valheim pod 1/1 |
| Silence | armed at window start, deleted at close, `expired` on both replicas |

The 300s drain timeout from PR #365 held across all nine drains, with no repeat of hop 1's slow-terminating-pod failure. The paired PG dump and server-token backup from PR #359 both completed before any node was touched.

### Judging thermal fitness: use minutes-above-threshold, not a long max

The window nearly excluded both node-1 nodes on a misread. Immediately before it, the host's **60-minute max was 89.25 C**, above the 85 C warning threshold, which looks like a clear abort signal.

Decomposing it changed the answer:

| Measure | Value |
|---------|-------|
| Minutes above 85 C in the last 60m | 2 |
| Minutes above 85 C in the last 20m | 0 |
| Last 20m max / min | 78.6 C / 74.9 C |
| `PVENodeHighTemperature` firing or pending | no |

The 89.25 C spike was a two-minute excursion during post-boot load; the host had been power-cycled about 90 minutes earlier and was still absorbing VM starts and Longhorn replica rebuilds. A 60-minute max that spans a reboot is not a measure of steady-state thermal fitness.

The node was included and came through clean. It peaked at 88.9 C during its own control-plane upgrade, then read 82.8 C and 80.4 C while its agent was draining, i.e. cooling under the very load that was supposed to break it.

**Rule to apply next hop:** judge on minutes-above-threshold plus a recent short window (20m), and confirm against whether the alert is actually firing or pending. Never abort on a long-window max alone, and note that the alert itself requires `> 85` sustained for 5m precisely because brief excursions are expected. Excluding nodes is not free either: skipping `lab-kcs-vm-pve-node-1` would have left the control plane on mixed minors.

### Expected post-window noise

Both of these appeared at hop 1 as well and neither indicates a problem:

- **Dependent Kustomizations hold stale "dependency not ready".** After `platform-configs` goes True, `apps`, `monitoring-configs` and `staging` can still report `dependency 'flux-system/platform-configs' is not ready` from their last evaluation. Clear it by annotating the three dependents rather than waiting out their interval:

  ```bash
  TS=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  for ks in apps monitoring-configs staging; do
    kubectl -n flux-system annotate kustomization $ks reconcile.fluxcd.io/requestedAt="$TS" --overwrite
  done
  ```

- **Transient API-server timeouts during the serial server restarts.** `kubectl` returns `dial tcp <vip>:443: connect: operation timed out` for a short period. This is the expected kine brownout while a control-plane member restarts; retry rather than treating it as a node failure. Note it also breaks any long-lived `port-forward`, so a monitoring probe that establishes its tunnel once will report "no data" afterwards and needs re-establishing per poll.

## Hop 3 result and arc completion (2026-08-21)

Executed `v1.34.10+k3s1` to `v1.35.7+k3s1`. **This completes the arc**: v1.32.12 to v1.33.13 to v1.34.10 to v1.35.7, plus FluxCD v2.7.5 to v2.9.4 in the post-hop-2 slot. The arc **holds at 1.35** pending the ingress migration, because ingress-nginx is retired upstream and its final release caps at K8s 1.35.

| Check | Result |
|-------|--------|
| Nodes | 9/9 Ready on `v1.35.7+k3s1` |
| `k3s-verify.sh --quick` | 33 PASS, 0 WARN, 0 FAIL |
| HelmReleases / Kustomizations / ExternalSecrets | 26/26, 7/7, 37/37 |
| Longhorn | `attached`/`healthy` on engine v1.12.1, migrated `node-5` to `node-7` |
| Non-running pods | 0 |
| Anchor | `pre-k3s-hop3-20260821`, Completed with a Completed DataUpload |

Pre-flight Step 1 was genuinely outstanding rather than a stale marker: the volume ran engine v1.12.0 against a chart pinned 1.12.1. The live upgrade cleared it with the volume staying attached and healthy throughout, so the drain cycle ran on a matched engine.

### The window aborted midway, and the cause was not K3s

The first agent failed with the censored installer error. The installer never ran. The **agent** install task resolves `K3S_TOKEN` through a `community.general.onepassword` lookup, and the `op` CLI had no active session:

```
The lookup plugin 'community.general.onepassword' failed.
Unable to sign in to 1Password. Missing required parameters: username, master_password, secret_key, subdomain.
```

Servers carry no token, which is exactly why all three servers succeeded and the first agent failed. `serial: 1` plus a fatal aborts the play, so the run stopped with three servers upgraded, six agents behind, and **node-2 cordoned** after a successful drain, which left `stash` in `Pending`.

### Recovering without an interactive signin

`op signin` is interactive. The same secret already exists on every server node, so read it from there into a mode-0600 vars file and override the lookup:

```bash
umask 077
ansible -i ansible/inventory/k3s.yml <a-server> -m slurp   -a "src=/var/lib/rancher/k3s/server/token" --become
# base64-decode the content into /path/token.yml as:  k3s_cluster_token: "<value>"

ansible-playbook -i ansible/inventory/k3s.yml ansible/playbooks/k3s-upgrade.yml   -e k3s_version=<target> -e @/path/token.yml --forks=1

rm -f /path/token.yml
```

Re-running the whole playbook is safe: the per-node version guard skips nodes already at the target, and the drain is idempotent, so it picks the cordoned node back up, installs, uncordons, and continues with the rest. Delete the vars file afterwards.

### PR #365's rescue block does not cover this failure mode

The rescue fired (`rescued=1`) and printed `Log tail:` **empty**. The failure happened at lookup-resolution time, *before* the shell task ran, so no installer log existed to tail. #365 captures installer output and surfaces it on installer failure; it does not cover pre-execution templating failures. The real cause was only visible in Ansible's own error output above the censored line, so read upward from the censored result rather than trusting the rescue output alone.

### Expected post-hop noise

Both benign, both self-heal, and both will recur on any window that reschedules the relevant pods:

- **`PodCrashLooping` on oauth2-proxy.** It performs OIDC discovery against Keycloak at startup and exits 1 on failure with no retry (`503 Service Temporarily Unavailable` from nginx while Keycloak was being rescheduled). Once Keycloak was up it started cleanly. The alert is correct; it clears as the 15-minute window rolls.
- **longhorn-manager restart counts in the 700s.** These are historical from the 2026-08 CSI deadlock, not new. DaemonSet pods are not evicted by `--ignore-daemonsets`, so they survive drains and keep their cumulative counters. Check pod age: any created before the window carries an old count, and pods created since show 0.

