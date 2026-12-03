-- Q2. When is observed pickup activity highest, and how do weekdays differ from weekends?
-- Skills: conditional aggregation, correct per-day denominators (calendar days, not active days).
WITH day_type_days AS (
  SELECT count(*) FILTER (WHERE NOT is_weekend) AS weekday_days,
         count(*) FILTER (WHERE is_weekend)     AS weekend_days
  FROM dim_date
),
hourly AS (
  SELECT h.pickup_hour,
         sum(h.trips) FILTER (WHERE NOT d.is_weekend) AS weekday_trips,
         sum(h.trips) FILTER (WHERE d.is_weekend)     AS weekend_trips
  FROM agg_hourly_zone_trips h
  JOIN dim_date d USING (date_key)
  GROUP BY 1
)
SELECT
  t.hour_label,
  t.day_part,
  round(weekday_trips / weekday_days, 0) AS avg_trips_per_weekday,
  round(weekend_trips / weekend_days, 0) AS avg_trips_per_weekend_day,
  round(100.0 * (weekend_trips / weekend_days) / (weekday_trips / weekday_days) - 100, 1)
                                          AS weekend_vs_weekday_pct
FROM hourly
JOIN dim_time t ON t.hour = hourly.pickup_hour
CROSS JOIN day_type_days
ORDER BY t.hour;
