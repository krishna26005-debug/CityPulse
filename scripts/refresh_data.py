"""Monthly data refresh.

Re-checks every source file (re-downloading any that changed upstream), looks for newly
published months, cleans only new/changed months, rebuilds the warehouse and artifacts,
and records the outcome in artifacts/metadata/refresh_status.json.

Usage:
    python scripts/refresh_data.py                 # check + rebuild
    python scripts/refresh_data.py --no-new        # only re-verify configured months
    python scripts/refresh_data.py --retrain       # also retrain forecasts
    python scripts/refresh_data.py --check-only    # report, do not rebuild

Exit code is non-zero on failure so a scheduler (Task Scheduler / cron / CI) can alert.
"""
import argparse
import json

import _bootstrap  # noqa: F401
from citypulse.ingestion.refresh import freshness, refresh


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-new", action="store_true", help="do not add newly published months")
    ap.add_argument("--retrain", action="store_true")
    ap.add_argument("--check-only", action="store_true")
    a = ap.parse_args()
    status = refresh(include_new=not a.no_new, rebuild=not a.check_only, retrain=a.retrain)
    print(json.dumps({k: status.get(k) for k in (
        "last_attempt_status", "latest_month", "months_available", "new_months_found", "changed_files",
        "failed_files", "months_reprocessed", "reconciliation_passed", "last_successful_refresh_at")}, indent=2))
    print(freshness(status)["message"])
    if status["last_attempt_status"] != "success":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
