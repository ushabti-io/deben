#!/usr/bin/env bash
# Renew the Tailscale-issued pveproxy cert on a Proxmox node.
#
# Behavior:
#   - Fails (exit 1, pveproxy_cert_renew_status=1) when tailscaled has no node
#     identity, i.e. it is logged out / NeedsLogin after node-key expiry.
#     `tailscale cert` cannot work without one, and a run that cannot renew
#     must not be recorded as a success.
#   - No-op if the current cert has more than RENEW_THRESHOLD_DAYS remaining.
#   - Otherwise: request a fresh cert from Tailscale (which fronts Let's Encrypt),
#     install it via `pvenode cert set --force --restart`, and emit success/failure
#     metrics for the node_exporter textfile collector.
#   - Bounds every `tailscale` call with `timeout` and traps SIGTERM, so a hung
#     tailscaled ends as a recorded failure instead of systemd killing the script
#     with last week's metrics still in place.
#
# Metrics emitted at TEXTFILE_DIR/pveproxy_cert.prom:
#   pveproxy_cert_not_after_seconds          : Unix ts of the *installed* cert's expiry
#   pveproxy_cert_renew_last_run_seconds     : Unix ts the script last ran (any outcome)
#   pveproxy_cert_renew_last_success_seconds : Unix ts of the last successful renewal/no-op
#   pveproxy_cert_renew_status               : 0 ok / 1 failed (most recent run)
#
# Tailscale state (logged in, key expiry) is published by pve-tailscale-probe.sh
# on its own hourly timer, not here: this script runs weekly, which is too slow
# to notice a logout and too slow to clear the alert after a re-auth.
#
# Exit codes: 0 ok (renewed or skipped), 1 failed.

# -E (errtrace) is load-bearing. Without it the ERR trap at the bottom is NOT
# inherited by functions, so a command failing inside main() exits the script
# through errexit without ever running on_failure. That is what happened on
# pve-node-1 and pve-node-4 from 2026-09-28 to 2026-10-12:
# `tailscale cert ""` failed three Mondays in a row, the unit went to
# failed/exit-code, the metrics file was never rewritten, status stayed 0, and
# PveProxyCertRenewalFailing never fired. Only the 14-day staleness rule did.
set -Eeuo pipefail

RENEW_THRESHOLD_DAYS="${RENEW_THRESHOLD_DAYS:-30}"
# `tailscale cert` returns the CACHED cert immediately and renews asynchronously,
# so a fresh cert can land seconds after the call returns. Poll for it rather than
# installing whatever came back first. See the comment in main().
TS_RENEW_WAIT_SECONDS="${TS_RENEW_WAIT_SECONDS:-180}"
TS_RENEW_POLL_SECONDS="${TS_RENEW_POLL_SECONDS:-10}"
# Bounds on the tailscale CLI calls. `tailscale status` is a local socket call
# and normally returns well under a second; `tailscale cert` returns the cached
# cert at once and only blocks on a first issuance (ACME, tens of seconds). A
# hung tailscaled would otherwise block here until systemd's TimeoutStartSec,
# and a SIGTERM-killed script writes no metrics (see on_terminate).
TS_STATUS_TIMEOUT_SECONDS="${TS_STATUS_TIMEOUT_SECONDS:-30}"
TS_CERT_TIMEOUT_SECONDS="${TS_CERT_TIMEOUT_SECONDS:-60}"
CERT_PATH="${CERT_PATH:-/etc/pve/local/pveproxy-ssl.pem}"
TEXTFILE_DIR="${TEXTFILE_DIR:-/var/lib/prometheus/node-exporter}"
METRICS_FILE="${TEXTFILE_DIR}/pveproxy_cert.prom"

log() { printf '[%s] %s\n' "$(date -Iseconds)" "$*"; }

# Script-scope so the EXIT trap can reference it after main() returns.
# Empty by default; cleanup() guards on it.
WORK_DIR=""
# The metrics temp file between mktemp and mv, so a failed write (disk full)
# does not leave pveproxy_cert.prom.XXXXXX files behind.
METRICS_TMP=""
cleanup() {
  if [[ -n "${WORK_DIR}" && -d "${WORK_DIR}" ]]; then
    rm -rf "${WORK_DIR}"
  fi
  if [[ -n "${METRICS_TMP}" && -f "${METRICS_TMP}" ]]; then
    rm -f "${METRICS_TMP}"
  fi
  return 0
}
trap cleanup EXIT

# tailscaled's view of itself, filled in by probe_tailscale(). Script-scope so
# main() and the log lines can use them.
TS_BACKEND="unknown"
TS_FQDN=""

