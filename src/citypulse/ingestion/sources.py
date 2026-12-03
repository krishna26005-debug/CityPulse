"""Download official TLC files and maintain a source manifest.

The manifest (artifacts/metadata/source_manifest.json) records, for every file:
source URL, file name, month, access time, size, SHA-256, remote validators
(ETag / Last-Modified / Content-Length), row count, ingestion status, and a history
of earlier checksums so that a changed upstream file is visible.

Network access is wrapped in a small `HttpClient` protocol so tests can inject a fake.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pyarrow.parquet as pq
import requests

from citypulse.config import Paths, get_paths, load_config
from citypulse.utils.common import (
    get_logger,
    is_parquet_file,
    read_json,
    sha256_file,
    utc_now_iso,
    write_json_atomic,
)

log = get_logger(__name__)


@dataclass
class RemoteInfo:
    exists: bool
    size: int | None = None
    etag: str | None = None
    last_modified: str | None = None
    status_code: int | None = None


class HttpClient(Protocol):
    def head(self, url: str) -> RemoteInfo: ...
    def download(self, url: str, dest: Path) -> None: ...


class RequestsClient:
    """Real HTTP client. A browser-neutral, generic User-Agent is used."""

    def __init__(self, timeout: int = 60):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "citypulse-pipeline/1.0"

    def head(self, url: str) -> RemoteInfo:
        r = self.session.head(url, timeout=self.timeout, allow_redirects=True)
        if r.status_code != 200:
            return RemoteInfo(exists=False, status_code=r.status_code)
        size = r.headers.get("Content-Length")
        return RemoteInfo(
            exists=True,
            size=int(size) if size else None,
            etag=(r.headers.get("ETag") or "").strip('"') or None,
            last_modified=r.headers.get("Last-Modified"),
            status_code=200,
        )

    def download(self, url: str, dest: Path) -> None:
        with self.session.get(url, stream=True, timeout=self.timeout) as r:
            r.raise_for_status()
            with open(dest, "wb") as fh:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    fh.write(chunk)


def trip_file_name(dataset: str, ym: str) -> str:
    return f"{dataset}_tripdata_{ym}.parquet"


def trip_url(ym: str) -> str:
    src = load_config()["source"]
    return f"{src['base_url']}/{trip_file_name(src['dataset'], ym)}"


class Manifest:
    """JSON-backed record of every source file the pipeline has seen."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.data = read_json(self.path, default={"files": {}})
        self.data.setdefault("files", {})

    def get(self, key: str) -> dict | None:
        return self.data["files"].get(key)

    def put(self, key: str, entry: dict) -> None:
        self.data["files"][key] = entry

    def entries(self) -> dict[str, dict]:
        return self.data["files"]

    def save(self) -> None:
        self.data["updated_at"] = utc_now_iso()
        write_json_atomic(self.path, self.data)


def _remote_changed(entry: dict, remote: RemoteInfo) -> bool:
    """True if remote validators differ from what we recorded at download time."""
    if entry.get("remote_etag") and remote.etag and entry["remote_etag"] != remote.etag:
        return True
    if entry.get("size_bytes") and remote.size and entry["size_bytes"] != remote.size:
        return True
    if (
        entry.get("remote_last_modified")
        and remote.last_modified
        and entry["remote_last_modified"] != remote.last_modified
    ):
        return True
    return False


