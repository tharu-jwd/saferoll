#!/usr/bin/env bash
# Create or delete the local kind cluster used for development and demos.
#
# Usage:
#   scripts/kind-cluster.sh up
#   scripts/kind-cluster.sh down
set -euo pipefail

CLUSTER_NAME="saferoll"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_FILE="${SCRIPT_DIR}/../k8s/kind-config.yaml"

usage() {
  echo "usage: $(basename "$0") {up|down}" >&2
  exit 1
}

[[ $# -eq 1 ]] || usage

case "$1" in
  up)
    if kind get clusters 2>/dev/null | grep -qx "${CLUSTER_NAME}"; then
      echo "kind cluster '${CLUSTER_NAME}' already exists" >&2
    else
      kind create cluster --name "${CLUSTER_NAME}" --config "${CONFIG_FILE}"
    fi
    kubectl cluster-info --context "kind-${CLUSTER_NAME}"
    ;;
  down)
    kind delete cluster --name "${CLUSTER_NAME}"
    ;;
  *)
    usage
    ;;
esac
