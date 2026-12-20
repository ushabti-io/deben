<!-- Source: homelab-iac/docs/runbooks/longhorn-stale-iscsi-session.md -->

---
title: "Longhorn Volume Stuck Attaching: Stale iSCSI Session On One Node"
component: longhorn-system / k3s-nodes
severity: warning
last-updated: 2026-09-06
type: Runbook
---

# Longhorn Volume Stuck Attaching: Stale iSCSI Session On One Node

A Longhorn volume will not attach on exactly one node, while every replica is
healthy and every other volume in the cluster is fine. The node holds an iSCSI
session pointing at an instance-manager pod IP that no longer exists, and the
Longhorn engine cannot start because its frontend cleanup step tries to log out
of that dead session and fails.

First seen 2026-08-27 on `games-valheim/valheim`, diagnosed 2026-08-28 after the
deployment had been down for roughly 49 hours.

## Signature

All of these together, and the combination is what makes it distinctive:

- One volume stuck oscillating `attaching` / `detaching`, robustness flipping
  between `faulted` and `unknown`.
- **Every replica `running` with an empty `failedAt`.** The data is fine. This is
  the detail that rules out replica corruption and points at the initiator.
- **Every node `Ready`,** and every other Longhorn volume `attached` / `healthy`.
- The pod never leaves `ContainerCreating`, with repeating `FailedAttachVolume`
  events alternating between `DeadlineExceeded` and
  `Aborted ... volume is not ready for workloads`.

The confirming evidence is in the `longhorn-manager` log on the affected node:

```
level=error msg="Failed to init frontend" func="controller.(*Controller).startFrontend"
  error="device pvc-<id>: failed to stop iSCSI device: failed to logout target:
  ... iscsiadm -m node -T iqn.2019-10.io.longhorn:pvc-<id> --logout ...
  iscsiadm: initiator reported error (32 - target likely not connected)"
```

Then on the node itself:

```bash
sudo iscsiadm -m session -P 3 | grep -E 'Target:|Portal|State'
```

```
Target: iqn.2019-10.io.longhorn:pvc-<id>
  Current Portal: 10.42.3.254:3260
    iSCSI Connection State: TRANSPORT WAIT
    iSCSI Session State: FREE
    Internal iscsid Session State: REOPEN
      Attached scsi disk sdb   State: transport-offline
```

`TRANSPORT WAIT` + `REOPEN` means `iscsid` is endlessly retrying a portal that
is never coming back. Prove the portal is dead, do not assume it:

```bash
kubectl get pods -A -o wide | awk '$6=="10.42.3.254"'   # no output = dead IP
kubectl -n longhorn-system get pods -o wide | grep instance-manager | grep <node>
```

The second command shows the live instance-manager on a different IP. The session
is pinned to a pod that was replaced.

## Not to be confused with

**`proxmox-host-down-longhorn-csi-outage.md`.** That one is cluster-wide, driven
by a hard-down node, and shows empty `csinode` drivers everywhere. This one is a
single volume on a single healthy node. If more than one volume is affected, or
`kubectl get csinode` shows missing drivers, you are in the other runbook.

**`longhorn-transient-manager-events.md`.** Those events clear on their own.
This does not clear, ever, until the node reboots.

## What does not work

Recorded so nobody re-runs the whole ladder. All of this was tried on
kernel 6.8.0-124 with iscsiadm 2.1.9, and none of it cleared the session:

| Attempt | Result |
|---|---|
| `iscsiadm -m node -T <iqn> -p <portal> -u` | `error (32 - target likely not connected)` |
| `echo 1 > /sys/block/sdb/device/delete` | disk removed, session survives |
| `echo 1 > /sys/class/iscsi_session/sessionN/delete` | **no such file**, the knob does not exist on this kernel |
| `echo 0 > /sys/class/iscsi_session/sessionN/recovery_tmo` | `EBUSY`, even with `iscsid` stopped |
| `iscsiadm -m node -o delete -T <iqn> -p <portal>` | refused, "a session is using it" |
| `iscsiadm -m session -r N --op delete` | refused, same reason |
| `systemctl restart iscsid` | session survives the daemon restart |

The kernel session object outlives userspace entirely. `iscsiadm` destroys
sessions over netlink and that path is what is erroring, so there is no userspace
escape hatch. **Only a reboot of that node clears it.**

## Recovery

The volume is fine and the replicas are fine, so restore service first by moving
the workload away from the bad node, then clear the node on your own schedule.

### 1. Move the workload off the affected node

```bash
kubectl cordon <bad-node>
kubectl -n <ns> delete pod -l <workload-selector>
```

**Leave the node cordoned until it is rebooted.** Uncordoning early is the
mistake to avoid: the pod gets rescheduled onto the same node by the next Helm
or deployment churn and wedges again immediately. Cordon does not evict anything
already running, so unrelated workloads on that node keep serving.

### 2. Delete stale VolumeAttachments

