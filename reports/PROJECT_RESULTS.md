# Project Results

What CityPulse found and delivered. All figures are for eligible yellow-taxi trips, pickup dates
2025-04-01 to 2026-09-30, unless stated otherwise. They describe observed activity, not causes,
and not unmet demand.

## Findings from the data

1. **Activity is concentrated in Manhattan.**
   - Manhattan zones produce 86.27% of pickups and receive 86.58% of drop-offs.
   - The 15 busiest pickup zones account for 47.1% of all pickups.
   - Upper East Side South alone has 2,939,204 pickups (4.49%).
2. **Queens is a net origin; Brooklyn is a net destination.**
   - Queens: 2,420,301 more pickups than drop-offs. JFK and LaGuardia account for about 74% of
     Queens pickups.
   - Brooklyn: 1,501,450 more drop-offs than pickups.
3. **The most common trips are short hops on the Upper East Side.**
   - Upper East Side South → Upper East Side North is the top pair: 425,357 trips, averaging 1.0 mi
     and $8.94.
4. **Weekday and weekend rhythms differ sharply.**
   - Weekdays peak at 18:00 (7,951 pickups per weekday).
   - At 02:00–03:00, weekend days have about 5.5× the weekday pickups.
5. **Traffic speed varies by hour.**
   - Trip speed averages about 20 mph at 05:00 and about 11 mph from 09:00 to 10:00.
6. **Airport trips are a small share of trips but a large share of fares.**
   - 7.3–10.2% of trips per month touch JFK, LaGuardia or Newark.
   - The average airport fare is about $55–58, vs $16–20 for other trips.
7. **There was a recording change in late 2025.**
   - Until November 2025, 3–8% of monthly records had payment type 0 and a fare ≤ $0. From
     December 2025, about 0.02% do.
   - Year-over-year comparisons across that date partly reflect this change. April 2026 vs
     April 2025: +0.1% eligible trips, −3.5% source rows.

## Forecast performance

- Next-day pickups for 204 zones.
- Test quarter (Jul–Sep 2026) WAPE **8.49%**, vs 13.59% for the best baseline (same day last
  week): a **38% reduction** in absolute error.
- Bias −0.23%.
- Citywide daily total WAPE 4.72%.
- Accuracy depends strongly on volume:

| Zone volume | Model WAPE | Best baseline WAPE |
|---|---:|---:|
| ≥ 500 pickups/day | 7.62% | 12.59% |
| 100–499 pickups/day | 13.17% | 17.74% |
| 10–99 pickups/day | 28.86% | 39.32% |

## Deliverables

| Deliverable | Location |
|---|---|
| Reproducible pipeline (download → clean → warehouse → forecast → replay) | `scripts/run_pipeline.py`, `src/citypulse/` |
| DuckDB star schema and reconciliation | `sql/01`–`04` |
| SQL analysis (8 queries) | `sql/analysis/`, `reports/sql_results/` |
| Power BI report (PBIP, 33 measures, 6 pages), validated 25/25 | `powerbi/`, `docs/POWER_BI_GUIDE.md` |
| Forecast model and evaluation | `artifacts/forecast/`, `reports/FORECAST_EVALUATION.md` |
| Hypothetical allocation scenario | `src/citypulse/simulation/`, app page |
| Data contract, event store, historical replay | `src/citypulse/live/`, app page |
| Monthly refresh with freshness status | `scripts/refresh_data.py` |
| Streamlit app (7 pages) | `app/` |
| Tests (93), Docker, CI workflow | `tests/`, `Dockerfile`, `.github/workflows/ci.yml` |
| Documentation and reports | `docs/`, `reports/` |

## Limits

- Historical, monthly-published data. Nothing here is real-time.
- Completed trips do not measure unmet demand, waiting time, driver supply or income.
- Yellow taxis only; app-based for-hire vehicles and green taxis are not included.
- The allocation is an illustration, not an optimised or validated plan.
- One test quarter; no prediction intervals.
