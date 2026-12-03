"""Monthly refresh: re-check sources, fetch new/changed months, rebuild outputs, record status.

TLC publishes monthly files with a lag of roughly two months, so this is a batch refresh,
not real-time data. The refresh status file records the latest ingested month and the time
of the last successful refresh; the app derives a staleness warning from it.
"""
from __future__ import annotations

import traceback
from datetime import date

from citypulse.config import Paths, configured_months, get_paths, load_config
from citypulse.ingestion.sources import HttpClient, Manifest, RequestsClient, acquire, discover_new_months, ingested_months
from citypulse.utils.common import get_logger, read_json, utc_now_iso, write_json_atomic

log = get_logger(__name__)


def months_behind(latest_month: str, today: date) -> int:
    y, m = map(int, latest_month.split("-"))
    return (today.year - y) * 12 + (today.month - m)


def freshness(status: dict | None, today: date | None = None) -> dict:
    """Describe data freshness for display. Pure function (easy to test)."""
    today = today or date.today()
    limit = load_config()["freshness"]["stale_after_months"]
    if not status or not status.get("latest_month"):
        return {"state": "unknown", "message": "No refresh has been recorded yet.", "months_behind": None}
    behind = months_behind(status["latest_month"], today)
    if behind > limit:
        return {"state": "stale", "months_behind": behind,
                "message": f"Newest month is {status['latest_month']} ({behind} months ago). "
                           f"TLC usually publishes with a ~2 month lag, so a newer file may be available."}
    return {"state": "current", "months_behind": behind,
            "message": f"Newest published month ingested: {status['latest_month']}."}


def refresh(
    paths: Paths | None = None,
    client: HttpClient | None = None,
    include_new: bool = True,
    rebuild: bool = True,
    retrain: bool = False,
) -> dict:
    paths = paths or get_paths()
    client = client or RequestsClient()
    status_file = paths.refresh_status_file
    previous = read_json(status_file, default={})
    status = {
        **previous,
        "last_attempt_at": utc_now_iso(),
        "last_attempt_status": "running",
    }
    try:
        manifest = Manifest(paths.manifest_file)
        known = sorted(set(configured_months()) | set(ingested_months(manifest)))
        new = discover_new_months(known[-1], client=client) if include_new else []
        if include_new:
            from citypulse.config import next_month

            # Record the first month that was probed and not (yet) published, for an auditable history.
            status["last_probe"] = {"month_not_yet_published": next_month(new[-1] if new else known[-1]),
                                    "checked_at": utc_now_iso()}
        if new:
            log.info("Newly published months found: %s", new)
        else:
            log.info("No newly published month after %s", known[-1])
        manifest = acquire(known + new, paths=paths, client=client)
        entries = manifest.entries()
        changed = [k for k, e in entries.items() if e.get("status") == "downloaded" and e.get("source_changed")]
        failures = {k: e.get("last_error") for k, e in entries.items()
                    if e.get("kind") == "trips" and e.get("status") in {"download_failed", "check_failed"}}
        months = ingested_months(manifest)
        status.update({
            "latest_month": months[-1] if months else None,
            "months_available": len(months),
            "new_months_found": new,
            "changed_files": changed,
            "failed_files": failures,
        })
        if rebuild:
            from citypulse.analytics.warehouse import build_warehouse
            from citypulse.cleaning.pipeline import prepare

            prep = prepare(paths)
            status["months_reprocessed"] = prep["processed"]
            summary = build_warehouse(paths)
            status["reconciliation_passed"] = summary["reconciliation_passed"]
            if retrain:
                from citypulse.forecasting.train import run as train

                train(paths)
                status["forecast_retrained_at"] = utc_now_iso()
        ok = not failures and status.get("reconciliation_passed", True)
        status["last_attempt_status"] = "success" if ok else "partial"
        if ok:
            status["last_successful_refresh_at"] = utc_now_iso()
        status.pop("last_error", None)
    except Exception as exc:  # record and re-raise so schedulers see the failure
        status["last_attempt_status"] = "failed"
        status["last_error"] = f"{type(exc).__name__}: {exc}"
        log.error("Refresh failed: %s\n%s", exc, traceback.format_exc())
        write_json_atomic(status_file, status)
        raise
    write_json_atomic(status_file, status)
    return status
