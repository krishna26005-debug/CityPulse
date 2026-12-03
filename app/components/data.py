"""Cached data access for the app. Reads only prepared artifacts (never raw data, never trains)."""
from __future__ import annotations

import json
import time
from contextlib import contextmanager
from datetime import date

import duckdb
import pandas as pd
import streamlit as st

from citypulse.config import get_paths
from citypulse.ingestion.refresh import freshness
from citypulse.utils.common import read_json

PATHS = get_paths()
A = PATHS.artifacts_dir

REQUIRED_ARTIFACTS = [
    "dim_zone.parquet", "dim_date.parquet", "agg_monthly_kpis.parquet", "agg_daily_kpis.parquet",
    "agg_daily_zone_trips.parquet", "agg_hourly_zone_trips.parquet", "agg_zone_pair_flows.parquet",
]


def missing_artifacts() -> list[str]:
    return [f for f in REQUIRED_ARTIFACTS if not (A / f).exists()]


def _p(name: str) -> str:
    return (A / name).as_posix()


def q(sql: str, params: list | None = None) -> pd.DataFrame:
    con = duckdb.connect()
    try:
        return con.execute(sql, params or []).df()
    finally:
        con.close()


@st.cache_data(show_spinner=False)
def zones() -> pd.DataFrame:
    return pd.read_parquet(A / "dim_zone.parquet")


@st.cache_data(show_spinner=False)
def monthly() -> pd.DataFrame:
    df = pd.read_parquet(A / "agg_monthly_kpis.parquet").sort_values("month_start")
    df["month_start"] = pd.to_datetime(df["month_start"])
    df["ym"] = df["month_start"].dt.strftime("%Y-%m")
    return df


@st.cache_data(show_spinner=False)
def daily() -> pd.DataFrame:
    df = pd.read_parquet(A / "agg_daily_kpis.parquet").sort_values("pickup_date")
    df["pickup_date"] = pd.to_datetime(df["pickup_date"])
    return df


def months_list() -> list[str]:
    return monthly()["ym"].tolist()


def period_bounds(period: tuple[str, str]) -> tuple[date, date]:
    start = pd.Timestamp(period[0] + "-01").date()
    end = (pd.Timestamp(period[1] + "-01") + pd.offsets.MonthEnd(0)).date()
    return start, end


@st.cache_data(show_spinner=False)
def period_kpis(period: tuple[str, str]) -> dict:
    start, end = period_bounds(period)
    d = q(f"""SELECT sum(trips) trips, sum(fare_sum) fare, sum(total_amount_sum) total,
                     sum(distance_sum) dist, sum(duration_min_sum) dur, count(*) n_days
              FROM read_parquet('{_p("agg_daily_kpis.parquet")}') WHERE pickup_date BETWEEN ? AND ?""",
          [start, end]).iloc[0]
    m = monthly()
    sel = m[(m["ym"] >= period[0]) & (m["ym"] <= period[1])]
    # previous period of equal length (in months), if available
    n = len(sel)
    prev = m[m["ym"] < period[0]].tail(n)
    prev_trips = int(prev["trips"].sum()) if len(prev) == n and n > 0 else None
    trips = int(d["trips"] or 0)
    return {
        "trips": trips,
        "fare_sum": float(d["fare"] or 0),
        "avg_fare": float(d["fare"] / d["trips"]) if trips else float("nan"),
        "avg_total": float(d["total"] / d["trips"]) if trips else float("nan"),
        "avg_distance": float(d["dist"] / d["trips"]) if trips else float("nan"),
        "avg_duration": float(d["dur"] / d["trips"]) if trips else float("nan"),
        "days": int(d["n_days"] or 0),
        "trips_per_day": trips / d["n_days"] if d["n_days"] else float("nan"),
        "prev_trips": prev_trips,
        "prev_label": f"{prev['ym'].iloc[0]} to {prev['ym'].iloc[-1]}" if prev_trips else None,
        # monthly medians cannot be combined into a period median; show the range instead
        "median_duration_range": (float(sel["median_duration_min"].min()), float(sel["median_duration_min"].max())) if n else None,
    }