probe_tailscale() {
  local status
  # `tailscale status --json` exits 0 even when logged out (checked on a
  # logged-out node running 1.104.1); it fails only if tailscaled is unreachable,
  # and that failure is a real one for a renewal job. So is a hang, which
  # `timeout` turns into exit 124.
  status="$(timeout "${TS_STATUS_TIMEOUT_SECONDS}" tailscale status --json)"
  # One jq pass for both fields. DNSName comes back with a trailing dot.
  IFS=$'\t' read -r TS_BACKEND TS_FQDN < <(
    jq -r '[(.BackendState // "unknown"), ((.Self.DNSName // "") | sub("\\.$"; ""))] | @tsv' <<<"${status}"
  )
  log "tailscale: BackendState=${TS_BACKEND} DNSName=${TS_FQDN:-<none>}"
}

cert_not_after_seconds() {
  # Capture openssl's output first. As a bare `date -d "$(...)"` argument its
  # exit status is discarded, and GNU `date -d ''` prints today's midnight with
  # rc 0, so an unreadable PEM used to look like a cert that expires today.
  local path="$1" enddate
  enddate="$(openssl x509 -in "${path}" -noout -enddate | cut -d= -f2)"
  if [[ -z "${enddate}" ]]; then
    return 1
  fi
  date -d "${enddate}" +%s
}

write_metrics() {
  local status="$1" not_after="$2" last_success_ts="$3"
  local now_ts
  now_ts="$(date +%s)"

  mkdir -p "${TEXTFILE_DIR}"
  METRICS_TMP="$(mktemp "${METRICS_FILE}.XXXXXX")"
  cat >"${METRICS_TMP}" <<METRICS
# HELP pveproxy_cert_not_after_seconds Unix timestamp of the installed pveproxy cert's notAfter date.
# TYPE pveproxy_cert_not_after_seconds gauge
pveproxy_cert_not_after_seconds ${not_after}
# HELP pveproxy_cert_renew_last_run_seconds Unix timestamp of the last time the renewal script ran (any outcome).
# TYPE pveproxy_cert_renew_last_run_seconds gauge
pveproxy_cert_renew_last_run_seconds ${now_ts}
# HELP pveproxy_cert_renew_last_success_seconds Unix timestamp of the last successful renewal or no-op.
# TYPE pveproxy_cert_renew_last_success_seconds gauge
pveproxy_cert_renew_last_success_seconds ${last_success_ts}
# HELP pveproxy_cert_renew_status Most recent run status (0 ok, 1 failed).
# TYPE pveproxy_cert_renew_status gauge
pveproxy_cert_renew_status ${status}
METRICS
  chmod 0644 "${METRICS_TMP}"
  mv "${METRICS_TMP}" "${METRICS_FILE}"
  METRICS_TMP=""
}

