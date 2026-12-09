#!/usr/bin/env bash
# One-time setup: a CI/CD service principal that GitHub Actions authenticates as through OIDC
# (workload identity federation), so no Databricks secret is ever stored in GitHub.
#
# Usage:
#   scripts/setup_cicd_sp.sh <databricks-profile> <github-owner/repo>
#
# Needs: the Databricks CLI (workspace admin for steps 1-2, account admin for step 3) and the gh CLI.
# If you are not an account admin, ask one to run step 3, or use the OAuth-secret fallback at the end.
set -euo pipefail
PROFILE="$1"; REPO="$2"
SP_NAME="${SP_NAME:-markdown-sim-cicd}"
ENDPOINT="${ENDPOINT:-demand-forecast}"
WAREHOUSE_NAME="${WAREHOUSE_NAME:-Serverless Starter Warehouse}"
DB=(databricks --profile "$PROFILE")

echo "== 1. Create (or reuse) the service principal in the workspace"
SP_JSON=$("${DB[@]}" service-principals list --filter "displayName eq '$SP_NAME'" -o json | jq '.[0] // empty')
if [[ -z "$SP_JSON" ]]; then
  SP_JSON=$("${DB[@]}" service-principals create --json "{\"displayName\": \"$SP_NAME\", \"active\": true}" -o json)
fi
SP_ID=$(jq -r .id <<<"$SP_JSON")              # numeric ID (used by the federation policy)
APP_ID=$(jq -r .applicationId <<<"$SP_JSON")  # UUID (DATABRICKS_CLIENT_ID in GitHub)
echo "   $SP_NAME  id=$SP_ID  application_id=$APP_ID"

echo "== 2. Grant what the deployer needs"
# Workspace entitlements: without workspace-access every CLI call returns 403.
"${DB[@]}" service-principals patch "$SP_ID" --json '{"schemas":["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
  "Operations":[{"op":"add","path":"entitlements","value":[{"value":"workspace-access"},{"value":"databricks-sql-access"}]}]}'
# To grant the app SELECT on the inventory table the deployer needs MANAGE on it:
#   GRANT MANAGE ON TABLE <catalog>.<schema>.inventory TO `<application-id>`
# The deployer must be able to manage what it attaches to the app (it grants the app's own SP access).
EP_ID=$("${DB[@]}" serving-endpoints get "$ENDPOINT" -o json | jq -r .id)
"${DB[@]}" permissions update serving-endpoints "$EP_ID" --json \
  "{\"access_control_list\": [{\"service_principal_name\": \"$APP_ID\", \"permission_level\": \"CAN_MANAGE\"}]}" >/dev/null
WH_ID=$("${DB[@]}" warehouses list -o json | jq -r --arg n "$WAREHOUSE_NAME" '.[] | select(.name==$n) | .id')
"${DB[@]}" permissions update warehouses "$WH_ID" --json \
  "{\"access_control_list\": [{\"service_principal_name\": \"$APP_ID\", \"permission_level\": \"CAN_MANAGE\"}]}" >/dev/null
echo "   CAN_MANAGE on endpoint $ENDPOINT and warehouse $WH_ID"

echo "== 3. Federation policies: trust GitHub OIDC tokens from this repo's ci/staging/prod environments"
# GitHub repos created, renamed or transferred on/after 2026-07-15 use numeric IDs in the OIDC subject.
OWNER=${REPO%%/*}; NAME=${REPO##*/}
REPO_META=$(gh api "repos/$REPO")
OWNER_ID=$(jq -r .owner.id <<<"$REPO_META"); REPO_ID=$(jq -r .id <<<"$REPO_META")
CREATED=$(jq -r .created_at <<<"$REPO_META")
if [[ "$CREATED" > "2026-07-15" ]]; then
  SUBJECT_PREFIX="repo:$OWNER@$OWNER_ID/$NAME@$REPO_ID"
else
  SUBJECT_PREFIX="repo:$OWNER/$NAME"
fi
ACCOUNT_ID=$(grep -A6 "^\[$PROFILE\]" ~/.databrickscfg | awk -F' *= *' '/account_id/{print $2; exit}')
for ENV in ci staging prod; do
  "${DB[@]}" account service-principal-federation-policy create "$SP_ID" --json "{
    \"oidc_policy\": {
      \"issuer\": \"https://token.actions.githubusercontent.com\",
      \"audiences\": [\"$ACCOUNT_ID\"],
      \"subject\": \"$SUBJECT_PREFIX:environment:$ENV\"
    }}" >/dev/null && echo "   trusted $SUBJECT_PREFIX:environment:$ENV"
done

echo "== 4. GitHub environments and variables (none of these are secrets)"
HOST=$(grep -A6 "^\[$PROFILE\]" ~/.databrickscfg | awk -F" *= *" "/^host/{print \$2; exit}")
for ENV in ci staging prod; do
  gh api -X PUT "repos/$REPO/environments/$ENV" >/dev/null
  gh variable set DATABRICKS_HOST --env "$ENV" --repo "$REPO" --body "$HOST"
  gh variable set DATABRICKS_CLIENT_ID --env "$ENV" --repo "$REPO" --body "$APP_ID"
done
ME=$(gh api user -q .id)
gh api -X PUT "repos/$REPO/environments/prod" --input - >/dev/null <<JSON
{"reviewers": [{"type": "User", "id": $ME}]}
JSON
echo "   environments ci, staging, prod created; prod requires your approval"

cat <<EOF

Done. Put the application ID in databricks.yml (variables.cicd_service_principal.default):
  $APP_ID

Fallback if you can't create federation policies (no account admin):
  databricks --profile $PROFILE service-principal-secrets-proxy create $SP_ID
  then store client_id/secret as GitHub *secrets* DATABRICKS_CLIENT_ID / DATABRICKS_CLIENT_SECRET,
  and in the workflows drop DATABRICKS_AUTH_TYPE: github-oidc and pass the two secrets instead.
EOF