@st.cache_data(show_spinner=False)
def zone_activity(period: tuple[str, str]) -> pd.DataFrame:
    start, end = period_bounds(period)
    df = q(f"""SELECT zone_id, sum(pickups) pickups, sum(dropoffs) dropoffs, sum(pickup_fare_sum) fare_sum
               FROM read_parquet('{_p("agg_daily_zone_trips.parquet")}')
               WHERE pickup_date BETWEEN ? AND ? GROUP BY 1""", [start, end])
    z = zones()
    df = z.merge(df, on="zone_id", how="left").fillna({"pickups": 0, "dropoffs": 0, "fare_sum": 0})
    df["net_inflow"] = df["dropoffs"] - df["pickups"]
    return df


@st.cache_data(show_spinner=False)
def zone_pairs(period: tuple[str, str], limit: int = 25, borough: str | None = None) -> pd.DataFrame:
    start, end = period_bounds(period)
    where = ""
    params = [start, end]
    if borough:
        where = "AND (pz.borough = ? OR dz.borough = ?)"
        params += [borough, borough]
    return q(f"""
        WITH p AS (
          SELECT pu_location_id, do_location_id, sum(trips) trips, sum(fare_sum) fare_sum,
                 sum(distance_sum) dist, sum(duration_min_sum) dur
          FROM read_parquet('{_p("agg_zone_pair_flows.parquet")}')
          WHERE month_start BETWEEN ? AND ? GROUP BY ALL)
        SELECT pz.zone_label AS pickup_zone, dz.zone_label AS dropoff_zone, p.trips,
               p.fare_sum / p.trips AS avg_fare, p.dist / p.trips AS avg_distance, p.dur / p.trips AS avg_duration
        FROM p JOIN read_parquet('{_p("dim_zone.parquet")}') pz ON pz.zone_id = p.pu_location_id
               JOIN read_parquet('{_p("dim_zone.parquet")}') dz ON dz.zone_id = p.do_location_id
        WHERE TRUE {where}
        ORDER BY p.trips DESC LIMIT {int(limit)}""", params)


@st.cache_data(show_spinner=False)
def day_counts(period: tuple[str, str]) -> pd.Series:
    """Number of calendar days per ISO weekday (1=Mon) in the period."""
    start, end = period_bounds(period)
    df = q(f"""SELECT iso_dow, count(*) n FROM read_parquet('{_p("dim_date.parquet")}')
               WHERE date BETWEEN ? AND ? GROUP BY 1 ORDER BY 1""", [start, end])
    return df.set_index("iso_dow")["n"].reindex(range(1, 8), fill_value=0)


AIRPORT_ZONES = (1, 132, 138)  # Newark, JFK, LaGuardia


@st.cache_data(show_spinner=False)
def airport_summary(period: tuple[str, str]) -> dict:
    start, end = period_bounds(period)
    ids = ",".join(map(str, AIRPORT_ZONES))
    r = q(f"""SELECT sum(trips) total,
                     sum(trips) FILTER (WHERE pu_location_id IN ({ids}) OR do_location_id IN ({ids})) air,
                     sum(fare_sum) FILTER (WHERE pu_location_id IN ({ids}) OR do_location_id IN ({ids})) air_fare,
                     sum(fare_sum) FILTER (WHERE NOT (pu_location_id IN ({ids}) OR do_location_id IN ({ids}))) oth_fare
              FROM read_parquet('{_p("agg_zone_pair_flows.parquet")}') WHERE month_start BETWEEN ? AND ?""",
          [start, end]).iloc[0]
    return {"share": 100 * r["air"] / r["total"], "airport_fare": r["air_fare"] / r["air"],
            "other_fare": r["oth_fare"] / (r["total"] - r["air"])}


