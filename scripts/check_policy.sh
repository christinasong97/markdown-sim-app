#!/usr/bin/env bash
# Run IT's app policy checks against the resolved bundle for a target. Same check CI runs on PRs.
# Usage: scripts/check_policy.sh <target> [extra databricks CLI flags, e.g. --profile my-workspace]
set -euo pipefail
TARGET="${1:-dev}"; shift || true
cd "$(dirname "$0")/.."
TMP=$(mktemp)
databricks bundle validate -o json -t "$TARGET" "$@" > "$TMP"
PY=${PYTHON:-python3}
if ! "$PY" -c "import yaml" 2>/dev/null; then
  if command -v uv >/dev/null; then PY="uv run --quiet --with pyyaml python"; else pip install -q pyyaml; fi
fi
$PY policy/check_app_policy.py --target "$TARGET" "$TMP"
