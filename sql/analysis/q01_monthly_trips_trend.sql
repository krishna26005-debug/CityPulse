-- Q1. How did observed trip volume change month to month?
-- Skills: CTE, LAG window function, period-over-period %, same-month-last-year comparison.
WITH monthly AS (
  SELECT month_start, trips, fare_sum / trips AS avg_fare
  FROM agg_monthly_kpis
)
SELECT
  strftime(month_start, '%Y-%m')                                        AS month,
  trips,
  round(avg_fare, 2)                                                    AS avg_fare_usd,
  trips - lag(trips) OVER (ORDER BY month_start)                        AS mom_change,
  round(100.0 * (trips - lag(trips) OVER (ORDER BY month_start))
        / lag(trips) OVER (ORDER BY month_start), 1)                    AS mom_change_pct,
  round(100.0 * (trips - lag(trips, 12) OVER (ORDER BY month_start))
        / lag(trips, 12) OVER (ORDER BY month_start), 1)                AS yoy_change_pct
FROM monthly
ORDER BY month_start;
