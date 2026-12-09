"""The in-workspace policy check resolves the bundle from YAML; make sure it reaches the same verdicts."""
import contextlib
import io
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "policy"))
from check_app_policy import report  # noqa: E402
from resolve_bundle import resolve  # noqa: E402

SP = "00000000-0000-0000-0000-00000000c1cd"


def findings(root: Path, target: str) -> list[str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        report(resolve(root, target, deployer=SP), target)
    return sorted(line.split()[1] for line in out.getvalue().splitlines() if line.strip().startswith("FAIL"))


def test_main_passes_for_staging_and_prod(monkeypatch):
    monkeypatch.setenv("BUNDLE_VAR_cicd_service_principal", SP)
    assert findings(ROOT, "staging") == []
    assert findings(ROOT, "prod") == []


def test_quick_way_change_fails_three_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("BUNDLE_VAR_cicd_service_principal", SP)
    copy = tmp_path / "repo"
    subprocess.run(["git", "worktree", "add", "--detach", str(copy)], cwd=ROOT, check=True, capture_output=True)
    try:
        subprocess.run(["git", "apply", str(ROOT / "demo/01_feature_quick_way.patch")], cwd=copy, check=True)
        assert findings(copy, "staging") == ["APP-03", "APP-04", "APP-08"]
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(copy)], cwd=ROOT, check=True)


def test_deployer_gets_can_manage_like_the_cli():
    app = resolve(ROOT, "dev", deployer="someone@example.com")["resources"]["apps"]["markdown_sim"]
    assert {"level": "CAN_MANAGE", "user_name": "someone@example.com"} in app["permissions"]
