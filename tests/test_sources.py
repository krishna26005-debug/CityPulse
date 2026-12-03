"""Source acquisition: download, integrity checks, manifest, change detection (fake HTTP client)."""
from pathlib import Path

import pandas as pd

from citypulse.ingestion.sources import (
    Manifest,
    RemoteInfo,
    discover_new_months,
    fetch_file,
    ingested_months,
)
from conftest import trip, write_raw


class FakeClient:
    """In-memory stand-in for the CDN. `files` maps URL -> bytes."""

    def __init__(self, files: dict[str, bytes], etags: dict[str, str] | None = None, fail: set[str] = frozenset(),
                 lie_size: bool = False):
        self.files, self.etags, self.fail, self.lie_size = files, etags or {}, fail, lie_size
        self.downloads = 0

    def head(self, url):
        if url not in self.files:
            return RemoteInfo(exists=False, status_code=404)
        size = len(self.files[url]) + (10 if self.lie_size else 0)
        return RemoteInfo(True, size, self.etags.get(url, "etag-1"), "Mon, 01 Jan 2026 00:00:00 GMT", 200)

    def download(self, url, dest: Path):
        self.downloads += 1
        if url in self.fail:
            raise ConnectionError("simulated network failure")
        Path(dest).write_bytes(self.files[url])


def parquet_bytes(tmp_path, n=3) -> bytes:
    f = write_raw(tmp_path / "src.parquet", [trip() for _ in range(n)])
    return f.read_bytes()


URL = "https://example.test/yellow_tripdata_2026-01.parquet"


def test_download_records_metadata(tmp_path):
    m = Manifest(tmp_path / "manifest.json")
    client = FakeClient({URL: parquet_bytes(tmp_path)})
    e = fetch_file("trips:2026-01", URL, tmp_path / "raw" / "f.parquet", m, client, kind="trips", month="2026-01")
    assert e["status"] == "downloaded"
    assert e["num_rows"] == 3 and len(e["sha256"]) == 64 and e["size_bytes"] > 0
    assert e["source_url"] == URL and e["month"] == "2026-01" and "accessed_at" in e
    assert "tpep_pickup_datetime" in e["columns"]
    m.save()
    assert Manifest(tmp_path / "manifest.json").get("trips:2026-01")["sha256"] == e["sha256"]


def test_rerun_is_idempotent(tmp_path):
    m = Manifest(tmp_path / "manifest.json")
    client = FakeClient({URL: parquet_bytes(tmp_path)})
    dest = tmp_path / "raw" / "f.parquet"
    fetch_file("k", URL, dest, m, client, kind="trips")
    e = fetch_file("k", URL, dest, m, client, kind="trips")
    assert e["status"] == "unchanged" and client.downloads == 1


def test_missing_remote_file(tmp_path):
    m = Manifest(tmp_path / "manifest.json")
    e = fetch_file("k", URL, tmp_path / "f.parquet", m, FakeClient({}), kind="trips")
    assert e["status"] == "not_available" and not (tmp_path / "f.parquet").exists()


def test_failed_download_leaves_no_file(tmp_path):
    m = Manifest(tmp_path / "manifest.json")
    client = FakeClient({URL: parquet_bytes(tmp_path)}, fail={URL})
    dest = tmp_path / "f.parquet"
    e = fetch_file("k", URL, dest, m, client, kind="trips")
    assert e["status"] == "download_failed" and "simulated" in e["last_error"]
    assert not dest.exists() and not dest.with_suffix(".parquet.part").exists()


def test_invalid_parquet_rejected(tmp_path):
    m = Manifest(tmp_path / "manifest.json")
    e = fetch_file("k", URL, tmp_path / "f.parquet", m, FakeClient({URL: b"<html>error page</html>"}), kind="trips")
    assert e["status"] == "download_failed" and "Parquet" in e["last_error"]


def test_size_mismatch_rejected(tmp_path):
    m = Manifest(tmp_path / "manifest.json")
    e = fetch_file("k", URL, tmp_path / "f.parquet", m, FakeClient({URL: parquet_bytes(tmp_path)}, lie_size=True),
                   kind="trips")
    assert e["status"] == "download_failed" and "size mismatch" in e["last_error"]


def test_changed_upstream_file_is_detected(tmp_path):
    m = Manifest(tmp_path / "manifest.json")
    dest = tmp_path / "f.parquet"
    fetch_file("k", URL, dest, m, FakeClient({URL: parquet_bytes(tmp_path, 3)}), kind="trips")
    old_sha = m.get("k")["sha256"]
    client2 = FakeClient({URL: parquet_bytes(tmp_path, 5)}, etags={URL: "etag-2"})
    e = fetch_file("k", URL, dest, m, client2, kind="trips")
    assert e["status"] == "downloaded" and e["source_changed"] is True
    assert e["history"][0]["sha256"] == old_sha and e["sha256"] != old_sha and e["num_rows"] == 5


def test_corrupted_local_file_redownloaded(tmp_path):
    m = Manifest(tmp_path / "manifest.json")
    dest = tmp_path / "f.parquet"
    client = FakeClient({URL: parquet_bytes(tmp_path)})
    fetch_file("k", URL, dest, m, client, kind="trips")
    dest.write_bytes(b"PAR1 tampered PAR1")
    e = fetch_file("k", URL, dest, m, client, kind="trips")
    assert e["status"] == "downloaded" and client.downloads == 2


def test_discover_new_months_stops_at_gap(monkeypatch):
    import citypulse.ingestion.sources as s

    monkeypatch.setattr(s, "trip_url", lambda ym: f"u/{ym}")
    client = FakeClient({"u/2026-10": b"x", "u/2026-11": b"x", "u/2027-01": b"x"})
    assert discover_new_months("2026-09", client=client) == ["2026-10", "2026-11"]


def test_ingested_months_only_counts_successful(tmp_path):
    m = Manifest(tmp_path / "m.json")
    m.put("trips:2026-01", {"kind": "trips", "month": "2026-01", "sha256": "a", "status": "unchanged"})
    m.put("trips:2026-02", {"kind": "trips", "month": "2026-02", "status": "not_available"})
    m.put("ref:x", {"kind": "reference", "sha256": "b", "status": "downloaded"})
    assert ingested_months(m) == ["2026-01"]
