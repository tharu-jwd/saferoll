#!/usr/bin/env bash
# Scenario A: a deployment that works.
#
# The point of this one is to establish what success looks like, so the two
# failure scenarios have something to be different from.
set -euo pipefail
# shellcheck source=scripts/demo/lib.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

step "Scenario A: successful deployment"
note "Deploy the healthy version, watch the rollout, and validate it."
pause

ensure_cluster

step "Deploying"
note "deploy.sh applies the overlay, waits for the rollout, then runs the smoke"
note "test against the Service. Only if that passes is the deploy kept."
pause

"${REPO_ROOT}/scripts/deploy.sh" healthy "${IMAGE}"

step "Result"
show_pods
note ""
note "Three pods, all ready, all running the healthy mode."
note "The smoke test confirmed readiness, that /api/version reports the tag that"
note "was deployed, and that a batch of real requests succeeded."
dashboard_hint
