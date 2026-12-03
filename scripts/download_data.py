"""Download the configured TLC months and reference files.

Usage (from project root):
    python scripts/download_data.py            # configured period
    python scripts/download_data.py --force    # re-download everything
"""
import argparse

import _bootstrap  # noqa: F401
from citypulse.config import configured_months
from citypulse.ingestion.sources import acquire, ingested_months


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    manifest = acquire(configured_months(), force=args.force)
    months = ingested_months(manifest)
    failed = [k for k, e in manifest.entries().items() if e.get("status") not in {"downloaded", "unchanged"}]
    print(f"Months available locally: {len(months)} ({months[0] if months else '-'} .. {months[-1] if months else '-'})")
    if failed:
        print("Problems:", failed)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
