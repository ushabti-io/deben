<!-- Source: homelab-iac/docs/runbooks/nfs-outage-recovery.md -->

---
title: "NFS Outage Recovery — Nexus/Flux Cascade Failure"
component: nfs, nexus, flux
severity: critical
last-updated: 2026-03-25
type: Runbook
---

# NFS Outage Recovery — Nexus/Flux Cascade Failure

## Symptoms

- Flux kustomizations stuck: `platform-controllers` shows `Unknown — Reconciliation in progress`, downstream kustomizations show `dependency not ready`
- All HelmRepositories report `Failed` with `connection refused` to Nexus:
  ```
  failed to fetch Helm repository index: dial tcp 10.43.181.139:8081: connect: connection refused
  ```
- Ingress validation errors on any kustomization containing Ingress resources:
  ```
  failed calling webhook "validate.nginx.ingress.kubernetes.io": no endpoints available
  ```
- Pods stuck in `Pending`, `ContainerCreating`, or `Terminating` across multiple namespaces
- Node load averages extremely high (100+) despite low CPU usage — indicates NFS-related `D` state processes
- `FailedMount` events referencing `192.0.2.161` (NAS IP):
  ```
  mount.nfs: No route to host for 192.0.2.161:/volume1/kubernetes/...
  ```

## Root Cause

All HelmRepositories are proxied through Nexus Repository Manager (`nexus-nexus-repository-manager.nexus.svc.cluster.local:8081`). Nexus stores its data on an NFS volume from the Synology NAS at `192.0.2.161:/volume1/kubernetes`. When the NAS becomes unreachable (network reconfiguration, NAS reboot, switch failure):

```
NAS unreachable
  → NFS mounts hang (kernel D state)
    → NFS provisioner pod stuck in ContainerCreating
    → Nexus pod can't mount PV → connection refused on :8081
      → All HelmRepositories fail to fetch indexes
        → platform-controllers can't reconcile (health check timeout)
          → ingress-nginx HelmRelease never deploys
            → Admission webhook has no endpoints
              → monitoring-controllers fails Ingress dry-run validation
                → Entire Flux dependency chain blocked
```

Additionally, NFS mount hangs cause kubelet processes to enter uninterruptible sleep (`D` state), creating "ghost pods" — pods that appear in `kubectl get pods` but can't be managed (`exec`, `logs`, `delete` all return `NotFound`). These ghost pods prevent kubelet from processing new pod syncs, causing newly scheduled pods to remain `Pending` indefinitely.

## Prerequisites

- SSH access to K3s VMs as `k3sadmin` via 1Password SSH agent
- `kubectl` with `~/.kube/config-lab`
- Identity file: `ansible/.ssh/k3s-cluster.pub`

```bash
# SSH shorthand used throughout this playbook
SSH_OPTS="-o ConnectTimeout=5 -o IdentitiesOnly=yes -o IdentityFile=ansible/.ssh/k3s-cluster.pub -o StrictHostKeyChecking=no"
```

## Key Infrastructure

| Component | Address | Role |
|-----------|---------|------|
| Synology NAS | 192.0.2.161 | NFS server, `/volume1/kubernetes` export |
| Nexus | ClusterIP `nexus-nexus-repository-manager.nexus.svc.cluster.local:8081` | Helm chart proxy for all HelmRepositories |
| NFS provisioner | `nfs-provisioner` namespace | Dynamic PV provisioner using NAS NFS |
| K3s servers | 192.0.2.50-52 | Control plane + kube-proxy |
| K3s agents | 192.0.2.60-64 | Worker nodes |

---

## Phase 1: Verify NFS Server Reachability

### 1.1 Check NAS from local machine

```bash
ping -c 2 -W 2 192.0.2.161
```

**Expected:** Replies with low latency.

**If no reply:** The NAS is down or unreachable. Fix network/NAS before proceeding.

