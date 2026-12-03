import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from citypulse.simulation.allocation import AllocationError, allocate
from components import data, ui

ui.hero("Vehicle allocation scenario",
        "A hypothetical split of a fleet across zones in proportion to forecast pickups - an illustration, "
        "not an operating plan.", eyebrow="What-if planning", badge_kinds=("forecast", "scenario"))
ui.callout(
    "<b>Hypothetical planning illustration.</b> Splits a fleet size you choose across selected zones, either evenly "
    "or in proportion to forecast pickups. It does <b>not</b> model vehicle availability, travel between zones, trip "
    "length, driver behaviour or waiting times, and it is <b>not</b> evidence that any allocation would reduce waits, "
    "raise income or serve unmet demand.", warn=True)

test = data.forecast_test()
nd = data.forecast_next_day()
if test is None:
    st.warning("Forecast artifacts are missing. Run `python scripts/train_forecast.py`.")
    st.stop()
z = data.zones().set_index("zone_id")["zone_label"]

dates = sorted(test["date"].dt.date.unique())
opts = ([f"{nd['date'].iloc[0].date()} (forward forecast)"] if nd is not None and len(nd) else []) + \
       [f"{d} (backtest)" for d in reversed(dates)]
c1, c2, c3 = st.columns([2, 1, 1])
choice = c1.selectbox("Forecast day", opts, key="al_day",
                      help="Backtest days come from the test period, so actual pickups are shown for comparison.")
total = c2.number_input("Hypothetical vehicles", min_value=0, max_value=20000, value=500, step=50, key="al_total")
minimum = c3.number_input("Minimum per zone", min_value=0, max_value=100, value=2, step=1, key="al_min")

day = pd.Timestamp(choice.split(" ")[0])
src = nd if "forward" in choice else test[test["date"] == day]
fc = src.set_index("zone_id")["model_forecast"]
default = [int(i) for i in fc.sort_values(ascending=False).head(15).index]
sel = st.multiselect("Zones in scope (default: 15 highest forecasts)", [int(i) for i in fc.sort_values(ascending=False).index],
                     default=default, format_func=lambda i: z.get(i, str(i)), key=f"al_zones_{choice}")

try:
    out, notes = allocate(fc.loc[sel] if sel else fc.iloc[0:0], int(total), int(minimum))
except AllocationError as e:
    st.info(str(e))
    st.stop()

for n in notes:
    st.caption(n)
out["zone"] = out["zone_id"].map(z)
if "backtest" in choice:
    out["actual_pickups"] = out["zone_id"].map(test[test["date"] == day].set_index("zone_id")["pickups"])

c = st.columns(3)
ui.kpi(c[0], "Vehicles allocated", f"{int(out['proportional_vehicles'].sum()):,}", f"across {len(out)} zones (total preserved)")
ui.kpi(c[1], "Forecast pickups in scope", f"{out['forecast_pickups'].sum():,.0f}", f"for {day.date()}")
moved = int(out["difference"].clip(lower=0).sum())
ui.kpi(c[2], "Vehicles moved vs uniform", f"{moved:,}", "proportional plan minus even split")

fig = go.Figure()
fig.add_bar(y=out["zone"], x=out["uniform_vehicles"], orientation="h", name="Uniform", marker_color=ui.SERIES[1],
            marker_cornerradius=4, hovertemplate="%{y}<br>uniform: %{x} vehicles<extra></extra>")
fig.add_bar(y=out["zone"], x=out["proportional_vehicles"], orientation="h", name="Proportional to forecast",
            marker_color=ui.SERIES[0], marker_cornerradius=4,
            hovertemplate="%{y}<br>proportional: %{x} vehicles<extra></extra>")
fig.update_layout(barmode="group", xaxis_title="Vehicles (hypothetical)", yaxis_title=None, bargroupgap=0.1)
fig.update_yaxes(autorange="reversed")
ui.chart(fig, max(320, 28 * len(out) + 80), key="alloc")

cols = ["zone", "forecast_pickups", "forecast_share_pct", "uniform_vehicles", "proportional_vehicles", "difference"]
if "actual_pickups" in out:
    cols.insert(2, "actual_pickups")
st.dataframe(out[cols], hide_index=True, width="stretch",
             column_config={"zone": "Zone",
                            "forecast_pickups": st.column_config.NumberColumn("Forecast pickups", format="%.0f"),
                            "actual_pickups": st.column_config.NumberColumn("Actual pickups (backtest)", format="%.0f"),
                            "forecast_share_pct": st.column_config.NumberColumn("Share of forecast", format="%.1f%%"),
                            "uniform_vehicles": "Uniform", "proportional_vehicles": "Proportional",
                            "difference": st.column_config.NumberColumn("Difference", format="%+d")})

with st.expander("Formula and assumptions"):
    st.markdown(
        "1. Every selected zone first receives the **minimum per zone**.\n"
        "2. The remaining vehicles R are shared by weight: uniform weight = 1 per zone; proportional weight = forecast "
        "pickups. Zone quota = R x weight / sum(weights).\n"
        "3. Quotas are rounded with the **largest-remainder method**: take the whole part, then give the leftover "
        "vehicles one at a time to the largest fractional parts (ties: larger forecast, then lower zone id). "
        "The total always equals the number entered.\n"
        "4. If every selected forecast is zero, the proportional plan falls back to uniform.\n\n"
        "Daily pickup totals say nothing about *when* in the day vehicles are needed, how long trips take, or where "
        "vehicles end up after a drop-off. A real plan would need those, plus fleet availability and driver choices.")

ui.footer()
