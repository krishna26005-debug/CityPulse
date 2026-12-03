-- Q6. Which major pickup zones gained or lost the most activity between the first and last
-- three months of the period? Skills: date windows, conditional aggregation, DENSE_RANK.
WITH bounds AS (
  SELECT min(month_start) AS first_m, max(month_start) AS last_m FROM agg_monthly_kpis
),
by_zone AS (
  SELECT
    d.zone_id,
    sum(d.pickups) FILTER (WHERE d.pickup_date <  (SELECT first_m FROM bounds) + INTERVAL 3 MONTH) AS first_3m,
    sum(d.pickups) FILTER (WHERE d.pickup_date >= (SELECT last_m FROM bounds) - INTERVAL 2 MONTH)  AS last_3m
  FROM agg_daily_zone_trips d
  GROUP BY 1
),
ranked AS (
  SELECT *,
         dense_rank() OVER (ORDER BY first_3m DESC) AS rank_first,
         dense_rank() OVER (ORDER BY last_3m DESC)  AS rank_last
  FROM by_zone
  WHERE first_3m >= 30000          -- only zones with meaningful volume (>= ~330 pickups/day)
)
SELECT z.zone_label, first_3m, last_3m,
       round(100.0 * (last_3m - first_3m) / first_3m, 1) AS change_pct,
       rank_first, rank_last
FROM ranked JOIN dim_zone z USING (zone_id)
ORDER BY change_pct DESC;
