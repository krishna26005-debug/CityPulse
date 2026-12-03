# Architecture

CityPulse has two halves:

- **Offline pipeline.** Runs on a workstation, monthly. It downloads the official TLC files, cleans
  them, builds a DuckDB star schema, trains the forecast and exports small artifacts.
- **Public app.** Streamlit, Docker or Streamlit Community Cloud. It reads only the exported
  artifacts (about 49 MB) plus a small local event store. It never downloads raw data or trains models.

```
 NYC TLC CloudFront (Parquet, monthly)      TLC taxi-zone lookup + shapefile
            |                                         |
            v                                         v
  [1] download_data.py  ---- source_manifest.json (URL, size, SHA-256, Last-Modified, rows, columns)
            |  raw/*.parquet (1.0 GB, outside the repo: CITYPULSE_DATA_DIR)
            v
  [2] prepare_data.py   ---- cleaning rules v1 -> every row kept + 13 flags + is_eligible
            |  processed/trips/month=YYYY-MM/trips.parquet ; data_quality.json
            v
  [3] build_warehouse.py ---- sql/01..04  ->  warehouse/citypulse.duckdb
            |  dims, fact_trips, 6 aggregates, 15 reconciliation checks (fail = stop)
            |  exports -> artifacts/*.parquet, taxi_zones.geojson, warehouse_summary.json
            |  sql/analysis/q01..q08 -> reports/sql_results/*.csv
            v
  [4] train_forecast.py ---- features (lags/rolls/calendar), 3 candidates + 3 baselines,
            |  chronological split, select on validation, test once -> artifacts/forecast/*
            v
  [5] build_replay_set.py -- 24,222 real trips (2026-09-30 17:00-19:59) -> artifacts/replay/
            |
            +--> build_powerbi_project.py -> powerbi/CityPulse.pbip (TMDL model + PBIR report)
            |      validate_powerbi.py (25 DAX vs SQL checks, against the open Power BI model)
            |
            +--> artifacts/  ==========================>  Streamlit app (app/app.py, 7 views)
                                                           |   DuckDB queries over Parquet
  sandbox CSV / replay batches  -->  live/contract.py  -->  live/store.py (events.duckdb)
                                     (validate)            (dedup, corrections, conflicts,
                                                            late arrivals, run log, cursor)
```

`run_pipeline.py` runs steps 1–5. `refresh_data.py` is the monthly job: it probes for newly
published months, re-checks the existing files' HTTP validators, re-processes only new or changed
months, rebuilds the warehouse, re-runs the reconciliation checks, and retrains on request
(`--retrain`). It writes `artifacts/metadata/refresh_status.json`, which the app shows as
"Data current / stale / unknown".

## Components

| Path | Role |
|---|---|
| `config/pipeline.toml` | Months, URLs, cleaning thresholds, forecast split dates, freshness rule |
| `config/sources.toml` | Registered event sources (replay, sandbox); unknown sources are rejected |
| `src/citypulse/config.py` | Paths (`CITYPULSE_DATA_DIR`, `CITYPULSE_EVENTS_DB`), config loading |
| `src/citypulse/ingestion/` | Download with manifest and validation; zone lookup and GeoJSON; refresh |
| `src/citypulse/cleaning/` | Schema harmonisation, flags, DST-aware duration, incremental state |
| `src/citypulse/analytics/warehouse.py` | Runs the SQL files, reconciliation gate, exports |
| `sql/` | All modelling SQL (DuckDB dialect) and eight analysis queries |
| `src/citypulse/forecasting/` | Feature building, baselines, metrics, training and selection |
| `src/citypulse/simulation/allocation.py` | Proportional vehicle split (largest remainder) |
| `src/citypulse/live/` | Data contract, event store, replay |
| `app/` | Streamlit entry point, `views/` (7 pages), `components/` (data access, UI) |
| `scripts/` | Command-line entry points; Power BI generation, validation and capture |
| `powerbi/` | Generated Power BI Project (PBIP) and theme |
| `tests/` | pytest suite (synthetic fixtures and committed artifacts; no network) |

## Key design decisions

| Decision | Why | Trade-off |
|---|---|---|
| DuckDB over a server database | Runs SQL directly on Parquet; nothing to host; fast on 71M rows on a laptop | Single writer; not a multi-user warehouse |
| Keep every source row and flag it | Exclusions can be audited and reconciled (`source = eligible + excluded`) | Processed data is larger than a filtered copy |
| Ship aggregates, not trips, to the app | Trip-level data is ~1 GB; the aggregates are 49 MB and cover every app question | No trip-level drill-down in the app |
| Hourly × pickup-zone grain as the main fact | Smallest grain that serves all time and geography visuals (2.0M rows) | Zone-pair flows need a separate monthly fact |
| Power BI imports the same Parquet aggregates | One source of truth; DAX checked against SQL | Power BI cannot drill to single trips |
| Generated PBIP (TMDL + PBIR) | The report is reviewable text in git and reproducible | PBIR is newer; desktop features beyond the generator need manual work |
| Event store in DuckDB with a primary key on (source, event_id, version) | Idempotent re-runs; history kept for corrections | Not a streaming system; batch-at-a-time |
| Replay of historical trips instead of a "live" feed | TLC publishes no real-time trip feed; honest demonstration of the ingestion path | Clearly labelled as simulated |

## Data flow for the incoming-events path

1. A batch (CSV/Parquet file, or a replay slice) is validated against the contract
   (`live/contract.py`): required fields, types, NYC zone ids, timestamps normalised to NYC
   local time, value ranges, batch size ≤ 100,000. Invalid rows go to `rejected_events` with a
   reason; valid rows get a payload hash.
2. `EventStore.ingest_dataframe` runs in one transaction:
   - Same id, version and payload → duplicate (ignored).
   - Same id and version, different payload → conflict (logged; the stored row is kept).
   - Higher version → correction (the old row is kept as history; the new row becomes current).
   - Lower version than current → stale (ignored).
   - A first-seen event whose pickup is older than the newest pickup already stored → accepted
     and flagged `arrived_late`.
3. An `ingestion_runs` row records the counts. For replay, the cursor advances only after the
   commit, so a crash cannot double-count or skip events (tested).

## Deployment shape

- **Docker:** `python:3.11-slim`, non-root user, health check on `/_stcore/health`. The event store
  lives in `/tmp/citypulse` (ephemeral by design: demo state resets with the container).
- **Streamlit Community Cloud:** same entry point (`app/app.py`), `requirements.txt`, committed
  artifacts. See `DEPLOYMENT.md`.