### 1.2 Check NAS from inside the cluster

```bash
kubectl --kubeconfig ~/.kube/config-lab run nfs-check --restart=Never \
  --image=busybox --command -- sh -c \
  "ping -c 2 -W 2 192.0.2.161; echo '---NFS PORT---'; nc -zv -w2 192.0.2.161 2049; echo DONE"

sleep 10
kubectl --kubeconfig ~/.kube/config-lab logs nfs-check
kubectl --kubeconfig ~/.kube/config-lab delete pod nfs-check --force --grace-period=0
```

**Expected:**
```
PING 192.0.2.161: 2 packets transmitted, 2 packets received, 0% packet loss
---NFS PORT---
192.0.2.161 (192.0.2.161:2049) open
DONE
```

**If ping succeeds but port 2049 is closed:** NFS service is stopped on the NAS. Enable it via DSM (Control Panel → File Services → NFS → Enable).

**If ping fails:** The cluster network can't route to the NAS. Check:
- NAS is on the `192.0.2.0/24` subnet
- NFS export allows `192.0.2.1/24` (check with `showmount -e 192.0.2.161` from a node)

### 1.3 Verify NFS exports include the kubernetes share

```bash
ssh $SSH_OPTS k3sadmin@192.0.2.61 "showmount -e 192.0.2.161"
```

**Expected:** `/volume1/kubernetes  192.0.2.1/24` in the export list.

---

## Phase 2: Restart K3s Cluster-Wide

> **Key lesson from 2026-03-25 incident:** After an NFS outage, surgical pod fixes are insufficient. NFS mount hangs corrupt kubelet state and kube-proxy iptables rules across multiple nodes. A full k3s restart is the fastest recovery path.

### 2.1 Clear stale SSH host keys (if needed)

After network reconfiguration, host keys may have changed:

```bash
for ip in 50 51 52 60 61 62 63 64; do
  ssh-keygen -R 192.0.2.$ip 2>/dev/null
done
```

### 2.2 Restart K3s on all server nodes

```bash
for ip in 192.0.2.50 192.0.2.51 192.0.2.52; do
  echo "Restarting k3s on $ip..."
  ssh $SSH_OPTS k3sadmin@$ip "sudo systemctl restart k3s"
done
```

### 2.3 Wait for API server, then restart all agent nodes

```bash
# Wait for API server to come back
sleep 30
kubectl --kubeconfig ~/.kube/config-lab get nodes

# Restart agents
for ip in 192.0.2.60 192.0.2.61 192.0.2.62 192.0.2.63 192.0.2.64; do
  echo "Restarting k3s-agent on $ip..."
  ssh $SSH_OPTS k3sadmin@$ip "sudo systemctl restart k3s-agent"
done
```

### 2.4 Verify all nodes are Ready

```bash
sleep 30
kubectl --kubeconfig ~/.kube/config-lab get nodes
```

**Expected:** All 8 nodes show `Ready`. If any show `SchedulingDisabled`, uncordon them:

```bash
kubectl --kubeconfig ~/.kube/config-lab uncordon <node-name>
```

---

## Phase 3: Clean Up Ghost Pods

Ghost pods are remnants of the NFS hang — they show in `kubectl get pods` but kubelet can't manage them. They block new pods from starting on the same node.

### 3.1 Find ghost pods

```bash
# Pods stuck in Terminating, Pending (with old age), or ContainerCreating
kubectl --kubeconfig ~/.kube/config-lab get pods -A \
  --field-selector status.phase!=Running,status.phase!=Succeeded \
  -o custom-columns=NS:.metadata.namespace,NAME:.metadata.name,STATUS:.status.phase,NODE:.spec.nodeName
```

### 3.2 Force-delete ghost pods

