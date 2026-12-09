"""The in-workspace policy check resolves the bundle from YAML. These tests build a small sample bundle,
so they test the resolver and the rules, not whichever branch they happen to run on."""
import contextlib
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "policy"))
from check_app_policy import report  # noqa: E402
from resolve_bundle import resolve  # noqa: E402

SP = "00000000-0000-0000-0000-00000000c1cd"

DATABRICKS_YML = f"""
bundle:
  name: sample
include:
  - resources/*.yml
variables:
  app_name: {{default: markdown-sim}}
  warehouse_id: {{lookup: {{warehouse: Starter}}}}
  cicd_service_principal: {{default: {SP}}}
targets:
  dev:
    mode: development
    variables: {{app_name: markdown-sim-dev}}
  staging:
    mode: production
    variables: {{app_name: markdown-sim-stg}}
    permissions:
      - {{level: CAN_MANAGE, service_principal_name: "${{var.cicd_service_principal}}"}}
"""

APP_YML = """
resources:
  apps:
    sample_app:
      name: ${var.app_name}
      description: sample
      source_code_path: ../src/app
      resources:
        - name: sql-warehouse
          sql_warehouse: {id: "${var.warehouse_id}", permission: CAN_USE}
      permissions:
        - {level: CAN_USE, group_name: users}
"""

APP_YAML_GOOD = "command: [streamlit, run, app.py]\nenv:\n  - name: DATABRICKS_WAREHOUSE_ID\n    valueFrom: sql-warehouse\n"
APP_YAML_SHORTCUT = "command: [streamlit, run, app.py]\nenv:\n  - name: DATABRICKS_WAREHOUSE_ID\n    value: 94e9371f643e7c6d\n"


def make_bundle(tmp: Path, app_yml: str = APP_YML, app_yaml: str = APP_YAML_GOOD) -> Path:
    (tmp / "resources").mkdir()
    (tmp / "src" / "app").mkdir(parents=True)
    (tmp / "databricks.yml").write_text(DATABRICKS_YML)
    (tmp / "resources" / "sample.app.yml").write_text(app_yml)
    (tmp / "src" / "app" / "app.yaml").write_text(app_yaml)
    (tmp / "src" / "app" / "requirements.txt").write_text("databricks-sdk>=0.60.0\n")
    (tmp / "src" / "app" / "app.py").write_text("import streamlit as st\n")
    return tmp


def findings(root: Path, target: str) -> list[str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        report(resolve(root, target, deployer=SP), target)
    return sorted(line.split()[1] for line in out.getvalue().splitlines() if line.strip().startswith("FAIL"))


def test_clean_app_passes_in_staging(tmp_path):
    assert findings(make_bundle(tmp_path), "staging") == []


def test_shortcuts_fail_three_rules(tmp_path):
    shortcut_perms = APP_YML + "        - {level: CAN_MANAGE, group_name: users}\n"
    root = make_bundle(tmp_path, app_yml=shortcut_perms, app_yaml=APP_YAML_SHORTCUT)
    assert findings(root, "staging") == ["APP-03", "APP-04", "APP-08"]


def test_target_overrides_and_variables_resolve(tmp_path):
    app = resolve(make_bundle(tmp_path), "staging", deployer=SP)["resources"]["apps"]["sample_app"]
    assert app["name"] == "markdown-sim-stg"
    assert {"level": "CAN_MANAGE", "service_principal_name": SP} in app["permissions"]
    assert app["source_code_path"].endswith("src/app")


def test_deployer_gets_can_manage_like_the_cli(tmp_path):
    app = resolve(make_bundle(tmp_path), "dev", deployer="someone@example.com")["resources"]["apps"]["sample_app"]
    assert {"level": "CAN_MANAGE", "user_name": "someone@example.com"} in app["permissions"]
