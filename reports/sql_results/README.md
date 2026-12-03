# SQL analysis results

Produced by `python scripts/build_warehouse.py` from `sql/analysis/q01`–`q08` (DuckDB) over
65,455,099 eligible trips, 2025-04-01 to 2026-09-30. Each CSV is the query's full output. These
are descriptive patterns, not causes.

| Query | Question | Key result |
|---|---|---|
| q01_monthly_trips_trend | How do monthly trips change (MoM, YoY with `LAG`)? | Busiest month 2025-05 (4,078,050); quietest 2026-08 (3,152,426), then 2025-08 (3,168,214). Sep 2026 +16.0% vs Aug 2026. YoY spans the Dec-2025 recording change (see caution) |
| q02_hourly_weekday_vs_weekend | Average pickups per hour, weekday vs weekend | Weekday peak 18:00 (7,951 per day). At 02:00 and 03:00, weekend days average about 5.5× weekday pickups (+446%, +461%); 00:00–03:59 combined is about 3.8× |
| q03_top_pickup_zones | Which zones generate most pickups? | Upper East Side South 2,939,204 (4.49%), Midtown Center 2,764,994, JFK Airport 2,718,504, Upper East Side North 2,566,340. Top 15 zones = 47.1% |
| q04_borough_pickups_vs_dropoffs | Net flow by borough | Manhattan 86.27% of pickups; Queens is a net origin (−2,420,301); JFK and LaGuardia account for about 74% of its pickups; Brooklyn a net destination (+1,501,450) |
| q05_top_zone_pairs | Most common origin–destination zone pairs | Upper East Side South → Upper East Side North 425,357 trips; the top pairs are short trips within the Upper East Side |
| q06_zone_rank_movers | Which zones with ≥ 30,000 pickups in Apr–Jun 2025 (54 zones) grew or shrank most by Jul–Sep 2026? | Alphabet City +41.6%; Upper East Side North −22.6%; Central Park −28.5%; East Elmhurst −36.7%. The first window predates the Dec-2025 recording change and the windows are different seasons, so treat these as indicative |
| q07_airport_trip_share | Share and fares of trips touching JFK, LaGuardia or Newark | 7.25–10.17% of trips per month; average airport fare about $55–58 vs $16–20 for other trips |
| q08_trip_profile_by_hour | Duration, distance, fare and speed by pickup hour | Speed about 20 mph at 05:00 vs about 11 mph from 09:00 to 10:00; early-morning trips are longest (about 6 mi at 05:00) |

**Caution.** The average non-airport fare rises from about $16–17 (Apr–Nov 2025) to about
$18–19 (Dec 2025 onward). This coincides with the recording change described in
`reports/DATA_QUALITY_REPORT.md`. The data alone does not establish the cause.
