# Data Quality Report

Generated from a real pipeline run on 2026-12-03. Machine-readable sources:
`artifacts/metadata/data_quality.json`, `artifacts/metadata/warehouse_summary.json`,
`artifacts/metadata/source_manifest.json`.

## Scope

| Item | Value |
|---|---|
| Dataset | NYC TLC yellow taxi trip records (official Parquet files) |
| Months | 2025-04 to 2026-09 (18 files, newest published month at run time) |
| Source rows | **71,103,975** |
| Eligible trips (used in analytics) | **65,455,099** (92.06%) |
| Excluded rows | 5,648,876 (7.94%) |
| Pickup zones with eligible trips | 262 of 265 TLC zone ids (same for drop-off) |
| Exact duplicate rows found | 8 |

No source row is deleted: every row is stored in the processed Parquet with its flags,
so `source rows = eligible + excluded` is checked in SQL (see Reconciliation).

## Flag counts (whole period)

A row can carry several flags, so these do not sum to the excluded total.

| Flag | Rule | Rows | % of source | Excluded? |
|---|---|---:|---:|---|
| nonpositive_fare | fare_amount or total_amount <= 0 | 2,527,603 | 3.55% | yes |
| invalid_distance | trip_distance <= 0 or > 100 mi | 2,211,631 | 3.11% | yes |
| nonpositive_duration | drop-off at or before pickup | 936,694 | 1.32% | yes |
| duration_too_short | 0 < duration < 1 min | 774,214 | 1.09% | yes |
| duration_too_long | duration > 6 h | 19,156 | 0.03% | yes |
| outside_month | pickup month differs from the file's month | 296 | <0.01% | yes |
| fare_outlier | fare_amount > $1,000 | 87 | <0.01% | yes |
| exact_duplicate | identical to an earlier row on all 20 source fields | 8 | <0.01% | yes |
| invalid_zone | zone id missing / not in lookup | 0 | 0% | yes |
| missing_timestamp | pickup or drop-off missing | 0 | 0% | yes |
| unknown_zone | zone 264 (Unknown) or 265 (Outside NYC) | 517,303 | 0.73% | no (kept, labelled) |
| missing_passenger_count | passenger_count is null | 18,255,246 | 25.67% | no (informational) |
| dst_window | trip touches a daylight-saving change day | 272,239 | 0.38% | no (informational) |

## Eligible share by month

| Month | Source rows | Eligible | Excluded % |
|---|---:|---:|---:|
| 2025-04 | 3,970,553 | 3,659,357 | 7.84 |
| 2025-05 | 4,591,845 | 4,078,050 | 11.19 |
| 2025-06 | 4,322,960 | 3,855,784 | 10.81 |
| 2025-07 | 3,898,963 | 3,482,408 | 10.68 |
| 2025-08 | 3,574,091 | 3,168,214 | 11.36 |
| 2025-09 | 4,251,015 | 3,824,211 | 10.04 |
| 2025-10 | 4,428,699 | 3,929,558 | 11.27 |
| 2025-11 | 4,181,444 | 3,630,191 | 13.18 |
| 2025-12 | 4,305,006 | 4,035,348 | 6.26 |
| 2026-01 | 3,724,889 | 3,504,995 | 5.90 |
| 2026-02 | 3,399,866 | 3,200,082 | 5.88 |
| 2026-03 | 3,952,451 | 3,749,882 | 5.13 |
| 2026-04 | 3,831,240 | 3,661,943 | 4.42 |
| 2026-05 | 4,090,836 | 3,899,091 | 4.69 |
| 2026-06 | 3,837,248 | 3,632,836 | 5.33 |
| 2026-07 | 3,530,109 | 3,334,004 | 5.56 |
| 2026-08 | 3,336,716 | 3,152,426 | 5.52 |
| 2026-09 | 3,876,044 | 3,656,719 | 5.66 |

### Important: a change in the source records around December 2025

The excluded share falls from 10-13% (Apr-Nov 2025) to about 5% (Dec 2025 onward). The driver is
`nonpositive_fare` among records with `payment_type = 0` (unknown / not recorded):

| Month | Rows with fare or total <= 0 | ...of which payment_type 0 |
|---|---:|---:|
| 2025-05 | 7.13% | 5.40% |
| 2025-11 | 9.51% | 8.32% |
| 2025-12 | 1.18% | 0.01% |
| 2026-09 | 0.43% | 0.02% |

(Full monthly table produced by the query in `docs/PROJECT_JOURNAL.md`, Phase 2.)

**Consequence:** comparisons of eligible trip counts across late 2025 are partly affected by this
recording change, not only by travel. Example: April 2026 vs April 2025 is **+0.1%** in eligible
trips but **-3.5%** in source rows. Year-over-year figures in the app and Power BI should be read
with this in mind. CityPulse does not try to "correct" for it, because the reason for the change is
not documented in the data.

## Other observations

- `passenger_count` is null for 25.7% of rows; all of those have `payment_type = 0`. Passenger
  counts are therefore not used in any KPI.
- `payment_type` 3 (no charge) and 4 (dispute) have low eligibility (50.6% and 47.0%) because
  many carry zero or negative fares; this is expected.
- 8 exact duplicate rows were found over 71.1M rows. Rows that differ in any field (for example a
  refund row with a negative fare next to the original trip) are not treated as duplicates.
- Timestamps are naive NYC local time. Durations are computed after localising to
  America/New_York, so a trip spanning the spring-forward hour is measured correctly (tested).
  During the autumn fall-back hour, local times are ambiguous; affected trips (0.38% touch a DST
  day at all) are flagged `dst_window` but not excluded.

## Reconciliation (all 15 checks passed)

From `artifacts/metadata/warehouse_summary.json`:

| Check | Expected | Actual |
|---|---:|---:|
| source rows = eligible + excluded | 71,103,975 | 71,103,975 |
| hourly aggregate trips = eligible trips | 65,455,099 | 65,455,099 |
| daily zone pickups = eligible trips | 65,455,099 | 65,455,099 |
| daily zone drop-offs = eligible trips | 65,455,099 | 65,455,099 |
| zone-pair flows = eligible trips | 65,455,099 | 65,455,099 |
| daily KPI trips = eligible trips | 65,455,099 | 65,455,099 |
| monthly KPI trips = eligible trips | 65,455,099 | 65,455,099 |
| pickup-zone join does not inflate | 65,455,099 | 65,455,099 |
| pickup+dropoff+date joins do not inflate | 65,455,099 | 65,455,099 |
| eligible trips with zone missing from dim_zone | 0 | 0 |
| duplicate keys in dim_zone | 0 | 0 |
| duplicate keys in dim_date | 0 | 0 |
| eligible trips outside dim_date | 0 | 0 |
| hourly fare sum = trip-level fare sum (cents) | 137,014,575,061 | 137,014,575,061 |
| daily KPI fare sum = trip-level fare sum (cents) | 137,014,575,061 | 137,014,575,061 |

## Source files

All 18 trip files plus the zone lookup and shapefile are recorded in
`artifacts/metadata/source_manifest.json` with URL, size, SHA-256, remote Last-Modified,
row count, columns and access time (2026-12-03). On re-check (`scripts/refresh_data.py --no-new`)
all 18 files were unchanged upstream. All 18 files share the same 20-column schema
(including `cbd_congestion_fee`); the cleaner also accepts older variants (tested).
