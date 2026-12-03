-- CityPulse warehouse: dimensions.
-- Placeholders ({{...}}) are substituted by src/citypulse/analytics/warehouse.py.

-- Zone dimension (official TLC lookup). Role-played as pickup and drop-off zone.
CREATE OR REPLACE TABLE dim_zone AS
SELECT zone_id, zone_name, borough, service_zone, zone_label, is_unknown_zone
FROM read_parquet('{{dim_zone_parquet}}');

CREATE OR REPLACE VIEW dim_pickup_zone AS
SELECT zone_id AS pu_location_id, zone_name AS pickup_zone, borough AS pickup_borough,
       service_zone AS pickup_service_zone, zone_label AS pickup_zone_label
FROM dim_zone;

CREATE OR REPLACE VIEW dim_dropoff_zone AS
SELECT zone_id AS do_location_id, zone_name AS dropoff_zone, borough AS dropoff_borough,
       service_zone AS dropoff_service_zone, zone_label AS dropoff_zone_label
FROM dim_zone;

-- Date dimension covering the analysis period. US federal holidays are loaded from Python.
CREATE OR REPLACE TABLE dim_date AS
WITH days AS (
  SELECT CAST(d AS DATE) AS date
  FROM range(DATE '{{start_date}}', DATE '{{end_date}}' + INTERVAL 1 DAY, INTERVAL 1 DAY) t(d)
)
SELECT
  CAST(strftime(date, '%Y%m%d') AS INTEGER)            AS date_key,
  date,
  year(date)                                          AS year,
  month(date)                                         AS month_num,
  strftime(date, '%b')                                AS month_short,
  CAST(date_trunc('month', date) AS DATE)             AS month_start,
  strftime(date, '%Y-%m')                             AS year_month,
  quarter(date)                                       AS quarter,
  isodow(date)                                        AS iso_dow,          -- 1 = Monday
  strftime(date, '%a')                                AS dow_short,
  isodow(date) IN (6, 7)                              AS is_weekend,
  CAST(date_trunc('week', date) AS DATE)              AS week_start,       -- Monday
  COALESCE(h.holiday_name IS NOT NULL, FALSE)         AS is_us_federal_holiday,
  h.holiday_name
FROM days
LEFT JOIN holidays h USING (date);

-- Hour-of-day dimension.
CREATE OR REPLACE TABLE dim_time AS
SELECT
  h AS hour,
  lpad(CAST(h AS VARCHAR), 2, '0') || ':00'           AS hour_label,
  CASE WHEN h BETWEEN 0 AND 5  THEN 'Overnight (00-05)'
       WHEN h BETWEEN 6 AND 9  THEN 'Morning peak (06-09)'
       WHEN h BETWEEN 10 AND 15 THEN 'Midday (10-15)'
       WHEN h BETWEEN 16 AND 19 THEN 'Evening peak (16-19)'
       ELSE 'Late evening (20-23)' END                AS day_part,
  CASE WHEN h BETWEEN 0 AND 5 THEN 1 WHEN h BETWEEN 6 AND 9 THEN 2
       WHEN h BETWEEN 10 AND 15 THEN 3 WHEN h BETWEEN 16 AND 19 THEN 4 ELSE 5 END AS day_part_order
FROM range(0, 24) t(h);