```bash
# Delete all non-running pods (except svclb-* DaemonSet pods which are a known separate issue)
kubectl --kubeconfig ~/.kube/config-lab get pods -A \
  --field-selector status.phase!=Running,status.phase!=Succeeded \
  -o jsonpath='{range .items[?(@.metadata.name)]}{.metadata.namespace}{" "}{.metadata.name}{"\n"}{end}' | \
  grep -v svclb- | \
  while read ns pod; do
    echo "Deleting $ns/$pod"
    kubectl --kubeconfig ~/.kube/config-lab delete pod -n "$ns" "$pod" --force --grace-period=0 2>/dev/null
  done
```

> **Note:** Some pods may return `NotFound` when deleting — this is expected for ghost pods that the API server has already cleaned up but kubelet still references. The k3s restart in Phase 2 will clear these.

---

## Phase 4: Restart Flux Controllers

The Flux source-controller and kustomize-controller cache HelmRepository status and source archives. After an NFS outage, these caches become stale.

### 4.1 Restart source-controller

```bash
kubectl --kubeconfig ~/.kube/config-lab rollout restart deploy -n flux-system source-controller
```

Wait for it to be ready:

```bash
kubectl --kubeconfig ~/.kube/config-lab rollout status deploy -n flux-system source-controller --timeout=60s
```

### 4.2 Verify HelmRepositories recover

```bash
# Wait 30s for source-controller to refetch indexes
sleep 30

kubectl --kubeconfig ~/.kube/config-lab get helmrepositories -A \
  -o custom-columns=NAMESPACE:.metadata.namespace,NAME:.metadata.name,READY:.status.conditions[0].status
```

**Expected:** All HelmRepositories show `True`.

**If any still show `False`:** Check the specific error:

```bash
kubectl --kubeconfig ~/.kube/config-lab get helmrepository <name> -n <namespace> \
  -o jsonpath='{.status.conditions[?(@.type=="Ready")].message}'
```

> **Gotcha:** `kubectl get helmrepositories` may show `READY=True` in the simple listing but the actual condition is `Ready: False` with `FetchFailed`. Always check the detailed conditions if Flux kustomizations are still stuck:
> ```bash
> kubectl --kubeconfig ~/.kube/config-lab get helmrepository <name> -n <namespace> -o json | \
>   python3 -c "import json,sys; d=json.load(sys.stdin); [print(f'{c[\"type\"]}: {c[\"status\"]} - {c[\"reason\"]}') for c in d.get('status',{}).get('conditions',[])]"
> ```

### 4.3 Restart kustomize-controller

```bash
kubectl --kubeconfig ~/.kube/config-lab rollout restart deploy -n flux-system kustomize-controller
kubectl --kubeconfig ~/.kube/config-lab rollout status deploy -n flux-system kustomize-controller --timeout=60s
```

### 4.4 Force reconcile all kustomizations

```bash
for ks in platform-controllers platform-configs monitoring-controllers monitoring-configs apps staging; do
  kubectl --kubeconfig ~/.kube/config-lab annotate --overwrite \
    kustomization "$ks" -n flux-system \
    reconcile.fluxcd.io/requestedAt="$(date +%s)"
done
```

---

## Phase 5: Verify Convergence

### 5.1 Watch kustomization recovery

```bash
# Check every 30 seconds until all are True
watch -n 30 'kubectl --kubeconfig ~/.kube/config-lab get kustomizations -A'
```

**Expected convergence order** (follows Flux dependency chain):

1. `flux-system` — always True (self-referential)
2. `platform-controllers` — HelmRepositories + HelmReleases for core platform
3. `platform-configs` — depends on platform-controllers
4. `monitoring-controllers` — depends on platform-configs (needs ingress-nginx webhook)
5. `monitoring-configs` — depends on monitoring-controllers
6. `apps` — depends on platform-configs
7. `staging` — depends on platform-configs

**Typical time to full convergence:** 5-10 minutes after Phase 4.

### 5.2 Verify critical services

