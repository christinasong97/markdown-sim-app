"""Check a resolved Databricks bundle against the IT app policy (policy/app_policy.yml).

Usage:
  databricks bundle validate -o json -t prod | python policy/check_app_policy.py --target prod

Reads the resolved bundle (after variables and target overrides), so it checks what will really
be deployed. It also scans each app's source folder for hard-coded credentials and IDs.
Exits 1 with a readable report if any rule fails.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(os.environ.get("BUNDLE_ROOT") or Path(__file__).resolve().parents[1])


def load_policy() -> dict:
    return yaml.safe_load((ROOT / "policy" / "app_policy.yml").read_text())["rules"]


def local_source_dir(app: dict) -> Path:
    """Map the resolved workspace path (.../files/src/app) back to the repo folder."""
    remote = app.get("source_code_path", "")
    if "/files/" in remote:                       # resolved by the CLI: <bundle root>/files/<path>
        return ROOT / remote.split("/files/", 1)[1]
    if Path(remote).is_absolute() and Path(remote).exists():   # resolved from YAML in the workspace
        return Path(remote)
    return ROOT / remote


def _rel(path: Path, src: Path) -> Path:
    """Path for messages: relative to the repo root (src/app's grandparent), e.g. src/app/app.yaml."""
    for base in (ROOT, src.parents[1] if len(src.parents) > 1 else src):
        try:
            return path.relative_to(base)
        except ValueError:
            continue
    return path


def check_app(key: str, app: dict, target: str, deployer: str, cicd_sp: str, rules: dict) -> list[tuple[str, str]]:
    f: list[tuple[str, str]] = []
    name = app.get("name", "")

    r = rules["APP-01"]
    if not re.match(r["name_pattern"], name) or len(name) > r["max_length"]:
        f.append(("APP-01", f"app name '{name}' must match {r['name_pattern']} and be <= {r['max_length']} chars"))

    if not (app.get("description") or "").strip():
        f.append(("APP-02", "add a description to the app resource"))

    r = rules["APP-03"]
    for p in app.get("permissions", []):
        if "group_name" in p and p["level"] not in r["allowed_group_levels"]:
            f.append(("APP-03", f"group '{p['group_name']}' has {p['level']}; groups may only get "
                                   f"{r['allowed_group_levels']}"))
        if "user_name" in p and p["user_name"] != deployer and not r["allow_individual_users"]:
            f.append(("APP-03", f"user '{p['user_name']}' is granted {p['level']}; grant a group instead"))

    if target in rules["APP-04"]["targets"]:
        managers = [p.get("user_name") or p.get("group_name") or p.get("service_principal_name")
                    for p in app.get("permissions", []) if p["level"] == "CAN_MANAGE"]
        others = [m for m in managers if m != cicd_sp]
        if others:
            f.append(("APP-04", f"only the CI/CD service principal may manage a {target} app, but CAN_MANAGE "
                                   f"would go to {others}. {target} is deployed by the pipeline, not by a person "
                                   f"(whoever deploys is granted CAN_MANAGE automatically)."))

    allowed = rules["APP-05"]["allowed"]
    for res in app.get("resources", []):
        rtype = next((k for k in res if k not in ("name", "description")), None)
        perm = (res.get(rtype) or {}).get("permission")
        if rtype not in allowed:
            f.append(("APP-05", f"resource '{res.get('name')}' has unapproved type '{rtype}'"))
        elif perm not in allowed[rtype]:
            f.append(("APP-05", f"resource '{res.get('name')}' asks for {perm} on {rtype}; allowed: {allowed[rtype]}"))

    ok_scopes = set(rules["APP-06"]["allowed_user_api_scopes"])
    bad = sorted(set(app.get("user_api_scopes") or []) - ok_scopes)
    if bad:
        f.append(("APP-06", f"user_api_scopes {bad} are not approved; allowed: {sorted(ok_scopes)}"))

    size = app.get("compute_size", "MEDIUM")
    if size not in rules["APP-07"]["allowed_compute_sizes"]:
        f.append(("APP-07", f"compute_size {size} needs an IT exception"))

    src = local_source_dir(app)
    r = rules["APP-08"]
    pats = [re.compile(p) for p in r["forbidden_patterns"]]
    for path in sorted(src.rglob("*")):
        if path.is_file() and path.suffix in {".py", ".yaml", ".yml", ".toml", ".json", ".txt", ".env", ""}:
            for n, line in enumerate(path.read_text(errors="ignore").splitlines(), 1):
                if any(p.search(line) for p in pats):
                    f.append(("APP-08", f"{_rel(path, src)}:{n}: looks like a hard-coded credential or host"))
    app_yaml = src / "app.yaml"
    if app_yaml.exists():
        for env in (yaml.safe_load(app_yaml.read_text()) or {}).get("env", []):
            if re.match(r["id_like_env_value"], str(env.get("value", ""))):
                f.append(("APP-08", f"{_rel(app_yaml, src)}: env {env['name']} hard-codes an ID; declare a "
                                       f"resource in resources/*.app.yml and use valueFrom"))

    req = src / "requirements.txt"
    if req.exists():
        for n, line in enumerate(req.read_text().splitlines(), 1):
            line = line.split("#")[0].strip()
            if line and not line.startswith("-") and not re.search(r"(==|~=|>=)", line):
                f.append(("APP-09", f"{_rel(req, src)}:{n}: '{line}' has no version pin"))
    return f


def report(bundle: dict, target: str) -> int:
    """Print the policy report for one resolved bundle; return 1 if any rule fails, else 0."""
    rules = load_policy()

    deployer = bundle["workspace"]["current_user"]["userName"]
    cicd_sp = bundle.get("variables", {}).get("cicd_service_principal", {}).get("value", "")
    apps = bundle.get("resources", {}).get("apps", {})

    findings = [(k, rid, msg) for k, app in apps.items()
                for rid, msg in check_app(k, app, target, deployer, cicd_sp, rules)]

    print(f"IT app policy · target={target} · deployer={deployer} · apps={len(apps)}")
    for rid, rule in rules.items():
        hits = [(k, m) for k, r, m in findings if r == rid]
        print(f"  {'FAIL' if hits else 'PASS'}  {rid}  {rule['title']}")
        for k, m in hits:
            print(f"          - [{k}] {m}")
    if findings:
        print(f"\n{len(findings)} policy finding(s). Fix them, or ask IT for an exception.")
        return 1
    print("\nAll policy checks passed.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True)
    ap.add_argument("bundle_json", nargs="?", help="file from `bundle validate -o json` (default: stdin)")
    args = ap.parse_args()
    raw = Path(args.bundle_json).read_text() if args.bundle_json else sys.stdin.read()
    return report(json.loads(raw), args.target)


if __name__ == "__main__":
    sys.exit(main())
