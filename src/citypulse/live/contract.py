"""Incoming trip-event data contract (v1) and validation.

Required fields
  event_id        string, 1..128 chars, unique per source (with record_version)
  pickup_ts       datetime. Naive values are NYC local time; values with an offset are
                  converted to NYC local time.
  dropoff_ts      datetime, same rules, must be after pickup_ts and within 6 hours
  pu_location_id  integer NYC TLC taxi-zone id present in the official lookup
  do_location_id  integer NYC TLC taxi-zone id present in the official lookup

Optional fields
  trip_distance   miles, 0 < x <= 100
  fare_amount     USD, 0 < x <= 1000
  total_amount    USD, 0 < x <= 1500
  passenger_count integer 0..9
  record_version  integer >= 1 (default 1). A higher version of an existing event is a correction.

Assigned by the system (never read from the file)
  source_name, source_mode, ingested_at (UTC), batch_id, payload_hash
"""
from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from citypulse.config import ROOT

CONTRACT_VERSION = 1
REQUIRED = ["event_id", "pickup_ts", "dropoff_ts", "pu_location_id", "do_location_id"]
OPTIONAL = ["trip_distance", "fare_amount", "total_amount", "passenger_count", "record_version"]
HASHED = REQUIRED + OPTIONAL
MAX_BATCH_ROWS = 100_000
NYC_TZ = "America/New_York"
VALID_MODES = {"replay", "sandbox", "real"}


@dataclass(frozen=True)
class Source:
    name: str
    mode: str
    zone_system: str
    description: str


def load_sources(path: Path | None = None) -> dict[str, Source]:
    with open(path or ROOT / "config" / "sources.toml", "rb") as fh:
        raw = tomllib.load(fh).get("sources", {})
    return {k: Source(k, v["mode"], v["zone_system"], v.get("description", "")) for k, v in raw.items()}


def resolve_source(name: str, sources: dict[str, Source] | None = None) -> Source:
    sources = sources or load_sources()
    if name not in sources:
        raise ValueError(f"Unknown source '{name}'. Register it in config/sources.toml first.")
    src = sources[name]
    if src.mode not in VALID_MODES:
        raise ValueError(f"Source '{name}' has invalid mode '{src.mode}'.")
    if src.zone_system != "nyc_tlc_taxi_zones":
        raise ValueError(f"Source '{name}' uses zone system '{src.zone_system}', which has no zone dimension yet.")
    return src


def _to_nyc_local(s: pd.Series) -> pd.Series:
    """Parse datetimes; tz-aware values are converted to NYC local, then made naive."""
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[us]")
    if s.empty:
        return out
    if pd.api.types.is_datetime64_any_dtype(s):
        parsed = s
        if getattr(parsed.dt, "tz", None) is not None:
            parsed = parsed.dt.tz_convert(NYC_TZ).dt.tz_localize(None)
        return parsed.astype("datetime64[us]")
    txt = s.astype("string")
    has_offset = txt.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", regex=True, na=False)
    if (~has_offset).any():
        out.loc[~has_offset] = pd.to_datetime(txt[~has_offset], errors="coerce", format="mixed")
    if has_offset.any():
        aware = pd.to_datetime(txt[has_offset], errors="coerce", utc=True, format="mixed")
        out.loc[has_offset] = aware.dt.tz_convert(NYC_TZ).dt.tz_localize(None)
    return out


def payload_hash(df: pd.DataFrame) -> pd.Series:
    cols = df[HASHED].astype("string").fillna("<NA>")
    joined = cols.agg("|".join, axis=1)
    return joined.map(lambda x: hashlib.sha256(x.encode()).hexdigest()[:32])


def validate(raw: pd.DataFrame, valid_zone_ids: set[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (valid_rows, rejected_rows). Rejected rows carry a `reason` column."""
    df = raw.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    df["row_number"] = np.arange(1, len(df) + 1)
    missing_cols = [c for c in REQUIRED if c not in df.columns]
    if missing_cols:
        rej = df.assign(reason=f"missing required column(s): {', '.join(missing_cols)}")
        return df.iloc[0:0], rej
    for c in OPTIONAL:
        if c not in df.columns:
            df[c] = pd.NA

    reasons = pd.Series("", index=df.index, dtype="object")

    def flag(mask: pd.Series, msg: str) -> None:
        mask = mask.fillna(False).astype(bool)
        reasons.loc[mask & (reasons == "")] = msg

    ev = df["event_id"].astype("string").str.strip()
    flag(ev.isna() | (ev == ""), "event_id missing")
    flag(ev.str.len() > 128, "event_id longer than 128 characters")
    df["event_id"] = ev

    df["pickup_ts"] = _to_nyc_local(df["pickup_ts"])
    df["dropoff_ts"] = _to_nyc_local(df["dropoff_ts"])
    flag(df["pickup_ts"].isna(), "pickup_ts missing or unparseable")
    flag(df["dropoff_ts"].isna(), "dropoff_ts missing or unparseable")
    dur = (df["dropoff_ts"] - df["pickup_ts"]).dt.total_seconds() / 60
    flag(dur <= 0, "dropoff_ts not after pickup_ts")
    flag(dur > 360, "trip longer than 6 hours")

    for col in ("pu_location_id", "do_location_id"):
        num = pd.to_numeric(df[col], errors="coerce")
        flag(num.isna() | (num % 1 != 0), f"{col} missing or not an integer")
        flag(~num.isin(list(valid_zone_ids)) & num.notna(), f"{col} is not an NYC TLC taxi-zone id")
        df[col] = num.astype("Int64")

    for col, lo, hi in (("trip_distance", 0, 100), ("fare_amount", 0, 1000), ("total_amount", 0, 1500)):
        num = pd.to_numeric(df[col], errors="coerce")
        bad_type = df[col].notna() & num.isna()
        flag(bad_type, f"{col} is not numeric")
        flag(num.notna() & ((num <= lo) | (num > hi)), f"{col} outside ({lo}, {hi}]")
        df[col] = num.astype("Float64")

    pc = pd.to_numeric(df["passenger_count"], errors="coerce")
    flag(df["passenger_count"].notna() & (pc.isna() | (pc < 0) | (pc > 9) | (pc % 1 != 0)),
         "passenger_count must be an integer 0..9")
    df["passenger_count"] = pc.astype("Int64")

    rv = pd.to_numeric(df["record_version"], errors="coerce")
    flag(df["record_version"].notna() & (rv.isna() | (rv < 1) | (rv % 1 != 0)),
         "record_version must be an integer >= 1")
    df["record_version"] = rv.fillna(1).astype("Int64")

    bad = reasons != ""
    rejected = raw.copy().assign(row_number=df["row_number"].to_numpy(), reason=reasons.to_numpy())[bad.to_numpy()]
    valid = df[~bad].copy()
    valid["payload_hash"] = payload_hash(valid) if len(valid) else pd.Series(dtype="string")
    return valid, rejected
