"""Persistent store for incoming trip events (DuckDB file) and the ingestion logic.

Outcome rules for each valid record (key = source_name + event_id):
  * new key                                  -> accepted
  * same version, identical payload          -> duplicate (ignored, counted)
  * same version, different payload          -> conflict (quarantined; stored record unchanged)
  * higher record_version                    -> correction (new version becomes current; old kept)
  * lower record_version than stored         -> rejected as stale version
A record whose pickup time is earlier than the newest pickup already stored for that source
is accepted and marked `arrived_late`; aggregates are computed from pickup time, so it lands
in the correct historical bucket.

Each batch is applied in a single transaction, so an interrupted run leaves no partial batch,
and re-running the same input is safe (everything becomes a duplicate).
"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

import duckdb
import pandas as pd

from citypulse.live.contract import (
    CONTRACT_VERSION,
    MAX_BATCH_ROWS,
    Source,
    resolve_source,
    validate,
)
from citypulse.utils.common import get_logger, utc_now_iso

log = get_logger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  source_mode VARCHAR NOT NULL, source_name VARCHAR NOT NULL, event_id VARCHAR NOT NULL,
  record_version INTEGER NOT NULL, pickup_ts TIMESTAMP NOT NULL, dropoff_ts TIMESTAMP NOT NULL,
  pu_location_id INTEGER NOT NULL, do_location_id INTEGER NOT NULL,
  trip_distance DOUBLE, fare_amount DOUBLE, total_amount DOUBLE, passenger_count INTEGER,
  payload_hash VARCHAR NOT NULL, is_current BOOLEAN NOT NULL, arrived_late BOOLEAN NOT NULL,
  ingested_at TIMESTAMP NOT NULL, batch_id VARCHAR NOT NULL,
  PRIMARY KEY (source_name, event_id, record_version)
);
CREATE TABLE IF NOT EXISTS rejected_events (
  batch_id VARCHAR, source_mode VARCHAR, source_name VARCHAR, row_number INTEGER,
  event_id VARCHAR, reason VARCHAR, received_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS conflicts (
  batch_id VARCHAR, source_mode VARCHAR, source_name VARCHAR, event_id VARCHAR,
  record_version INTEGER, stored_hash VARCHAR, incoming_hash VARCHAR, received_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS ingestion_runs (
  batch_id VARCHAR PRIMARY KEY, source_mode VARCHAR, source_name VARCHAR, input_name VARCHAR,
  started_at TIMESTAMP, finished_at TIMESTAMP, received INTEGER, accepted INTEGER,
  corrections INTEGER, duplicates INTEGER, conflicts INTEGER, rejected INTEGER,
  late INTEGER, status VARCHAR, error VARCHAR, contract_version INTEGER
);
CREATE TABLE IF NOT EXISTS replay_state (
  replay_id VARCHAR PRIMARY KEY, cursor_position BIGINT, total_events BIGINT, updated_at TIMESTAMP
);
"""

EVENT_COLS = ["source_mode", "source_name", "event_id", "record_version", "pickup_ts", "dropoff_ts",
              "pu_location_id", "do_location_id", "trip_distance", "fare_amount", "total_amount",
              "passenger_count", "payload_hash", "is_current", "arrived_late", "ingested_at", "batch_id"]


@dataclass
class IngestResult:
    batch_id: str
    source_name: str
    source_mode: str
    received: int = 0
    accepted: int = 0
    corrections: int = 0
    duplicates: int = 0
    conflicts: int = 0
    rejected: int = 0
    late: int = 0
    status: str = "ok"
    error: str | None = None
    reject_reasons: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


