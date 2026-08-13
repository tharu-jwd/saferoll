#!/usr/bin/env bash
# Apply a kustomize overlay, wait for the rollout, run the smoke test, and
# automatically roll back if either the rollout stalls or the smoke test
# fails. The same script runs in CI (against an ephemeral kind cluster) and
# locally (against a persistent one) - see docs/adr/0004 and 0005.
#
# Usage: scripts/deploy.sh <healthy|broken-readiness|degraded> <image> [commit_sha]
#   image      full image reference including tag, e.g. demo-service:abc1234
#   commit_sha defaults to the current git HEAD short SHA
#
# Exit codes, because callers (CI, the Makefile, the demo scripts) need to tell
# these apart:
#   0  deployed and verified healthy
#   1  failed validation, and the previous version was restored and verified
#   2  failed validation, and the rollback itself did not work - needs a human
#   3  failed validation, and there was no previous version to roll back to
set -euo pipefail

OVERLAY="${1:?usage: deploy.sh <overlay> <image> [commit_sha]}"
IMAGE="${2:?usage: deploy.sh <overlay> <image> [commit_sha]}"
COMMIT_SHA="${3:-$(git rev-parse --short HEAD 2>/dev/null || echo unknown)}"

NAMESPACE="saferoll"
DEPLOYMENT="demo-service"
ROLLOUT_TIMEOUT="150s"
PORT_FORWARD_LOCAL_PORT="18080"
VERSION="${IMAGE##*:}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
OVERLAY_DIR="${REPO_ROOT}/k8s/overlays/${OVERLAY}"
DB_PATH="${DASHBOARD_DB_PATH:-${REPO_ROOT}/dashboard/data/deployments.db}"

if [[ ! -d "${OVERLAY_DIR}" ]]; then
  echo "unknown overlay '${OVERLAY}' (expected one of: healthy, broken-readiness, degraded)" >&2
  exit 1
fi

record() { python3 "${SCRIPT_DIR}/record_event.py" --db "${DB_PATH}" "$@"; }

PORT_FORWARD_PID=""
WORKDIR="$(mktemp -d)"
cleanup() {
  local exit_code=$?
  if [[ -n "${PORT_FORWARD_PID}" ]]; then
    kill "${PORT_FORWARD_PID}" 2>/dev/null || true
    wait "${PORT_FORWARD_PID}" 2>/dev/null || true
  fi
  rm -rf "${WORKDIR}"
  exit "${exit_code}"
}
trap cleanup EXIT

# Runs the smoke test against a temporary port-forward to the Service (not
# a specific pod), so it exercises the same path real traffic would.
# Returns the smoke test's exit code.
run_smoke_test() {
  kubectl -n "${NAMESPACE}" port-forward "service/${DEPLOYMENT}" \
    "${PORT_FORWARD_LOCAL_PORT}:80" >/tmp/saferoll-port-forward.log 2>&1 &
  PORT_FORWARD_PID=$!

  local reachable=0
  for _ in $(seq 1 20); do
    if curl -sf "http://127.0.0.1:${PORT_FORWARD_LOCAL_PORT}/health/live" >/dev/null 2>&1; then
      reachable=1
      break
    fi
    sleep 0.5
  done

  local result=0
  if [[ "${reachable}" -eq 1 ]]; then
    python3 "${SCRIPT_DIR}/smoke_test.py" "http://127.0.0.1:${PORT_FORWARD_LOCAL_PORT}" \
      --expected-version "${VERSION}" || result=$?
  else
    echo "==> could not reach demo-service through port-forward" >&2
    result=1
  fi

  kill "${PORT_FORWARD_PID}" 2>/dev/null || true
  wait "${PORT_FORWARD_PID}" 2>/dev/null || true
  PORT_FORWARD_PID=""
  return "${result}"
}

# Polls status directly rather than `kubectl rollout status`. After a
# rollout has already tripped progressDeadlineSeconds once, the Deployment's
# Progressing condition stays False for a beat even once `rollout undo` has
# genuinely restored every pod - status would report the old failure instead
# of the real, already-healthy state.
#
# Three conditions, not one: readyReplicas alone isn't enough, because with
# maxUnavailable: 0 the old pods stay up (and ready) throughout a rollback
# rollout. updatedReplicas confirms the count on the reverted template. And
# even both of those can momentarily be satisfied while a terminating old
# pod is still present but no longer counted - `kubectl port-forward
# service/x` pins to a single pod for its whole session and doesn't
# reliably skip a pod that's mid-termination, so an old pod that's still
# technically "Running" can get every smoke-test request. Requiring the
# live pod count to match desired replicas rules that out.
wait_for_ready_replicas() {
  local timeout_seconds="$1"
  local deadline=$(( $(date +%s) + timeout_seconds ))
  local desired ready updated pod_count
  while [[ "$(date +%s)" -lt "${deadline}" ]]; do
    desired="$(kubectl get "deployment/${DEPLOYMENT}" -n "${NAMESPACE}" -o jsonpath='{.spec.replicas}')"
    ready="$(kubectl get "deployment/${DEPLOYMENT}" -n "${NAMESPACE}" -o jsonpath='{.status.readyReplicas}')"
    updated="$(kubectl get "deployment/${DEPLOYMENT}" -n "${NAMESPACE}" -o jsonpath='{.status.updatedReplicas}')"
    pod_count="$(kubectl get pods -n "${NAMESPACE}" -l "app=${DEPLOYMENT}" --no-headers 2>/dev/null | wc -l | tr -d ' ')"
    if [[ -n "${ready}" && "${ready}" == "${desired}" \
       && "${updated}" == "${desired}" && "${pod_count}" == "${desired}" ]]; then
      return 0
    fi
    sleep 2
  done
  return 1
}

