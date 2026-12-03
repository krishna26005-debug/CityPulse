"""Validate Power BI DAX measures against SQL reference values.

Requires powerbi/CityPulse.pbip to be OPEN (and refreshed) in Power BI Desktop on Windows.
Reference values are computed independently with DuckDB from the same artifacts.

Usage: python scripts/validate_powerbi.py [--port 61585]
Writes powerbi/validation/sql_reference_values.json and powerbi/validation/validation_results.json.
"""
import argparse
import json
import math
import subprocess
import tempfile
from pathlib import Path

import duckdb

import _bootstrap  # noqa: F401
from citypulse.config import ROOT
from citypulse.utils.common import read_json, utc_now_iso, write_json_atomic

A = (ROOT / "artifacts").as_posix()
OUT = ROOT / "powerbi" / "validation"


def sql(query: str):
    return duckdb.sql(query.replace("{A}", A)).fetchall()


def one(query: str):
    return sql(query)[0][0]


def references() -> dict:
    H = "read_parquet('{A}/agg_hourly_zone_trips.parquet')"
    D = "read_parquet('{A}/dim_date.parquet')"
    Z = "read_parquet('{A}/dim_zone.parquet')"
    P = "read_parquet('{A}/agg_zone_pair_flows.parquet')"
    M = "read_parquet('{A}/agg_monthly_kpis.parquet')"
    F = "read_parquet('{A}/forecast/forecast_test.parquet')"
    monthly = dict(sql(f"SELECT strftime(month_start, '%Y-%m'), trips FROM {M} ORDER BY 1"))
    wk18_days = one(f"SELECT count(*) FROM {D} WHERE NOT is_weekend")
    return {
        "total_trips": one(f"SELECT sum(trips) FROM {H}"),
        "total_fare": one(f"SELECT sum(fare_sum) FROM {H}"),
        "avg_fare_per_trip": one(f"SELECT sum(fare_sum) / sum(trips) FROM {H}"),
        "avg_distance_mi": one(f"SELECT sum(distance_sum) / sum(trips) FROM {H}"),
        "avg_duration_min": one(f"SELECT sum(duration_min_sum) / sum(trips) FROM {H}"),
        "avg_speed_mph": one(f"SELECT sum(distance_sum) / (sum(duration_min_sum) / 60) FROM {H}"),
        "trips_by_month": monthly,
        "mom_2026_09": (monthly["2026-09"] - monthly["2026-08"]) / monthly["2026-08"],
        "yoy_2026_04": (monthly["2026-04"] - monthly["2025-04"]) / monthly["2025-04"],
        "mom_total_period": None,
        "queens_pickups": one(f"SELECT sum(h.trips) FROM {H} h JOIN {Z} z ON z.zone_id = h.pu_location_id WHERE z.borough = 'Queens'"),
        "sep2026_hour18": one(f"SELECT sum(trips) FROM {H} WHERE date_key BETWEEN 20260901 AND 20260930 AND pickup_hour = 18"),
        "top_pickup_zone": list(sql(f"SELECT z.zone_name, sum(h.trips) t FROM {H} h JOIN {Z} z ON z.zone_id = h.pu_location_id "
                                    "GROUP BY 1 ORDER BY 2 DESC LIMIT 1")[0]),
        "weekend_share": one(f"SELECT sum(trips) FILTER (WHERE d.is_weekend) / sum(trips) FROM {H} h JOIN {D} d USING (date_key)"),
        "weekday_hour18_avg_per_day": one(f"SELECT sum(trips) FROM {H} h JOIN {D} d USING (date_key) "
                                          "WHERE NOT d.is_weekend AND pickup_hour = 18") / wk18_days,
        "brooklyn_dropoffs": one(f"SELECT sum(p.trips) FROM {P} p JOIN {Z} z ON z.zone_id = p.do_location_id WHERE z.borough = 'Brooklyn'"),
        "pair_237_to_236": one(f"SELECT sum(trips) FROM {P} WHERE pu_location_id = 237 AND do_location_id = 236"),
        "median_duration_2026_09": one(f"SELECT median_duration_min FROM {M} WHERE month_start = DATE '2026-09-01'"),
        "days_2026_02": one(f"SELECT count(*) FROM {D} WHERE year_month = '2026-02'"),
        "jfk_pickup_share": one(f"SELECT sum(trips) FILTER (WHERE pu_location_id = 132) / sum(trips) FROM {H}"),
        "model_wape": one(f"SELECT sum(abs(model_forecast - pickups)) / sum(pickups) FROM {F}"),
        "seasonal_naive_wape": one(f"SELECT sum(abs(seasonal_naive_last_week - pickups)) / sum(pickups) FROM {F}"),
        "previous_day_wape": one(f"SELECT sum(abs(naive_previous_day - pickups)) / sum(pickups) FROM {F}"),
        "jfk_model_wape": one(f"SELECT sum(abs(model_forecast - pickups)) / sum(pickups) FROM {F} WHERE zone_id = 132"),
        "forecast_aug_actual": one(f"SELECT sum(pickups) FROM {F} WHERE month(date) = 8"),
    }


