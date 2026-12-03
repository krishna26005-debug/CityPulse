"""Historical replay: re-send a fixed subset of official TLC trips through the normal
ingestion path in small batches, to demonstrate how the dashboard reacts to new events.

Replayed events keep their ORIGINAL historical pickup timestamps; only the ingestion
time is current. This is simulated live ingestion, not current NYC taxi activity.
"""
from __future__ import annotations

import time
from pathlib import Path

import duckdb
import pandas as pd

from citypulse.config import Paths, get_paths
from citypulse.live.store import EventStore, IngestResult
from citypulse.utils.common import get_logger

log = get_logger(__name__)

REPLAY_SOURCE = "tlc-yellow-replay"
REPLAY_FILE = "replay/replay_events.parquet"


def build_replay_set(paths: Paths, day: str, start_hour: int, end_hour: int) -> Path:
    """Extract eligible trips for one historical window into the replay artifact."""
    src = (paths.processed_dir / "trips" / f"month={day[:7]}" / "trips.parquet").as_posix()
    out = paths.artifacts_dir / REPLAY_FILE
    out.parent.mkdir(parents=True, exist_ok=True)
    duckdb.sql(f"""
        COPY (
          SELECT trip_key AS event_id, pickup_ts, dropoff_ts, pu_location_id, do_location_id,
                 trip_distance, fare_amount, total_amount, CAST(passenger_count AS INTEGER) AS passenger_count
          FROM read_parquet('{src}')
          WHERE is_eligible AND pickup_date = DATE '{day}'
            AND pickup_hour >= {start_hour} AND pickup_hour < {end_hour}
          ORDER BY pickup_ts, trip_key
        ) TO '{out.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)
    """)
    return out


def load_replay_events(paths: Paths | None = None) -> pd.DataFrame:
    paths = paths or get_paths()
    return pd.read_parquet(paths.artifacts_dir / REPLAY_FILE)


def replay_batches(store: EventStore, events: pd.DataFrame, batch_size: int = 500,
                   max_batches: int | None = None, interval_s: float = 0.0) -> list[IngestResult]:
    """Ingest the next batches after the stored cursor. Safe to stop and restart."""
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    results = []
    total = len(events)
    done = 0
    while max_batches is None or done < max_batches:
        cursor = store.get_cursor(REPLAY_SOURCE)
        if cursor >= total:
            log.info("Replay complete (%d/%d events sent)", cursor, total)
            break
        batch = events.iloc[cursor: cursor + batch_size]
        res = store.ingest_dataframe(batch, REPLAY_SOURCE, input_name=f"replay[{cursor}:{cursor + len(batch)}]")
        # Cursor advances only after the batch committed; if we crash before this line, the
        # batch is re-sent on restart and its events are counted as duplicates, not twice.
        store.set_cursor(REPLAY_SOURCE, cursor + len(batch), total)
        results.append(res)
        done += 1
        if interval_s and (max_batches is None or done < max_batches):
            time.sleep(interval_s)
    return results
