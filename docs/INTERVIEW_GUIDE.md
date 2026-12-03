# Interview Guide

How to explain CityPulse in an interview, with the facts to back each answer. Every number here
comes from files in this repo. The source is named in brackets.

## 30-second summary

> CityPulse is an end-to-end analytics project on 71 million real NYC yellow-taxi records
> (Apr 2025–Sep 2026). I built a DuckDB star schema with 15 reconciliation checks, a Power BI
> report whose DAX I validated against SQL (25 of 25 checks), and a next-day zone forecast that
> cuts error by 38% against the best simple baseline (WAPE 8.5% vs 13.6% on a held-out quarter).
> A Streamlit app presents it, including a batch ingestion path with deduplication, corrections
> and conflict handling, demonstrated with a clearly labelled historical replay.

## Likely questions

**Why this data?**
It is public and large. It is messy in realistic ways: voids, refunds, mis-dated rows and
schema drift. It also has a real geography. It is published monthly with a delay, so I am explicit
that it is historical, not live.

**How did you clean it, and how do you know you did not lose trips?**
- Every row is kept with 13 flags; analytics use rows with no exclusion flag.
- The warehouse then checks that source rows = eligible + excluded (71,103,975), and that every
  aggregate sums back to 65,455,099 trips and to the exact fare total in cents.
- The build stops if any check fails. [`reports/DATA_QUALITY_REPORT.md`]

**What was the most interesting data-quality finding?**
- Until November 2025, 3–8% of each month's records had payment type 0 and a zero or negative fare.
  From December 2025 almost none do.
- So year-over-year changes in "valid trips" across that date partly reflect how records were
  kept. April 2026 vs April 2025 is +0.1% on eligible trips but −3.5% on all rows.
- I documented it rather than "correcting" it, because the cause is not in the data.

**Why DuckDB rather than Postgres?**
- It queries Parquet in place, with no server to run.
- The full warehouse build over 71M rows takes about 45 s on a laptop.
- The trade-off is a single writer, which is fine for a batch analytics pipeline.

**How did you model it for Power BI?**
- Star schema with a role-played zone dimension: pickup and drop-off copies, so filters don't
  interfere.
- Single-direction one-to-many relationships.
- Averages as ratio-of-sums measures.
- MoM/YoY guarded with `HASONEVALUE`, because the total row originally showed a meaningless
  +196.6% YoY.
- The project is generated as text (PBIP: TMDL + PBIR), so it is version-controlled.

**How did you validate the DAX?**
- A script connects to the open Power BI model's local Analysis Services port and runs 25 DAX
  queries.
- Each is compared with the same figure from DuckDB: totals, averages, MoM/YoY, a median, zone
  pairs and WAPE.
- All 25 match. [`powerbi/validation/validation_results.json`]

**Explain the forecast and why it is trustworthy.**
- Next-day pickups for 204 zones.
- Features:
  - lags (1/7/14/28 days);
  - rolling statistics shifted by one day;
  - calendar and holiday flags.
- A unit test proves that changing day D's data does not change day D's features.
- Chronological split. I chose the model on the validation quarter only, then scored the test
  quarter once.
- Test WAPE: 8.49% vs 13.59% for "same day last week".
- Error is much higher for quiet zones: 28.9% for 10–99 pickups/day.
  [`reports/FORECAST_EVALUATION.md`]

**Why WAPE and not MAPE?**
MAPE divides by each actual value, so small zones with 3 pickups dominate it, and it is undefined
at zero. WAPE weights errors by volume and reads as "error as a share of trips".

**What does the allocation page do, and what does it not do?**
- It splits a user-chosen fleet across zones in proportion to forecast pickups.
- It uses whole vehicles and an exact total (largest remainder), with a per-zone minimum.
- It is a scenario illustration: no vehicle positions, travel times, waiting times or revenue are
  modelled. So I make no claim that it improves service.

**How does the ingestion path handle duplicates, corrections and late data?**
- Each event has (source, event_id, record_version) as a primary key and a payload hash.
- Same version and same hash → duplicate.
- Same version and different hash → conflict (logged; the stored row is kept).
- Higher version → correction (history kept).
- A first-seen event older than the newest stored pickup → accepted and flagged late.
- Each batch is one transaction. The replay cursor advances only after commit, and a test
  simulates a crash between batches.

**Is any of this real-time?**
No. TLC publishes monthly with a delay. The "Incoming events" page replays real trips from
30 Sep 2026, 17:00–20:00, labelled "Historical replay — simulated live updates". The sandbox file
is synthetic and labelled as such.

**What would you do next?**
- Add FHV (Uber/Lyft) records to see total for-hire activity.
- Add prediction intervals: quantile loss or conformal.
- Evaluate on more seasons, especially holidays.
- Schedule the monthly refresh with alerts.
- Deploy publicly with the owner's accounts.

## Numbers to remember

| Fact | Value | Source |
|---|---|---|
| Source rows / eligible trips | 71,103,975 / 65,455,099 (92.06%) | DATA_QUALITY_REPORT.md |
| Reconciliation checks | 15/15 passed | warehouse_summary.json |
| Power BI DAX vs SQL | 25/25 matched | powerbi/validation/validation_results.json |
| Forecast test WAPE | 8.49% (model) vs 13.59% (best baseline) | forecast_metrics.json |
| Zones modelled | 204 (≥ 10 pickups/day) | forecast_metrics.json |
| Top pickup zone | Upper East Side South, 2,939,204 trips (4.49%) | reports/sql_results/q03 |
| Manhattan share of pickups | 86.27% | reports/sql_results/q04 |
| Replay set | 24,222 real trips | artifacts/replay |
| Tests | see TESTING.md (latest run) | pytest output |
