# pve-tailscale-cert

Installs and schedules weekly renewal of the Tailscale-issued `pveproxy` SSL
certificate on Proxmox VE hosts. The cert is what your browser sees when hitting
`https://<node>.tailnet-example.ts.net:8006/` — internal PVE cluster certs
(`pve-ssl.pem`, `pve-root-ca.pem`) are handled separately by PVE itself.

## Why this role exists

The previous workflow (in `ansible/playbooks/pve.yml`'s `pve-ts-certs` play) had
to be re-run manually. Without that manual trigger, the certs would silently
expire 90 days after issuance — which is exactly what happened on 2026-05-14
when 5 of 7 PVE nodes lost their pveproxy certs all at once.

## What it installs

| Path | Purpose |
|------|---------|
| `/usr/local/sbin/renew-pveproxy-cert.sh` | Idempotent renewal script |
| `/etc/systemd/system/pveproxy-cert-renew.service` | Oneshot service running the script |
| `/etc/systemd/system/pveproxy-cert-renew.timer` | Weekly Mon 04:00 ±30m |
| `/usr/local/sbin/pve-tailscale-probe.sh` | Publishes tailscaled's state (logged in, key expiry) |
| `/etc/systemd/system/pve-tailscale-probe.service` | Oneshot service running the probe |
| `/etc/systemd/system/pve-tailscale-probe.timer` | Hourly ±5m |

## Metrics

The script writes to `/var/lib/prometheus/node-exporter/pveproxy_cert.prom`,
which the Debian `prometheus-node-exporter` textfile collector picks up.

| Metric | Meaning |
|--------|---------|
| `pveproxy_cert_not_after_seconds` | Unix ts of installed cert's `notAfter` |
| `pveproxy_cert_renew_last_run_seconds` | Last script run (any outcome) |
| `pveproxy_cert_renew_last_success_seconds` | Last successful run/no-op |
| `pveproxy_cert_renew_status` | 0 ok, 1 failed (most recent) |

The probe writes `/var/lib/prometheus/node-exporter/pve_tailscale.prom` hourly:

| Metric | Meaning |
|--------|---------|
| `pve_tailscale_logged_in` | 1 when tailscaled's `BackendState` is `Running`, else 0 |
| `pve_tailscale_key_expiry_seconds` | Unix ts the Tailscale node key expires; 0 when disabled or absent, -1 when the reported value did not parse |
| `pve_tailscale_probe_last_run_seconds` | Last probe run |

The two are separate on purpose. The renewal runs weekly, which is too slow to
notice a logout and too slow to clear the alert after a re-auth; the probe is
one `tailscale status --json` an hour.

The alerts in `kubernetes/platform/monitoring/configs/homelab-alerts.yaml`
(group `pve-pveproxy-cert`) fire on `pveproxy_cert_not_after_seconds` (cert
about to expire or expired), on `last_success_seconds` and `last_run_seconds`
going stale (script broken, timer disabled, or script dying before it writes),
on `renew_status` (last run failed), on the two Tailscale gauges (node logged
out, node key expiring soon, key expiry unparseable), and on the probe's own
`last_run` going stale.

## Tailscale node identity

`tailscale cert` needs a node identity. Tailscale node keys expire on a
schedule (180 days by default), not only after an outage. A node past expiry
keeps its DNSName and its old session until tailscaled restarts, then comes
back `Logged out` with an empty `Self.DNSName`, and `tailscale cert ""` fails
with `500 Internal Server Error: invalid domain`. The script fails loudly in
that state (exit 1, `pveproxy_cert_renew_status=1`) and tells you to run
`tailscale up` on the host. The hourly probe makes the state visible before
that: `PveTailscaleLoggedOut` fires within about two hours of a logout and
clears within the hour of a re-auth (or immediately after a playbook run, which
runs the probe). For PVE nodes, disabling key expiry in the Tailscale admin
console removes the failure mode entirely. Full write-up:
`docs/reference/project_pveproxy-cert-renewal.md`.

The script uses `set -E` (errtrace) on purpose: without it bash does not pass
the `ERR` trap into functions, and a command failing inside `main()` exits
without writing the failure metric. That silence is how the 2026-09/10 logout
went unnoticed for four weeks. For the same reason both scripts bound their
`tailscale` calls with `timeout`, and the renewal script traps SIGTERM and
records a failure before exiting: a hung tailscaled must not leave the previous
run's metrics in place either.

## Usage

Apply to the whole fleet:

```bash
ansible-playbook -i ansible/inventory/inventory.yml \
  ansible/playbooks/pve-tailscale-cert.yml --forks=1
```

Every apply runs the Tailscale probe once, so its metrics are current the
moment the play finishes. On a node that has never run the renewal script (no
`pveproxy_cert.prom` yet) the play also runs that once, so the node exposes
cert metrics immediately rather than after its first Monday tick. It also runs
it when the file records a failed last run (`pveproxy_cert_renew_status 1`),
so a rerun after `tailscale up` retries the renewal and clears
`PveProxyCertRenewalFailing` without waiting for Monday or `run_now`. Outside
the renewal window that run is a no-op that only writes the metrics file.

Both run through their systemd units (`systemctl start`), so the play exercises
the same `ProtectSystem=strict` sandbox the timers use, and a path the unit
cannot write fails the play instead of the next tick. The renewal unit carries
the role's threshold, cert path and textfile directory as `Environment=`, so the
timer and the play agree. The renewal task echoes that invocation's journal
lines, so the play output still shows FQDN, days left and whether it renewed.

On a node that is logged out of Tailscale the renewal run exits 1 and the play
fails for that host. That is deliberate: the node cannot renew, and
`pveproxy_cert_renew_status=1` has already been written, so the alerts are
right. Re-authenticate with `tailscale up` on the host and re-run the play.

Force an immediate renewal (useful for new nodes or recovery):

```bash
ansible-playbook -i ansible/inventory/inventory.yml \
  ansible/playbooks/pve-tailscale-cert.yml --forks=1 \
  -e pve_tailscale_cert_run_now=true
```

## Variables

See `defaults/main.yml`. Most useful:

- `pve_tailscale_cert_renew_threshold_days` (default `30`)
- `pve_tailscale_cert_run_now` (default `false`)