DAX = {
    "total_trips": "EVALUATE ROW(\"v\", [Total Trips])",
    "total_fare": "EVALUATE ROW(\"v\", [Total Fare])",
    "avg_fare_per_trip": "EVALUATE ROW(\"v\", [Avg Fare per Trip])",
    "avg_distance_mi": "EVALUATE ROW(\"v\", [Avg Trip Distance (mi)])",
    "avg_duration_min": "EVALUATE ROW(\"v\", [Avg Trip Duration (min)])",
    "avg_speed_mph": "EVALUATE ROW(\"v\", [Avg Speed (mph)])",
    "trips_by_month": "EVALUATE SUMMARIZECOLUMNS(DimDate[year_month], \"v\", [Total Trips])",
    "mom_2026_09": "EVALUATE ROW(\"v\", CALCULATE([Trips MoM %], DimDate[year_month] = \"2026-09\"))",
    "yoy_2026_04": "EVALUATE ROW(\"v\", CALCULATE([Trips YoY %], DimDate[year_month] = \"2026-04\"))",
    "mom_total_period": "EVALUATE ROW(\"v\", [Trips MoM %])",
    "queens_pickups": "EVALUATE ROW(\"v\", CALCULATE([Total Trips], DimPickupZone[borough] = \"Queens\"))",
    "sep2026_hour18": "EVALUATE ROW(\"v\", CALCULATE([Total Trips], DimDate[year_month] = \"2026-09\", DimTime[hour] = 18))",
    "top_pickup_zone": "EVALUATE TOPN(1, SUMMARIZECOLUMNS(DimPickupZone[zone_name], \"v\", [Total Trips]), [v], DESC)",
    "weekend_share": "EVALUATE ROW(\"v\", [Weekend Share %])",
    "weekday_hour18_avg_per_day": "EVALUATE ROW(\"v\", CALCULATE([Avg Trips per Day], DimDate[is_weekend] = FALSE(), DimTime[hour] = 18))",
    "brooklyn_dropoffs": "EVALUATE ROW(\"v\", CALCULATE([Drop-offs], DimDropoffZone[borough] = \"Brooklyn\"))",
    "pair_237_to_236": "EVALUATE ROW(\"v\", CALCULATE([Zone Pair Trips], DimPickupZone[zone_id] = 237, DimDropoffZone[zone_id] = 236))",
    "median_duration_2026_09": "EVALUATE ROW(\"v\", CALCULATE([Median Trip Duration (min)], DimDate[year_month] = \"2026-09\"))",
    "days_2026_02": "EVALUATE ROW(\"v\", CALCULATE([Days in Period], DimDate[year_month] = \"2026-02\"))",
    "jfk_pickup_share": "EVALUATE ROW(\"v\", CALCULATE([Pickup Share %], DimPickupZone[zone_id] = 132))",
    "model_wape": "EVALUATE ROW(\"v\", [Model WAPE %])",
    "seasonal_naive_wape": "EVALUATE ROW(\"v\", [Seasonal Naive WAPE %])",
    "previous_day_wape": "EVALUATE ROW(\"v\", [Previous Day WAPE %])",
    "jfk_model_wape": "EVALUATE ROW(\"v\", CALCULATE([Model WAPE %], DimPickupZone[zone_id] = 132))",
    "forecast_aug_actual": "EVALUATE ROW(\"v\", CALCULATE([Actual Pickups (test)], DimDate[month_num] = 8))",
}


def close(a, b, rel=1e-9) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, str) or isinstance(b, str):
        return a == b
    return math.isclose(float(a), float(b), rel_tol=rel, abs_tol=1e-9)


def compare(ref, rows) -> tuple[bool, object]:
    if isinstance(ref, dict):  # by month
        got = {r["DimDate[year_month]"]: r["[v]"] for r in rows}
        return all(close(v, got.get(k)) for k, v in ref.items()) and len(got) == len(ref), got
    if isinstance(ref, list):  # [name, value]
        r = rows[0]
        got = [r["DimPickupZone[zone_name]"], r["[v]"]]
        return got[0] == ref[0] and close(got[1], ref[1]), got
    got = rows[0]["[v]"] if rows else None
    return close(ref, got), got


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    refs = references()
    write_json_atomic(OUT / "sql_reference_values.json", {"computed_at": utc_now_iso(), "values": refs})

    with tempfile.TemporaryDirectory() as td:
        qf, of = Path(td) / "q.json", Path(td) / "r.json"
        qf.write_text(json.dumps(DAX), encoding="utf-8")
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "pbi_dax.ps1"),
               "-QueryFile", str(qf), "-OutFile", str(of)]
        if a.port:
            cmd += ["-Port", str(a.port)]
        subprocess.run(cmd, check=True)
        dax = json.loads(of.read_text(encoding="utf-8-sig"))

    results, passed = [], 0
    for name, ref in refs.items():
        r = dax.get(name, {})
        if not r.get("ok"):
            results.append({"check": name, "passed": False, "error": r.get("error")})
            continue
        ok, got = compare(ref, r["rows"])
        passed += ok
        results.append({"check": name, "passed": ok, "sql_reference": ref, "dax_result": got, "dax": DAX[name]})
    summary = {"validated_at": utc_now_iso(), "checks": len(results), "passed": passed,
               "power_bi_database": dax.get("_database"), "results": results}
    write_json_atomic(OUT / "validation_results.json", summary)
    for r in results:
        print(f"[{'PASS' if r['passed'] else 'FAIL'}] {r['check']}: sql={r.get('sql_reference')!s:.60} "
              f"dax={r.get('dax_result', r.get('error'))!s:.60}")
    print(f"{passed}/{len(results)} checks passed")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
