"""Build the DuckDB warehouse from cleaned Parquet, run reconciliation and business queries,
and export compact artifacts used by the Streamlit app and Power BI.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import duckdb
import holidays
import pandas as pd

from citypulse.config import Paths, get_paths
from citypulse.utils.common import get_logger, read_json, utc_now_iso, write_json_atomic

log = get_logger(__name__)

SQL_DIR = Path(__file__).resolve().parents[3] / "sql"
class ReconciliationError(RuntimeError):
    """Raised when the warehouse does not reconcile; no artifacts are exported."""


BUILD_FILES = ["01_dimensions.sql", "02_facts.sql", "03_aggregates.sql", "04_reconciliation.sql"]

EXPORT_TABLES = [
    "dim_date",
    "dim_time",
    "agg_hourly_zone_trips",
    "agg_daily_zone_trips",
    "agg_zone_pair_flows",
    "agg_daily_kpis",
    "agg_monthly_kpis",
    "agg_zone_dow_hour_profile",
]


def render_sql(text: str, params: dict[str, str]) -> str:
    for k, v in params.items():
        text = text.replace("{{" + k + "}}", v)
    leftover = re.search(r"\{\{\w+\}\}", text)
    if leftover:
        raise ValueError(f"Unresolved placeholder in SQL: {leftover.group(0)}")
    return text


def _holiday_frame(start: date, end: date) -> pd.DataFrame:
    us = holidays.country_holidays("US", years=range(start.year, end.year + 1), categories=("public",))
    rows = [(d, name) for d, name in sorted(us.items()) if start <= d <= end]
    return pd.DataFrame(rows, columns=["date", "holiday_name"]).astype({"date": "datetime64[ns]"})


def connect(paths: Paths, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    paths.warehouse_db.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(paths.warehouse_db), read_only=read_only)


def build_warehouse(paths: Paths | None = None, months: list[str] | None = None) -> dict:
    paths = paths or get_paths()
    dq = read_json(paths.metadata_dir / "data_quality.json", default={"months": {}})
    months = sorted(months or dq["months"].keys())
    if not months:
        raise RuntimeError("No processed months. Run scripts/prepare_data.py first.")
    start = date.fromisoformat(months[0] + "-01")
    last = pd.Timestamp(months[-1] + "-01") + pd.offsets.MonthEnd(0)
    end = last.date()

    glob = (paths.processed_dir / "trips" / "month=*" / "trips.parquet").as_posix()
    params = {
        "processed_glob": glob,
        "dim_zone_parquet": (paths.artifacts_dir / "dim_zone.parquet").as_posix(),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    }
    con = connect(paths)
    con.execute("SET memory_limit = '6GB'")
    hol = _holiday_frame(start, end)
    con.register("holidays_df", hol)
    con.execute("CREATE OR REPLACE TABLE holidays AS SELECT CAST(date AS DATE) AS date, holiday_name FROM holidays_df")
    for fname in BUILD_FILES:
        log.info("Running %s", fname)
        con.execute(render_sql((SQL_DIR / fname).read_text(encoding="utf-8"), params))

    checks = con.execute("SELECT check_name, expected, actual, passed FROM reconciliation_checks").df()
    failed = checks[~checks["passed"]]
    if not failed.empty:
        # Gate: never publish artifacts that do not reconcile to the trip level; the previous artifacts stay.
        log.error("Reconciliation failures:\n%s", failed.to_string())
        con.close()
        raise ReconciliationError(f"{len(failed)} reconciliation check(s) failed: "
                                  + ", ".join(failed["check_name"]) + ". Artifacts were not updated.")

    # Export artifacts for the app / Power BI.
    for t in EXPORT_TABLES:
        out = paths.artifacts_dir / f"{t}.parquet"
        con.execute(f"COPY (SELECT * FROM {t}) TO '{out.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")

    # Business queries -> reports/sql_results/*.csv
    results_dir = paths.root / "reports" / "sql_results"
    results_dir.mkdir(parents=True, exist_ok=True)
    query_outputs = {}
    for q in sorted((SQL_DIR / "analysis").glob("q*.sql")):
        df = con.execute(q.read_text(encoding="utf-8")).df()
        df.to_csv(results_dir / f"{q.stem}.csv", index=False)
        query_outputs[q.stem] = len(df)

    totals = con.execute("""
        SELECT (SELECT count(*) FROM fact_trips_all) AS source_rows,
               (SELECT count(*) FROM fact_trips) AS eligible_trips,
               (SELECT count(DISTINCT pu_location_id) FROM fact_trips) AS pickup_zones,
               (SELECT count(DISTINCT do_location_id) FROM fact_trips) AS dropoff_zones,
               (SELECT min(pickup_date) FROM fact_trips) AS first_date,
               (SELECT max(pickup_date) FROM fact_trips) AS last_date
    """).df().iloc[0].to_dict()
    con.close()

    summary = {
        "built_at": utc_now_iso(),
        "months": months,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "totals": {k: (v.isoformat() if hasattr(v, "isoformat") else int(v)) for k, v in totals.items()},
        "reconciliation": checks.astype({"expected": "int64", "actual": "int64"}).to_dict(orient="records"),
        "reconciliation_passed": bool(failed.empty),
        "analysis_queries": query_outputs,
    }
    write_json_atomic(paths.metadata_dir / "warehouse_summary.json", summary)
    return summary
