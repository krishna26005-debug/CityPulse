-- Q7. What share of observed trips start or end at an airport zone, and how do they differ?
-- Airport zones in the TLC lookup: 1 = Newark Airport (EWR), 132 = JFK Airport, 138 = LaGuardia Airport.
WITH flows AS (
  SELECT month_start,
         (pu_location_id IN (1, 132, 138) OR do_location_id IN (1, 132, 138)) AS airport_trip,
         trips, fare_sum, distance_sum
  FROM agg_zone_pair_flows
)
SELECT
  strftime(month_start, '%Y-%m')                                            AS month,
  sum(trips)                                                                AS trips,
  sum(trips) FILTER (WHERE airport_trip)                                    AS airport_trips,
  round(100.0 * sum(trips) FILTER (WHERE airport_trip) / sum(trips), 2)     AS airport_share_pct,
  round(sum(fare_sum) FILTER (WHERE airport_trip)
        / sum(trips) FILTER (WHERE airport_trip), 2)                        AS airport_avg_fare_usd,
  round(sum(fare_sum) FILTER (WHERE NOT airport_trip)
        / sum(trips) FILTER (WHERE NOT airport_trip), 2)                    AS other_avg_fare_usd
FROM flows
GROUP BY month_start
ORDER BY month_start;
