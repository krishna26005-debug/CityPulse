"""Incoming-event ingestion: contract validation, duplicates, corrections, conflicts, late data,
restart safety, persistence and source separation. Sandbox rows are synthetic test events."""
import pandas as pd
import pytest

from citypulse.live.contract import Source, resolve_source, validate
from citypulse.live.replay import REPLAY_SOURCE, replay_batches
from citypulse.live.store import EventStore
from conftest import ROOT

ZONES = set(range(1, 266))
SANDBOX = ROOT / "data" / "sample" / "sandbox_events.csv"
LATE = ROOT / "data" / "sample" / "sandbox_late_event.csv"


@pytest.fixture
def store(tmp_path):
    s = EventStore(tmp_path / "events.duckdb", ZONES)
    yield s
    s.close()


def ev(i, pu="2026-10-01 08:00:00", do="2026-10-01 08:15:00", z=161, **kw):
    return {"event_id": f"E{i}", "pickup_ts": pu, "dropoff_ts": do, "pu_location_id": z, "do_location_id": 236,
            "trip_distance": 1.5, "fare_amount": 12.0, "total_amount": 18.0, **kw}


def test_sandbox_file_outcomes(store):
    r = store.ingest_file(SANDBOX, "sandbox")
    assert (r.received, r.accepted, r.corrections, r.duplicates, r.conflicts, r.rejected) == (12, 4, 1, 1, 1, 5)
    assert r.reject_reasons == {
        "pu_location_id is not an NYC TLC taxi-zone id": 1, "dropoff_ts not after pickup_ts": 1,
        "event_id missing": 1, "pickup_ts missing or unparseable": 1, "trip_distance is not numeric": 1}
    cur = store.current_events().set_index("event_id")
    assert len(cur) == 4
    assert cur.loc["SANDBOX-TEST-0002", "record_version"] == 2 and cur.loc["SANDBOX-TEST-0002", "total_amount"] == 95.25
    assert cur.loc["SANDBOX-TEST-0003", "fare_amount"] == 10.70  # conflicting row did not overwrite
    assert str(cur.loc["SANDBOX-TEST-0003", "pickup_ts"]) == "2026-10-01 08:15:00"  # 12:15Z -> 08:15 EDT
    assert not cur["arrived_late"].any()


def test_reingesting_is_idempotent(store):
    store.ingest_file(SANDBOX, "sandbox")
    r = store.ingest_file(SANDBOX, "sandbox")
    assert (r.accepted, r.corrections, r.duplicates, r.conflicts) == (0, 0, 6, 1)
    assert len(store.current_events()) == 4
    assert store.con.execute("SELECT count(*) FROM events").fetchall()[0][0] == 5  # 4 current + 1 history


def test_late_event_is_accepted_and_flagged(store):
    store.ingest_file(SANDBOX, "sandbox")
    r = store.ingest_file(LATE, "sandbox")
    assert r.accepted == 1 and r.late == 1
    row = store.current_events().set_index("event_id").loc["SANDBOX-TEST-0100"]
    assert row["arrived_late"] and row["pickup_ts"].hour == 6


def test_correction_then_stale_version(store):
    store.ingest_dataframe(pd.DataFrame([ev(1, record_version=1)]), "sandbox")
    r2 = store.ingest_dataframe(pd.DataFrame([ev(1, record_version=2, fare_amount=13.0)]), "sandbox")
    assert r2.corrections == 1 and r2.accepted == 0
    r3 = store.ingest_dataframe(pd.DataFrame([ev(1, record_version=1, fare_amount=99.0)]), "sandbox")
    assert r3.rejected == 1 and "older" in list(r3.reject_reasons)[0]
    cur = store.current_events()
    assert len(cur) == 1 and cur.iloc[0]["fare_amount"] == 13.0


def test_conflict_is_quarantined_not_overwritten(store):
    store.ingest_dataframe(pd.DataFrame([ev(1)]), "sandbox")
    r = store.ingest_dataframe(pd.DataFrame([ev(1, fare_amount=50.0)]), "sandbox")
    assert r.conflicts == 1 and r.accepted == 0
    assert store.current_events().iloc[0]["fare_amount"] == 12.0
    assert store.con.execute("SELECT count(*) FROM conflicts").fetchall()[0][0] == 1


