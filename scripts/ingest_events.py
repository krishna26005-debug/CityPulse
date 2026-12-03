"""Ingest a CSV or Parquet file of trip events that follows the CityPulse data contract.

Usage:
    python scripts/ingest_events.py data/sample/sandbox_events.csv --source sandbox
    python scripts/ingest_events.py path/to/file.parquet --source <registered-source>

The source must be registered in config/sources.toml; its mode (replay/sandbox/real)
comes from that registry, never from the file. Exit code 1 if the file could not be read.
"""
import argparse
import json

import _bootstrap  # noqa: F401
from citypulse.live import open_store


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--source", required=True)
    args = ap.parse_args()
    with open_store() as store:
        res = store.ingest_file(args.path, args.source)
    print(json.dumps(res.as_dict(), indent=2))
    if res.status == "failed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
