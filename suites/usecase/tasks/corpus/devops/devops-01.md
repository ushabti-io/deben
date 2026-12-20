<!-- Source: homelab-iac/docs/runbooks/postgresql-manual-failover.md -->

---
title: "Runbook: PostgreSQL manual failover"
description: Procedure for promoting the standby to primary when the active primary has truly failed. Auto-promotion is intentionally disabled — see postgresql-ha.md for the reason.
tags:
  - postgresql
  - high-availability
  - failover
  - runbook
severity: critical
type: Runbook
---

# Runbook: PostgreSQL manual failover

When the keepalived notify script logs `VIP acquired but local PG is in recovery; auto-promote is DISABLED`, the cluster has experienced a VIP movement that the script refused to act on. Decide whether the move is real or transient, then either recover the original primary or follow the steps below to promote the standby.

> **Why this is manual.** Auto-promotion caused two split-brain incidents in 2026-04. See [postgresql-ha.md § Why automatic failover was disabled](../reference/postgresql-ha.md#why-automatic-failover-was-disabled).

## Pre-flight: is the primary actually dead?

**Most "failovers" in this cluster have historically been transient — a keepalived restart, a brief network blip, a deploy. Do this triage before you promote.**

```bash
# Where is the VIP right now?
ssh k3sadmin@192.0.2.46 "ip addr show eth0 | grep 192.0.2.44"
ssh k3sadmin@192.0.2.45 "ip addr show eth0 | grep 192.0.2.44"

# Can the original primary still serve queries directly?
PGPASSWORD=$(op read 'op://Homelab/mcp_readonly/password') \
  psql -h 192.0.2.46 -U mcp_readonly -d postgres -tAc \
  "SELECT pg_is_in_recovery(), pg_postmaster_start_time(), pg_current_wal_lsn();"
```

| Observation | Action |
|---|---|
| `.46` responds; `pg_is_in_recovery=f`; uptime > 1 min | **Do NOT promote**. Restart keepalived on `.46`: `ssh k3sadmin@192.0.2.46 "sudo systemctl restart keepalived"`. VIP returns to `.46`, apps recover. |
| `.46` does not respond at all (SSH fails or PG down >5 min); root cause clear | **Promote**. Proceed below. |
| Ambiguous / partial outage | Pause. Investigate underlying VM / Proxmox host state before promoting — once you promote, rejoin requires a full `pg_basebackup`. |

## Promote the standby (only if you're sure)

```bash
# 1. Confirm the standby is up-to-date with no replication lag.
ssh k3sadmin@192.0.2.45 "sudo -u postgres psql -tAc 'SELECT pg_is_in_recovery(), pg_last_wal_receive_lsn(), pg_last_wal_replay_lsn();'"
# Expect: t | <lsn> | <lsn>   — receive_lsn and replay_lsn should match.

# 2. Promote.
ssh k3sadmin@192.0.2.45 "sudo -u postgres pg_ctlcluster 16 main promote"
# Expect: 'server promoting'

# 3. Verify.
ssh k3sadmin@192.0.2.45 "sudo -u postgres psql -tAc 'SELECT pg_is_in_recovery();'"
# Expect: f
```

After step 3, `192.0.2.45` is the new primary and the VIP is already pointing at it (keepalived moved the VIP first; the operator is just promoting the database).

## Restore the failed node as the new standby

The promoted node's timeline has incremented. The old primary cannot rejoin without a full re-clone — `pg_ctlcluster promote` is irreversible.

See [postgresql-ha.md § Restoring the Failed Node as Standby](../reference/postgresql-ha.md#restoring-the-failed-node-as-standby) for the procedure. The key step is `pg_basebackup -h 192.0.2.44 -U replicator -D /mnt/data/postgresql/16/main --wal-method=stream --checkpoint=fast -P -R` against the new primary (via the VIP).

## After failover — checklist

- [ ] **Reorder `pg_nodes` in `ansible/inventory/k3s.yml` so the live primary is listed FIRST.**
      This is not cosmetic. `pg-create-db.yml`, `pg-ensure-backup-role.yml` and
      `pg-ensure-monitoring-role.yml` all gate primary-only writes on
      `groups['pg_nodes'][0]`, which is an inventory position and not a live fact. Skipping this
      leaves every one of them aborting with:
      `pg_nodes[0] (...) reports pg_is_in_recovery=true`.
      That abort is the guard working correctly, added in PR #398; fix the inventory order rather
      than bypassing it. Detail in
      [project_pg-keepalived-auto-promote-fix.md](../reference/project_pg-keepalived-auto-promote-fix.md).
- [ ] `pg_stat_replication` on the new primary shows one streaming row from the old (now-rebuilt) standby.
- [ ] `pg-backup` CronJob fires correctly on next schedule (the [backup script checks the VIP](../reference/postgresql-ha.md#operational-procedures) and runs on whichever node holds it; no action needed if the dedicated `backup` role with `BYPASSRLS` is intact).
- [ ] Prometheus replication alert clears.
- [ ] Update the runbook with anything new you learned during this incident.

## Footgun reminder

The two PG VMs have **hostnames that are inverted from their current roles**: `192.0.2.46` (the typical primary holding the VIP) has hostname `lab-psql-standby`; `192.0.2.45` (the typical standby) is `lab-psql-primary`. The hostnames reflect the *original* cloud-init role assignment from initial provisioning, not current state. **Trust the IP, not the hostname.** All commands in this runbook use IPs deliberately.


---

<!-- Source: homelab-iac/docs/reference/postgresql-ha.md (lines 186-269) -->

### Notify Script (Logging Only — Promotion Disabled)

> **Auto-promotion was disabled in 2026-05.** See [Why automatic failover was disabled](#why-automatic-failover-was-disabled) below. Failover is now a manual procedure documented in [`postgresql-manual-failover.md`](../runbooks/postgresql-manual-failover.md).

The notify script (`/usr/local/bin/keepalived-notify.sh`) runs on VRRP state transitions and only logs the transition — it never calls `pg_ctlcluster promote`:

```bash
#!/bin/bash
TYPE=$1   # INSTANCE
NAME=$2   # VI_POSTGRES
STATE=$3  # MASTER|BACKUP|FAULT

case $STATE in
  MASTER)
    if sudo -u postgres psql -tAc "SELECT pg_is_in_recovery();" 2>/dev/null | grep -q "t"; then
      logger -p user.warning "keepalived: VIP acquired but local PG is in recovery; auto-promote is DISABLED. If the peer has truly failed, run the manual failover runbook."
    else
      logger "keepalived: VIP acquired, local PG is already primary"
    fi
    ;;
  BACKUP|FAULT)
    logger "keepalived: PostgreSQL entering $STATE state"
    ;;
esac
```

The script is managed in two places:

- **Cloud-init templates** — `infrastructure/modules/pg-ha/cloud-configs/postgresql-{primary,standby}.yml.tftpl` — used when a new VM is provisioned.
- **Ansible** — `ansible/playbooks/pg-harden-keepalived.yml` (template at `ansible/templates/keepalived-notify.sh.j2`) — used to push the script to existing VMs without re-provisioning.

### Why automatic failover was disabled

Two split-brain incidents (`docs/runbooks/pg-splitbrain-replication-20260418.md`, `pg-splitbrain-replication-20260423.md`) traced to the same root cause: keepalived's notify script promoted the standby on every MASTER transition with no check that the actual primary had failed. The 2026-04-23 incident was triggered by routine `unattended-upgrades` upgrading `libcap2`, which forced a `systemd` re-exec, which stopped keepalived on the primary for ~2 seconds. The standby's keepalived briefly claimed MASTER, ran `pg_ctlcluster promote` against an otherwise-healthy streaming standby, and irreversibly forked the WAL timeline.

Without fencing/STONITH and without a peer-liveness gate, the script could not tell "real primary failure" from "transient VRRP advert gap." In a homelab where the failure events the script tried to handle have been less common than the transient blips it mis-handled, the script caused two real outages and prevented zero. Disabling auto-promote eliminates that whole failure class — at the cost of requiring manual intervention on a genuine primary failure (the manual procedure is ~5 minutes once the runbook is in front of you).

Mitigations layered with the auto-promote removal:

- `/etc/apt/apt.conf.d/51unattended-upgrades-pg-blacklist` blocks `libcap2`, `systemd*`, and `keepalived` from being auto-upgraded by the daily unattended-upgrades job. They can still be upgraded manually during a maintenance window.
- The notify script logs a `user.warning` syslog priority on the "VIP acquired, local PG in recovery" path so the condition is greppable in alerts.

A future migration to Patroni (or any consensus-based PG cluster manager) would re-introduce automated failover with proper safeguards. Tracked separately.

### Failover Timing (manual procedure)

| Phase | Duration | Description |
|-------|----------|-------------|
| Operator notices primary down | minutes–hours | Driven by Prometheus alert or app errors. Add an alert on `pg_stat_replication = 0` to catch this fast. |
| Operator runs manual failover runbook | ~5 minutes | See [`postgresql-manual-failover.md`](../runbooks/postgresql-manual-failover.md). |

```mermaid
sequenceDiagram
    participant C as Consumers
    participant V as VIP 192.0.2.44
    participant P as Primary .46 (MASTER)
    participant S as Standby .45 (BACKUP)
    participant O as Operator

    Note over P,S: Normal operation — Primary holds VIP

    C->>V: connect
    V->>P: route
    P-->>S: streaming WAL replication

    Note over P: PostgreSQL stops (crash / maintenance)

    loop Health check fails ×2 (~10s)
        P->>P: pg_isready → fails
    end
    P->>P: priority drops: 100 - 20 = 80

    S->>S: wins election (priority 90 > 80)
    S->>V: acquire VIP
    S->>S: notify script: pg_is_in_recovery() = true → LOG ONLY (auto-promote disabled)
    Note over V,S: Apps now fail-open: connections to VIP land on the standby<br/>but the standby is still in recovery and rejects writes.<br/>This is the intended state until the operator decides what to do.

    O->>S: SSH, confirm primary is truly dead
    O->>S: sudo -u postgres pg_ctlcluster 16 main promote
    Note over S: Standby is now Primary (timeline incremented)
    C->>V: connect (same address)
    V->>S: route to promoted node
```


---

<!-- Source: homelab-iac/docs/reference/postgresql-ha.md (lines 316-351) -->

### Restoring the Failed Node as Standby

After a failover, the old primary must be re-initialized as a standby before it can rejoin the cluster. PostgreSQL promotion is irreversible — you cannot simply restart the old primary and have it resume as standby.

The data directory on this cluster is `/mnt/data/postgresql/<version>/main` (not the default `/var/lib/postgresql/`).

```bash
# 1. Stop PostgreSQL on the failed node
ssh k3sadmin@<failed-node-ip> "sudo systemctl stop postgresql"

# 2. Wipe the old data directory
ssh k3sadmin@<failed-node-ip> "sudo find /mnt/data/postgresql/16/main -mindepth 1 -delete"

# 3. Re-clone from the current primary (check VIP holder first)
ssh k3sadmin@<failed-node-ip> "
  sudo -u postgres pg_basebackup \
    -h 192.0.2.44 \
    -U replicator \
    -D /mnt/data/postgresql/16/main \
    -Fp -Xs -P \
    --checkpoint=fast \
    -R
"

# 4. Start PostgreSQL
ssh k3sadmin@<failed-node-ip> "sudo systemctl start postgresql"

# 5. Verify new standby is in recovery
ssh k3sadmin@<failed-node-ip> "sudo -u postgres psql -tAc 'SELECT pg_is_in_recovery();'"
# Expected: t (true, now standby)
```

**Important:** Use `--checkpoint=fast` with `pg_basebackup` to avoid waiting up to 5 minutes for a scheduled checkpoint. The `-R` flag writes `standby.signal` and `primary_conninfo` automatically.

> **Current role assignment (as of 2026-03-26):** Primary is `pve-node-3` (192.0.2.46), standby is `pve-node-2` (192.0.2.45). This is the inverse of the original Terraform module defaults; the roles swapped after a failover event. The keepalived configs on both VMs already reflect this correctly.

