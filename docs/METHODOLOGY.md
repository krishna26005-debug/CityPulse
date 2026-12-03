# Methodology

## 1. Data source

| Item | Detail |
|---|---|
| Publisher | NYC Taxi & Limousine Commission (TLC), Trip Record Data |
| Files | `yellow_tripdata_YYYY-MM.parquet`, `taxi_zone_lookup.csv`, `taxi_zones.zip` |
| Base URL | `https://d37ci6vzurychx.cloudfront.net/` (URLs in `config/pipeline.toml`) |
| Period used | Pickup months 2025-04 to 2026-09: 18 files, 71,103,975 rows |
| Accessed | 2026-12-03 (the latest published month then was 2026-09) |
| Timeliness | Published monthly, typically with a delay of about two months. **Not real-time.** |
| Licence / terms | Public NYC open data. CityPulse is not affiliated with or endorsed by TLC. |

What one row is: a completed yellow-taxi trip as reported by a technology provider. It has pickup
and drop-off times (local time, no time zone), taxi-zone ids (areas, not coordinates), distance,
fare components and payment type. Rows include voids, refunds and disputes.

What the data cannot tell us: people who wanted a taxi and did not get one, waiting times, driver
or vehicle availability, driver income, green-taxi and app-based (FHV) trips, cash tips, and exact
locations or routes.

## 2. Cleaning (rules_version 1)

Every row is kept in `processed/trips` with boolean flags. A row is **eligible** when it has no
exclusion flag. The thresholds live in `config/pipeline.toml`.

| Rule | Threshold | Reasoning |
|---|---|---|
| Pickup in the file's month | `strftime(pickup, '%Y-%m') = file month` | Removes mis-dated records (e.g. 2009 timestamps) |
| Timestamps present | both non-null | Needed for every metric |
| Valid zone ids | in the 265-row lookup | Unknown ids cannot be placed |
| Duration | 1 min to 6 h, computed on localised NYC time | Under 1 min is mostly cancellations; over 6 h is meter left running |
| Distance | > 0 and ≤ 100 mi | 0 is a cancelled or void trip; over 100 mi is a reporting error |
| Fare | `fare_amount > 0` and `total_amount > 0` | Voids, refunds and disputes carry ≤ 0 |
| Fare outlier | `fare_amount ≤ $1,000` | Extreme values are data-entry errors |
| Exact duplicate | identical on all 20 source fields (first occurrence kept) | Duplicates inflate counts |

Kept but flagged:
- `unknown_zone` (zones 264 / 265): labelled "Unknown" / "Outside NYC".
- `missing_passenger_count`: passenger counts are not used anywhere.
- `dst_window`: trips on daylight-saving change days.

**Results:** 65,455,099 eligible trips (92.06%). See `reports/DATA_QUALITY_REPORT.md`.

**Daylight saving time.** Timestamps are naive local times. Durations are computed after
`timezone('America/New_York', ts)`, so a trip from 01:50 to 03:10 on spring-forward day counts as
20 minutes, not 80 (unit-tested). The ambiguous fall-back hour cannot be resolved from the data;
those trips are flagged.

### 2.1 Recording change around December 2025

Until November 2025, 3–8% of each month's rows had `payment_type = 0` (not recorded) and a zero or
negative fare. From December 2025 the share is about 0.02%. These rows are excluded by the fare
rule, so eligible-trip counts before and after the change are not fully comparable.

Example: April 2026 vs April 2025 is +0.1% in eligible trips but −3.5% in source rows. The reason
is not documented in the data, so no adjustment is made. The caveat is shown in the app and in
the Power BI methodology page.

## 3. Warehouse (DuckDB star schema)

| Table | Grain | Notes |
|---|---|---|
| `dim_zone` | taxi zone (265) | Borough, service zone, `zone_label` = "Zone (Borough)" |
| `dim_pickup_zone`, `dim_dropoff_zone` | views over `dim_zone` | Role-playing dimension |
| `dim_date` | calendar day (548) | Weekday, weekend, month, US federal holiday (`holidays` package) |
| `dim_time` | hour (24) | Hour label, day part |
| `fact_trips` | eligible trip | View over the processed Parquet |
| `agg_hourly_zone_trips` | date × hour × pickup zone | Main fact for time and geography |
| `agg_daily_zone_trips` | date × zone | Pickups, drop-offs: the forecast input |
| `agg_zone_pair_flows` | month × pickup zone × drop-off zone | Origin–destination areas |
| `agg_daily_kpis`, `agg_monthly_kpis` | day / month | Exact medians (medians cannot be re-aggregated) |
| `agg_zone_dow_hour_profile` | zone × weekday × hour | Average per calendar day |

**Averages are always computed as sum ÷ count** (`fare_sum / trips`), so they stay correct under
any filter. Medians are computed in SQL at a fixed grain and are never averaged.

**Reconciliation gate.** `sql/04_reconciliation.sql` runs 15 checks:
- every aggregate's trip and fare totals equal the trip-level totals;
- joins don't inflate row counts;
- no orphan keys;
- no duplicate dimension keys.

The build fails if any check fails. All 15 passed.

## 4. Metric definitions

