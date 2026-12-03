# Verification Report

What was checked, how, and the outcome. Run on 2026-12-03 on Windows 11 with Python 3.11.9,
Docker Desktop and Power BI Desktop (Microsoft Store). "Not verified" means exactly that.

## Summary

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | Real public data, with provenance | ✅ Verified | 18 official TLC files; SHA-256, size, Last-Modified and row counts in `artifacts/metadata/source_manifest.json` |
| 2 | Cleaning keeps every row, with flags | ✅ Verified | 71,103,975 rows in = 71,103,975 rows out; `test_rows_are_never_dropped` |
| 3 | Star schema reconciles | ✅ Verified | 15/15 checks pass (`warehouse_summary.json`). Failing checks now block export (`test_failed_reconciliation_blocks_export`) |
| 4 | SQL analysis | ✅ Verified | 8 queries → `reports/sql_results/*.csv` |
| 5 | Power BI model and DAX | ✅ Verified in Power BI Desktop | 25/25 DAX-vs-SQL checks (`powerbi/validation/validation_results.json`); 6 pages rendered (`docs/screenshots/powerbi_*.png`) |
| 6 | Forecast beats baselines, no leakage | ✅ Verified | Test WAPE 8.49% vs 13.59%; selection on validation only; leakage unit test |
| 7 | Allocation scenario | ✅ Verified (as a hypothetical) | 16 unit tests; labelled as illustration in the app and docs |
| 8 | Data contract and ingestion | ✅ Verified | 13 tests; sandbox and replay runs (below) |
| 9 | Historical replay labelled honestly | ✅ Verified | Label visible in `docs/screenshots/incoming_after_batch.png` |
| 10 | Monthly refresh | ✅ Verified | Real run: 18 files unchanged, 2026-10 probed and not yet published, reconciliation passed (`refresh_status.json`) |
| 11 | Streamlit app (7 pages) | ✅ Verified locally and in Docker | AppTest (10 tests) and Playwright: 7 pages, 0 exceptions |
| 12 | Test suite | ✅ 93 passed | `python -m pytest`: 93 passed in 13.95 s (final run) |
| 13 | Docker | ✅ Verified locally | Image built; `healthy`; non-root user; HTTP 200 |
| 14 | GitHub Actions | ⚠️ Not verified | Workflow written; never run (no remote repository) |
| 15 | Public deployment | ❌ Not done | Needs the owner's GitHub and Streamlit accounts and authorisation |
| 16 | Power BI Service publish | ❌ Not done | Needs a Power BI account; not requested |

## Details

### Data and warehouse

- `prepare_data.py`: 18 months, 265 s; 65,455,099 eligible rows (92.06%).
- `build_warehouse.py`: about 45 s; all 15 reconciliation checks passed, including trip counts per
  aggregate, join inflation, orphan keys, duplicate keys, and fare sums equal to the cent
  (137,014,575,061 cents).
- `refresh_data.py` (default mode, about 42 s):
  - re-validated 18 trip files and the 2 zone files (unchanged);
  - probed 2026-10 (not published);
  - rebuilt and reconciled successfully.

### Power BI

- Generated: 9 tables, 9 relationships, 33 measures, 6 pages.
- Opened in Power BI Desktop and refreshed through the local Analysis Services endpoint.
  Total Trips was 65,455,099 and FactHourlyPickups had 2,027,680 rows.
- `validate_powerbi.py` passed 25 of 25 checks:
  - totals and averages;
  - trips by month;
  - MoM, YoY and the blank multi-month MoM;
  - Queens pickups;
  - a September-2026 hour-18 count;
  - top pickup zone;
  - weekend share;
  - weekday 18:00 average per day;
  - Brooklyn drop-offs;
  - the top zone pair;
  - the September-2026 median duration;
  - days in February 2026;
  - JFK share;
  - model, seasonal-naive, previous-day and JFK WAPE;
  - August forecast actuals.
- Issues found during visual review and fixed:
  - meaningless MoM/YoY on the Total row;
  - the zone-pair table failing on duplicate column names;
  - clipped text and columns.
- Screenshot provenance is in `docs/screenshots/README.md`. Pages 4–5 were captured one generator
  revision before two small layout changes (a wider table and an added caution paragraph). The
  final re-capture was stopped because the Power BI window had been minimized while the machine
  was in use.

### Forecast

| Method (test, 18,768 zone-days) | WAPE % | MAE |
|---|---:|---:|
| Model (HistGradientBoosting, Poisson) | 8.49 | 45.79 |
| Same day last week | 13.59 | 73.30 |
| Previous day | 17.78 | 95.91 |
| 7-day moving average | 18.43 | 99.42 |

The model was selected on the validation period (Apr–Jun 2026) and the test period (Jul–Sep 2026)
was scored once. The next-day forecast for 2026-10-01 cannot be checked until TLC publishes
October 2026.

### Ingestion

| Run | Received | Accepted | Corrections | Duplicates | Conflicts | Rejected | Late |
|---|---:|---:|---:|---:|---:|---:|---:|
| Sandbox file, first run | 12 | 4 | 1 | 1 | 1 | 5 | 0 |
| Same file again | 12 | 0 | 0 | 6 | 1 | 5 | 0 |
| Late-event file | 1 | 1 | 0 | 0 | 0 | 0 | 1 |
| Replay, 5 CLI batches of 500 | 2,500 | 2,500 | 0 | 0 | 0 | 0 | 0 |
| Replay in the browser (Docker), 1 batch | 250 | 250 | 0 | 0 | 0 | 0 | 0 |

The browser click changed the dashboard: replay trips 0 → 250, and Upper East Side South pickups
0 → 18.

### App performance (local)

| Measure | Value |
|---|---|
| Container start to healthy | about 2–4 s |
| Page load (Docker, headless Chromium, first visit) | 2.2–5.2 s per page |
| Container memory after visiting all pages | 248 MiB |
| Artifacts shipped with the app | 49 MB (largest file 33 MB) |
| Docker image size | 1.39 GB |

These are single-user local measurements, not load tests.

### Privacy and secrets

- Searched the project (excluding `.venv`) for secrets, tokens, passwords, the owner's name and
  e-mail, and absolute user paths. No secrets were found.
- The only personal path was the Power BI `DataFolder` parameter. The committed project was
  regenerated with the placeholder `C:\path\to\CityPulse\artifacts`.
- `.gitignore` excludes `.env`, `.streamlit/secrets.toml`, Power BI cache and local settings,
  raw data and DuckDB files.

## Not verified / outstanding

1. GitHub Actions run: needs a pushed repository.
2. Public deployment URL: needs the owner's accounts and authorisation.
3. Fresh Power BI screenshots of pages 4–5 after the final layout tweak.
4. Accuracy of the forward forecast for 2026-10-01: needs the October 2026 TLC file.
