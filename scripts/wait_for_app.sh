#!/usr/bin/env bash
# Fail the pipeline unless the app is RUNNING and its latest deployment SUCCEEDED.
# Usage: scripts/wait_for_app.sh <app-name> [extra databricks CLI flags, e.g. --profile dev]
set -euo pipefail
APP="$1"; shift || true
for i in $(seq 1 20); do
  J=$(databricks apps get "$APP" -o json "$@")
  APP_STATE=$(jq -r '.app_status.state // "UNKNOWN"' <<<"$J")
  DEPLOY_STATE=$(jq -r '.active_deployment.status.state // .pending_deployment.status.state // "UNKNOWN"' <<<"$J")
  echo "[$i/20] app=$APP_STATE deployment=$DEPLOY_STATE"
  if [[ "$APP_STATE" == "RUNNING" && "$DEPLOY_STATE" == "SUCCEEDED" ]]; then
    echo "Healthy: $(jq -r .url <<<"$J")"; exit 0
  fi
  if [[ "$DEPLOY_STATE" == "FAILED" ]]; then
    jq -r '.active_deployment.status.message // .pending_deployment.status.message' <<<"$J" >&2
    echo "Deployment failed. Check: databricks apps logs $APP" >&2; exit 1
  fi
  sleep 15
done
echo "App $APP did not become healthy within 5 minutes" >&2; exit 1