@st.cache_data(show_spinner=False)
def hourly_profile(period: tuple[str, str], zone_ids: tuple[int, ...] = ()) -> pd.DataFrame:
    """Average pickups per calendar day by weekday x hour (zero-trip days count in the denominator)."""
    start, end = period_bounds(period)
    zf = f"AND pu_location_id IN ({','.join(map(str, zone_ids))})" if zone_ids else ""
    return q(f"""
        WITH day_n AS (SELECT iso_dow, count(*) n FROM read_parquet('{_p("dim_date.parquet")}')
                      WHERE date BETWEEN ? AND ? GROUP BY 1),
        h AS (SELECT d.iso_dow, h.pickup_hour, sum(h.trips) trips, sum(h.fare_sum) fare,
                     sum(h.duration_min_sum) dur, sum(h.distance_sum) dist
              FROM read_parquet('{_p("agg_hourly_zone_trips.parquet")}') h
              JOIN read_parquet('{_p("dim_date.parquet")}') d USING (date_key)
              WHERE h.pickup_date BETWEEN ? AND ? {zf} GROUP BY ALL)
        SELECT h.*, h.trips / day_n.n AS avg_trips_per_day, day_n.n AS n_days
        FROM h JOIN day_n USING (iso_dow) ORDER BY iso_dow, pickup_hour""", [start, end, start, end])


@st.cache_data(show_spinner=False)
def zone_daily(zone_id: int) -> pd.DataFrame:
    df = q(f"""SELECT pickup_date, pickups, dropoffs FROM read_parquet('{_p("agg_daily_zone_trips.parquet")}')
               WHERE zone_id = ? ORDER BY 1""", [zone_id])
    df["pickup_date"] = pd.to_datetime(df["pickup_date"])
    return df


@st.cache_data(show_spinner=False)
def geojson() -> dict | None:
    f = A / "taxi_zones.geojson"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


# ---------------------------------------------------------------- forecasts
@st.cache_data(show_spinner=False)
def forecast_metrics() -> dict | None:
    return read_json(A / "forecast" / "forecast_metrics.json")


@st.cache_data(show_spinner=False)
def forecast_test() -> pd.DataFrame | None:
    f = A / "forecast" / "forecast_test.parquet"
    if not f.exists():
        return None
    df = pd.read_parquet(f)
    df["date"] = pd.to_datetime(df["date"])
    return df


@st.cache_data(show_spinner=False)
def forecast_next_day() -> pd.DataFrame | None:
    f = A / "forecast" / "forecast_next_day.parquet"
    if not f.exists():
        return None
    df = pd.read_parquet(f)
    df["date"] = pd.to_datetime(df["date"])
    return df


# ---------------------------------------------------------------- metadata
def refresh_status() -> dict:
    return read_json(PATHS.refresh_status_file, default={}) or {}


def warehouse_summary() -> dict:
    return read_json(PATHS.metadata_dir / "warehouse_summary.json", default={}) or {}


def data_quality() -> dict:
    return read_json(PATHS.metadata_dir / "data_quality.json", default={"months": {}})


def manifest() -> dict:
    return read_json(PATHS.manifest_file, default={"files": {}})


def freshness_info() -> dict:
    return freshness(refresh_status())


# ---------------------------------------------------------------- live events
@contextmanager
def event_store(retries: int = 8):
    """Open the event store briefly. Retries if another process (e.g. the replay CLI) holds the file."""
    from citypulse.live import open_store

    last = None
    for i in range(retries):
        try:
            store = open_store(PATHS)
            break
        except duckdb.IOException as exc:  # file locked by another process
            last = exc
            time.sleep(0.25 * (i + 1))
    else:
        raise RuntimeError(f"Event store is busy: {last}")
    try:
        yield store
    finally:
        store.close()
