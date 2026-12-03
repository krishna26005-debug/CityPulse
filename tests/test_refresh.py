"""Refresh workflow: discovery of new months, status recording, failure logging, staleness."""
from datetime import date

import pytest

from citypulse.ingestion import refresh as rf
from citypulse.utils.common import read_json
from test_sources import FakeClient, parquet_bytes


def test_freshness_states():
    assert rf.freshness(None)["state"] == "unknown"
    assert rf.freshness({"latest_month": "2026-09"}, today=date(2026, 12, 3))["state"] == "current"
    s = rf.freshness({"latest_month": "2026-03"}, today=date(2026, 12, 3))
    assert s["state"] == "stale" and s["months_behind"] == 9


def test_refresh_discovers_new_month_and_records_status(paths, tmp_path, monkeypatch):
    monkeypatch.setattr(rf, "configured_months", lambda: ["2026-08", "2026-09"])
    import citypulse.ingestion.sources as src

    monkeypatch.setattr(src, "trip_url", lambda ym: f"https://t/{ym}")
    monkeypatch.setattr(src, "load_config", lambda: {"source": {
        "dataset": "yellow", "zone_lookup_url": "https://t/lookup", "zone_shapes_url": "https://t/shapes"}})
    pq = parquet_bytes(tmp_path)
    files = {f"https://t/{m}": pq for m in ("2026-08", "2026-09", "2026-10")}
    files.update({"https://t/lookup": b"LocationID\n1\n", "https://t/shapes": b"zip"})
    status = rf.refresh(paths, client=FakeClient(files), rebuild=False)
    assert status["new_months_found"] == ["2026-10"] and status["latest_month"] == "2026-10"
    assert status["last_probe"]["month_not_yet_published"] == "2026-11"
    assert status["last_attempt_status"] == "success" and status["last_successful_refresh_at"]
    assert read_json(paths.refresh_status_file)["months_available"] == 3

    # second run: nothing new, nothing re-downloaded
    client = FakeClient(files)
    status2 = rf.refresh(paths, client=client, rebuild=False)
    assert status2["new_months_found"] == [] and client.downloads == 0


def test_refresh_failure_is_recorded(paths, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(rf, "acquire", boom)
    monkeypatch.setattr(rf, "discover_new_months", lambda *a, **k: [])
    with pytest.raises(RuntimeError):
        rf.refresh(paths, client=FakeClient({}), rebuild=False)
    s = read_json(paths.refresh_status_file)
    assert s["last_attempt_status"] == "failed" and "disk full" in s["last_error"]
