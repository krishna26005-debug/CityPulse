"""Shared test fixtures. All trip rows built here are SYNTHETIC test fixtures, not real TLC data."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from citypulse.config import Paths  # noqa: E402

RAW_COLUMNS = ["VendorID", "tpep_pickup_datetime", "tpep_dropoff_datetime", "passenger_count", "trip_distance",
               "RatecodeID", "store_and_fwd_flag", "PULocationID", "DOLocationID", "payment_type", "fare_amount",
               "extra", "mta_tax", "tip_amount", "tolls_amount", "improvement_surcharge", "total_amount",
               "congestion_surcharge", "Airport_fee", "cbd_congestion_fee"]


def make_paths(base: Path) -> Paths:
    data = base / "data"
    art = base / "artifacts"
    p = Paths(root=base, data_dir=data, raw_dir=data / "raw", reference_dir=data / "reference",
              processed_dir=data / "processed", warehouse_db=data / "warehouse" / "test.duckdb",
              artifacts_dir=art, metadata_dir=art / "metadata", events_db=data / "live" / "events.duckdb",
              logs_dir=data / "logs")
    for d in (p.raw_dir, p.reference_dir, p.processed_dir, p.metadata_dir):
        d.mkdir(parents=True, exist_ok=True)
    return p


@pytest.fixture
def paths(tmp_path) -> Paths:
    p = make_paths(tmp_path)
    shutil.copy2(ROOT / "artifacts" / "taxi_zone_lookup.csv", p.reference_dir / "taxi_zone_lookup.csv")
    from citypulse.ingestion.zones import load_zone_lookup

    load_zone_lookup(p.reference_dir / "taxi_zone_lookup.csv").to_parquet(p.artifacts_dir / "dim_zone.parquet")
    return p


def trip(pu="2026-01-10 08:00:00", do="2026-01-10 08:20:00", pu_zone=161, do_zone=236, dist=2.0,
         fare=15.0, total=22.0, vendor=1, passengers=1.0, **extra) -> dict:
    row = {c: None for c in RAW_COLUMNS}
    row.update({"VendorID": vendor, "tpep_pickup_datetime": pd.Timestamp(pu), "tpep_dropoff_datetime": pd.Timestamp(do),
                "passenger_count": passengers, "trip_distance": dist, "RatecodeID": 1.0, "store_and_fwd_flag": "N",
                "PULocationID": pu_zone, "DOLocationID": do_zone, "payment_type": 1, "fare_amount": fare,
                "extra": 0.0, "mta_tax": 0.5, "tip_amount": 3.0, "tolls_amount": 0.0, "improvement_surcharge": 1.0,
                "total_amount": total, "congestion_surcharge": 2.5, "Airport_fee": 0.0, "cbd_congestion_fee": 0.75})
    row.update(extra)
    return row


def write_raw(path: Path, rows: list[dict], drop: tuple[str, ...] = (), rename: dict | None = None) -> Path:
    df = pd.DataFrame(rows, columns=RAW_COLUMNS).drop(columns=list(drop))
    df["tpep_pickup_datetime"] = pd.to_datetime(df["tpep_pickup_datetime"]).astype("datetime64[us]")
    df["tpep_dropoff_datetime"] = pd.to_datetime(df["tpep_dropoff_datetime"]).astype("datetime64[us]")
    if rename:
        df = df.rename(columns=rename)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path
