"""Extract the historical replay subset (default: 2026-09-30 17:00-19:59) into artifacts/replay/.

Usage: python scripts/build_replay_set.py [--day 2026-09-30] [--start-hour 17] [--end-hour 20]
"""
import argparse

import _bootstrap  # noqa: F401
import pandas as pd
from citypulse.config import get_paths
from citypulse.live.replay import build_replay_set


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="2026-09-30")
    ap.add_argument("--start-hour", type=int, default=17)
    ap.add_argument("--end-hour", type=int, default=20)
    a = ap.parse_args()
    out = build_replay_set(get_paths(), a.day, a.start_hour, a.end_hour)
    df = pd.read_parquet(out)
    print(f"Replay set: {len(df):,} events, {df.pickup_ts.min()} .. {df.pickup_ts.max()} -> {out}")


if __name__ == "__main__":
    main()
