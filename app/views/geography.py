import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from components import data, ui

period = st.session_state["period"]
ui.hero("Geographic patterns", "Where trips start and end across New York City's 263 taxi zones.",
        eyebrow="Zones · boroughs · flows", badge_kinds=("historical",))
st.caption(
    f"Pickup months {period[0]} to {period[1]}. TLC records give a pickup and drop-off **taxi zone**, not GPS "
    "coordinates, so the map shades whole zones and zone pairs describe origin and destination areas, not routes."
)

za = data.zone_activity(period)
geo = data.geojson()

c1, c2 = st.columns([2, 1])
metric = c1.radio("Map metric", ["Pickups", "Drop-offs", "Net inflow (drop-offs minus pickups)"],
                  horizontal=True, key="geo_metric")
scale = c2.radio("Colour scale", ["Log", "Linear"], horizontal=True, key="geo_scale",
                 help="Activity is extremely concentrated; a log scale keeps quieter zones visible.")

col = {"Pickups": "pickups", "Drop-offs": "dropoffs"}.get(metric, "net_inflow")
mapped = za[~za["is_unknown_zone"]].copy()
if geo is None:
    st.warning("Zone geometry is unavailable, showing a ranked table instead.")
    st.dataframe(mapped.sort_values(col, ascending=False)[["zone_label", col]], hide_index=True)
else:
    import numpy as np

    if col == "net_inflow":
        lim = float(np.nanpercentile(mapped[col].abs(), 98)) or 1.0
        fig = px.choropleth(mapped, geojson=geo, locations="zone_id", color=col,
                                color_continuous_scale=ui.DIVERGING, range_color=(-lim, lim),
                                hover_name="zone_label",
                                hover_data={"zone_id": False, "pickups": ":,.0f", "dropoffs": ":,.0f", col: ":+,.0f"})
        cb_title = "Net inflow"
    else:
        mapped["value"] = np.log10(mapped[col].clip(lower=1)) if scale == "Log" else mapped[col]
        fig = px.choropleth(mapped, geojson=geo, locations="zone_id", color="value",
                                color_continuous_scale=ui.BLUE_SEQ, hover_name="zone_label",
                                hover_data={"zone_id": False, "value": False, "pickups": ":,.0f", "dropoffs": ":,.0f"})
        cb_title = metric
        if scale == "Log":
            ticks = [v for v in [1, 10, 100, 1_000, 10_000, 100_000, 1_000_000] if v <= mapped[col].max() * 1.5]
            fig.update_coloraxes(colorbar=dict(tickvals=np.log10(ticks), ticktext=[ui.fmt_compact(t) for t in ticks]))
    fig.update_traces(marker_line_width=0.4, marker_line_color=ui.SURFACE)
    # SVG geo projection fitted to the zones: no WebGL, no external map tiles needed.
    fig.update_geos(fitbounds="locations", visible=False, projection_type="mercator")
    fig.update_layout(coloraxis_colorbar=dict(title=cb_title), margin=dict(l=0, r=0, t=10, b=0))
    ui.chart(fig, 560, key="zone_map")
    st.caption("Zone boundaries: official TLC taxi-zone shapefile, simplified for the web. Zones 264 (Unknown) and "
               "265 (Outside NYC) have no geometry and are listed in the tables below.")

st.subheader("By borough")
b = za.groupby("borough", as_index=False)[["pickups", "dropoffs"]].sum().sort_values("pickups", ascending=True)
fig = go.Figure()
fig.add_bar(y=b["borough"], x=b["pickups"], orientation="h", name="Pickups", marker_color=ui.SERIES[0],
            marker_cornerradius=4, hovertemplate="%{y}<br>%{x:,.0f} pickups<extra></extra>")
fig.add_bar(y=b["borough"], x=b["dropoffs"], orientation="h", name="Drop-offs", marker_color=ui.SERIES[1],
            marker_cornerradius=4, hovertemplate="%{y}<br>%{x:,.0f} drop-offs<extra></extra>")
fig.update_layout(barmode="group", xaxis_title="Trips", yaxis_title=None, bargroupgap=0.1)
fig.update_xaxes(type="log", title="Trips (log scale)", dtick=1)
ui.chart(fig, 340, key="borough_bar")

c1, c2 = st.columns(2)
with c1:
    st.subheader("Top pickup zones")
    t = za.sort_values("pickups", ascending=False).head(15).copy()
    t["share_pct"] = 100 * t["pickups"] / za["pickups"].sum()
    t["avg_fare"] = t["fare_sum"] / t["pickups"]
    st.dataframe(
        t[["zone_name", "borough", "pickups", "share_pct", "avg_fare"]], hide_index=True, width="stretch",
        column_config={"zone_name": "Zone", "borough": "Borough",
                       "pickups": st.column_config.NumberColumn("Pickups", format="localized"),
                       "share_pct": st.column_config.ProgressColumn("Share of pickups", format="%.1f%%", width="medium",
                                                                    min_value=0, max_value=float(t["share_pct"].max())),
                       "avg_fare": st.column_config.NumberColumn("Avg fare ($)", format="%.2f")})
with c2:
    st.subheader("Top drop-off zones")
    t = za.sort_values("dropoffs", ascending=False).head(15).copy()
    t["share_pct"] = 100 * t["dropoffs"] / za["dropoffs"].sum()
    t["net"] = t["net_inflow"]
    st.dataframe(
        t[["zone_name", "borough", "dropoffs", "share_pct", "net"]], hide_index=True, width="stretch",
        column_config={"zone_name": "Zone", "borough": "Borough",
                       "dropoffs": st.column_config.NumberColumn("Drop-offs", format="localized"),
                       "share_pct": st.column_config.ProgressColumn("Share of drop-offs", format="%.1f%%", width="medium",
                                                                    min_value=0, max_value=float(t["share_pct"].max())),
                       "net": st.column_config.NumberColumn("Net inflow", format="%+d",
                                                            help="Drop-offs minus pickups in this zone")})

st.subheader("Most common pickup -> drop-off zone pairs")
boroughs = ["All boroughs"] + sorted(za["borough"].unique())
bsel = st.selectbox("Pairs touching borough", boroughs, key="pair_borough")
pairs = data.zone_pairs(period, 20, None if bsel == "All boroughs" else bsel)
st.dataframe(pairs, hide_index=True, width="stretch",
             column_config={"pickup_zone": "Pickup zone", "dropoff_zone": "Drop-off zone",
                            "trips": st.column_config.NumberColumn("Trips", format="localized"),
                            "avg_fare": st.column_config.NumberColumn("Avg fare ($)", format="%.2f"),
                            "avg_distance": st.column_config.NumberColumn("Avg distance (mi)", format="%.2f"),
                            "avg_duration": st.column_config.NumberColumn("Avg duration (min)", format="%.1f")})
st.caption("A pair counts trips from one zone to another; it does not show the path taken. Same-zone pairs are "
           "short trips that start and end inside one zone.")

ui.footer()
