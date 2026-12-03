-- Reconciliation checks. Each row is one check; `passed` must be TRUE for every row.
CREATE OR REPLACE TABLE reconciliation_checks AS
WITH
src AS (SELECT count(*) AS n FROM fact_trips_all),
elig AS (SELECT count(*) AS n FROM fact_trips),
excl AS (SELECT count(*) AS n FROM fact_trips_all WHERE NOT is_eligible),
hourly AS (SELECT sum(trips) AS n, sum(fare_sum) AS fare FROM agg_hourly_zone_trips),
daily_pu AS (SELECT sum(pickups) AS n, sum(dropoffs) AS d FROM agg_daily_zone_trips),
pairs AS (SELECT sum(trips) AS n FROM agg_zone_pair_flows),
dkpi AS (SELECT sum(trips) AS n, sum(fare_sum) AS fare FROM agg_daily_kpis),
mkpi AS (SELECT sum(trips) AS n FROM agg_monthly_kpis),
fare_src AS (SELECT sum(fare_amount) AS fare FROM fact_trips),
joined_pu AS (  -- joining a dimension must not inflate counts
  SELECT count(*) AS n FROM fact_trips f JOIN dim_pickup_zone z USING (pu_location_id)
),
joined_both AS (
  SELECT count(*) AS n FROM fact_trips f
  JOIN dim_pickup_zone pz USING (pu_location_id)
  JOIN dim_dropoff_zone dz USING (do_location_id)
  JOIN dim_date d USING (date_key)
),
unmatched_zone AS (
  SELECT count(*) AS n FROM fact_trips f
  WHERE pu_location_id NOT IN (SELECT zone_id FROM dim_zone)
     OR do_location_id NOT IN (SELECT zone_id FROM dim_zone)
),
dim_zone_dupes AS (SELECT count(*) - count(DISTINCT zone_id) AS n FROM dim_zone),
dim_date_dupes AS (SELECT count(*) - count(DISTINCT date_key) AS n FROM dim_date),
dates_missing AS (
  SELECT count(*) AS n FROM fact_trips WHERE date_key NOT IN (SELECT date_key FROM dim_date)
)
SELECT 'source rows = eligible + excluded' AS check_name,
       (SELECT n FROM src) AS expected, (SELECT n FROM elig) + (SELECT n FROM excl) AS actual
UNION ALL SELECT 'hourly aggregate trips = eligible trips', (SELECT n FROM elig), (SELECT n FROM hourly)
UNION ALL SELECT 'daily zone pickups = eligible trips', (SELECT n FROM elig), (SELECT n FROM daily_pu)
UNION ALL SELECT 'daily zone drop-offs = eligible trips', (SELECT n FROM elig), (SELECT d FROM daily_pu)
UNION ALL SELECT 'zone-pair flows = eligible trips', (SELECT n FROM elig), (SELECT n FROM pairs)
UNION ALL SELECT 'daily KPI trips = eligible trips', (SELECT n FROM elig), (SELECT n FROM dkpi)
UNION ALL SELECT 'monthly KPI trips = eligible trips', (SELECT n FROM elig), (SELECT n FROM mkpi)
UNION ALL SELECT 'pickup-zone join does not inflate', (SELECT n FROM elig), (SELECT n FROM joined_pu)
UNION ALL SELECT 'pickup+dropoff+date joins do not inflate', (SELECT n FROM elig), (SELECT n FROM joined_both)
UNION ALL SELECT 'eligible trips with zone missing from dim_zone', 0, (SELECT n FROM unmatched_zone)
UNION ALL SELECT 'duplicate keys in dim_zone', 0, (SELECT n FROM dim_zone_dupes)
UNION ALL SELECT 'duplicate keys in dim_date', 0, (SELECT n FROM dim_date_dupes)
UNION ALL SELECT 'eligible trips outside dim_date', 0, (SELECT n FROM dates_missing)
UNION ALL SELECT 'hourly fare sum = trip-level fare sum (cents)',
       CAST(round((SELECT fare FROM fare_src) * 100) AS BIGINT), CAST(round((SELECT fare FROM hourly) * 100) AS BIGINT)
UNION ALL SELECT 'daily KPI fare sum = trip-level fare sum (cents)',
       CAST(round((SELECT fare FROM fare_src) * 100) AS BIGINT), CAST(round((SELECT fare FROM dkpi) * 100) AS BIGINT);

CREATE OR REPLACE TABLE reconciliation_checks AS
SELECT *, expected = actual AS passed FROM reconciliation_checks;
