"""Incremental cleaning of all downloaded months.

A month is (re)processed only when its raw checksum or the cleaning rules version
changed since the last successful run, so the command is cheap and safe to re-run.
State lives in <processed_dir>/_state.json; per-month quality counts are written to
artifacts/metadata/data_quality.json for reporting.
"""
from __future__ import annotations

from pathlib import Path

import duckdb

from citypulse.cleaning.clean import clean_month
from citypulse.config import Paths, get_paths, load_config
from citypulse.ingestion.sources import Manifest, ingested_months
from citypulse.ingestion.zones import load_zone_lookup
from citypulse.utils.common import get_logger, read_json, utc_now_iso, write_json_atomic

log = get_logger(__name__)


def processed_path(paths: Paths, month: str) -> Path:
    return paths.processed_dir / "trips" / f"month={month}" / "trips.parquet"


def prepare(paths: Paths | None = None, months: list[str] | None = None, force: bool = False) -> dict:
    paths = paths or get_paths()
    rules_version = load_config()["cleaning"]["rules_version"]
    manifest = Manifest(paths.manifest_file)
    available = ingested_months(manifest)
    months = [m for m in (months or available) if m in available]
    if not months:
        raise RuntimeError("No downloaded months found. Run scripts/download_data.py first.")

    zones = load_zone_lookup(paths.reference_dir / "taxi_zone_lookup.csv")
    valid_ids = sorted(zones["zone_id"].tolist())

    state_file = paths.processed_dir / "_state.json"
    state = read_json(state_file, default={})
    dq_file = paths.metadata_dir / "data_quality.json"
    dq = read_json(dq_file, default={"months": {}})

    con = duckdb.connect()
    con.execute("SET memory_limit = '6GB'")
    processed, skipped = [], []
    for month in months:
        entry = manifest.get(f"trips:{month}")
        out = processed_path(paths, month)
        prev = state.get(month, {})
        if (not force and out.exists() and prev.get("raw_sha256") == entry["sha256"]
                and prev.get("rules_version") == rules_version):
            skipped.append(month)
            continue
        log.info("Cleaning %s", month)
        res = clean_month(paths.raw_dir / entry["file_name"], month, out, valid_ids, con=con)
        state[month] = {"raw_sha256": entry["sha256"], "rules_version": rules_version,
                        "processed_at": utc_now_iso(), "source_rows": res.source_rows,
                        "eligible_rows": res.eligible_rows}
        dq["months"][month] = {"source_rows": res.source_rows, "eligible_rows": res.eligible_rows,
                               "excluded_rows": res.source_rows - res.eligible_rows,
                               "flags": res.flag_counts, "rules_version": rules_version}
        write_json_atomic(state_file, state)
        write_json_atomic(dq_file, dq)
        processed.append(month)
        log.info("%s: %s source rows, %s eligible", month, f"{res.source_rows:,}", f"{res.eligible_rows:,}")
    con.close()
    # drop quality entries for months no longer in scope
    dq["months"] = {m: v for m, v in dq["months"].items() if m in months}
    dq["updated_at"] = utc_now_iso()
    write_json_atomic(dq_file, dq)
    return {"processed": processed, "skipped": skipped, "months": months}