def fetch_file(
    key: str,
    url: str,
    dest: Path,
    manifest: Manifest,
    client: HttpClient,
    *,
    kind: str,
    month: str | None = None,
    force: bool = False,
    validate_parquet: bool = True,
) -> dict:
    """Download `url` to `dest` if missing, corrupted, or changed upstream.

    Returns the manifest entry. Never raises for a missing remote file; the entry's
    `status` explains what happened.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    entry = dict(manifest.get(key) or {})
    entry.update({"key": key, "kind": kind, "source_url": url, "file_name": dest.name})
    if month:
        entry["month"] = month
    entry["last_checked_at"] = utc_now_iso()

    try:
        remote = client.head(url)
    except Exception as exc:  # network failure
        log.error("HEAD failed for %s: %s", url, exc)
        entry["status"] = "check_failed"
        entry["last_error"] = str(exc)
        manifest.put(key, entry)
        return entry

    if not remote.exists:
        log.warning("Not published / not found: %s (HTTP %s)", url, remote.status_code)
        entry["status"] = "not_available"
        entry["last_error"] = f"HTTP {remote.status_code}"
        manifest.put(key, entry)
        return entry

    local_ok = dest.exists() and entry.get("sha256") and (
        not validate_parquet or is_parquet_file(dest)
    )
    if local_ok and entry.get("sha256") != sha256_file(dest):
        log.warning("Local file %s does not match its recorded checksum; re-downloading", dest)
        local_ok = False
    changed = bool(entry.get("sha256")) and _remote_changed(entry, remote)

    if local_ok and not changed and not force:
        entry["status"] = "unchanged"
        entry.pop("last_error", None)
        manifest.put(key, entry)
        log.info("Up to date: %s", dest.name)
        return entry

    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        log.info("Downloading %s", url)
        client.download(url, tmp)
        if validate_parquet and not is_parquet_file(tmp):
            raise ValueError("downloaded file is not a valid Parquet file (magic bytes missing)")
        if remote.size and tmp.stat().st_size != remote.size:
            raise ValueError(
                f"size mismatch: expected {remote.size} bytes, got {tmp.stat().st_size}"
            )
        new_sha = sha256_file(tmp)
    except Exception as exc:
        log.error("Download failed for %s: %s", url, exc)
        if tmp.exists():
            tmp.unlink()
        entry["status"] = "download_failed"
        entry["last_error"] = str(exc)
        manifest.put(key, entry)
        return entry

    previous_sha = entry.get("sha256")
    os.replace(tmp, dest)
    if previous_sha and previous_sha != new_sha:
        entry.setdefault("history", []).append(
            {"sha256": previous_sha, "replaced_at": utc_now_iso(),
             "remote_last_modified": entry.get("remote_last_modified")}
        )
        entry["source_changed"] = True
        log.warning("Upstream file changed: %s", dest.name)
    else:
        entry.setdefault("source_changed", False)

    entry.update(
        {
            "status": "downloaded",
            "accessed_at": utc_now_iso(),
            "size_bytes": dest.stat().st_size,
            "sha256": new_sha,
            "remote_etag": remote.etag,
            "remote_last_modified": remote.last_modified,
        }
    )
    entry.pop("last_error", None)
    if validate_parquet:
        meta = pq.read_metadata(dest)
        entry["num_rows"] = meta.num_rows
        entry["columns"] = [meta.schema.column(i).name for i in range(meta.num_columns)]
    manifest.put(key, entry)
    return entry


def acquire(
    months: list[str],
    *,
    paths: Paths | None = None,
    client: HttpClient | None = None,
    force: bool = False,
) -> Manifest:
    """Fetch reference files and the trip files for `months`. Safe to re-run."""
    paths = paths or get_paths()
    client = client or RequestsClient()
    src = load_config()["source"]
    manifest = Manifest(paths.manifest_file)

    fetch_file("ref:taxi_zone_lookup", src["zone_lookup_url"],
               paths.reference_dir / "taxi_zone_lookup.csv", manifest, client,
               kind="reference", force=force, validate_parquet=False)
    fetch_file("ref:taxi_zones_shapes", src["zone_shapes_url"],
               paths.reference_dir / "taxi_zones.zip", manifest, client,
               kind="reference", force=force, validate_parquet=False)
    manifest.save()

    for ym in months:
        name = trip_file_name(src["dataset"], ym)
        fetch_file(f"trips:{ym}", trip_url(ym), paths.raw_dir / name, manifest, client,
                   kind="trips", month=ym, force=force)
        manifest.save()  # persist after every month so an interruption loses nothing
    return manifest


def discover_new_months(after: str, client: HttpClient | None = None, max_probe: int = 12) -> list[str]:
    """Probe the CDN for months published after `after` (stops at first gap)."""
    from citypulse.config import next_month

    client = client or RequestsClient()
    found = []
    ym = next_month(after)
    for _ in range(max_probe):
        info = client.head(trip_url(ym))
        if not info.exists:
            break
        found.append(ym)
        ym = next_month(ym)
    return found


def ingested_months(manifest: Manifest) -> list[str]:
    return sorted(
        e["month"] for e in manifest.entries().values()
        if e.get("kind") == "trips" and e.get("sha256") and e.get("status") in {"downloaded", "unchanged"}
    )


def copy_reference(paths: Paths) -> None:  # pragma: no cover - convenience
    shutil.copytree(paths.reference_dir, paths.artifacts_dir / "reference", dirs_exist_ok=True)
