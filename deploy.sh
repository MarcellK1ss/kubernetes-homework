#!/usr/bin/env bash
set -euo pipefail

RELEASE_NAME="webapp"
NAMESPACE="aykc2w"
CHART_PATH="./helm/webapp"

if ! command -v helm >/dev/null 2>&1; then
  echo "ERROR: Helm is not installed. Please install Helm first." >&2
  exit 1
fi

echo "Deploying/Upgrading Helm release '${RELEASE_NAME}' into namespace '${NAMESPACE}'..."

helm upgrade --install "${RELEASE_NAME}" "${CHART_PATH}" \
  --namespace "${NAMESPACE}" \
  --create-namespace

echo ""
echo "Helm release status:"
helm status "${RELEASE_NAME}" -n "${NAMESPACE}"
