# CityPulse: NYC Urban Mobility Demand & Operations Analytics

An end-to-end analytics project on **71.1 million real NYC yellow-taxi trip records**
(pickup months April 2025 – September 2026, official NYC TLC data). It covers:
- data acquisition with provenance;
- auditable cleaning;
- a DuckDB star schema with reconciliation checks;
- SQL analysis;
- a Power BI report validated against SQL;
- next-day zone forecasts evaluated against baselines;
- a hypothetical fleet-allocation scenario;
- a batch ingestion path for new trip events;
- a Streamlit web app.

> **Data honesty.** TLC publishes trip records monthly with a delay, so CityPulse shows
> **historical** activity, not real-time conditions. Completed trips are *observed activity*: they
> do not measure unmet demand, waiting times or driver availability. The "Incoming events" page
> replays real historical trips and is labelled *Historical replay — simulated live updates*. The
> sandbox events are synthetic test data. CityPulse is not affiliated with or endorsed by NYC TLC.

**Live demo:** <https://citypulse-nyc.streamlit.app/> (Streamlit Community Cloud; a free app may take about 30 s to wake up).
It also runs locally or in Docker in one command; see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

[![CI](https://github.com/krishna26005-debug/CityPulse/actions/workflows/ci.yml/badge.svg)](https://github.com/krishna26005-debug/CityPulse/actions)

![Executive overview](docs/screenshots/overview.png)

## Results at a glance

| Area | Result | Evidence |
|---|---|---|
| Data | 71,103,975 source rows → 65,455,099 eligible trips (92.06%); every excluded row flagged, none deleted | [Data quality report](reports/DATA_QUALITY_REPORT.md) |
| Warehouse | 15/15 reconciliation checks pass (trip counts and fare totals to the cent) | `artifacts/metadata/warehouse_summary.json` |
| Power BI | 33 DAX measures; **25/25** DAX results match DuckDB SQL | [Power BI guide](docs/POWER_BI_GUIDE.md), `powerbi/validation/` |
| Forecast | Next-day pickups for 204 zones: test WAPE **8.49%** vs 13.59% for the best baseline (38% lower error) | [Forecast evaluation](reports/FORECAST_EVALUATION.md) |
| Ingestion | Contract validation, duplicates, corrections, conflicts, late arrivals, crash-safe replay | `tests/test_live.py` |
| Tests | 93 pytest tests pass (synthetic fixtures, no network) | [Testing](docs/TESTING.md) |

One data finding matters for any year-over-year reading: **until November 2025, 3–8% of each
month's records had an unrecorded payment type and a zero or negative fare; from December 2025
almost none do.** Comparisons across that date partly reflect a recording change. Details are in
the [data quality report](reports/DATA_QUALITY_REPORT.md).

## App pages

| Page | What it shows |
|---|---|
| Executive Overview | KPIs for any month range, monthly and daily trends, key observations computed from the data |
| Geographic Patterns | Zone map (pickups, drop-offs, net inflow), boroughs, top zones and zone pairs |
| Time & Trip Patterns | Weekday × hour heatmap, weekday vs weekend, speed and duration by hour |
| Forecasts | Model vs baselines, error by zone and volume tier, actual vs forecast for any zone |
| Allocation Scenario | Hypothetical split of a fleet across zones in proportion to forecast pickups |
| Incoming Data Demo | Historical replay and sandbox ingestion with live counters and run history |
| Methodology & Data Quality | Sources, files with checksums, rules, flag counts, reconciliation, definitions, limitations |

| | |
|---|---|
| ![Geography](docs/screenshots/geography.png) | ![Forecasts](docs/screenshots/forecasts.png) |
| ![Incoming data demo after one replay batch](docs/screenshots/incoming_after_batch.png) | ![Power BI overview](docs/screenshots/powerbi_1_executive_overview.png) |

## Run it

**App only** (uses the committed artifacts, about 49 MB):

```
python -m venv .venv && .venv\Scripts\activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app/app.py
```

**Docker:**

```
docker build -t citypulse .
docker run -p 8501:8501 citypulse        # http://localhost:8501
```

**Full pipeline from the official TLC files** (about 1 GB download; about 7 minutes of processing
on a laptop):

```
pip install -r requirements-dev.txt
set CITYPULSE_DATA_DIR=C:\path\to\CityPulseData          # macOS/Linux: export CITYPULSE_DATA_DIR=...
python scripts/run_pipeline.py                          # download → clean → warehouse → forecast → replay set
python -m pytest
```

**Monthly refresh** (new months, changed files, rebuild, reconciliation gate):

```
python scripts/refresh_data.py            # add --retrain to refit the forecast
```

**Incoming events from the command line:**

```
python scripts/ingest_events.py data/sample/sandbox_events.csv --source sandbox
python scripts/run_replay.py --batches 5 --batch-size 500
python scripts/run_replay.py --status
```

**Power BI:** `python scripts/build_powerbi_project.py`, then open `powerbi/CityPulse.pbip` and
refresh. See [docs/POWER_BI_GUIDE.md](docs/POWER_BI_GUIDE.md).

## Repository layout

```
app/                 Streamlit app (app.py, views/, components/)
config/              pipeline.toml (months, rules, splits), sources.toml (event sources)
src/citypulse/       ingestion/, cleaning/, analytics/, forecasting/, simulation/, live/
sql/                 01–04 warehouse build + reconciliation; analysis/q01–q08
scripts/             command-line entry points (pipeline, refresh, replay, Power BI, screenshots)
artifacts/           exported aggregates, forecasts, replay set, metadata (used by the app)
powerbi/             generated Power BI Project (TMDL model + PBIR report), theme, validation
tests/               pytest suite
docs/                architecture, methodology, data dictionary, guides, journal, screenshots
reports/             data quality, forecast evaluation, verification, results, SQL results
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Methodology](docs/METHODOLOGY.md)
- [Data dictionary](docs/DATA_DICTIONARY.md)
- [Power BI guide](docs/POWER_BI_GUIDE.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Testing](docs/TESTING.md)
- [Project journal](docs/PROJECT_JOURNAL.md)
- [Interview guide](docs/INTERVIEW_GUIDE.md)
- Reports:
  - [Data quality](reports/DATA_QUALITY_REPORT.md)
  - [Forecast evaluation](reports/FORECAST_EVALUATION.md)
  - [SQL results](reports/sql_results/README.md)
  - [Verification](reports/VERIFICATION_REPORT.md)
  - [Project results](reports/PROJECT_RESULTS.md)
  - [Résumé evidence](reports/RESUME_EVIDENCE.md)

## Data source and licence

Trip data: NYC Taxi & Limousine Commission, TLC Trip Record Data (public). Zone boundaries: TLC
taxi-zone shapefile. Files and checksums are listed in `artifacts/metadata/source_manifest.json`.