This is the step that is easy to miss and blocks everything else. A wedged RWO
volume accumulates one `VolumeAttachment` per node it was ever scheduled onto,
because detach never completes:

```bash
kubectl get volumeattachment \
  -o custom-columns='NAME:.metadata.name,NODE:.spec.nodeName,ATTACHED:.status.attached,PV:.spec.source.persistentVolumeName' \
  | grep <pvc-id>
```

Three attachments for one RWO volume is the deadlock. Longhorn keeps resetting
`volume.spec.nodeID` to the stale node, so the volume chases a node the pod is no
longer on. Delete the attachment for the bad node:

```bash
kubectl delete volumeattachment <csi-...-for-bad-node>
```

Verify the volume follows the pod afterwards, which is the signal it worked:

```bash
kubectl -n longhorn-system get volumes.longhorn.io <pvc-id> \
  -o custom-columns='STATE:.status.state,ROBUST:.status.robustness,SPECNODE:.spec.nodeID,CURNODE:.status.currentNodeID'
```

`SPECNODE` should now match the node running the pod, and state should settle on
`attached` / `healthy` within about 60 to 90 seconds.

### 3. Reboot the affected node to clear the leak

Until this happens the node cannot host any Longhorn volume that reuses the same
IQN, and the cordon has to stay. Check what a drain would cost before scheduling
it, because single-replica infrastructure lands on ordinary worker nodes:

```bash
kubectl get pods -A --field-selector spec.nodeName=<bad-node> -o wide
for d in kube-system/coredns envoy-gateway-system/envoy-gateway; do
  kubectl -n "${d%%/*}" get deploy "${d##*/}" -o jsonpath='{.metadata.name} {.status.replicas}/{.status.availableReplicas}{"\n"}'
done
```

On 2026-08-28 `coredns`, `envoy-gateway`, and `grafana` were all `1/1` on the
affected node, so draining meant a brief cluster DNS and ingress outage. That is
a bigger deal than the stuck volume and is worth scheduling rather than doing
reflexively.

**Verify before uncordoning, not after.** If the reboot did not clear the session,
uncordoning immediately lets a pending Longhorn workload schedule straight back
onto the node and wedge again, which is the same trap as step 1.

```bash
kubectl drain <bad-node> --ignore-daemonsets --delete-emptydir-data
./scripts/k8s/k3s-ssh.sh <role> 'sudo reboot'

# Wait for the node to come back, then CONFIRM the session is gone.
kubectl wait --for=condition=Ready node/<bad-node> --timeout=10m
./scripts/k8s/k3s-ssh.sh <role> 'sudo iscsiadm -m session'
# THIS is the gate. Expect "No active sessions", or only live sessions.
# If a stale SESSION is still listed, STOP: leave the node cordoned and
# investigate. Do not run the uncordon below.

# A leftover NODE RECORD is NOT a blocker and is expected after a reboot.
./scripts/k8s/k3s-ssh.sh <role> 'sudo iscsiadm -m node'
# A reboot clears the session but leaves the discovery record behind, so this
# will still list the dead portal. Confirm it is inert, then delete it:
./scripts/k8s/k3s-ssh.sh <role> 'sudo iscsiadm -m node -T <iqn> -p <portal> -o show | grep startup'
#   node.startup = manual  -> iscsid will not reconnect to it. Inert.
./scripts/k8s/k3s-ssh.sh <role> 'sudo iscsiadm -m node -o delete -T <iqn> -p <portal>'
# This SUCCEEDS now, unlike before the reboot, because no session is holding
# the record. That is the same "-o delete" listed as refused in the
# cannot-be-cleared-from-userspace table above.

kubectl uncordon <bad-node>
```

**Close-out checklist. Do not consider step 3 finished until all of these are
true.** The 9-day cordon happened because the work stopped after the reboot and
nothing said what "done" meant.

- [ ] `iscsiadm -m session` reports no stale session on the node.
- [ ] The leftover node record is deleted (see below).
- [ ] `kubectl uncordon <bad-node>` has been run.
- [ ] `kubectl get nodes` shows the node `Ready` with no `SchedulingDisabled`.
- [ ] Workloads are scheduling onto it again (`kubectl get pods -A --field-selector=spec.nodeName=<bad-node>`).
- [ ] If the node is being held longer on purpose, that reason is written down
      here, because `NodeCordonedTooLong` will fire at 12h and the next person
      needs to know it is deliberate.

> **Session versus node record.** These are different objects and only the first
> gates the uncordon. `iscsiadm -m session` lists live connections; `iscsiadm -m
> node` lists persistent discovery records that survive reboots. Reading the two
> as one thing turns a safe uncordon into an indefinite hold. Encountered on
> 2026-09-06, where sessions were clear and the record was not.

## Flux will fight you while you work

Two behaviours that cost real time during the 2026-08-28 recovery.

**A `kubectl patch` suspending a HelmRelease gets silently reverted.** If the
HelmRelease carries these labels it is owned by a Flux Kustomization, which
reconciles it back to the Git state:

