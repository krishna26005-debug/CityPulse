"""Clean one raw TLC month into an analysis-ready Parquet file with quality flags.

Design principles
-----------------
* Rows are never silently dropped: every source row is kept in the processed file with
  boolean flags and an `is_eligible` column. Analytics use `is_eligible = TRUE`.
  This makes reconciliation (source rows = eligible + excluded) trivial.
* Column names are normalised and missing columns are filled with NULL, so schema
  differences between months (e.g. `Airport_fee` vs `airport_fee`, the 2025
  `cbd_congestion_fee`) do not break the pipeline.
* Timestamps in TLC files are naive NYC local wall-clock times. They are kept as-is
  for calendar attributes (hour of day, weekday). Durations are computed after
  localising to America/New_York so trips spanning a DST change are measured correctly.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb

from citypulse.config import load_config
from citypulse.utils.common import get_logger

log = get_logger(__name__)

# canonical name -> (accepted lower-case source names, DuckDB type)
CANONICAL_COLUMNS: dict[str, tuple[tuple[str, ...], str]] = {
    "vendor_id": (("vendorid", "vendor_id"), "INTEGER"),
    "pickup_ts": (("tpep_pickup_datetime", "pickup_datetime"), "TIMESTAMP"),
    "dropoff_ts": (("tpep_dropoff_datetime", "dropoff_datetime"), "TIMESTAMP"),
    "passenger_count": (("passenger_count",), "DOUBLE"),
    "trip_distance": (("trip_distance",), "DOUBLE"),
    "ratecode_id": (("ratecodeid", "ratecode_id"), "DOUBLE"),
    "store_and_fwd_flag": (("store_and_fwd_flag",), "VARCHAR"),
    "pu_location_id": (("pulocationid", "pu_location_id"), "INTEGER"),
    "do_location_id": (("dolocationid", "do_location_id"), "INTEGER"),
    "payment_type": (("payment_type",), "INTEGER"),
    "fare_amount": (("fare_amount",), "DOUBLE"),
    "extra": (("extra",), "DOUBLE"),
    "mta_tax": (("mta_tax",), "DOUBLE"),
    "tip_amount": (("tip_amount",), "DOUBLE"),
    "tolls_amount": (("tolls_amount",), "DOUBLE"),
    "improvement_surcharge": (("improvement_surcharge",), "DOUBLE"),
    "total_amount": (("total_amount",), "DOUBLE"),
    "congestion_surcharge": (("congestion_surcharge",), "DOUBLE"),
    "airport_fee": (("airport_fee",), "DOUBLE"),
    "cbd_congestion_fee": (("cbd_congestion_fee",), "DOUBLE"),
}

# Columns compared when looking for exact duplicate rows.
DUPLICATE_KEY = [c for c in CANONICAL_COLUMNS]

EXCLUSION_FLAGS = [
    "flag_outside_month",
    "flag_missing_timestamp",
    "flag_invalid_zone",
    "flag_nonpositive_duration",
    "flag_duration_too_short",
    "flag_duration_too_long",
    "flag_invalid_distance",
    "flag_nonpositive_fare",
    "flag_fare_outlier",
    "flag_exact_duplicate",
]
INFO_FLAGS = ["flag_unknown_zone", "flag_missing_passenger_count", "flag_dst_window"]


@dataclass
class CleanResult:
    month: str
    source_rows: int
    eligible_rows: int
    flag_counts: dict[str, int]
    output_path: Path


def build_select(available: list[str]) -> str:
    """SQL select list mapping whatever columns exist to canonical names."""
    lower = {c.lower(): c for c in available}
    parts = []
    for canon, (aliases, dtype) in CANONICAL_COLUMNS.items():
        src = next((lower[a] for a in aliases if a in lower), None)
        if src is None:
            parts.append(f"CAST(NULL AS {dtype}) AS {canon}")
        else:
            parts.append(f'TRY_CAST("{src}" AS {dtype}) AS {canon}')
    return ",\n    ".join(parts)


def missing_columns(available: list[str]) -> list[str]:
    lower = {c.lower() for c in available}
    return [c for c, (aliases, _) in CANONICAL_COLUMNS.items() if not any(a in lower for a in aliases)]


def clean_sql(raw_path: str, month: str, valid_zone_ids: list[int], cfg: dict) -> str:
    """Return the full cleaning query for one month (used by tests too)."""
    return f"""
