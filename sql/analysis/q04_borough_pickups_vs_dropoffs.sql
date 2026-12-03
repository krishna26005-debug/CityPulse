-- Q4. How do pickups and drop-offs compare by borough (pickup and drop-off as separate roles)?
WITH pu AS (
  SELECT z.borough, sum(d.pickups) AS pickups
  FROM agg_daily_zone_trips d JOIN dim_zone z USING (zone_id) GROUP BY 1
),
dropoffs AS (
  SELECT z.borough, sum(d.dropoffs) AS dropoffs
  FROM agg_daily_zone_trips d JOIN dim_zone z USING (zone_id) GROUP BY 1
)
SELECT
  borough,
  COALESCE(pickups, 0)                                     AS pickups,
  COALESCE(dropoffs, 0)                                    AS dropoffs,
  COALESCE(dropoffs, 0) - COALESCE(pickups, 0)             AS net_inflow,
  round(100.0 * pickups / sum(pickups) OVER (), 2)         AS pickup_share_pct,
  round(100.0 * dropoffs / sum(dropoffs) OVER (), 2)       AS dropoff_share_pct
FROM pu FULL OUTER JOIN dropoffs USING (borough)
ORDER BY pickups DESC NULLS LAST;
