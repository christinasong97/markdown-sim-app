"""Resolve the bundle's YAML for one target, without the Databricks CLI.

Used by the "Check IT policy" job, which runs inside the workspace where there is no CLI. Produces the
same shape the checker reads from `databricks bundle validate -o json` (only the parts it needs):
includes, target overrides, variables, target-level permissions, and the CAN_MANAGE grant the CLI
gives the deploying identity.
"""
from __future__ import annotations

import copy
import os
import re
from pathlib import Path

import yaml

VAR = re.compile(r"\$\{([a-zA-Z0-9_.]+)\}")


def _merge(a: dict, b: dict) -> dict:
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def _sub(obj, values: dict):
    if isinstance(obj, str):
        for _ in range(5):
            new = VAR.sub(lambda m: str(values.get(m.group(1), m.group(0))), obj)
            if new == obj:
                break
            obj = new
        return obj
    if isinstance(obj, list):
        return [_sub(x, values) for x in obj]
    if isinstance(obj, dict):
        return {k: _sub(v, values) for k, v in obj.items()}
    return obj


def resolve(root: Path, target: str, deployer: str) -> dict:
    root = Path(root)
    cfg = yaml.safe_load((root / "databricks.yml").read_text()) or {}
    resources, app_dirs = copy.deepcopy(cfg.get("resources") or {}), {}
    targets, variables = copy.deepcopy(cfg.get("targets") or {}), copy.deepcopy(cfg.get("variables") or {})
    for k in (resources.get("apps") or {}):
        app_dirs[k] = root
    for pattern in cfg.get("include") or []:
        for f in sorted(root.glob(pattern)):
            part = yaml.safe_load(f.read_text()) or {}
            for k in ((part.get("resources") or {}).get("apps") or {}):
                app_dirs[k] = f.parent
            resources = _merge(resources, part.get("resources") or {})
            targets = _merge(targets, part.get("targets") or {})
            variables = _merge(variables, part.get("variables") or {})

    t = targets.get(target) or {}
    values = {}
    for name, spec in variables.items():
        spec = spec if isinstance(spec, dict) else {"default": spec}
        if "default" in spec:
            values[name] = spec["default"]
        elif "lookup" in spec:
            values[name] = f"<lookup {spec['lookup']}>"
    for name, v in (t.get("variables") or {}).items():
        values[name] = v["default"] if isinstance(v, dict) and "default" in v else v
    for name in list(variables):
        env = os.environ.get(f"BUNDLE_VAR_{name}")
        if env:
            values[name] = env
    ctx = {f"var.{k}": v for k, v in values.items()}
    ctx.update({"bundle.name": (cfg.get("bundle") or {}).get("name", ""), "bundle.target": target,
                "workspace.current_user.userName": deployer,
                "workspace.current_user.short_name": deployer.split("@")[0]})

    resources = _merge(resources, t.get("resources") or {})
    shared_perms = list(cfg.get("permissions") or []) + list(t.get("permissions") or [])
    apps = {}
    for key, app in (resources.get("apps") or {}).items():
        app = _sub(copy.deepcopy(app), ctx)
        own = list(app.get("permissions") or [])
        perms = own + [p for p in _sub(shared_perms, ctx) if p not in own]
        principal_key = "user_name" if "@" in deployer else "service_principal_name"
        if not any(p.get(principal_key) == deployer and p.get("level") == "CAN_MANAGE" for p in perms):
            perms.append({"level": "CAN_MANAGE", principal_key: deployer})   # the CLI grants the deployer CAN_MANAGE
        app["permissions"] = perms
        src = app.get("source_code_path")
        if src:
            app["source_code_path"] = str((app_dirs.get(key, root) / src).resolve())
        apps[key] = app

    return {"workspace": {"current_user": {"userName": deployer}},
            "variables": {k: {"value": v} for k, v in values.items()},
            "resources": {"apps": apps}}
