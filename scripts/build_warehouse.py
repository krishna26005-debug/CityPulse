"""Build the DuckDB analytical model, run reconciliation, export app/Power BI artifacts.

Usage: python scripts/build_warehouse.py
"""
import _bootstrap  # noqa: F401
from citypulse.analytics.warehouse import build_warehouse


def main() -> None:
    s = build_warehouse()
    t = s["totals"]
    print(f"Period {s['period_start']} .. {s['period_end']} ({len(s['months'])} months)")
    print(f"Source rows {t['source_rows']:,} | eligible trips {t['eligible_trips']:,} | "
          f"pickup zones {t['pickup_zones']} | drop-off zones {t['dropoff_zones']}")
    for c in s["reconciliation"]:
        print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['check_name']}: expected {c['expected']:,} actual {c['actual']:,}")
    if not s["reconciliation_passed"]:
        raise SystemExit("Reconciliation failed")


if __name__ == "__main__":
    main()
