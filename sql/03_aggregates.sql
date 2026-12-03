-- Aggregates. All store additive SUMs and COUNTs (never pre-computed averages) so that any
-- re-aggregation (by month, borough, zone set...) produces correct averages:
--   average fare = SUM(fare_sum) / SUM(trips)   -- denominator = eligible trips

-- Grain: pickup date x pickup hour x pickup zone.
CREATE OR REPLACE TABLE agg_hourly_zone_trips AS
SELECT
  date_key,
  pickup_date,
  pickup_hour,
  pu_location_id,
  count(*)                    AS trips,
  sum(fare_amount)            AS fare_sum,
  sum(total_amount)           AS total_amount_sum,
  sum(trip_distance)          AS distance_sum,
  sum(duration_min)           AS duration_min_sum
FROM fact_trips
GROUP BY ALL;

-- Grain: pickup date x zone, with pickups and drop-offs as separate roles.
-- Drop-offs are attributed to the trip's pickup date (consistent time rule).
CREATE OR REPLACE TABLE agg_daily_zone_trips AS
WITH pu AS (
  SELECT pickup_date, pu_location_id AS zone_id, count(*) AS pickups,
         sum(fare_amount) AS pickup_fare_sum
  FROM fact_trips GROUP BY ALL
), dropoffs AS (
  SELECT pickup_date, do_location_id AS zone_id, count(*) AS dropoffs
  FROM fact_trips GROUP BY ALL
)
SELECT
  CAST(strftime(pickup_date, '%Y%m%d') AS INTEGER) AS date_key,
  pickup_date,
  zone_id,
  COALESCE(pu.pickups, 0)          AS pickups,
  COALESCE(dropoffs.dropoffs, 0)   AS dropoffs,
  COALESCE(pu.pickup_fare_sum, 0)  AS pickup_fare_sum
FROM pu FULL OUTER JOIN dropoffs USING (pickup_date, zone_id);

-- Grain: month x pickup zone x drop-off zone (origin-destination flows by zone, not routes).
CREATE OR REPLACE TABLE agg_zone_pair_flows AS
SELECT
  CAST(date_trunc('month', pickup_date) AS DATE) AS month_start,
  pu_location_id,
  do_location_id,
  count(*)               AS trips,
  sum(fare_amount)       AS fare_sum,
  sum(trip_distance)     AS distance_sum,
  sum(duration_min)      AS duration_min_sum
FROM fact_trips
GROUP BY ALL;

-- Daily KPIs including exact medians (medians are NOT additive, so they are computed here
-- from trip-level rows and must not be averaged across days).
CREATE OR REPLACE TABLE agg_daily_kpis AS
SELECT
  CAST(strftime(pickup_date, '%Y%m%d') AS INTEGER) AS date_key,
  pickup_date,
  count(*)                              AS trips,
  sum(fare_amount)                      AS fare_sum,
  sum(total_amount)                     AS total_amount_sum,
  sum(trip_distance)                    AS distance_sum,
  sum(duration_min)                     AS duration_min_sum,
  median(duration_min)                  AS median_duration_min,
  median(trip_distance)                 AS median_distance_mi,
  median(fare_amount)                   AS median_fare
FROM fact_trips
GROUP BY ALL;

-- Monthly KPIs with exact monthly medians.
CREATE OR REPLACE TABLE agg_monthly_kpis AS
SELECT
  CAST(date_trunc('month', pickup_date) AS DATE) AS month_start,
  count(*)                              AS trips,
  sum(fare_amount)                      AS fare_sum,
  sum(total_amount)                     AS total_amount_sum,
  sum(trip_distance)                    AS distance_sum,
  sum(duration_min)                     AS duration_min_sum,
  median(duration_min)                  AS median_duration_min,
  median(trip_distance)                 AS median_distance_mi,
  median(fare_amount)                   AS median_fare,
  count(DISTINCT pu_location_id)        AS active_pickup_zones
FROM fact_trips
GROUP BY ALL;

-- Typical hourly profile: average trips per hour by weekday, per pickup zone.
-- Denominator = number of calendar days of that weekday in the period (zero-trip days count).
CREATE OR REPLACE TABLE agg_zone_dow_hour_profile AS
WITH day_counts AS (
  SELECT iso_dow, count(*) AS n_days FROM dim_date GROUP BY 1
)
SELECT
  h.pu_location_id,
  d.iso_dow,
  h.pickup_hour,
  sum(h.trips)                               AS trips,
  sum(h.trips) / any_value(dc.n_days)        AS avg_trips_per_day
FROM agg_hourly_zone_trips h
JOIN dim_date d USING (date_key)
JOIN day_counts dc USING (iso_dow)
GROUP BY ALL;
