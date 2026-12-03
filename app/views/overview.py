import plotly.graph_objects as go
import streamlit as st

from components import data, ui

period = st.session_state["period"]
k = data.period_kpis(period)
m = data.monthly()

ui.hero("CityPulse",
        "Operations analytics for New York City yellow-taxi activity: where and when trips happen, "
        "how well next-day pickups can be forecast, and how a hypothetical fleet could be spread across zones.",
        eyebrow="NYC urban mobility · executive overview", badge_kinds=("historical",))

c1, c2 = st.columns([3, 2])
with c1:
    ui.callout(
        f"<b>What you are looking at.</b> {k['trips']:,} completed yellow-taxi trips from the official "
        f"NYC Taxi & Limousine Commission (TLC) trip records, pickup months <b>{period[0]}</b> to <b>{period[1]}</b>, "
        "after documented quality filters. Completed trips are <i>observed activity</i>: they do not measure "
        "everyone who wanted a taxi, waiting times or driver availability."
    )
with c2:
    ui.callout(
        "<b>Try this first:</b> open <b>Incoming Data Demo</b> and press <i>Ingest next replay batch</i> to watch "
        "the counters update, then see <b>Forecasts</b> for model vs. baseline accuracy."
    )

cols = st.columns(5)
delta = ""
if k["prev_trips"]:
    pct = 100 * (k["trips"] - k["prev_trips"]) / k["prev_trips"]
    delta = f"{ui.fmt_pct(pct)} vs {k['prev_label']}"
ui.kpi(cols[0], "Observed trips", ui.fmt_compact(k["trips"]), delta or "no equal-length prior period in data")
ui.kpi(cols[1], "Trips per day", ui.fmt_int(k["trips_per_day"]), f"average over {k['days']} days")
ui.kpi(cols[2], "Average fare", f"${k['avg_fare']:.2f}", "fare_amount per trip, excl. tips/fees")
ui.kpi(cols[3], "Average distance", f"{k['avg_distance']:.2f} mi", "metered miles per trip")
lo, hi = k["median_duration_range"]
ui.kpi(cols[4], "Median duration (min)", f"{lo:.1f}-{hi:.1f}", "range of monthly medians")

st.write("")
sel = m[(m["ym"] >= period[0]) & (m["ym"] <= period[1])]
fig = go.Figure()
fig.add_bar(x=sel["month_start"], y=sel["trips"], marker_color=ui.SERIES[0], name="Trips",
            marker_cornerradius=4,
            hovertemplate="%{x|%b %Y}<br>%{y:,.0f} trips<extra></extra>")
fig.update_layout(title="Observed trips per month", yaxis_title="Trips", xaxis_title=None, showlegend=False)
fig.update_xaxes(dtick="M1", tickformat="%b\n%Y")
ui.chart(fig, 330)

d = data.daily()
start, end = data.period_bounds(period)
dd = d[(d["pickup_date"].dt.date >= start) & (d["pickup_date"].dt.date <= end)].copy()
dd["avg7"] = dd["trips"].rolling(7, min_periods=7).mean()
fig = go.Figure()
fig.add_scatter(x=dd["pickup_date"], y=dd["trips"], mode="lines", name="Daily trips",
                line=dict(color=ui.SERIES_MUTED, width=1.5), hovertemplate="%{x|%a %d %b %Y}<br>%{y:,.0f} trips<extra></extra>")
fig.add_scatter(x=dd["pickup_date"], y=dd["avg7"], mode="lines", name="7-day average",
                line=dict(color=ui.SERIES[0], width=2), hovertemplate="%{x|%d %b %Y}<br>7-day avg %{y:,.0f}<extra></extra>")
fig.update_layout(title="Daily trips with 7-day average", yaxis_title="Trips per day", hovermode="x unified")
ui.chart(fig, 330)

st.subheader("Key observations for the selected period")
st.caption("Computed live from the prepared data. They describe patterns, not causes.")
peak = sel.loc[sel["trips"].idxmax()]
low = sel.loc[sel["trips"].idxmin()]
za = data.zone_activity(period)
top = za.sort_values("pickups", ascending=False)
manh_share = 100 * za.loc[za["borough"] == "Manhattan", "pickups"].sum() / za["pickups"].sum()
top4 = ", ".join(top["zone_name"].head(4))
hp = data.hourly_profile(period)
dc = data.day_counts(period)
wk = hp[hp["iso_dow"] <= 5].groupby("pickup_hour")["trips"].sum() / dc[dc.index <= 5].sum()
we = hp[hp["iso_dow"] >= 6].groupby("pickup_hour")["trips"].sum() / dc[dc.index >= 6].sum()
night = [0, 1, 2, 3]
night_ratio = we.reindex(night).sum() / wk.reindex(night).sum()
air = data.airport_summary(period)
st.markdown(
    f"- Busiest month: **{peak['ym']}** ({peak['trips']:,} trips); quietest: **{low['ym']}** ({low['trips']:,}).\n"
    f"- Manhattan zones account for **{manh_share:.1f}%** of pickups. The four busiest pickup zones are {top4}.\n"
    f"- The busiest weekday pickup hour is **{int(wk.idxmax()):02d}:00**. Between 00:00 and 04:00, weekend days "
    f"average **{night_ratio:.1f}x** the pickups of weekdays.\n"
    f"- Trips starting or ending at an airport zone (JFK, LaGuardia, Newark) are **{air['share']:.1f}%** of trips, "
    f"with an average fare of **${air['airport_fare']:.2f}** vs **${air['other_fare']:.2f}** for other trips."
)
st.caption(
    "Comparing months before and after December 2025: until November 2025, 3-8% of each month's records had an "
    "unrecorded payment type and a zero or negative fare (excluded here); from December 2025 almost none do. "
    "Part of any change in observed trips across that boundary therefore reflects how records were kept, not travel. "
    "See Methodology."
)

ui.footer()
