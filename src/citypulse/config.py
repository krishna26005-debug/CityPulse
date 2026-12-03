"""Central configuration: paths and pipeline settings.

Every path is derived from the project root, so the code has no machine-specific
absolute paths. Heavy data can be redirected with the CITYPULSE_DATA_DIR environment
variable (useful when the repository lives inside a cloud-synced folder).
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = ROOT / "config" / "pipeline.toml"


@dataclass(frozen=True)
class Paths:
    root: Path
    data_dir: Path
    raw_dir: Path
    reference_dir: Path
    processed_dir: Path
    warehouse_db: Path
    artifacts_dir: Path
    metadata_dir: Path
    events_db: Path
    logs_dir: Path

    @property
    def manifest_file(self) -> Path:
        return self.metadata_dir / "source_manifest.json"

    @property
    def refresh_status_file(self) -> Path:
        return self.metadata_dir / "refresh_status.json"


def get_paths() -> Paths:
    data_dir = Path(os.environ.get("CITYPULSE_DATA_DIR", ROOT / "data")).resolve()
    artifacts = ROOT / "artifacts"
    events_db = Path(os.environ.get("CITYPULSE_EVENTS_DB", data_dir / "live" / "events.duckdb"))
    return Paths(
        root=ROOT,
        data_dir=data_dir,
        raw_dir=data_dir / "raw",
        reference_dir=data_dir / "reference",
        processed_dir=data_dir / "processed",
        warehouse_db=data_dir / "warehouse" / "citypulse.duckdb",
        artifacts_dir=artifacts,
        metadata_dir=artifacts / "metadata",
        events_db=events_db,
        logs_dir=data_dir / "logs",
    )


@lru_cache(maxsize=1)
def load_config() -> dict:
    with open(CONFIG_FILE, "rb") as fh:
        return tomllib.load(fh)


def month_range(start: str, end: str) -> list[str]:
    """Inclusive list of YYYY-MM strings."""
    y, m = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    out = []
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def next_month(ym: str) -> str:
    y, m = map(int, ym.split("-"))
    return f"{y + (m == 12):04d}-{(m % 12) + 1:02d}"


def month_start(ym: str) -> date:
    y, m = map(int, ym.split("-"))
    return date(y, m, 1)


def configured_months() -> list[str]:
    cfg = load_config()["period"]
    return month_range(cfg["start_month"], cfg["end_month"])