WITH src AS (
  SELECT {{select_list}}, file_row_number AS source_row_number
  FROM read_parquet('{raw_path}', file_row_number = true)
),
typed AS (
  SELECT *,
    -- Duration measured on real elapsed time (DST-aware): naive NYC local -> timestamptz.
    (epoch(timezone('America/New_York', dropoff_ts)) - epoch(timezone('America/New_York', pickup_ts))) / 60.0
        AS duration_min,
    count(*) OVER (PARTITION BY {", ".join(DUPLICATE_KEY)}) AS dup_group_size,
    row_number() OVER (PARTITION BY {", ".join(DUPLICATE_KEY)} ORDER BY source_row_number) AS dup_rank
  FROM src
)
SELECT
  '{month}' AS source_month,
  source_row_number,
  'tlc-yellow-{month}-' || source_row_number AS trip_key,
  * EXCLUDE (source_row_number, dup_group_size, dup_rank),
  CAST(pickup_ts AS DATE) AS pickup_date,
  hour(pickup_ts) AS pickup_hour,
  (pickup_ts IS NULL OR dropoff_ts IS NULL) AS flag_missing_timestamp,
  (pickup_ts IS NOT NULL AND strftime(pickup_ts, '%Y-%m') <> '{month}') AS flag_outside_month,
  (pu_location_id IS NULL OR do_location_id IS NULL
     OR pu_location_id NOT IN ({",".join(map(str, valid_zone_ids))})
     OR do_location_id NOT IN ({",".join(map(str, valid_zone_ids))})) AS flag_invalid_zone,
  (pu_location_id IN (264, 265) OR do_location_id IN (264, 265)) AS flag_unknown_zone,
  (duration_min IS NOT NULL AND duration_min <= 0) AS flag_nonpositive_duration,
  (duration_min > 0 AND duration_min < {cfg['min_duration_minutes']}) AS flag_duration_too_short,
  (duration_min > {cfg['max_duration_minutes']}) AS flag_duration_too_long,
  (trip_distance IS NULL OR trip_distance <= 0 OR trip_distance > {cfg['max_distance_miles']}) AS flag_invalid_distance,
  (fare_amount IS NULL OR fare_amount <= 0 OR total_amount IS NULL OR total_amount <= 0) AS flag_nonpositive_fare,
  (fare_amount > {cfg['max_fare_amount']}) AS flag_fare_outlier,
  (dup_group_size > 1 AND dup_rank > 1) AS flag_exact_duplicate,
  (passenger_count IS NULL) AS flag_missing_passenger_count,
  -- Trip touches a calendar day on which NYC changes clocks (2nd Sun Mar / 1st Sun Nov).
  (CAST(pickup_ts AS DATE) IN (SELECT d FROM dst_days) OR CAST(dropoff_ts AS DATE) IN (SELECT d FROM dst_days))
     AS flag_dst_window
FROM typed
"""


def _first_sunday_on_or_after(d: date) -> date:
    return d + timedelta(days=(6 - d.weekday()) % 7)


def us_dst_change_days(year: int) -> tuple[date, date]:
    """(start, end) of US daylight saving time: 2nd Sunday of March, 1st Sunday of November."""
    return _first_sunday_on_or_after(date(year, 3, 8)), _first_sunday_on_or_after(date(year, 11, 1))


def _dst_days_sql(years: range) -> str:
    rows = [f"(DATE '{d.isoformat()}')" for y in years for d in us_dst_change_days(y)]
    return "SELECT x AS d FROM (VALUES " + ", ".join(rows) + ") t(x)"


def clean_month(
    raw_path: Path,
    month: str,
    output_path: Path,
    valid_zone_ids: list[int],
    con: duckdb.DuckDBPyConnection | None = None,
) -> CleanResult:
    cfg = load_config()["cleaning"]
    own = con is None
    con = con or duckdb.connect()
    try:
        raw = Path(raw_path).as_posix()
        cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{raw}')").fetchall()]
        gaps = missing_columns(cols)
        if gaps:
            log.info("%s: columns absent in source, filled with NULL: %s", month, gaps)
        con.execute("SET TimeZone = 'UTC'")
        con.execute(f"CREATE OR REPLACE TEMP TABLE dst_days AS {_dst_days_sql(range(2000, 2031))}")
        sql = clean_sql(raw, month, valid_zone_ids, cfg).replace("{select_list}", build_select(cols))
        flags_sql = " OR ".join(EXCLUSION_FLAGS)
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = output_path.with_suffix(".parquet.tmp")
        con.execute(
            f"COPY (SELECT *, NOT ({flags_sql}) AS is_eligible FROM ({sql}) ORDER BY pickup_ts) "
            f"TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)"
        )
        tmp.replace(output_path)
        out = output_path.as_posix()
        all_flags = EXCLUSION_FLAGS + INFO_FLAGS
        agg = ", ".join(f"sum(CAST({f} AS INTEGER))" for f in all_flags)
        row = con.execute(
            f"SELECT count(*), sum(CAST(is_eligible AS INTEGER)), {agg} FROM read_parquet('{out}')"
        ).fetchone()
        counts = {f: int(v or 0) for f, v in zip(all_flags, row[2:])}
        return CleanResult(month, int(row[0]), int(row[1] or 0), counts, output_path)
    finally:
        if own:
            con.close()
