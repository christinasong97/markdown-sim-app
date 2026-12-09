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

## Data scientist loop (all inside Databricks)

1. **Workspace → Create → Git folder** with this repo's URL. Add `local/overrides.yml` (above).
2. **Git → Create Branch**, make your change (by hand or with Genie Code).
3. Open `databricks.yml` → **Deployments** → target **dev** → **Deploy**. In **Bundle resources**, run
   `markdown_sim` to try your copy (`markdown-sim-dev`), then run **Check IT policy**: it checks your
   change against IT's rules exactly as the pipeline will deploy it to staging and prod.
4. **Git → Commit & Push**, then **⋮ → Merge** your branch into `main`. The push to `main` deploys
   staging as the CI/CD service principal (the pipeline runs IT's checks again before deploying).
5. Prod: an approver publishes a GitHub release and approves the `prod` deployment.

Teams that protect `main` open a pull request instead of merging in step 4; the same checks run on it.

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
