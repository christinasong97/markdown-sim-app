"""Entry point for the "Check IT policy" job: run IT's app policy from inside the Databricks workspace.

The job is deployed with your dev target and reads the files in your Git folder (whatever branch it is on).
It checks the app as the pipeline would deploy it to staging and prod, so a green run here means the
same checks will pass in CI. The job fails (red) if any rule fails.
"""
import argparse
import os
import sys
from pathlib import Path

try:
    HERE = Path(__file__).resolve()
except NameError:  # some job runners exec the file without __file__
    HERE = Path(sys.argv[0]).resolve()
ROOT = HERE.parents[1]
os.environ.setdefault("BUNDLE_ROOT", str(ROOT))
sys.path.insert(0, str(HERE.parent))

from check_app_policy import report  # noqa: E402
from resolve_bundle import resolve  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", default="staging,prod", help="comma-separated bundle targets to check")
    ap.add_argument("--cicd-sp", default="", help="CI/CD service principal application ID (deployer for staging/prod)")
    args = ap.parse_args()

    failed = 0
    for target in [t.strip() for t in args.targets.split(",") if t.strip()]:
        probe = resolve(ROOT, target, deployer="probe@local")
        sp = args.cicd_sp or probe["variables"].get("cicd_service_principal", {}).get("value", "")
        # staging and prod are deployed by the pipeline's service principal, so check them as CI would
        bundle = resolve(ROOT, target, deployer=sp)
        print()
        failed += report(bundle, target)
    print()
    if failed:
        raise Exception(f"IT app policy: {failed} target(s) have findings. See the report above for the fix.")
    print("IT app policy: all targets pass. Safe to merge.")


if __name__ == "__main__":
    main()
