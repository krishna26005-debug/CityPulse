# Data Dictionary

Row counts are from the run on 2026-12-03 (period 2025-04-01 to 2026-09-30).

## Processed trips — `processed/trips/month=YYYY-MM/trips.parquet` (outside the repo)

One row per source row: 71,103,975 rows, none dropped.

| Column | Type | Description |
|---|---|---|
| source_month | text | File month (`YYYY-MM`) |
| source_row_number | bigint | Row position in the source file (0-based) |
| trip_key | text | `tlc-yellow-{month}-{row}`: unique and stable while the file is unchanged |
| vendor_id | int | TLC technology provider code |
| pickup_ts, dropoff_ts | timestamp | NYC local time as published (no time zone) |
| passenger_count | double | Driver-entered; null for 25.7% of rows; not used in KPIs |
| trip_distance | double | Miles, from the taximeter |
| ratecode_id | double | 1 standard, 2 JFK, 3 Newark, 4 Nassau/Westchester, 5 negotiated, 6 group, 99 unknown |
| store_and_fwd_flag | text | Y = record held in vehicle memory before sending |
| pu_location_id, do_location_id | int | TLC taxi-zone ids (1–265) |
| payment_type | int | 0 = code not described in the main TLC value list (treated here as "not recorded"), 1 card, 2 cash, 3 no charge, 4 dispute, 5 unknown, 6 voided. Observed counts: 0 18.26M, 1 44.84M, 2 6.55M, 3 0.34M, 4 1.11M, 5 six rows |
| fare_amount … cbd_congestion_fee | double | Fare components in USD as published |
| total_amount | double | Total charged; excludes cash tips |
| duration_min | double | Drop-off minus pickup, DST-aware (America/New_York) |
| pickup_date, pickup_hour | date, int | NYC local pickup date and hour |
| flag_* | boolean | One per quality rule (see METHODOLOGY §2) |
| is_eligible | boolean | No exclusion flag set; used by all analytics |

Older source files with different column names (`VendorID`, `Airport_fee`, missing
`cbd_congestion_fee`) are mapped to these names, and missing columns are filled with null.

## Warehouse dimensions

**dim_zone** (265 rows, `artifacts/dim_zone.parquet`)

| Column | Description |
|---|---|
| zone_id | TLC LocationID (key) |
| zone_name, borough, service_zone | From `taxi_zone_lookup.csv` |
| zone_label | "Zone (Borough)", unique display name |
| is_unknown_zone | true for 264 (Unknown) and 265 (Outside NYC) |

**dim_date** (548 rows): `date_key` (yyyymmdd, key), `date`, `year`, `month_num`, `month_short`,
`month_start`, `year_month`, `quarter`, `iso_dow` (1 = Mon), `dow_short`, `is_weekend`,
`week_start`, `is_us_federal_holiday`, `holiday_name`.

**dim_time** (24 rows): `hour` (key), `hour_label` ("08:00"), `day_part`, `day_part_order`.

## Aggregates exported to `artifacts/`

| File | Grain | Rows | Columns |
|---|---|---:|---|
| agg_hourly_zone_trips | date × hour × pickup zone | 2,027,680 | date_key, pickup_date, pickup_hour, pu_location_id, trips, fare_sum, total_amount_sum, distance_sum, duration_min_sum |
| agg_daily_zone_trips | date × zone | 139,348 | date_key, pickup_date, zone_id, pickups, dropoffs, pickup_fare_sum |
| agg_zone_pair_flows | month × pickup zone × drop-off zone | 686,469 | month_start, pu_location_id, do_location_id, trips, fare_sum, distance_sum, duration_min_sum |
| agg_daily_kpis | date | 548 | date_key, pickup_date, trips, sums, median_duration_min, median_distance_mi, median_fare |
| agg_monthly_kpis | month | 18 | month_start, trips, sums, monthly medians, active_pickup_zones |
| agg_zone_dow_hour_profile | zone × weekday × hour | 41,802 | pu_location_id, iso_dow, pickup_hour, trips, avg_trips_per_day |
| taxi_zones.geojson | zone polygons | 263 features | zone_id only (names come from dim_zone); EPSG:4326, simplified to ~60 ft, 5 decimals |

Rows with zero trips are not stored in these aggregates. Per-day averages divide by calendar
days, not by rows.

## Forecast outputs — `artifacts/forecast/`

| File | Rows | Columns |
|---|---:|---|
| forecast_test.parquet | 18,768 | zone_id, date, pickups (actual), model_forecast, naive_previous_day, seasonal_naive_last_week, moving_average_7d, zone_avg_train, volume_tier |
| forecast_next_day.parquet | 204 | zone_id, date (2026-10-01), model_forecast and the three baselines |
| forecast_zone_errors.parquet | 204 | zone_id, actual, abs_err, abs_err_s7, avg_daily, wape_model_pct, wape_seasonal_naive_pct |
| forecast_metrics.json | – | Splits, features, candidates, validation and test metrics, tiers, weekday errors |
| model.joblib | – | Fitted model (scikit-learn 1.9.1) |

## Incoming-event contract (`src/citypulse/live/contract.py`)

| Field | Required | Rule |
|---|---|---|
| event_id | yes | Non-empty, ≤ 128 characters; unique per source and version |
| pickup_ts, dropoff_ts | yes | Parseable; time-zone-aware values are converted to NYC local; drop-off after pickup; ≤ 6 h |
| pu_location_id, do_location_id | yes | Integer NYC TLC zone id (1–265) |
| trip_distance | no | Numeric, in (0, 100] |
| fare_amount | no | Numeric, in (0, 1000] |
| total_amount | no | Numeric, in (0, 1500] |
| passenger_count | no | Integer 0–9 |
| record_version | no | Integer ≥ 1 (default 1); higher = correction |

- The source must be registered in `config/sources.toml` with `zone_system = "nyc_tlc_taxi_zones"`.
- Batches are limited to 100,000 rows.
- The payload hash covers every contract field.

### Event store tables (`events.duckdb`; set `CITYPULSE_EVENTS_DB` to relocate)

| Table | Key / purpose |
|---|---|
| events | PK (source_name, event_id, record_version). Includes source_mode, is_current, arrived_late, payload_hash, ingested_at, batch_id |
| rejected_events | batch_id, source, row_number, event_id and reason for every invalid row |
| conflicts | Same id and version with a different payload: stored_hash and incoming_hash kept |
| ingestion_runs | One row per batch: received, accepted, corrections, duplicates, conflicts, rejected, late, status, error, contract_version |
| replay_state | replay_id, cursor_position, total_events (cursor advanced after commit) |

## Metadata — `artifacts/metadata/`

| File | Contents |
|---|---|
| source_manifest.json | Every downloaded file: URL, size, SHA-256, Last-Modified/ETag, rows, columns, access time, history |
| data_quality.json | Per-month source rows, eligible and excluded counts, flag counts, rules version |
| warehouse_summary.json | Totals, the 15 reconciliation results, analysis query row counts |
| refresh_status.json | Last refresh attempt and outcome, latest month, new and changed files |