class EventStore:
    def __init__(self, db_path: Path | str, valid_zone_ids: set[int]):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.valid_zone_ids = set(valid_zone_ids)
        self.con = duckdb.connect(self.db_path)
        self._x(SCHEMA)

    def _x(self, sql: str, params: list | None = None) -> None:
        """Execute a statement and consume its result (DuckDB 2 requires this before reuse)."""
        self.con.execute(sql, params or []).fetchall()

    def close(self) -> None:
        self.con.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------------ ingestion
    def ingest_dataframe(self, raw: pd.DataFrame, source_name: str, input_name: str = "dataframe",
                         source: Source | None = None) -> IngestResult:
        source = source or resolve_source(source_name)
        res = IngestResult(batch_id=uuid.uuid4().hex[:12], source_name=source.name, source_mode=source.mode)
        started = utc_now_iso()
        res.received = len(raw)
        if len(raw) > MAX_BATCH_ROWS:
            res.status, res.error = "failed", f"batch has {len(raw)} rows; limit is {MAX_BATCH_ROWS}"
            res.rejected = len(raw)
            self._log_run(res, input_name, started)
            return res

        valid, rejected = validate(raw, self.valid_zone_ids)
        now = pd.Timestamp(utc_now_iso()).tz_localize(None)
        self._x("BEGIN TRANSACTION")
        try:
            # 1. Within-batch exact repeats -> duplicates; same key+version, different payload -> conflict.
            valid = valid.sort_values("row_number")
            same = valid.duplicated(["event_id", "record_version", "payload_hash"], keep="first")
            res.duplicates += int(same.sum())
            valid = valid[~same]
            clash = valid.duplicated(["event_id", "record_version"], keep="first")
            conflict_frames = [valid[clash].assign(stored_hash="(earlier row in same batch)")]
            valid = valid[~clash]
            stale_frames = []

            # 2. Apply versions in rounds (lowest version of each event first), so a v1 and its
            #    v2 correction arriving in the same batch end with v2 current and v1 as history.
            rounds = []
            if len(valid):
                valid = valid.assign(_round=valid.groupby("event_id")["record_version"].rank(method="dense").astype(int))
                rounds = valid.groupby("_round", sort=True)
            for _, part in rounds:
                stale, conflicts = self._apply_round(part.drop(columns="_round"), source, res, now)
                stale_frames.append(stale)
                conflict_frames.append(conflicts)

            conflicts = pd.concat(conflict_frames, ignore_index=True)
            res.conflicts = len(conflicts)
            if len(conflicts):
                cdf = pd.DataFrame({
                    "batch_id": res.batch_id, "source_mode": source.mode, "source_name": source.name,
                    "event_id": conflicts["event_id"].astype(str), "record_version": conflicts["record_version"].astype(int),
                    "stored_hash": conflicts["stored_hash"].astype(str), "incoming_hash": conflicts["payload_hash"].astype(str),
                    "received_at": now,
                })
                self.con.register("cdf", cdf)
                self._x("INSERT INTO conflicts SELECT * FROM cdf")
                self.con.unregister("cdf")

            stale_rows = pd.concat(stale_frames, ignore_index=True) if stale_frames else pd.DataFrame()
            rej_parts = [rejected[["row_number", "reason"]].assign(
                event_id=rejected["event_id"] if "event_id" in rejected else pd.NA)]
            if len(stale_rows):
                rej_parts.append(stale_rows.assign(reason="record_version older than stored version")[
                    ["row_number", "reason", "event_id"]])
            rej_all = pd.concat(rej_parts, ignore_index=True)
            res.rejected = len(rej_all)
            res.reject_reasons = rej_all["reason"].value_counts().to_dict() if len(rej_all) else {}
            if len(rej_all):
                rdf = pd.DataFrame({
                    "batch_id": res.batch_id, "source_mode": source.mode, "source_name": source.name,
                    "row_number": rej_all["row_number"].astype(int), "event_id": rej_all["event_id"].astype("string"),
                    "reason": rej_all["reason"].astype(str), "received_at": now,
                })
                self.con.register("rdf", rdf)
                self._x("INSERT INTO rejected_events SELECT * FROM rdf")
                self.con.unregister("rdf")

            if res.rejected == res.received and res.received > 0:
                res.status = "all_rejected"
            self._log_run(res, input_name, started)
            self._x("COMMIT")
        except Exception as exc:
            self._x("ROLLBACK")
            log.exception("Ingestion failed; batch rolled back")
            res.status, res.error = "failed", str(exc)
            self._log_run(res, input_name, started)
            raise
        log.info("Batch %s [%s/%s]: received %d, accepted %d, corrections %d, duplicates %d, conflicts %d, rejected %d",
                 res.batch_id, source.mode, source.name, res.received, res.accepted, res.corrections,
                 res.duplicates, res.conflicts, res.rejected)
        return res

    def _apply_round(self, part: pd.DataFrame, source: Source, res: IngestResult,
                     now: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Classify one round (at most one row per event_id) against stored current versions."""
        stored = self._current_versions(source.name, part["event_id"].astype(str).tolist())
        merged = part.merge(stored, on="event_id", how="left")
        is_new = merged["stored_version"].isna()
        same_ver = (merged["stored_version"] == merged["record_version"]).fillna(False).astype(bool)
        same_hash = (merged["stored_hash"] == merged["payload_hash"]).fillna(False).astype(bool)
        newer = (merged["record_version"] > merged["stored_version"]).fillna(False).astype(bool)
        older = (merged["record_version"] < merged["stored_version"]).fillna(False).astype(bool)
        res.duplicates += int((same_ver & same_hash).sum())
        conflicts = merged[same_ver & ~same_hash]
        stale = merged[older]
        if len(stale):
            # An older version identical to one already kept in history is a re-send (duplicate),
            # not a stale correction.
            hist = self._all_versions(source.name, stale["event_id"].astype(str).tolist())
            known = stale.merge(hist, on=["event_id", "record_version", "payload_hash"], how="left", indicator=True)
            is_known = (known["_merge"] == "both").to_numpy()
            res.duplicates += int(is_known.sum())
            stale = stale[~is_known]

        to_insert = merged[is_new | newer].copy()
        if len(to_insert):
            latest = self.con.execute(
                "SELECT max(pickup_ts) FROM events WHERE source_name = ?", [source.name]).fetchall()[0][0]
            # "Late" applies to new events whose pickup precedes the newest stored pickup;
            # corrections are tracked separately and never flagged late.
            first_seen = to_insert["stored_version"].isna()
            to_insert["arrived_late"] = (first_seen & (to_insert["pickup_ts"] < latest)) if latest is not None else False
            to_insert = to_insert.assign(source_mode=source.mode, source_name=source.name,
                                         is_current=True, ingested_at=now, batch_id=res.batch_id)
            corr_ids = to_insert.loc[newer[is_new | newer].to_numpy(), "event_id"]
            if len(corr_ids):
                self.con.register("corr_ids", pd.DataFrame({"event_id": corr_ids.astype(str)}))
                self._x("UPDATE events SET is_current = FALSE WHERE source_name = ? "
                        "AND is_current AND event_id IN (SELECT event_id FROM corr_ids)", [source.name])
                self.con.unregister("corr_ids")
            ins = to_insert[EVENT_COLS].copy()
            ins["event_id"] = ins["event_id"].astype(str)
            self.con.register("ins", ins)
            self._x(f"INSERT INTO events SELECT {', '.join(EVENT_COLS)} FROM ins")
            self.con.unregister("ins")
            res.corrections += len(corr_ids)
            res.accepted += int(len(to_insert)) - len(corr_ids)
            res.late += int(pd.Series(to_insert["arrived_late"]).sum())
        return stale, conflicts

    def ingest_file(self, path: Path | str, source_name: str) -> IngestResult:
        path = Path(path)
        source = resolve_source(source_name)
        try:
            if path.suffix.lower() == ".csv":
                raw = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
            elif path.suffix.lower() == ".parquet":
                raw = pd.read_parquet(path)
            else:
                raise ValueError(f"unsupported file type '{path.suffix}' (use .csv or .parquet)")
        except Exception as exc:  # malformed / unreadable input
            res = IngestResult(batch_id=uuid.uuid4().hex[:12], source_name=source.name, source_mode=source.mode,
                               status="failed", error=f"could not read input: {exc}")
            self._log_run(res, path.name, utc_now_iso())
            return res
        return self.ingest_dataframe(raw, source_name, input_name=path.name, source=source)

    # ------------------------------------------------------------------ helpers
    def _current_versions(self, source_name: str, event_ids: list[str]) -> pd.DataFrame:
        if not event_ids:
            return pd.DataFrame({"event_id": pd.Series(dtype="string"), "stored_version": pd.Series(dtype="Int64"),
                                 "stored_hash": pd.Series(dtype="string")})
        self.con.register("ids", pd.DataFrame({"event_id": pd.Series(event_ids, dtype=str)}))
        df = self.con.execute(
            """SELECT e.event_id, e.record_version AS stored_version, e.payload_hash AS stored_hash
               FROM events e JOIN ids USING (event_id)
               WHERE e.source_name = ? AND e.is_current""", [source_name]).df()
        self.con.unregister("ids")
        df["event_id"] = df["event_id"].astype("string")
        df["stored_version"] = df["stored_version"].astype("Int64")
        return df

    def _all_versions(self, source_name: str, event_ids: list[str]) -> pd.DataFrame:
        self.con.register("ids", pd.DataFrame({"event_id": pd.Series(event_ids, dtype=str)}))
        df = self.con.execute(
            """SELECT e.event_id, e.record_version, e.payload_hash FROM events e JOIN ids USING (event_id)
               WHERE e.source_name = ?""", [source_name]).df()
        self.con.unregister("ids")
        df["event_id"] = df["event_id"].astype("string")
        df["record_version"] = df["record_version"].astype("Int64")
        return df

    def _log_run(self, res: IngestResult, input_name: str, started: str) -> None:
        self._x(
            "INSERT INTO ingestion_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [res.batch_id, res.source_mode, res.source_name, input_name,
             pd.Timestamp(started).tz_localize(None), pd.Timestamp(utc_now_iso()).tz_localize(None),
             res.received, res.accepted, res.corrections, res.duplicates, res.conflicts, res.rejected,
             res.late, res.status, res.error, CONTRACT_VERSION])

    # ------------------------------------------------------------------ replay cursor
    def get_cursor(self, replay_id: str) -> int:
        rows = self.con.execute("SELECT cursor_position FROM replay_state WHERE replay_id = ?", [replay_id]).fetchall()
        return int(rows[0][0]) if rows else 0

    def set_cursor(self, replay_id: str, position: int, total: int) -> None:
        self._x(
            """INSERT INTO replay_state VALUES (?, ?, ?, ?)
               ON CONFLICT (replay_id) DO UPDATE SET cursor_position = excluded.cursor_position,
               total_events = excluded.total_events, updated_at = excluded.updated_at""",
            [replay_id, position, total, pd.Timestamp(utc_now_iso()).tz_localize(None)])

    # ------------------------------------------------------------------ read side
    def status(self) -> dict:
        q = self.con.execute
        totals = q("""SELECT source_mode, source_name, count(*) FILTER (WHERE is_current) AS current_events,
                             max(pickup_ts) AS latest_event_ts, max(ingested_at) AS last_ingested_at
                      FROM events GROUP BY ALL ORDER BY 1, 2""").df()
        runs = q("""SELECT source_mode, source_name, sum(received) received, sum(accepted) accepted,
                           sum(corrections) corrections, sum(duplicates) duplicates, sum(conflicts) conflicts,
                           sum(rejected) rejected, sum(late) late, count(*) batches,
                           max(finished_at) FILTER (WHERE status IN ('ok','all_rejected')) AS last_success
                    FROM ingestion_runs GROUP BY ALL ORDER BY 1, 2""").df()
        return {"by_source": totals, "runs": runs}

    def recent_runs(self, limit: int = 20) -> pd.DataFrame:
        return self.con.execute("SELECT * FROM ingestion_runs ORDER BY finished_at DESC LIMIT ?", [limit]).df()

    def current_events(self, source_mode: str | None = None) -> pd.DataFrame:
        sql = "SELECT * FROM events WHERE is_current"
        params: list = []
        if source_mode:
            sql += " AND source_mode = ?"
            params.append(source_mode)
        return self.con.execute(sql, params).df()

    def reset_source(self, source_name: str) -> None:
        """Delete all stored data for one source (used to restart a replay demo)."""
        for t in ("events", "rejected_events", "conflicts", "ingestion_runs"):
            self._x(f"DELETE FROM {t} WHERE source_name = ?", [source_name])
        self._x("DELETE FROM replay_state WHERE replay_id = ?", [source_name])