```bash
kubectl -n <ns> get helmrelease <name> -o jsonpath='{.metadata.labels}'
# kustomize.toolkit.fluxcd.io/name: apps
# kustomize.toolkit.fluxcd.io/namespace: flux-system
```

The patch applies, `suspend` disappears within one reconcile interval (`apps` is
`10m`), the release resumes, and the churn restarts. This is drift correction
working as designed. For a window longer than the interval, suspend the parent
Kustomization or commit the suspension to Git. For a short window the patch is
fine, just know the clock is running.

**The rollback loop is self-sustaining.** A failing HelmRelease alternates
upgrade and rollback, and each attempt rewrites the Deployment's pod template.
With `strategy: Recreate` that deletes and recreates the pod every couple of
minutes, on a possibly different node, so the volume never gets the 60 to 90
seconds of quiet it needs to finish attaching. The valheim release reached Helm
revision **588** this way. Suspend the release to get a stable window, let the
volume attach, confirm the pod is `Ready`, then resume and let Helm converge.

## Monitoring notes

`PodStuckPending` cannot catch this. Prometheus evaluates `for:` per time series,
and a pod recreated every two minutes is a new series each time, so a `for: 30m`
rule keyed on `pod` never matures. Verified: zero `firing` samples for
`ALERTS{alertname="PodStuckPending"}` across the whole outage.

`DeploymentNoAvailableReplicas` and `FluxHelmReleaseWedged` were added for this
case, both keyed on identities that survive pod churn. See
`kubernetes/platform/monitoring/configs/homelab-alerts.yaml`.

`FluxReconciliationFailed` did fire correctly, for the entire 49 hours, and was
not acted on. Detection was never the gap here. See issue #342 for routing.

## Follow-up: cordon outlived the incident (2026-09-06)

Found by the scheduled cluster-health routine, 9 days after the original
incident: `lab-kca-vm-pve-node-6` (agent4, 192.0.2.63) is still
`Ready,SchedulingDisabled`, taint `node.kubernetes.io/unschedulable` added
`2026-08-29T04:08:45Z`. That timestamp lines up with this runbook's step 1
cordon, and the `games-valheim/valheim` HelmRelease shows `UpgradeSucceeded`
one hour later (`2026-08-29T05:24:08Z`, revision v596) — the recovery worked,
but the final step 3 verify-and-uncordon was never done.

Current state otherwise looks clean: valheim's pod has been `Running` 0
restarts on a different node (`lab-kca-vm-pve-node-2`) for 8 days, all 9
nodes are `Ready`, Flux is fully reconciled (26/26 HelmReleases, 7/7
Kustomizations), and there are no non-Running pods cluster-wide. That is
consistent with the reboot having cleared the stale iSCSI session — but per
this runbook's own "verify before uncordoning, not after" rule, that has to be
confirmed on the node itself, not inferred from cluster state, and the
scheduled routine has no SSH path to do that (LAN-only kubeconfig, no
1Password agent socket in the automation LXC).

**Closed out 2026-09-06.** The node was drained, rebooted, verified and
uncordoned. All 9 nodes are Ready with none cordoned.

What the verification actually showed, which is why the gate wording above was
corrected:

```text
sudo iscsiadm -m session   ->  iscsiadm: No active sessions.      <- the real gate
sudo iscsiadm -m node      ->  10.42.3.254:3260,1 iqn...pvc-...   <- inert leftover
```

The reboot cleared the SESSION but left the discovery RECORD, whose portal
(10.42.3.254) matches no live pod. It carried `node.startup = manual`, so iscsid
would not reconnect to it. It was deleted with `iscsiadm -m node -o delete`,
which succeeded because no session was holding it, and the node was then
uncordoned. Reading "no records" literally would have blocked a safe uncordon.

Two further observations from the closure:

- The stale session **survived the Longhorn instance-manager being evicted**
  during the drain. Re-checking `iscsiadm -m session` after that eviction is a
  cheap way to prove a reboot is genuinely required rather than assumed.
- CoreDNS was running its **only** replica on this node, so rebooting it would
  have taken cluster DNS down. Fixed separately by raising CoreDNS to two
  replicas with a PodDisruptionBudget. Check what single-replica workloads sit
  on a node before rebooting it.

**Prevention.** The original gap had two halves and both are now closed. Step 3
had no closing checklist item, so a cordon surviving the reboot had nothing
defining "done"; there is now a close-out checklist at the end of step 3, which
is the forcing function at the point of the work. Separately,
`NodeCordonedTooLong` fires at `severity: warning` into Slack once a node has
been unschedulable for more than 12 hours
(`kubernetes/platform/monitoring/configs/homelab-alerts.yaml`). The alert is the
backstop for when the checklist is skipped, not a substitute for it.

The window is 12h rather than something longer because Prometheus retention is
24h; the rule reads the TSDB via `min_over_time` rather than an in-memory `for:`
timer, so raising the window past retention would make it go quietly dead.
Raising it means raising retention first.

