"""Incoming-event ingestion (replay, sandbox and future authorized real sources)."""
from __future__ import annotations

import pandas as pd

from citypulse.config import Paths, get_paths


def valid_zone_ids(paths: Paths | None = None) -> set[int]:
    paths = paths or get_paths()
    return set(pd.read_parquet(paths.artifacts_dir / "dim_zone.parquet", columns=["zone_id"])["zone_id"].astype(int))


def open_store(paths: Paths | None = None, db_path=None):
    from citypulse.live.store import EventStore

    paths = paths or get_paths()
    return EventStore(db_path or paths.events_db, valid_zone_ids(paths))
