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

The Overstock tab reads a Unity Catalog table that you point the bundle at (it isn't in the repo).
Create `local/overrides.yml` in your copy of the repo (a Databricks Git folder or a clone); it's gitignored:

```yaml
targets:
  dev:
    variables:
      inventory_table: <catalog>.<schema>.inventory
```

In CI the same value comes from the GitHub environment secret `INVENTORY_TABLE` (a secret, so public
Actions logs mask it, like `DATABRICKS_HOST`).

## Data scientist loop (all in the browser)

1. **Workspace → Create → Git folder** with this repo's URL. Add `local/overrides.yml` (above).
2. Open `databricks.yml` → **Deployments** → target **dev** → **Deploy**. Then in **Bundle resources**, click run
   next to `markdown_sim` to start your copy (`markdown-sim-dev`).
3. Make your change in the workspace editor, then **Git → Create Branch**, and **Commit & Push**.
4. On GitHub, **Compare & pull request**. CI runs unit tests, bundle validate and **IT's policy checks**, and
   tells you exactly what to fix.
5. Merge → staging deploys itself. **Releases → Draft a new release** → prod deploys after a required reviewer
   approves.

Prefer a terminal? The same steps with the CLI:

```bash
databricks bundle deploy -t dev && databricks bundle run markdown_sim -t dev
./scripts/check_policy.sh dev      # IT's policy checks, same as CI
```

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
