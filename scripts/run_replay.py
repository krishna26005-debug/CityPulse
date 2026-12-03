"""Historical replay: feed official TLC trips through the ingestion path in batches.

Usage:
    python scripts/run_replay.py --batches 5 --batch-size 500             # five batches now
    python scripts/run_replay.py --batch-size 200 --interval 10           # one batch every 10 s until done
    python scripts/run_replay.py --status                                 # show counts only
    python scripts/run_replay.py --reset                                  # clear replay data and restart

Replayed trips keep their historical timestamps. This is simulated live ingestion,
not current NYC taxi activity.
"""
import argparse

import _bootstrap  # noqa: F401
from citypulse.live import open_store
from citypulse.live.replay import REPLAY_SOURCE, load_replay_events, replay_batches


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch-size", type=int, default=500)
    ap.add_argument("--batches", type=int, default=None, help="number of batches (default: until done)")
    ap.add_argument("--interval", type=float, default=0.0, help="seconds between batches")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    events = load_replay_events()
    with open_store() as store:
        if args.reset:
            store.reset_source(REPLAY_SOURCE)
            print("Replay data cleared.")
            return
        if not args.status:
            results = replay_batches(store, events, args.batch_size, args.batches, args.interval)
            print(f"Batches sent this run: {len(results)}; accepted {sum(r.accepted for r in results)}, "
                  f"duplicates {sum(r.duplicates for r in results)}, rejected {sum(r.rejected for r in results)}")
        print(f"Replay cursor: {store.get_cursor(REPLAY_SOURCE)} / {len(events)}")
        print(store.status()["runs"].to_string(index=False))


if __name__ == "__main__":
    main()
