# Markdown Simulator: build, check against IT policy, deploy

A Databricks App (Streamlit) that lets footwear planners run markdown what-ifs against the
`demand-forecast` model, packaged as a **Declarative Automation Bundle** and shipped with
**GitHub Actions**. Every change has to pass IT's app policy before it can reach staging or prod.

```
databricks.yml                  bundle: variables + dev / staging / prod targets        (IT-owned)
resources/markdown_sim.app.yml  the app, its resources (endpoint, warehouse), who can use it
src/app/                        app code, app.yaml (command + env), requirements, VERSION
policy/app_policy.yml           IT's rules for apps (APP-01 … 09)                      (IT-owned)
policy/check_app_policy.py      checks the *resolved* bundle against those rules
tests/                          unit tests for the business logic (no workspace needed)
.github/workflows/ci.yml        PR: lint + tests + bundle validate + policy (staging, prod)
.github/workflows/deploy.yml    main -> staging · GitHub Release -> prod · manual rollback
scripts/                        check_policy.sh, wait_for_app.sh, setup_cicd_sp.sh
```

## Before you start

The Overstock tab reads a Unity Catalog table that you point the bundle at (it isn't hard-coded):

```bash
mkdir -p .databricks/bundle/dev
echo '{"inventory_table": "<catalog>.<schema>.inventory"}' > .databricks/bundle/dev/variable-overrides.json
```

In CI the same value comes from the GitHub environment secret `INVENTORY_TABLE` (a secret, so public Actions logs mask it, like `DATABRICKS_HOST`).

## Data scientist loop

```bash
# 1. build and try your own copy (deploys as you, app name markdown-sim-dev)
databricks bundle validate -t dev
databricks bundle deploy -t dev && databricks bundle run markdown_sim -t dev

# 2. check IT policy before you open a PR (same check CI runs)
./scripts/check_policy.sh dev
./scripts/check_policy.sh prod     # fails on a laptop by design (APP-04): prod is deployed by CI

# 3. open a PR -> CI runs tests + policy -> merge -> staging -> publish a release -> prod
```

You can also deploy the `dev` target from the workspace UI: open this repo as a Git folder,
open `databricks.yml`, and click **Deploy** in the bundle panel.

## Environments

| Target  | App name            | Deployed by                     | When                         |
|---------|---------------------|---------------------------------|------------------------------|
| dev     | `markdown-sim-dev`  | you (CLI, VS Code or workspace UI) | whenever you like          |
| staging | `markdown-sim-stg`  | CI/CD service principal         | merge to `main`              |
| prod    | `markdown-sim-prod` | CI/CD service principal         | publish a GitHub Release     |

Roll back: **Actions → Deploy → Run workflow**, enter the previous tag (for example `v1.0.0`) and `prod`.

## One-time setup (platform team)

`scripts/setup_cicd_sp.sh <profile> <owner/repo>` creates the CI/CD service principal, grants it
CAN_MANAGE on the resources the app attaches, trusts GitHub OIDC for the `ci`, `staging` and `prod`
environments, and sets the GitHub variables. The demo workspace has no account-admin access, so the
demo uses the documented fallback: an OAuth secret stored as a GitHub environment secret.
The demo workspace has an IP allowlist, so workspace jobs run on a self-hosted runner
(repo variable `WORKSPACE_RUNNER=self-hosted`).
