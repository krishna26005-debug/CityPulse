"""Cleaning rules, schema differences, DST handling and incremental processing (synthetic fixtures)."""
from datetime import date

import duckdb
import pandas as pd
import pytest

from citypulse.cleaning.clean import clean_month, us_dst_change_days
from citypulse.ingestion.zones import load_zone_lookup
from conftest import ROOT, trip, write_raw

ZONES = load_zone_lookup(ROOT / "artifacts" / "taxi_zone_lookup.csv")["zone_id"].tolist()


def run(tmp_path, rows, month="2026-01", **kw):
    raw = write_raw(tmp_path / "raw.parquet", rows, **kw)
    res = clean_month(raw, month, tmp_path / "out.parquet", ZONES)
    df = duckdb.sql(f"SELECT * FROM '{(tmp_path / 'out.parquet').as_posix()}' ORDER BY source_row_number").df()
    return res, df


def test_valid_trip_is_eligible(tmp_path):
    res, df = run(tmp_path, [trip()])
    assert res.source_rows == 1 and res.eligible_rows == 1
    r = df.iloc[0]
    assert r.is_eligible and r.duration_min == pytest.approx(20.0)
    assert r.pickup_hour == 8 and str(r.pickup_date)[:10] == "2026-01-10"
    assert r.trip_key == "tlc-yellow-2026-01-0"


@pytest.mark.parametrize("override,flag", [
    ({"pu_zone": 999}, "flag_invalid_zone"),
    ({"do_zone": None}, "flag_invalid_zone"),
    ({"do": "2026-01-10 07:59:00"}, "flag_nonpositive_duration"),
    ({"do": "2026-01-10 08:00:30"}, "flag_duration_too_short"),
    ({"do": "2026-01-10 15:00:00"}, "flag_duration_too_long"),
    ({"dist": 0.0}, "flag_invalid_distance"),
    ({"dist": 250.0}, "flag_invalid_distance"),
    ({"fare": -12.0, "total": -20.0}, "flag_nonpositive_fare"),
    ({"fare": 0.0}, "flag_nonpositive_fare"),
    ({"fare": 5000.0, "total": 5010.0}, "flag_fare_outlier"),
    ({"pu": "2025-12-31 23:50:00", "do": "2026-01-01 00:10:00"}, "flag_outside_month"),
])
def test_exclusion_flags(tmp_path, override, flag):
    res, df = run(tmp_path, [trip(**override)])
    assert bool(df.iloc[0][flag]) and not df.iloc[0].is_eligible
    assert res.flag_counts[flag] == 1 and res.eligible_rows == 0


def test_unknown_zone_kept_but_labelled(tmp_path):
    _, df = run(tmp_path, [trip(do_zone=265), trip(pu_zone=264)])
    assert df["flag_unknown_zone"].all() and df["is_eligible"].all()


def test_missing_passenger_count_is_informational(tmp_path):
    _, df = run(tmp_path, [trip(passengers=None)])
    assert df.iloc[0].flag_missing_passenger_count and df.iloc[0].is_eligible


def test_exact_duplicates_flagged_but_similar_trips_kept(tmp_path):
    rows = [trip(), trip(), trip(fare=16.0)]  # third differs in fare -> legitimate, not a duplicate
    res, df = run(tmp_path, rows)
    assert df["flag_exact_duplicate"].tolist() == [False, True, False]
    assert res.eligible_rows == 2


def test_negative_refund_row_does_not_remove_original(tmp_path):
    rows = [trip(), trip(fare=-15.0, total=-22.0, payment_type=4)]
    res, df = run(tmp_path, rows)
    assert df["is_eligible"].tolist() == [True, False]


def test_trip_crossing_midnight(tmp_path):
    _, df = run(tmp_path, [trip(pu="2026-01-10 23:50:00", do="2026-01-11 00:15:00")])
    r = df.iloc[0]
    assert r.is_eligible and r.duration_min == pytest.approx(25.0) and str(r.pickup_date)[:10] == "2026-01-10"


def test_dst_spring_forward_duration(tmp_path):
    # 2026-03-08: clocks jump 02:00 -> 03:00. Wall clock 01:50 -> 03:10 is 20 real minutes.
    _, df = run(tmp_path, [trip(pu="2026-03-08 01:50:00", do="2026-03-08 03:10:00")], month="2026-03")
    r = df.iloc[0]
    assert r.duration_min == pytest.approx(20.0) and r.flag_dst_window and r.is_eligible


def test_dst_change_days():
    assert us_dst_change_days(2026) == (date(2026, 3, 8), date(2026, 11, 1))
    assert us_dst_change_days(2025) == (date(2025, 3, 9), date(2025, 11, 2))
    assert us_dst_change_days(2020) == (date(2020, 3, 8), date(2020, 11, 1))


def test_schema_differences_are_tolerated(tmp_path):
    # older files: lower-case airport_fee and no cbd_congestion_fee column
    res, df = run(tmp_path, [trip()], drop=("cbd_congestion_fee",), rename={"Airport_fee": "airport_fee"})
    assert res.eligible_rows == 1 and pd.isna(df.iloc[0].cbd_congestion_fee) and df.iloc[0].airport_fee == 0.0


def test_rows_are_never_dropped(tmp_path):
    rows = [trip(), trip(pu_zone=999), trip(dist=0.0), trip(fare=-1, total=-1)]
    res, df = run(tmp_path, rows)
    assert len(df) == res.source_rows == 4
    assert res.eligible_rows + int((~df.is_eligible).sum()) == 4


def test_prepare_is_incremental(paths, monkeypatch):
    from citypulse.cleaning import pipeline
    from citypulse.ingestion.sources import Manifest
    from citypulse.utils.common import sha256_file

    m = Manifest(paths.manifest_file)
    for ym in ("2026-01", "2026-02"):
        f = write_raw(paths.raw_dir / f"yellow_tripdata_{ym}.parquet", [trip(pu=f"{ym}-05 10:00", do=f"{ym}-05 10:30")])
        m.put(f"trips:{ym}", {"kind": "trips", "month": ym, "file_name": f.name, "sha256": sha256_file(f),
                              "status": "downloaded"})
    m.save()
    first = pipeline.prepare(paths)
    assert first["processed"] == ["2026-01", "2026-02"]
    second = pipeline.prepare(paths)
    assert second["processed"] == [] and second["skipped"] == ["2026-01", "2026-02"]
    # a changed source checksum triggers reprocessing of that month only
    e = m.get("trips:2026-02")
    e["sha256"] = "changed"
    m.save()
    third = pipeline.prepare(paths)
    assert third["processed"] == ["2026-02"]
