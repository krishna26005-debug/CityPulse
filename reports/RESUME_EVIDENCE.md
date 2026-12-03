# Résumé Evidence

Suggested bullet points for **CityPulse**. Each one gives the file that proves every number in
it. Your existing résumé has not been edited; choose, shorten or reword these yourself. Keep the
numbers exactly as evidenced. If you re-run the pipeline, re-check them.

---

**1. Data engineering and quality**
> Built a reproducible pipeline that ingests and cleans **71.1M official NYC taxi trip records**
> (18 monthly Parquet files) with DuckDB. It flags rather than deletes invalid rows (92.1%
> eligible), and **15 SQL reconciliation checks** confirm trip counts and fare totals to the cent.

Evidence:
- `artifacts/metadata/data_quality.json`: 71,103,975 source rows, 65,455,099 eligible;
- `artifacts/metadata/warehouse_summary.json`: 15/15 checks passed;
- `reports/DATA_QUALITY_REPORT.md`.

**2. BI modelling and validation**
> Designed a star schema with a role-playing zone dimension and a **Power BI report with 33 DAX
> measures**. I validated it by querying the live model programmatically: **25 of 25 DAX results
> matched SQL**.

Evidence:
- `scripts/build_powerbi_project.py`: 33 measures, 9 relationships;
- `powerbi/validation/validation_results.json`: 25/25;
- `docs/screenshots/powerbi_*.png`.

**3. Forecasting**
> Built next-day pickup forecasts for **204 taxi zones** (gradient boosting, Poisson loss) with a
> leakage-tested chronological split. On a held-out quarter the model reached **8.5% WAPE vs 13.6%
> for the best baseline (38% lower error)**.

Evidence:
- `artifacts/forecast/forecast_metrics.json`: test WAPE 8.49 vs 13.59;
- `reports/FORECAST_EVALUATION.md`;
- `tests/test_forecasting.py::test_no_future_leakage`.

**4. Data ingestion reliability**
> Implemented a validated ingestion path for trip events. It has a data contract, idempotent
> de-duplication, versioned corrections, conflict quarantine, late-arrival flags and a crash-safe
> replay cursor, covered by **13 automated tests**.

Evidence:
- `src/citypulse/live/`;
- `tests/test_live.py` (13 tests, incl. `test_replay_restart_does_not_double_count`).

**5. Delivery**
> Shipped the analysis as a **publicly deployed 7-page Streamlit app** with a Docker image, a
> GitHub Actions CI pipeline (tests + Docker health check) and **93 passing tests**. Documented one source-data recording change that
> distorts year-over-year comparisons.

Evidence:
- live app: https://citypulse-nyc.streamlit.app/;
- CI runs: https://github.com/krishna26005-debug/CityPulse/actions;
- `app/views/` (7 pages);
- `reports/VERIFICATION_REPORT.md`: Docker healthy, 93 passed;
- `reports/DATA_QUALITY_REPORT.md`: recording change.

---

## Do not claim

- Real-time or live data: the data is historical, and the replay is simulated.
- Unmet demand, waiting times, efficiency gains, revenue impact or causal effects.
- That the allocation scenario improves operations: it is a hypothetical proportional split.