| Metric | Definition | Unit | Denominator |
|---|---|---|---|
| Observed trips | count of eligible trips | trips | – |
| Trips per day | trips ÷ calendar days in the period (days with zero trips included) | trips/day | calendar days |
| Average fare | Σ fare_amount ÷ trips | USD | eligible trips |
| Average total amount | Σ total_amount ÷ trips | USD | eligible trips |
| Average distance | Σ trip_distance ÷ trips | miles | eligible trips |
| Average duration | Σ duration ÷ trips | minutes | eligible trips |
| Average speed | Σ distance ÷ Σ duration (hours) | mph | trip time |
| Median duration | exact monthly median | minutes | eligible trips |
| Pickup share | zone pickups ÷ all pickups in the filter context | % | all pickups |
| Net inflow | drop-offs − pickups for a zone or borough | trips | – |
| MoM % / YoY % | (this month ÷ previous month or same month last year) − 1; blank for a multi-month total | % | prior period |
| Weekend share | Saturday + Sunday trips ÷ all trips | % | all trips |
| WAPE | Σ abs(forecast − actual) ÷ Σ actual | % | actual pickups |
| Bias % | Σ (forecast − actual) ÷ Σ actual | % | actual pickups |

Trips are dated by **pickup** time in NYC local time. A drop-off after midnight still counts on
the pickup day.

## 5. Forecasting

- **Target:** eligible pickups per zone per day, predicted one day ahead.
- **Zones:** 204 zones averaging ≥ 10 pickups/day in training. 57 quieter zones are excluded
  because percentage errors there are dominated by noise.
- **Missing days:** the zone-day grid is completed with zeros, since a zone with no pickups that
  day really had zero.
- **Features:**
  - lags of 1, 7, 14 and 28 days;
  - 7- and 28-day rolling means and a 7-day rolling std, all on the series shifted one day;
  - weekday, month, weekend flag and US holiday flag (known in advance);
  - the zone as a categorical feature.
- **Leakage controls:**
  - features use only data before the target day (unit test: changing day D or later leaves
    day D's features unchanged);
  - the split is chronological;
  - the model is selected on validation only;
  - the test period is scored once.
- **Candidates:**
  - HistGradientBoosting with Poisson loss (two sizes);
  - Ridge on log features.
- **Baselines:**
  - previous day;
  - same day last week (seasonal naive);
  - 7-day moving average.
- **Split:**
  - Train: 2025-04-29 → 2026-03-31.
  - Validation: 2026-04-01 → 2026-06-30.
  - Test: 2026-07-01 → 2026-09-30.
- **Selection and refit:** the best candidate on validation WAPE is refit on train + validation
  and evaluated once on test.
- **Result:** test WAPE 8.49% vs 13.59% for the best baseline. Details are in
  `reports/FORECAST_EVALUATION.md`.

## 6. Allocation scenario (hypothetical)

The user picks:
- a fleet size N;
- a minimum per zone m;
- zones, all or a subset (for example a borough).

CityPulse then gives each selected zone m vehicles and splits the rest in proportion to that
zone's forecast pickups. The split uses the largest-remainder method, so the parts are whole
numbers and add up exactly to N.

Inputs are validated (`AllocationError` with a plain message otherwise):
- at least one zone must be selected;
- vehicle counts must be whole and non-negative;
- forecasts must be numeric and non-negative;
- m × zones must not exceed N.

This is an **illustration**. It does not model:
- vehicle positions, repositioning time or trip lengths;
- driver behaviour, waiting times or unmet demand;
- revenue.

It is not evidence that any allocation would improve service.

## 7. Incoming events: replay and sandbox

TLC has no real-time trip feed. The "Incoming events" page demonstrates the ingestion path with
two sources, both registered in `config/sources.toml`:

- **Historical replay** (`tlc-yellow-replay`). Real eligible trips with pickups on 2026-09-30
  between 17:00 and 19:59 (24,222 events), fed in batches. Labelled *"Historical replay —
  simulated live updates"*. It is not current activity.
- **Sandbox** (`sandbox`). A small **synthetic** CSV (`data/sample/sandbox_events.csv`) written to
  exercise every rule:
  - valid rows;
  - a duplicate;
  - a correction (version 2);
  - a same-version conflict;
  - invalid rows: bad zone, negative fare, end before start, missing id, out-of-range values;
  - a late file.

No real live source is registered, so there is no "real" mode. Sources must use the NYC TLC zone
system, which keeps maps and joins valid.

## 8. Monthly refresh

`scripts/refresh_data.py` runs these steps in order:

1. Probe the next months after the latest ingested one; TLC publishes with a delay.
2. Re-validate the existing files with HEAD requests (ETag, Last-Modified, size).
3. Download new or changed files only.
4. Re-clean the affected months only.
5. Rebuild the warehouse and reconciliation; a failure keeps the previous artifacts.
6. Retrain only with `--retrain`.

Freshness is computed against today's date:

| Status | When |
|---|---|
| current | latest month is ≤ 4 months old (`stale_after_months`) |
| stale | latest month is older than that |
| unknown | no refresh status file exists |

GitHub Actions does not run the refresh: the raw data is about 1 GB, and publishing new data is a
decision for the maintainer.

## 9. Limitations

- Completed trips measure **observed activity**, not demand. They are capped by supply.
- Yellow taxis are a minority of NYC for-hire trips; FHV and green-taxi data are not included.
- Zones are areas. Zone pairs are origin–destination areas, not routes.
- Total amount understates tips: only card tips are recorded.
- The recording change around December 2025 affects comparisons across that date.
- Forecasts are evaluated on one summer test window; seasonality and event effects elsewhere are
  unverified. There are no prediction intervals.
- The allocation is a hypothetical proportional split.
- The replay uses historical trips. The app shows no current activity.