def test_persistence_across_restart(tmp_path):
    db = tmp_path / "events.duckdb"
    with EventStore(db, ZONES) as s:
        s.ingest_dataframe(pd.DataFrame([ev(1), ev(2)]), "sandbox")
    with EventStore(db, ZONES) as s:
        assert len(s.current_events()) == 2
        assert s.ingest_dataframe(pd.DataFrame([ev(1)]), "sandbox").duplicates == 1


def test_sources_are_kept_separate(store):
    store.ingest_dataframe(pd.DataFrame([ev(1)]), "sandbox")
    r = store.ingest_dataframe(pd.DataFrame([ev(1)]), REPLAY_SOURCE)
    assert r.accepted == 1  # same event id in a different source is a different event
    modes = store.current_events().groupby("source_mode").size().to_dict()
    assert modes == {"replay": 1, "sandbox": 1}


def test_unknown_and_unsupported_sources_refused():
    with pytest.raises(ValueError, match="Unknown source"):
        resolve_source("partner-feed")
    other_city = {"x": Source("x", "real", "london_boroughs", "")}
    with pytest.raises(ValueError, match="zone system"):
        resolve_source("x", other_city)


def test_malformed_and_unsupported_files(store, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    assert store.ingest_file(bad, "sandbox").status == "failed"
    broken = tmp_path / "broken.parquet"
    broken.write_bytes(b"not parquet")
    assert store.ingest_file(broken, "sandbox").status == "failed"
    nocols = tmp_path / "nocols.csv"
    nocols.write_text("a,b\n1,2\n")
    r = store.ingest_file(nocols, "sandbox")
    assert r.status == "all_rejected" and "missing required column" in list(r.reject_reasons)[0]


def test_batch_size_limit(store, monkeypatch):
    import citypulse.live.store as st

    monkeypatch.setattr(st, "MAX_BATCH_ROWS", 2)
    r = store.ingest_dataframe(pd.DataFrame([ev(1), ev(2), ev(3)]), "sandbox")
    assert r.status == "failed" and len(store.current_events()) == 0


def test_validate_converts_offsets_and_flags_outliers():
    df = pd.DataFrame([ev(1, pu="2026-07-01T12:00:00+00:00", do="2026-07-01T12:30:00+00:00"),
                       ev(2, fare_amount=5000), ev(3, passenger_count=12), ev(4, do="2026-10-01 20:00:00")])
    valid, rej = validate(df, ZONES)
    assert valid.iloc[0]["pickup_ts"] == pd.Timestamp("2026-07-01 08:00:00")
    assert sorted(rej["reason"]) == sorted(["fare_amount outside (0, 1000]", "passenger_count must be an integer 0..9",
                                            "trip longer than 6 hours"])


def test_replay_restart_does_not_double_count(tmp_path):
    events = pd.DataFrame([ev(i, pu=f"2026-09-30 17:{i:02d}:00", do=f"2026-09-30 17:{i:02d}:30") for i in range(25)])
    db = tmp_path / "events.duckdb"
    with EventStore(db, ZONES) as s:
        res = replay_batches(s, events, batch_size=10, max_batches=2)
        assert sum(r.accepted for r in res) == 20 and s.get_cursor(REPLAY_SOURCE) == 20
    with EventStore(db, ZONES) as s:  # "restart"
        s.set_cursor(REPLAY_SOURCE, 10, 25)  # simulate a crash after batch 2 committed but before cursor saved
        res = replay_batches(s, events, batch_size=10)
        assert sum(r.accepted for r in res) == 5 and sum(r.duplicates for r in res) == 10
        assert len(s.current_events()) == 25 and s.get_cursor(REPLAY_SOURCE) == 25
        assert replay_batches(s, events, batch_size=10) == []  # finished


def test_new_event_changes_dashboard_metric(store):
    """The incoming page counts current replay events by pickup zone; one new event must move it by one."""
    def zone_count(z):
        cur = store.current_events("replay")
        return int((cur["pu_location_id"] == z).sum()) if len(cur) else 0

    before = zone_count(132)
    store.ingest_dataframe(pd.DataFrame([ev("JFK1", z=132)]), REPLAY_SOURCE)
    assert zone_count(132) == before + 1
    store.ingest_dataframe(pd.DataFrame([ev("JFK1", z=132)]), REPLAY_SOURCE)  # duplicate: no change
    assert zone_count(132) == before + 1
