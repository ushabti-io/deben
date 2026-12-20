#!/usr/bin/env bash
# Publish tailscaled's view of this node for the node_exporter textfile collector.
#
# Runs hourly from pve-tailscale-probe.timer, deliberately decoupled from the
# weekly pveproxy cert renewal: a node that logs out on a Tuesday is visible
# within the hour instead of at the next Monday tick, and the alerts clear
# within the hour of a re-auth instead of staying red for a week.
#
# Metrics at TEXTFILE_DIR/pve_tailscale.prom:
#   pve_tailscale_logged_in              : 1 if BackendState is Running, else 0
#   pve_tailscale_key_expiry_seconds     : Unix ts the node key expires; 0 = none or
#                                          disabled; -1 = present but unparseable
#   pve_tailscale_probe_last_run_seconds : Unix ts this probe last ran
#
# Always writes the file: a stopped or hung tailscaled (the status call is
# bounded by TS_STATUS_TIMEOUT_SECONDS) or an unparseable status is reported as
# logged_in=0 with BackendState=unknown, not as a missing series.
set -euo pipefail

TEXTFILE_DIR="${TEXTFILE_DIR:-/var/lib/prometheus/node-exporter}"
METRICS_FILE="${TEXTFILE_DIR}/pve_tailscale.prom"
TS_STATUS_TIMEOUT_SECONDS="${TS_STATUS_TIMEOUT_SECONDS:-20}"

# The temp file between mktemp and mv, so a failed write does not leave
# pve_tailscale.prom.XXXXXX files behind.
tmp=""
cleanup() {
  if [[ -n "${tmp}" && -f "${tmp}" ]]; then
    rm -f "${tmp}"
  fi
  return 0
}
trap cleanup EXIT

backend="unknown"
expiry=""
logged_in=0
key_expiry=0

# `tailscale status --json` exits 0 even when logged out (checked on a logged-out
# node running 1.104.1). It fails only when tailscaled itself is unreachable, and
# `timeout` turns a hung tailscaled into the same failure (exit 124) instead of
# letting the unit run into TimeoutStartSec with nothing written.
if status="$(timeout "${TS_STATUS_TIMEOUT_SECONDS}" tailscale status --json 2>/dev/null)"; then
  backend="$(jq -r '.BackendState // "unknown"' <<<"${status}" 2>/dev/null || echo unknown)"
  expiry="$(jq -r '.Self.KeyExpiry // ""' <<<"${status}" 2>/dev/null || true)"
fi
if [[ "${backend}" == "Running" ]]; then
  logged_in=1
fi
# KeyExpiry is null without a netmap, and the Go zero time (0001-01-01, a negative
# epoch) when key expiry is disabled; both mean "no expiry" and read 0. A value
# that is present but will not parse reads -1, not 0: 0 would be indistinguishable
# from "disabled" and would switch PveTailscaleKeyExpiringSoon off on every node
# after, say, a tailscale release changing the timestamp format, with nothing to
# say so. PveTailscaleKeyExpiryUnknown fires on -1.
if [[ -n "${expiry}" && "${expiry}" != "null" ]]; then
  if key_expiry="$(date -d "${expiry}" +%s 2>/dev/null)"; then
    if (( key_expiry <= 0 )); then
      key_expiry=0
    fi
  else
    echo "pve-tailscale-probe: cannot parse Self.KeyExpiry '${expiry}', publishing -1" >&2
    key_expiry=-1
  fi
fi

mkdir -p "${TEXTFILE_DIR}"
tmp="$(mktemp "${METRICS_FILE}.XXXXXX")"
cat >"${tmp}" <<METRICS
# HELP pve_tailscale_logged_in 1 when tailscaled's BackendState is Running, 0 otherwise (NeedsLogin after node-key expiry, tailscaled down, ...).
# TYPE pve_tailscale_logged_in gauge
pve_tailscale_logged_in ${logged_in}
# HELP pve_tailscale_key_expiry_seconds Unix timestamp of the Tailscale node key's expiry; 0 when key expiry is disabled or unknown, -1 when the reported value could not be parsed.
# TYPE pve_tailscale_key_expiry_seconds gauge
pve_tailscale_key_expiry_seconds ${key_expiry}
# HELP pve_tailscale_probe_last_run_seconds Unix timestamp of the last pve-tailscale-probe run.
# TYPE pve_tailscale_probe_last_run_seconds gauge
pve_tailscale_probe_last_run_seconds $(date +%s)
METRICS
chmod 0644 "${tmp}"
mv "${tmp}" "${METRICS_FILE}"
tmp=""
printf '[%s] BackendState=%s logged_in=%s key_expiry=%s\n' "$(date -Iseconds)" "${backend}" "${logged_in}" "${key_expiry}"