# Counts entries in the Deployment's revision history. Fewer than two means
# there is nothing to roll back *to*, which is the normal situation on the very
# first deploy of a fresh cluster.
revision_count() {
  kubectl rollout history "deployment/${DEPLOYMENT}" -n "${NAMESPACE}" 2>/dev/null \
    | awk '$1 ~ /^[0-9]+$/ { count++ } END { print count + 0 }'
}

# Undoes the rollout, waits for the previous ReplicaSet to be healthy again,
# and re-runs the smoke test against it - "rolled back" means verified
# healthy, not just "kubectl said undo succeeded".
roll_back() {
  local reason="$1"
  echo "==> ${reason}" >&2

  # A first deploy that fails validation has no previous version behind it.
  # `kubectl rollout undo` fails in that case, and treating that as a broken
  # rollback would be wrong twice over: the rollback mechanism is fine, and
  # what actually needs saying is that the cluster is now running a version
  # that failed its checks with nothing to fall back to.
  if [[ "$(revision_count)" -lt 2 ]]; then
    record event "${DEPLOYMENT_ID}" "rollback_unavailable" \
      --detail "no previous revision exists - this was the first deploy"
    record complete "${DEPLOYMENT_ID}" --status failed
    echo "==> no previous version to roll back to: this is the first revision of" >&2
    echo "    deployment/${DEPLOYMENT}, so there is no known-good state to return to." >&2
    echo "    The failed version is still running. Deploy a known-good image, or" >&2
    echo "    'kubectl delete -k k8s/overlays/${OVERLAY}' to tear it down." >&2
    exit 3
  fi

  record event "${DEPLOYMENT_ID}" "rollback_initiated" --detail "${reason}"

  echo "==> rolling back deployment/${DEPLOYMENT}"
  if ! kubectl rollout undo "deployment/${DEPLOYMENT}" -n "${NAMESPACE}"; then
    record complete "${DEPLOYMENT_ID}" --status failed
    echo "==> rollback command itself failed - manual intervention needed" >&2
    exit 2
  fi

  if ! wait_for_ready_replicas 120; then
    record complete "${DEPLOYMENT_ID}" --status failed
    echo "==> previous version did not come back healthy - manual intervention needed" >&2
    exit 2
  fi

  if ! run_smoke_test; then
    record complete "${DEPLOYMENT_ID}" --status failed
    echo "==> previous version is up but failing its own smoke test - manual intervention needed" >&2
    exit 2
  fi

  record event "${DEPLOYMENT_ID}" "previous_version_restored"
  record complete "${DEPLOYMENT_ID}" --status rolled_back
  echo "==> rollback verified: previous version is healthy again"
  exit 1
}

echo "==> deploying: overlay=${OVERLAY} image=${IMAGE} commit=${COMMIT_SHA}"
DEPLOYMENT_ID="$(record start --commit-sha "${COMMIT_SHA}" --version "${VERSION}" \
  --mode "${OVERLAY}" --build-url "${SAFEROLL_BUILD_URL:-}")"
echo "==> recorded as deployment #${DEPLOYMENT_ID}"

# The image tag is stamped into a scratch copy of the overlay rather than
# the checked-out one (so the repo never carries a commit SHA) and rather
# than a follow-up `kubectl set image` (which would bump the Deployment
# twice for one logical change and corrupt `rollout undo`'s revision
# history - the mode change and the image change must land as one apply).
echo "==> applying k8s/overlays/${OVERLAY} with image ${IMAGE}"
cp -r "${REPO_ROOT}/k8s" "${WORKDIR}/k8s"
( cd "${WORKDIR}/k8s/overlays/${OVERLAY}" && kustomize edit set image "demo-service=${IMAGE}" )
kubectl apply -k "${WORKDIR}/k8s/overlays/${OVERLAY}"

echo "==> waiting for rollout (timeout ${ROLLOUT_TIMEOUT})"
# The cause is recorded as its own event before roll_back adds
# rollback_initiated, so the dashboard timeline shows *why* the rollback
# happened as a distinct step rather than burying it in a reason string.
if ! kubectl rollout status "deployment/${DEPLOYMENT}" -n "${NAMESPACE}" --timeout="${ROLLOUT_TIMEOUT}"; then
  record event "${DEPLOYMENT_ID}" "rollout_failed" --detail "no progress within ${ROLLOUT_TIMEOUT}"
  roll_back "rollout did not complete within ${ROLLOUT_TIMEOUT} - new pods are likely failing readiness"
fi

record event "${DEPLOYMENT_ID}" "rollout_completed"
echo "==> rollout complete, running smoke test"

if ! run_smoke_test; then
  record event "${DEPLOYMENT_ID}" "smoke_checks_failed"
  roll_back "post-deployment smoke test failed"
fi

record event "${DEPLOYMENT_ID}" "smoke_checks_passed"
record complete "${DEPLOYMENT_ID}" --status healthy
echo "==> deployment #${DEPLOYMENT_ID} is healthy"