```bash
echo "=== Ingress nginx ===" && \
kubectl --kubeconfig ~/.kube/config-lab get pods -n ingress-nginx && \
echo "=== Nexus ===" && \
kubectl --kubeconfig ~/.kube/config-lab get pods -n nexus && \
echo "=== NFS provisioner ===" && \
kubectl --kubeconfig ~/.kube/config-lab get pods -n nfs-provisioner && \
echo "=== Admission webhook ===" && \
kubectl --kubeconfig ~/.kube/config-lab get endpoints -n ingress-nginx ingress-nginx-controller-admission
```

**Expected:** All pods `Running 1/1`, admission webhook endpoint populated.

### 5.3 Check for remaining non-running pods

```bash
kubectl --kubeconfig ~/.kube/config-lab get pods -A \
  --field-selector status.phase!=Running,status.phase!=Succeeded \
  -o custom-columns=NS:.metadata.namespace,NAME:.metadata.name,STATUS:.status.phase
```

**Known acceptable Pending pods:**
- `svclb-kong-proxy-*` — K3s ServiceLB/MetalLB port conflict (separate issue, tracked in `k3s-servicelb-metallb-conflict`)
- Failed Velero backup jobs — one-off failures during the outage, will succeed on next schedule

Any other Pending pods: force-delete them (Phase 3.2) and they should reschedule and start.

---

## Phase 6: Post-Recovery Validation

### 6.1 Test Nexus chart proxy

```bash
kubectl --kubeconfig ~/.kube/config-lab run nexus-test --rm -it --restart=Never \
  --image=busybox --command -- wget -q -O /dev/null -S \
  http://nexus-nexus-repository-manager.nexus.svc.cluster.local:8081/
```

**Expected:** `HTTP/1.1 200 OK` with `Server: Nexus/3.x.x`

### 6.2 Verify Flux source-controller internal connectivity

```bash
kubectl --kubeconfig ~/.kube/config-lab run sc-test --rm -it --restart=Never \
  --image=busybox --command -- wget -q -O /dev/null -S \
  http://source-controller.flux-system.svc.cluster.local:80/
```

**Expected:** HTTP response (any status code, confirms kube-proxy routing works).

**If `connection refused`:** kube-proxy iptables rules are still stale. Restart k3s on all server nodes again (Phase 2.2).

### 6.3 Verify NFS mounts on a sample node

```bash
ssh $SSH_OPTS k3sadmin@192.0.2.61 "mount | grep nfs | wc -l"
```

**Expected:** Non-zero count of NFS mounts.

---

## Recovery Timeline

| Phase | Description | Duration |
|-------|-------------|----------|
| 1 | Verify NFS server reachability | 1-2 min |
| 2 | Restart K3s cluster-wide | 2-3 min |
| 3 | Clean up ghost pods | 1-2 min |
| 4 | Restart Flux controllers + force reconcile | 2-3 min |
| 5 | Wait for convergence | 5-10 min |
| 6 | Post-recovery validation | 2-3 min |
| **Total** | | **~15-20 min** |

## Prevention

1. **NAS high availability:** Consider a second NFS server or Longhorn for critical PVs
2. **Nexus resilience:** If Nexus is a single point of failure for all Helm charts, consider caching chart tarballs in the Git repo or using OCI registries
3. **NFS mount options:** Adding `soft,timeo=30` to NFS mounts would prevent kernel D-state hangs (at the risk of data corruption on write-heavy volumes)
4. **Monitoring:** Alert on `mount.nfs: No route to host` or HelmRepository `FetchFailed` conditions to catch NFS issues before the full cascade develops

## Related Documents

- [power-cycle-recovery-playbook.md](../reference/power-cycle-recovery-playbook.md) — Full power cycle recovery (broader scope)
- [flux-gitops-patterns.md](../reference/flux-gitops-patterns.md) — Flux dependency chain reference
- [technical-gotchas.md](../reference/technical-gotchas.md) — Known issues and workarounds

