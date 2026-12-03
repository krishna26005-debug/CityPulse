-- Q8. How do trip duration, distance, fare and speed vary through the day?
-- Averages use eligible trips as the denominator; speed = total miles / total hours (trip-weighted).
SELECT
  t.hour_label,
  sum(h.trips)                                                  AS trips,
  round(sum(h.duration_min_sum) / sum(h.trips), 1)              AS avg_duration_min,
  round(sum(h.distance_sum) / sum(h.trips), 2)                  AS avg_distance_mi,
  round(sum(h.fare_sum) / sum(h.trips), 2)                      AS avg_fare_usd,
  round(sum(h.distance_sum) / (sum(h.duration_min_sum) / 60), 1) AS avg_speed_mph
FROM agg_hourly_zone_trips h
JOIN dim_time t ON t.hour = h.pickup_hour
GROUP BY t.hour, t.hour_label
ORDER BY t.hour;
