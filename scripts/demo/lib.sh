#!/usr/bin/env bash
# Shared setup for the three demo scenarios.
#
# Sourced, not executed. Every scenario needs the same things: a cluster, the
# image loaded into it, and a known-good version already deployed so there is
# something to roll back to. Doing that here keeps each scenario script down to
# the part that is actually interesting.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export REPO_ROOT
IMAGE="${IMAGE:-demo-service:dev}"
NAMESPACE="saferoll"
CLUSTER="saferoll"

# Pause between steps when someone is watching, so the narration can be read and
# the cluster state inspected. Skipped when stdin is not a terminal, so CI and
# `make demo-a < /dev/null` still run start to finish.
pause() {
  if [[ -t 0 ]]; then
    printf '\n    [enter] '
    read -r _
  else
    echo
  fi
}

step() {
  echo
  echo "────────────────────────────────────────────────────────────────────────"
  echo "  $*"
  echo "────────────────────────────────────────────────────────────────────────"
}

note() {
  echo "  $*"
}

show_pods() {
  echo
  kubectl get pods -n "${NAMESPACE}" \
    -o custom-columns='NAME:.metadata.name,READY:.status.containerStatuses[0].ready,STATUS:.status.phase,MODE:.spec.containers[0].env[?(@.name=="MODE")].value' \
    2>/dev/null || true
}

require_tools() {
  local missing=()
  for tool in docker kind kubectl kustomize; do
    command -v "${tool}" >/dev/null 2>&1 || missing+=("${tool}")
  done
  if [[ ${#missing[@]} -gt 0 ]]; then
    echo "missing required tools: ${missing[*]}" >&2
    exit 1
  fi
}

# Brings the cluster up and loads the image if needed. Idempotent, so running a
# scenario twice in a row does not rebuild anything it does not have to.
ensure_cluster() {
  require_tools
  if ! kind get clusters 2>/dev/null | grep -qx "${CLUSTER}"; then
    note "creating the kind cluster"
    "${REPO_ROOT}/scripts/kind-cluster.sh" up
  fi
  note "building and loading ${IMAGE}"
  make -C "${REPO_ROOT}" --no-print-directory kind-load
}

# Every scenario starts from a healthy deployment. Scenarios B and C need it so
# that a rollback has a previous revision to return to; without it deploy.sh
# correctly refuses to roll back and exits 3.
ensure_healthy_baseline() {
  step "Baseline: deploy the healthy version"
  note "Scenarios B and C need a known-good version already running, otherwise"
  note "there is nothing to roll back to."
  "${REPO_ROOT}/scripts/deploy.sh" healthy "${IMAGE}"
  show_pods
}

dashboard_hint() {
  echo
  note "Deployment history: run 'make dashboard' and open http://127.0.0.1:8081"
  note "Grafana: run 'make observability-up' and open http://127.0.0.1:30030"
}
