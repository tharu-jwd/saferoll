#!/usr/bin/env bash
# Scenario B: the new version starts but never becomes ready.
#
# What this demonstrates is that a readiness failure is the safe kind of failure.
# Traffic never reaches the broken pod, the old pods keep serving, and the
# rollout stalls rather than breaking anything.
set -euo pipefail
# shellcheck source=scripts/demo/lib.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

step "Scenario B: readiness failure"
note "Deploy a version that starts successfully and never passes readiness."
pause

ensure_cluster
ensure_healthy_baseline
pause

step "Deploying the broken-readiness version"
note "The process starts and stays alive. /health/live keeps returning 200, so"
note "nothing restarts it. /health/ready returns 503 forever."
note ""
note "Because maxUnavailable is 0, Kubernetes will not retire an old pod until a"
note "new one is ready. It never will be, so watch the rollout stall with all"
note "three original pods still serving traffic."
note ""
note "This takes about 2 minutes: the rollout has to hit progressDeadlineSeconds"
note "before it is considered failed. Expect a non-zero exit at the end."
pause

# Expected to fail: exit 1 means the rollout was rejected and the previous
# version was restored and verified. Anything else is worth seeing.
set +e
"${REPO_ROOT}/scripts/deploy.sh" broken-readiness "${IMAGE}"
result=$?
set -e

step "Result"
show_pods
note ""
case "${result}" in
  1)
    note "deploy.sh exited 1: the rollout was rejected and the previous version"
    note "was restored and re-verified with its own smoke test."
    ;;
  3)
    note "deploy.sh exited 3: nothing to roll back to. Run scenario A first."
    ;;
  *)
    note "deploy.sh exited ${result}. See docs/adr/0005-rollback-strategy.md for"
    note "what each exit code means."
    ;;
esac
note ""
note "Note what did not happen: no user-facing request ever failed. The broken"
note "pod was never added to the Service, because readiness controls traffic."
dashboard_hint
exit 0
