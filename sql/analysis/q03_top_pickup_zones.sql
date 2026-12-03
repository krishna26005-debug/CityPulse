-- Q3. Which taxi zones generate the most observed pickups, and how concentrated is activity?
-- Skills: join to role-played dimension, RANK, share of total, running (cumulative) share.
WITH zone_totals AS (
  SELECT pz.pickup_zone, pz.pickup_borough, sum(h.trips) AS pickups
  FROM agg_hourly_zone_trips h
  JOIN dim_pickup_zone pz USING (pu_location_id)
  GROUP BY ALL
),
ranked AS (
  SELECT *,
         rank() OVER (ORDER BY pickups DESC)                          AS pickup_rank,
         pickups / sum(pickups) OVER ()                               AS share,
         sum(pickups) OVER (ORDER BY pickups DESC
                            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
           / sum(pickups) OVER ()                                     AS cumulative_share
  FROM zone_totals
)
SELECT pickup_rank, pickup_zone, pickup_borough, pickups,
       round(100 * share, 2) AS share_pct, round(100 * cumulative_share, 1) AS cumulative_share_pct
FROM ranked
WHERE pickup_rank <= 15
ORDER BY pickup_rank;