main() {
  local not_after now_ts days_left
  now_ts="$(date +%s)"

  probe_tailscale

  # No DNSName means no node identity: the key expired and tailscaled has since
  # restarted, so it came back logged out. `tailscale cert ""` then fails with
  # "500 Internal Server Error: invalid domain". Say so plainly and fail, rather
  # than recording a no-op "success" for a job that could not renew if asked.
  if [[ -z "${TS_FQDN}" ]]; then
    log "tailscaled has no node identity (BackendState=${TS_BACKEND}); 'tailscale cert' cannot run."
    log "Re-authenticate this host with 'tailscale up' (node key expired?) and re-run."
    return 1
  fi
  # A node whose key expired keeps its DNSName and its old session until
  # tailscaled restarts, so renewal still works today. Warn and carry on;
  # pve-tailscale-probe.sh publishes the state and PveTailscaleLoggedOut fires.
  if [[ "${TS_BACKEND}" != "Running" ]]; then
    log "WARNING: BackendState=${TS_BACKEND} (not Running). Renewal may still work on the old session,"
    log "  but the next tailscaled restart logs this node out. Re-authenticate with 'tailscale up'."
  fi

  if [[ ! -f "${CERT_PATH}" ]]; then
    log "No cert at ${CERT_PATH}: forcing initial issuance for ${TS_FQDN}"
    not_after=0
    days_left=-1
  else
    not_after="$(cert_not_after_seconds "${CERT_PATH}")"
    days_left=$(( (not_after - now_ts) / 86400 ))
  fi

  log "FQDN=${TS_FQDN} days_left=${days_left} threshold=${RENEW_THRESHOLD_DAYS}"

  if (( days_left > RENEW_THRESHOLD_DAYS )); then
    log "Cert valid for ${days_left}d, no renewal needed."
    write_metrics 0 "${not_after}" "${now_ts}"
    exit 0
  fi

  log "Renewing cert for ${TS_FQDN}..."

  # `tailscale cert` does NOT block on renewal. When the cached cert is inside
  # Tailscale's own renewal window it kicks off an ASYNC renewal and returns the
  # STALE cached cert immediately; the fresh one is written to Tailscale's cert
  # store seconds later. Installing whatever the first call returns therefore
  # reinstalls the about-to-expire cert and reports success, which is exactly what
  # happened on pve-node-5 (2026-08-17: installed at 04:13:52, tailscaled logged
  # "got cert" at 04:14:14, and pveproxy served a Jun-01 cert for another 3 days
  # while a valid Nov-15 one sat on disk).
  #
  # So: poll until we hold a cert that actually expires later than the installed
  # one, and treat "never improved" as a failure rather than a silent success.
  local installed_before="${not_after}"
  local deadline obtained
  deadline=$(( $(date +%s) + TS_RENEW_WAIT_SECONDS ))

  WORK_DIR="$(mktemp -d)"
  local crt="${WORK_DIR}/${TS_FQDN}.crt"
  local key="${WORK_DIR}/${TS_FQDN}.key"
  while :; do
    timeout "${TS_CERT_TIMEOUT_SECONDS}" tailscale cert --cert-file "${crt}" --key-file "${key}" "${TS_FQDN}"
    obtained="$(cert_not_after_seconds "${crt}")"

    if (( obtained > installed_before )); then
      log "Obtained a newer cert (expires $(date -d "@${obtained}" -Iseconds))"
      break
    fi

    if (( $(date +%s) >= deadline )); then
      log "tailscale cert kept returning a cert no newer than the installed one after ${TS_RENEW_WAIT_SECONDS}s"
      log "  installed expires: $(date -d "@${installed_before}" -Iseconds)"
      log "  returned  expires: $(date -d "@${obtained}" -Iseconds)"
      log "Refusing to reinstall a stale cert; check 'journalctl -u tailscaled | grep cert'"
      return 1
    fi

    log "Cert returned is not newer yet (async renewal in flight); retrying in ${TS_RENEW_POLL_SECONDS}s"
    sleep "${TS_RENEW_POLL_SECONDS}"
  done

  pvenode cert set "${crt}" "${key}" --force --restart

  not_after="$(cert_not_after_seconds "${CERT_PATH}")"
  log "Installed cert valid until $(date -d "@${not_after}" -Iseconds)"

  # Belt and braces: verify what pveproxy actually ended up with.
  if (( not_after <= installed_before )); then
    log "pvenode reported success but ${CERT_PATH} did not advance; treating as failure"
    return 1
  fi

  write_metrics 0 "${not_after}" "${now_ts}"
}

# Shared by the ERR and TERM traps. Publishes status=1 while preserving the
# previous success timestamp (so staleness stays measurable) and the previous
# expiry when the cert cannot be read (so a transient read error is a
# RenewalFailing warning, not a fabricated PveProxyCertExpired critical).
record_failure() {
  local not_after=0
  if [[ -f "${CERT_PATH}" ]]; then
    not_after="$(cert_not_after_seconds "${CERT_PATH}" 2>/dev/null || echo 0)"
  fi
  local prev_success=0 prev_not_after=0
  if [[ -f "${METRICS_FILE}" ]]; then
    prev_success="$(awk '/^pveproxy_cert_renew_last_success_seconds/ {print $2}' "${METRICS_FILE}" || echo 0)"
    prev_not_after="$(awk '/^pveproxy_cert_not_after_seconds/ {print $2}' "${METRICS_FILE}" || echo 0)"
  fi
  if (( not_after == 0 )); then
    not_after="${prev_not_after:-0}"
  fi
  write_metrics 1 "${not_after}" "${prev_success:-0}"
}

on_failure() {
  local exit_code=$?
  # With errtrace this trap also fires inside $(...) and ( ... ) subshells. Leave
  # those to the parent shell: it sees the non-zero status and runs the trap once,
  # with the real script-scope variables.
  if [[ "${BASHPID}" != "$$" ]]; then
    exit "${exit_code}"
  fi
  log "Renewal failed (exit ${exit_code})"
  record_failure
  exit "${exit_code}"
}

# systemd's TimeoutStartSec, or an operator's `systemctl stop`, arrives as
# SIGTERM. Without this trap bash dies on the spot, on_failure never runs, and
# the metrics file keeps saying whatever the previous run said: the same
# silence as the missing-errtrace bug, with a hang as the trigger. The
# `timeout` wrappers above should keep this from being reached; the metrics
# write must not depend on that.
on_terminate() {
  trap - TERM
  log "Renewal interrupted by SIGTERM (TimeoutStartSec, or a hung tailscale call)"
  record_failure
  exit 143
}

trap on_failure ERR
trap on_terminate TERM
main "$@"
