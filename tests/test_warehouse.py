"""SQL model: reconciliation, join safety, role-played zones, aggregates and denominators (synthetic data)."""
import duckdb
import pandas as pd
import pytest

from citypulse.analytics import warehouse as wh
from citypulse.analytics.warehouse import ReconciliationError, build_warehouse, render_sql
from citypulse.cleaning.pipeline import prepare
from citypulse.ingestion.sources import Manifest
from citypulse.utils.common import sha256_file
from conftest import trip, write_raw


@pytest.fixture
def warehouse(paths):
    rows = {
        "2026-01": [
            trip(pu="2026-01-05 08:10", do="2026-01-05 08:30", pu_zone=161, do_zone=236, fare=10, total=15, dist=1.0),
            trip(pu="2026-01-05 08:40", do="2026-01-05 09:00", pu_zone=161, do_zone=132, fare=70, total=90, dist=17.0),
            trip(pu="2026-01-06 18:00", do="2026-01-06 18:15", pu_zone=236, do_zone=161, fare=12, total=16, dist=1.2),
            trip(pu="2026-01-06 18:05", do="2026-01-06 18:20", pu_zone=999, do_zone=161),          # invalid zone
            trip(pu="2026-01-07 09:00", do="2026-01-07 09:10", dist=0.0),                          # invalid distance
        ],
        "2026-02": [
            trip(pu="2026-02-02 07:00", do="2026-02-02 07:30", pu_zone=132, do_zone=161, fare=60, total=80, dist=16.0),
            trip(pu="2026-02-03 23:50", do="2026-02-04 00:10", pu_zone=236, do_zone=265, fare=40, total=50, dist=9.0),
        ],
    }
    m = Manifest(paths.manifest_file)
    for ym, r in rows.items():
        f = write_raw(paths.raw_dir / f"yellow_tripdata_{ym}.parquet", r)
        m.put(f"trips:{ym}", {"kind": "trips", "month": ym, "file_name": f.name, "sha256": sha256_file(f),
                              "status": "downloaded"})
    m.save()
    prepare(paths)
    summary = build_warehouse(paths)
    con = duckdb.connect(str(paths.warehouse_db), read_only=True)
    yield summary, con
    con.close()


def test_reconciliation_passes(warehouse):
    summary, _ = warehouse
    assert summary["reconciliation_passed"]
    assert summary["totals"]["source_rows"] == 7 and summary["totals"]["eligible_trips"] == 5
    assert all(c["passed"] for c in summary["reconciliation"])


def test_joins_do_not_inflate(warehouse):
    _, con = warehouse
    n = con.execute("SELECT count(*) FROM fact_trips").fetchall()[0][0]
    joined = con.execute("""SELECT count(*) FROM fact_trips JOIN dim_pickup_zone USING (pu_location_id)
                            JOIN dim_dropoff_zone USING (do_location_id) JOIN dim_date USING (date_key)""").fetchall()[0][0]
    assert n == joined == 5


def test_pickup_and_dropoff_roles_are_separate(warehouse):
    _, con = warehouse
    df = con.execute("SELECT zone_id, sum(pickups) p, sum(dropoffs) d FROM agg_daily_zone_trips GROUP BY 1").df()
    df = df.set_index("zone_id")
    assert df.loc[161, "p"] == 2 and df.loc[161, "d"] == 2
    assert df.loc[132, "p"] == 1 and df.loc[132, "d"] == 1
    assert df.loc[265, "p"] == 0 and df.loc[265, "d"] == 1  # outside-NYC drop-off kept and labelled


def test_hourly_and_daily_aggregates(warehouse):
    _, con = warehouse
    h = con.execute("SELECT pickup_date, pickup_hour, sum(trips) t FROM agg_hourly_zone_trips GROUP BY ALL ORDER BY 1, 2").df()
    assert h["t"].sum() == 5
    assert h[(h.pickup_date == pd.Timestamp("2026-01-05")) & (h.pickup_hour == 8)]["t"].item() == 2
    # midnight-crossing trip is counted on its pickup date
    assert h[h.pickup_date == pd.Timestamp("2026-02-03")]["t"].item() == 1


def test_average_fare_uses_eligible_trip_denominator(warehouse):
    _, con = warehouse
    m = con.execute("SELECT month_start, trips, fare_sum, fare_sum / trips avg FROM agg_monthly_kpis ORDER BY 1").df()
    assert m["trips"].tolist() == [3, 2]
    assert m["avg"].tolist() == pytest.approx([(10 + 70 + 12) / 3, (60 + 40) / 2])


def test_dim_date_covers_period_with_unique_keys(warehouse):
    _, con = warehouse
    d = con.execute("SELECT min(date), max(date), count(*), count(DISTINCT date_key) FROM dim_date").fetchall()[0]
    assert str(d[0]) == "2026-01-01" and str(d[1]) == "2026-02-28" and d[2] == d[3] == 59
    hol = con.execute("SELECT holiday_name FROM dim_date WHERE date = DATE '2026-01-01'").fetchall()[0][0]
    assert hol is not None


def test_period_comparison_query(warehouse, paths):
    q1 = (paths.root / "reports" / "sql_results" / "q01_monthly_trips_trend.csv")
    df = pd.read_csv(q1)
    assert df["trips"].tolist() == [3, 2] and df["mom_change"].iloc[1] == -1
    assert df["mom_change_pct"].iloc[1] == pytest.approx(-33.3)


def test_render_sql_rejects_unresolved_placeholder():
    assert render_sql("SELECT '{{a}}' -- {{...}} comment", {"a": "x"}) == "SELECT 'x' -- {{...}} comment"
    with pytest.raises(ValueError):
        render_sql("SELECT {{missing}}", {})


def test_failed_reconciliation_blocks_export(warehouse, paths, monkeypatch):
    """A failing check must stop the build before any artifact is overwritten."""
    warehouse[1].close()  # release the fixture's read-only connection so the build can reopen the file
    art = paths.artifacts_dir / "agg_daily_kpis.parquet"
    before = art.stat().st_mtime_ns
    real = wh.render_sql

    def with_failing_check(sql, params):
        out = real(sql, params)
        if "reconciliation_checks" in out:
            out += "\nINSERT INTO reconciliation_checks VALUES ('injected failure', 1, 0, false);"
        return out

    monkeypatch.setattr(wh, "render_sql", with_failing_check)
    with pytest.raises(ReconciliationError, match="injected failure"):
        build_warehouse(paths)
    assert art.stat().st_mtime_ns == before
