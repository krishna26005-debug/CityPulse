import plotly.graph_objects as go
import streamlit as st

from components import data, ui

period = st.session_state["period"]
ui.hero("Time & trip patterns", "When trips happen and how trip length, speed and fares shift through the day.",
        eyebrow="Hours · weekdays · trip profile", badge_kinds=("historical",))
st.caption(f"Pickup months {period[0]} to {period[1]}. Hours are NYC local pickup time. "
           "Averages per day divide by every calendar day in the period, including days with no trips.")

z = data.zones()
z = z[~z["is_unknown_zone"]]
labels = dict(zip(z["zone_label"], z["zone_id"]))
picked = st.multiselect("Limit to pickup zones (optional)", sorted(labels), key="tp_zones",
                        placeholder="All zones")
ids = tuple(sorted(labels[p] for p in picked))
hp = data.hourly_profile(period, ids)
if hp.empty:
    st.info("No trips for this selection.")
    st.stop()

dow_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
pivot = hp.pivot_table(index="iso_dow", columns="pickup_hour", values="avg_trips_per_day", fill_value=0)
pivot = pivot.reindex(index=range(1, 8), columns=range(24), fill_value=0)
fig = go.Figure(go.Heatmap(
    z=pivot.values, x=[f"{h:02d}:00" for h in range(24)], y=dow_names, colorscale=ui.BLUE_SEQ,
    xgap=2, ygap=2, colorbar=dict(title="Avg pickups"),
    hovertemplate="%{y} %{x}<br>%{z:,.0f} pickups per day on average<extra></extra>"))
fig.update_layout(title="When do pickups happen? Average pickups by weekday and hour")
fig.update_yaxes(autorange="reversed", showgrid=False)
ui.chart(fig, 330, key="heat")

dc = data.day_counts(period)  # calendar days per ISO weekday in the period
hours = range(24)
wk_avg = hp[hp["iso_dow"] <= 5].groupby("pickup_hour")["trips"].sum().reindex(hours, fill_value=0) \
    / dc[dc.index <= 5].sum()
we_avg = hp[hp["iso_dow"] >= 6].groupby("pickup_hour")["trips"].sum().reindex(hours, fill_value=0) \
    / dc[dc.index >= 6].sum()
fig = go.Figure()
fig.add_scatter(x=wk_avg.index, y=wk_avg.values, mode="lines+markers", name="Weekday",
                line=dict(color=ui.SERIES[0], width=2), marker=dict(size=7),
                hovertemplate="%{x}:00 weekday<br>%{y:,.0f} pickups/day<extra></extra>")
fig.add_scatter(x=we_avg.index, y=we_avg.values, mode="lines+markers", name="Weekend",
                line=dict(color=ui.SERIES[1], width=2), marker=dict(size=7),
                hovertemplate="%{x}:00 weekend<br>%{y:,.0f} pickups/day<extra></extra>")
fig.update_layout(title="Weekday vs weekend: average pickups per hour", xaxis_title="Hour of day (pickup)",
                  yaxis_title="Pickups per day", hovermode="x unified")
fig.update_xaxes(dtick=2)
ui.chart(fig, 340, key="wkwe")

st.subheader("How trips change through the day")
byh = hp.groupby("pickup_hour")[["trips", "fare", "dur", "dist"]].sum()
byh["avg_duration"] = byh["dur"] / byh["trips"]
byh["avg_fare"] = byh["fare"] / byh["trips"]
byh["speed"] = byh["dist"] / (byh["dur"] / 60)
c1, c2, c3 = st.columns(3)
for col, (field, title, unit, fmt) in zip(
        (c1, c2, c3),
        [("avg_duration", "Average duration", "minutes", ".1f"),
         ("avg_fare", "Average fare", "USD", ".2f"),
         ("speed", "Average speed", "mph", ".1f")]):
    with col:
        fig = go.Figure(go.Scatter(x=byh.index, y=byh[field], mode="lines", line=dict(color=ui.SERIES[0], width=2),
                                   hovertemplate="%{x}:00<br>%{y:" + fmt + "} " + unit + "<extra></extra>"))
        fig.update_layout(title=title, xaxis_title="Hour", yaxis_title=unit, showlegend=False)
        fig.update_yaxes(rangemode="tozero")
        fig.update_xaxes(dtick=4)
        ui.chart(fig, 260, key=f"h_{field}")
st.caption("Average speed is trip-weighted (total miles / total trip hours). Fare is the metered fare_amount "
           "(excludes tips, tolls and surcharges). Speed falls during the working day, consistent with congestion, "
           "but this data cannot establish the cause.")

st.subheader("Monthly trend")
m = data.monthly()
sel = m[(m["ym"] >= period[0]) & (m["ym"] <= period[1])].copy()
sel["avg_fare"] = sel["fare_sum"] / sel["trips"]
c1, c2 = st.columns(2)
with c1:
    fig = go.Figure(go.Scatter(x=sel["month_start"], y=sel["median_duration_min"], mode="lines+markers",
                               line=dict(color=ui.SERIES[0], width=2), marker=dict(size=7),
                               hovertemplate="%{x|%b %Y}<br>median %{y:.1f} min<extra></extra>"))
    fig.update_layout(title="Median trip duration by month", yaxis_title="minutes")
    fig.update_yaxes(rangemode="tozero")
    ui.chart(fig, 280, key="m_dur")
with c2:
    fig = go.Figure(go.Scatter(x=sel["month_start"], y=sel["avg_fare"], mode="lines+markers",
                               line=dict(color=ui.SERIES[0], width=2), marker=dict(size=7),
                               hovertemplate="%{x|%b %Y}<br>$%{y:.2f} per trip<extra></extra>"))
    fig.update_layout(title="Average fare per trip by month", yaxis_title="USD")
    fig.update_yaxes(rangemode="tozero")
    ui.chart(fig, 280, key="m_fare")

ui.footer()
