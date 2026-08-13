#!/usr/bin/env bash
# Scenario C: the new version becomes ready and is still broken.
#
# This is the interesting one. Kubernetes reports the rollout as a success,
# because by its own definition it is one. The release is bad anyway, and only
# something that sends real requests can tell.
set -euo pipefail
# shellcheck source=scripts/demo/lib.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

step "Scenario C: post-deployment validation failure"
note "Deploy a version that passes every health check and still fails."
pause

ensure_cluster
ensure_healthy_baseline
pause

step "Deploying the degraded version"
note "This version answers both probes correctly, so the rollout will complete"
note "and Kubernetes will call it a success. Every third request to /api/roll"
note "returns 500 and every request carries 800ms of added latency."
note ""
note "The smoke test sends 12 real requests and tolerates 20% failures. Degraded"
note "mode fails about 33%, so it trips the check, and deploy.sh rolls back."
note ""
note "The rollback is not reported as done until the restored version has passed"
note "the same smoke test. Expect exit code 1."
pause

set +e
"${REPO_ROOT}/scripts/deploy.sh" degraded "${IMAGE}"
result=$?
set -e

step "Result"
show_pods
note ""
case "${result}" in
  1)
    note "deploy.sh exited 1: the smoke test caught what the probes could not,"
    note "the rollback ran, and the previous version was verified healthy again."
    ;;
  0)
    note "deploy.sh exited 0, meaning the smoke test passed. With 12 requests and"
    note "a one-in-three failure rate this is possible but unlikely. Run it again."
    ;;
  3)
    note "deploy.sh exited 3: nothing to roll back to. Run scenario A first."
    ;;
  *)
    note "deploy.sh exited ${result}. See docs/adr/0005-rollback-strategy.md."
    ;;
esac
note ""
note "This is the scenario worth explaining in an interview: 'kubectl rollout"
note "status' said success, and the release was broken anyway."
dashboard_hint
exit 0
