<!-- Source: homelab-iac/docs/runbooks/proxmox-host-down-longhorn-csi-outage.md -->

---
title: "Proxmox Host Down (node-1) — Wedged Longhorn Upgrade Breaks CSI Cluster-Wide"
component: k3s-nodes / longhorn-system
severity: critical
last-updated: 2026-08-18
type: Runbook
---

# Proxmox Host Down (node-1) — Wedged Longhorn Upgrade Breaks CSI Cluster-Wide

> **RESOLVED 2026-08-20.** The host was power-cycled back and the deadlock was
> cleared by force-deleting the two stranded v1.12.0 `longhorn-manager` pods, then
> restarting `longhorn-driver-deployer` and the crashlooping `csi-*` sidecars (they do
> not clear their backoff promptly on their own). Longhorn completed its 1.12.0 to
> 1.12.1 manager upgrade, `driver.longhorn.io` re-registered on every node, and the
> valheim pod mounted after 4d18h in `ContainerCreating`.
>
> Durable fixes shipped the same day: the Longhorn chart is now pinned exactly
> (PR #373) because *any* version change triggers this rollout gate, and Alertmanager
> moved to 2 replicas with hard anti-affinity (PR #373/#374) because it was a
> single-replica StatefulSet stuck `Terminating` on the dead node, so nothing routed
> the alerts that were firing correctly in Prometheus the whole time.
>
> **Worth recording about this runbook itself:** it was filed by the scheduled
> cluster-health routine on 2026-08-18 and correctly diagnosed the entire causal chain
> two days before a human looked at the problem. The detection was not missing. It
> landed in an unreviewed pull request, which is where it stayed. Treat that as the
> real gap, not alert coverage.
>
> Background: [Longhorn upgrade deadlock](../reference/project_longhorn-upgrade-deadlock-dead-node.md),
> [Alertmanager single point of failure](../reference/project_alertmanager-single-replica-spof.md).

## Symptoms

- `kubectl get nodes` against the primary kubeconfig server (`192.0.2.50`) fails: `dial tcp 192.0.2.50:6443: connect: no route to host`. Other cluster IPs on the same `192.0.2.0/24` subnet (e.g. `.201`, `.51`, `.52`) remain reachable — this is not a general LAN outage.
- Two nodes `NotReady`/`Unknown` since `2026-08-11T23:47:08Z`:
  - `lab-kcs-vm-pve-node-1` (K3s server-1, `192.0.2.50`)
  - `lab-kca-vm-pve-node-1` (K3s agent, `192.0.2.62`)
  - Both VMs run on the same physical Proxmox host, `pve-node-1` — simultaneous loss of both indicates a host-level failure (power/hang/network), not two independent VM failures.
- `flux get all -A`: `kustomization/apps` `READY=False` — `health check failed ... timeout waiting for: [HelmRelease/games-valheim/valheim status: 'InProgress']`.
- `helmrelease/valheim` (games-valheim): `Helm rollback ... failed: release valheim failed: context deadline exceeded`.
- Pod `games-valheim/valheim-*` stuck `ContainerCreating` for days. `FailedMount` event: `driver name driver.longhorn.io not found in the list of registered CSI drivers`.
- `kubectl get csinodes`: `driver.longhorn.io` shows 0 registered drivers on every currently-healthy node; only the two dead nodes show a (stale) registration.
- `longhorn-system` namespace: `csi-attacher`, `csi-provisioner`, `csi-resizer`, `csi-snapshotter`, `longhorn-driver-deployer` Deployments all `CrashLoopBackOff`/`0 ready`.
- `longhorn-driver-deployer` logs: `Error deploying driver: CSI cannot be deployed because MountPropagation is not set: ... dial tcp 10.43.48.107:9500: connect: connection refused` (the `longhorn-backend` service).
- Healthy `longhorn-manager` pods loop: `Found old longhorn manager: longhorn-manager-gzq9f with image docker.io/longhornio/longhorn-manager:v1.12.0` — the v1.12.0→v1.12.1 upgrade is blocked waiting for old-version manager pods to be removed.
- `longhorn-csi-plugin` DaemonSet `status` reports `7/7/7` ready, but the only two actual pods (`longhorn-csi-plugin-rm6hn`, `-sk8gs`) are `Terminating`, pinned to the two dead nodes — the DaemonSet status is stale and not trustworthy while this is ongoing.
- All PVCs remain `Bound` — no data loss observed, this is a control-plane/driver-registration outage, not a storage-data outage.

## Root Cause

1. Proxmox host `pve-node-1` went unreachable at `2026-08-11T23:47:08Z`, taking down both K3s VMs it hosts (server-1 and one agent). As of this check (`2026-08-18`, 7 days later) it is still down.
2. The `NoExecute` taint for `node.kubernetes.io/unreachable` was only applied at `2026-08-18T10:05Z` (~7 days after the node actually died — worth investigating why the taint controller took so long, see Prevention). This triggered eviction of the `longhorn-manager` and `longhorn-csi-plugin` pods on both dead nodes, but eviction can't complete because the node's kubelet will never acknowledge deletion — the pods are permanently wedged in `Terminating`.
3. Longhorn is mid-upgrade from v1.12.0 to v1.12.1 (per the `longhorn` HelmRelease). The new-version `longhorn-manager` pods on healthy nodes are blocked in `upgrade.waitForOldLonghornManagersToBeFullyRemoved`, waiting for the wedged old-version pod (`longhorn-manager-gzq9f`) to disappear. It never will on its own.
4. Because the manager upgrade never completes, `longhorn-backend` (the manager API service) never accepts connections cleanly, which makes `longhorn-driver-deployer` fatal-error on every attempt, which means it never (re)applies a correctly-configured `longhorn-csi-plugin` DaemonSet / CSI driver registration on the 7 healthy nodes.
5. Net effect: **no node in the cluster can currently attach/mount a new Longhorn volume**, even though existing already-mounted volumes are unaffected. `valheim` hit this because its pod was rescheduled and needed a fresh mount. Any other pod that gets rescheduled, restarted, or newly deployed with a Longhorn PVC will hit the same failure until this is fixed.

## Diagnosis Steps

```bash
export KUBECONFIG=~/.kube/config-lab
# If the API server IP in KUBECONFIG (192.0.2.50) is down, fall back to another K3s server —
# all 3 share the same external PostgreSQL datastore/CA, so any server works:
sed 's/192.0.2.50/192.0.2.51/' ~/.kube/config-lab > /tmp/kubeconfig-fallback.yaml
export KUBECONFIG=/tmp/kubeconfig-fallback.yaml

kubectl get nodes -o wide
kubectl get node lab-kcs-vm-pve-node-1 -o jsonpath='{.status.conditions}'
kubectl get csinodes
kubectl -n longhorn-system get deploy,ds
kubectl -n longhorn-system logs deploy/longhorn-driver-deployer --tail=30
kubectl -n longhorn-system get pods -l app=longhorn-manager -o wide
flux get all -A
```

## Fix Applied (this run)

**None — read-only diagnosis only, per the unattended-session remediation boundary.** This is not a "merely stalled" Kustomization (`flux reconcile` would not fix it — the underlying CSI/mount problem is untouched by re-applying already-declared Git state), and it requires touching `NotReady` nodes and force-deleting wedged pods, both of which are outside the autonomous session's authority.

## Recommended Manual Fix (requires human judgment/approval)

1. **Investigate/restore `pve-node-1`** (Proxmox host). This is the actual root cause and the only fix that avoids the steps below recurring. Needs Proxmox console/BMC access — outside Terraform/Ansible until the host responds again.
2. **If the host is confirmed down for the foreseeable future**, unwedge the Longhorn upgrade by force-deleting the stuck pods (safe once you're sure the node is truly gone — force-deleting a pod that's still actually running elsewhere can cause split-brain):
   ```bash
   kubectl delete pod longhorn-manager-gzq9f -n longhorn-system --grace-period=0 --force
   kubectl delete pod longhorn-manager-jv6fv -n longhorn-system --grace-period=0 --force
   kubectl delete pod longhorn-csi-plugin-rm6hn -n longhorn-system --grace-period=0 --force
   kubectl delete pod longhorn-csi-plugin-sk8gs -n longhorn-system --grace-period=0 --force
   ```
3. Watch `longhorn-driver-deployer` and the CSI sidecar Deployments recover, and confirm `driver.longhorn.io` registers on the 7 healthy nodes:
   ```bash
   kubectl -n longhorn-system get pods -w
   kubectl get csinodes
   ```
4. Recover the `valheim` pod (delete to force a fresh mount attempt once CSI is healthy):
   ```bash
   kubectl delete pod -n games-valheim -l app.kubernetes.io/name=valheim
   ```
5. Force Flux to re-check the `apps` Kustomization:
   ```bash
   flux reconcile kustomization apps -n flux-system
   ```
6. Once `pve-node-1` is confirmed permanently gone (vs. temporarily down), decide whether to `kubectl delete node lab-kcs-vm-pve-node-1 lab-kca-vm-pve-node-1` and rebuild via Terraform/Ansible, or wait for the host to come back — this is a scope/cost decision for a human, not something to automate.

## Prevention

- Investigate why the `node.kubernetes.io/unreachable:NoExecute` taint took ~7 days to apply after the node actually went `Unknown` (`2026-08-11` → `2026-08-18`) instead of the default `~5 minutes` (`default-unreachable-toleration-seconds`). If this is expected K3s/cloud-controller-manager behavior here, document why; if not, it delayed pod eviction (and thus surfacing this outage) by a week.
- Add alerting on `kube_node_status_condition{condition="Ready",status!="true"}` persisting > 15 minutes, so a genuinely-down node (as opposed to a transient reboot, see `agent-node-reboot-recovery.md`) pages a human well before a week passes.
- Add alerting on Longhorn HelmRelease/`longhorn-driver-deployer` `CrashLoopBackOff` — a stuck Longhorn upgrade is a cluster-wide storage-provisioning risk, not a single-app issue, and shouldn't be discovered via an unrelated game server's pod failing to mount.
- Consider whether `longhorn-manager`/`longhorn-csi-plugin` DaemonSets should tolerate `node.kubernetes.io/unreachable` for a bounded time rather than immediately entering an unrecoverable wedge when a node disappears mid-upgrade.

## References

- Related (different failure mode — transient, self-resolving): `docs/runbooks/agent-node-reboot-recovery.md`, `docs/runbooks/longhorn-transient-manager-events.md`
- Longhorn HelmRelease: `kubernetes/platform/controllers/` (search for `longhorn`)
- Node topology: `README.md` — Proxmox Cluster diagram
- Longhorn node-failure docs: https://longhorn.io/docs/latest/high-availability/node-failure-handling/

## History

### 2026-08-18 — Scheduled cluster-health check

- Primary kubeconfig target `192.0.2.50` (K3s server-1) unreachable (`no route to host`); confirmed via fallback to `192.0.2.51`/`.52` that this is host-specific, not a full LAN/cluster outage.
- Found `lab-kcs-vm-pve-node-1` (server, `.50`) and `lab-kca-vm-pve-node-1` (agent, `.62`) — both on Proxmox host `pve-node-1` — `NotReady`/`Unknown` since `2026-08-11T23:47:08Z` (7 days).
- Traced cascading failure: wedged `Terminating` Longhorn pods on the dead nodes → blocked Longhorn v1.12.0→v1.12.1 manager upgrade → `longhorn-driver-deployer` fatal error → all CSI sidecar Deployments `CrashLoopBackOff` → `driver.longhorn.io` unregistered on all 7 healthy nodes → `valheim` pod `FailedMount` → `apps` Kustomization `READY=False`.
- All PVCs remain `Bound`; no data loss observed. No live-cluster mutation performed (outside this session's remediation boundary — needs a human to force-delete wedged pods and/or investigate the Proxmox host).

