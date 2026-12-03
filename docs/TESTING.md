# Testing

## Run

```
pip install -r requirements-dev.txt
python -m pytest            # pytest.ini: testpaths=tests, pythonpath=src tests app
```

**Latest run (2026-12-03, Windows 11, Python 3.11.9): 93 passed in 13.95 s.**

- Tests use small synthetic Parquet fixtures (`tests/conftest.py`) and the committed `artifacts/`.
- They need no network, no raw TLC data and no Power BI.
- HTTP is replaced by a fake client.

## What is covered

| File | Tests | Covers |
|---|---:|---|
| test_sources.py | 10 | Download metadata in the manifest; idempotent re-run; missing remote file; failed download leaves no partial file; invalid Parquet and size mismatch rejected; changed upstream file detected (validators); corrupted local file re-downloaded; new-month discovery stops at a gap; only successful months count as ingested |
| test_cleaning.py | 22 | Each exclusion flag; unknown zones kept and labelled; passenger count informational; exact duplicates flagged while similar trips are kept; refund rows do not remove the original; midnight-crossing trips; **DST spring-forward duration** and DST day calculation; older schema variants; rows never dropped; incremental re-processing |
| test_warehouse.py | 9 | Reconciliation passes; joins do not inflate; pickup and drop-off roles stay separate; hourly and daily aggregates; average fare uses the eligible-trip denominator; dim_date coverage and unique keys; period comparison query; unresolved SQL placeholders rejected; **failed reconciliation blocks export** |
| test_forecasting.py | 10 | Lag and rolling values; no leakage between zones; **no future leakage**; calendar and holiday features; zero-filled grid; disjoint, ordered splits; baselines equal their definitions; metrics on known values and empty/zero input; saved artifacts respect the split |
| test_allocation.py | 16 | Totals preserved; proportional to forecast; largest-remainder rounding; minimum per zone; infeasible minimum rejected; all-zero forecasts fall back to uniform; invalid inputs (parametrised) |
| test_live.py | 13 | Sandbox file outcomes; idempotent re-ingest; late event accepted and flagged; correction then stale version; conflict quarantined, not overwritten; persistence across restart; sources kept separate; unknown or unsupported sources refused; malformed files; batch size limit; time-zone offsets converted; **replay restart does not double count**; a new event changes a dashboard metric |
| test_refresh.py | 3 | Freshness states (current, stale, unknown); refresh discovers a new month and records status; refresh failure is recorded |
| test_app.py | 10 | All 7 pages render without exceptions (Streamlit AppTest); the period filter changes KPIs; an empty allocation selection shows a message; the replay button updates counters |

## Checks outside pytest

| Check | Command | Result (2026-12-03) |
|---|---|---|
| Reconciliation on the real data | `python scripts/build_warehouse.py` | 15/15 passed |
| Power BI DAX vs SQL | `python scripts/validate_powerbi.py` (Power BI Desktop open) | 25/25 passed |
| Browser check of every app page | `python scripts/capture_screenshots.py --url http://localhost:8599` | 7 pages rendered, no exceptions; replay click changed counters 0 → 250 |
| Docker image and health | `docker build -t citypulse:local .` then `docker run -p 8502:8501 citypulse:local` | Built; health `ok` about 4 s after start |
| Refresh on real files | `python scripts/refresh_data.py --no-new` | 18 files unchanged; rebuilt and reconciled in about 50 s |
| GitHub Actions (tests + docker jobs) | push to `main` | 3 runs, all successful (2026-12-03) |
| Deployed app | `python scripts/capture_screenshots.py --url "https://citypulse-nyc.streamlit.app/~/+"` | 7 pages loaded, no exceptions; replay click 0 → 250 (2026-12-04) |

## Not tested

- **Power BI Service:** publish and scheduled refresh were not attempted.
- **Load and concurrency:** the app was tested by one user locally. The event store allows a
  single writer (DuckDB); simultaneous writers retry and may wait.
- **Real live sources:** none exist for TLC data; only the replay and the synthetic sandbox are
  exercised.
