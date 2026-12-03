"""Run the full CityPulse pipeline end to end.

    python scripts/run_pipeline.py            # download -> clean -> warehouse -> forecast -> replay set -> PBI project
    python scripts/run_pipeline.py --skip-forecast

Every step is incremental/idempotent, so re-running is safe and cheap.
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def step(name: str, *args: str) -> None:
    t = time.time()
    print(f"\n=== {name} ===", flush=True)
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)
    print(f"--- {name} done in {time.time() - t:.1f}s", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-forecast", action="store_true")
    a = ap.parse_args()
    step("1/6 download official TLC files", "scripts/download_data.py")
    step("2/6 clean months + zone artifacts", "scripts/prepare_data.py")
    step("3/6 build SQL warehouse + reconcile + export", "scripts/build_warehouse.py")
    if not a.skip_forecast:
        step("4/6 train + evaluate forecasts", "scripts/train_forecast.py")
    step("5/6 build replay subset", "scripts/build_replay_set.py")
    step("6/6 record refresh status", "scripts/refresh_data.py", "--no-new")


if __name__ == "__main__":
    main()
