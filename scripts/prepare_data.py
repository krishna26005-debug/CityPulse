"""Clean downloaded TLC months and build zone reference artifacts.

Usage (from project root):
    python scripts/prepare_data.py           # incremental: only new/changed months
    python scripts/prepare_data.py --force   # rebuild every month
"""
import argparse
import shutil

import _bootstrap  # noqa: F401
from citypulse.cleaning.pipeline import prepare
from citypulse.config import get_paths
from citypulse.ingestion.zones import build_geojson, load_zone_lookup


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    paths = get_paths()

    zones = load_zone_lookup(paths.reference_dir / "taxi_zone_lookup.csv")
    (paths.artifacts_dir).mkdir(parents=True, exist_ok=True)
    zones.to_parquet(paths.artifacts_dir / "dim_zone.parquet", index=False)
    geo_out = paths.artifacts_dir / "taxi_zones.geojson"
    if args.force or not geo_out.exists():
        build_geojson(paths.reference_dir / "taxi_zones.zip", geo_out)
    shutil.copy2(paths.reference_dir / "taxi_zone_lookup.csv", paths.artifacts_dir / "taxi_zone_lookup.csv")

    result = prepare(paths, force=args.force)
    print(f"Months in scope: {len(result['months'])}  processed: {len(result['processed'])}  "
          f"skipped (unchanged): {len(result['skipped'])}")


if __name__ == "__main__":
    main()
