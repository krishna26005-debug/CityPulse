import pandas as pd
import streamlit as st

from components import data, ui

ui.hero("Methodology & data quality",
        "Sources, cleaning rules, reconciliation checks, metric definitions and limitations.",
        eyebrow="How the numbers are made", badge_kinds=("historical",))
ws = data.warehouse_summary()
dq = data.data_quality()
man = data.manifest()

st.subheader("Data source")
st.markdown(
    "- **Source:** [NYC Taxi & Limousine Commission (TLC) Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page), "
    "yellow taxi trip records (Parquet), the official taxi-zone lookup table and taxi-zone shapefile.\n"
    "- TLC publishes monthly files with a delay of roughly two months. **CityPulse is not real-time.**\n"
    "- TLC notes that trip data is submitted by technology providers and that it cannot guarantee its accuracy or "
    "completeness. CityPulse is an independent portfolio project and is not affiliated with or endorsed by NYC TLC."
)
if ws:
    t = ws["totals"]
    c = st.columns(4)
    ui.kpi(c[0], "Source rows", f"{t['source_rows']:,}", f"{len(ws['months'])} monthly files")
    ui.kpi(c[1], "Eligible trips", f"{t['eligible_trips']:,}",
           f"{100 * t['eligible_trips'] / t['source_rows']:.1f}% of source rows")
    ui.kpi(c[2], "Pickup zones with trips", f"{t['pickup_zones']}", "of 265 TLC zone ids")
    ui.kpi(c[3], "Reconciliation checks", "all passed" if ws["reconciliation_passed"] else "FAILED",
           f"{len(ws['reconciliation'])} checks")

st.subheader("Source files")
files = [e for e in man.get("files", {}).values()]
if files:
    mf = pd.DataFrame(files)
    cols = [c for c in ["file_name", "month", "num_rows", "size_bytes", "sha256", "accessed_at", "status", "source_changed"] if c in mf]
    mf = mf[cols].sort_values("file_name")
    if "sha256" in mf:
        mf["sha256"] = mf["sha256"].astype(str).str[:16] + "..."
    st.dataframe(mf, hide_index=True, width="stretch")

st.subheader("Quality rules and excluded rows")
st.markdown(
    "Every source row is kept in the processed data with flags; analytics use rows with **no exclusion flag**.\n\n"
    "| Flag | Rule | Excluded? |\n|---|---|---|\n"
    "| outside_month | pickup month differs from the file's month (mis-dated records) | yes |\n"
    "| missing_timestamp | pickup or drop-off time missing | yes |\n"
    "| invalid_zone | zone id missing or not in the TLC lookup | yes |\n"
    "| nonpositive_duration | drop-off at or before pickup | yes |\n"
    "| duration_too_short / too_long | under 1 minute / over 6 hours | yes |\n"
    "| invalid_distance | distance <= 0 or > 100 miles | yes |\n"
    "| nonpositive_fare | fare_amount or total_amount <= 0 (voids, refunds, disputes, no-charge) | yes |\n"
    "| fare_outlier | fare_amount > $1,000 | yes |\n"
    "| exact_duplicate | identical to an earlier row on all 20 source fields | yes (none found) |\n"
    "| unknown_zone | zone 264 (Unknown) or 265 (Outside NYC) | no - kept, labelled |\n"
    "| missing_passenger_count | passenger_count missing | no - informational |\n"
    "| dst_window | trip touches a daylight-saving change day | no - informational |\n"
)
if dq.get("months"):
    rows = []
    for m, v in sorted(dq["months"].items()):
        rows.append({"month": m, "source_rows": v["source_rows"], "eligible": v["eligible_rows"],
                     "excluded_pct": 100 * v["excluded_rows"] / v["source_rows"], **v["flags"]})
    df = pd.DataFrame(rows)
    st.dataframe(df, hide_index=True, width="stretch",
                 column_config={"excluded_pct": st.column_config.NumberColumn("excluded %", format="%.2f")})
    st.caption("A row can carry several flags, so flag counts do not add up to the excluded total.")
    st.markdown(
        "**A change in the source records around December 2025.** The excluded share falls from 10-13% "
        "(Apr-Nov 2025) to about 5% (Dec 2025 onward). The difference is almost entirely records with "
        "`payment_type = 0` (not recorded) and a zero or negative fare: 3-8% of rows per month until November 2025, "
        "about 0.02% afterwards. The reason is not documented in the data, so CityPulse does not adjust for it. "
        "Effect: April 2026 vs April 2025 is +0.1% in eligible trips but -3.5% in source rows, so year-over-year "
        "comparisons that span the change should be read with care."
    )

if ws:
    st.subheader("Reconciliation checks (SQL)")
    st.dataframe(pd.DataFrame(ws["reconciliation"]), hide_index=True, width="stretch")

st.subheader("Metric definitions")
st.markdown(
    "| Metric | Definition | Unit | Denominator |\n|---|---|---|---|\n"
    "| Observed trips | count of eligible trips | trips | - |\n"
    "| Trips per day | observed trips / calendar days in period | trips/day | calendar days |\n"
    "| Average fare | sum(fare_amount) / trips | USD | eligible trips |\n"
    "| Average total amount | sum(total_amount) / trips (incl. surcharges, tolls, card tips) | USD | eligible trips |\n"
    "| Average distance | sum(trip_distance) / trips | miles | eligible trips |\n"
    "| Average duration | sum(drop-off - pickup) / trips, DST-aware | minutes | eligible trips |\n"
    "| Median duration | exact median per month (medians cannot be averaged across months) | minutes | eligible trips |\n"
    "| Pickups / drop-offs by zone | trips by pickup zone / drop-off zone, dated by pickup time | trips | - |\n"
    "| Net inflow | drop-offs - pickups for a zone | trips | - |\n"
    "| WAPE | sum abs(forecast - actual) / sum actual | % | actual pickups |\n"
)
st.subheader("Limitations")
st.markdown(
    "- Completed trips show **observed activity only**: not unmet demand, waiting times, driver availability or income.\n"
    "- Yellow taxis are only one part of NYC for-hire travel (green taxis and app-based for-hire vehicles are not included).\n"
    "- Zones are areas; there are no exact pickup coordinates or routes.\n"
    "- Tips are recorded only for card payments, so total amount understates cash tips.\n"
    "- Forecasts cover zones averaging >= 10 pickups/day; quieter zones are excluded and error rises as volume falls.\n"
    "- The allocation page is a hypothetical illustration, not an optimised or validated operating plan.\n"
    "- A recording change around December 2025 (see above) affects comparisons of eligible trips across that date."
)

ui.footer()
