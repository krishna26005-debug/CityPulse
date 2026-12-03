-- Q5. Which pickup -> drop-off zone pairs are most common, and what do those trips look like?
-- Zone pairs describe origin and destination AREAS, not the route driven.
WITH pairs AS (
  SELECT pu_location_id, do_location_id,
         sum(trips) AS trips, sum(fare_sum) AS fare_sum,
         sum(distance_sum) AS distance_sum, sum(duration_min_sum) AS duration_sum
  FROM agg_zone_pair_flows
  GROUP BY ALL
)
SELECT
  row_number() OVER (ORDER BY trips DESC)        AS pair_rank,
  pz.pickup_zone, dz.dropoff_zone,
  pu_location_id = do_location_id                AS same_zone,
  trips,
  round(fare_sum / trips, 2)                     AS avg_fare_usd,
  round(distance_sum / trips, 2)                 AS avg_distance_mi,
  round(duration_sum / trips, 1)                 AS avg_duration_min
FROM pairs
JOIN dim_pickup_zone pz USING (pu_location_id)
JOIN dim_dropoff_zone dz USING (do_location_id)
QUALIFY pair_rank <= 15
ORDER BY pair_rank;
