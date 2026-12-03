-- Trip-level facts. fact_trips_all is a view over the cleaned monthly Parquet files and keeps
-- every source row with its quality flags; fact_trips holds only analysis-eligible trips.
-- Time attribution rule: every trip is dated by its PICKUP timestamp (NYC local time).

CREATE OR REPLACE VIEW fact_trips_all AS
SELECT * FROM read_parquet('{{processed_glob}}', hive_partitioning = false);

CREATE OR REPLACE VIEW fact_trips AS
SELECT
  trip_key,
  source_month,
  CAST(strftime(pickup_date, '%Y%m%d') AS INTEGER) AS date_key,
  pickup_date,
  pickup_hour,
  pickup_ts,
  dropoff_ts,
  pu_location_id,
  do_location_id,
  vendor_id,
  payment_type,
  passenger_count,
  trip_distance,
  duration_min,
  fare_amount,
  tip_amount,
  tolls_amount,
  total_amount,
  airport_fee,
  cbd_congestion_fee
FROM fact_trips_all
WHERE is_eligible;
