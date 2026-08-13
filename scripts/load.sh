#!/usr/bin/env bash
# Generate steady traffic against demo-service's business endpoint.
#
# The smoke test only sends a dozen requests, which is enough to make a
# pass/fail decision and nowhere near enough to draw a graph. The Grafana
# panels need traffic flowing to show anything at all, so this runs alongside
# a demo: start it, run a deploy, watch the rate and error-rate panels react.
#
# Not a benchmark and not a load test - it aims for a modest, steady rate so
# the graphs are readable, not to find a breaking point.
#
# Usage: scripts/load.sh [base_url] [requests_per_second]
set -euo pipefail

BASE_URL="${1:-http://127.0.0.1:30080}"
RPS="${2:-10}"

# awk rather than bc: bc isn't installed everywhere, awk is.
INTERVAL="$(awk -v r="${RPS}" 'BEGIN { printf "%.4f", 1 / r }')"

ok=0
failed=0
unreachable=0

summary() {
  echo
  echo "sent $((ok + failed + unreachable)) requests to ${BASE_URL}/api/roll"
  echo "  ${ok} ok, ${failed} 5xx, ${unreachable} unreachable"
  exit 0
}
trap summary INT TERM

echo "==> ${RPS} req/s at ${BASE_URL}/api/roll (Ctrl-C to stop)"

while true; do
  # curl's own failure (connection refused mid-rollout, say) is expected here
  # and must not kill the loop, so a non-2xx or a transport error just gets
  # counted. That's the honest behaviour during a rollout: some requests
  # genuinely do fail while pods are being replaced.
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "${BASE_URL}/api/roll" 2>/dev/null || echo "000")"

  case "${code}" in
    2??) ok=$((ok + 1)) ;;
    000) unreachable=$((unreachable + 1)) ;;
    *) failed=$((failed + 1)) ;;
  esac

  total=$((ok + failed + unreachable))
  if (( total % 50 == 0 )); then
    printf '\r    %d sent · %d ok · %d 5xx · %d unreachable' \
      "${total}" "${ok}" "${failed}" "${unreachable}"
  fi

  sleep "${INTERVAL}"
done
