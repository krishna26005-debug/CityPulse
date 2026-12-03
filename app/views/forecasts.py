import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import data, ui

ui.hero("Next-day pickup forecasts",
        "How accurately pickups per zone can be predicted one day ahead, compared with simple baselines.",
        eyebrow="Model evaluation · test period Jul-Sep 2026", badge_kinds=("historical", "forecast"))
met = data.forecast_metrics()
test = data.forecast_test()
if met is None or test is None:
    st.warning("Forecast artifacts are missing. Run `python scripts/train_forecast.py`.")
    st.stop()

sp = met["splits"]
ui.callout(
    f"<b>Target:</b> eligible pickups per taxi zone per day, forecast at the end of the previous day. "
    f"<b>Zones:</b> {met['zones_modeled']} zones averaging at least {met['min_avg_daily_pickups']} pickups/day in training "
    f"({len(met['zones_excluded_low_volume'])} quieter zones excluded). "
    f"<b>Chronological split:</b> train {sp['train']['start']} to {sp['train']['end']}, validation "
    f"{sp['validation']['start']} to {sp['validation']['end']} (used to pick the model), test "
    f"{sp['test']['start']} to {sp['test']['end']} (used once, for the numbers below)."
)

NAMES = {"model_forecast": f"Model ({met['selected_model']})", "seasonal_naive_last_week": "Same day last week",
         "naive_previous_day": "Previous day", "moving_average_7d": "7-day moving average"}
rows = []
for k, name in NAMES.items():
    r = met["test_overall"][k]
    rows.append({"Method": name, "WAPE %": r["wape_pct"], "MAE (trips)": r["mae"], "RMSE (trips)": r["rmse"],
                 "Bias %": r["bias_pct"], "Zone-days": r["n"]})
tbl = pd.DataFrame(rows)
best_base = tbl.iloc[1:]["WAPE %"].min()
model_wape = tbl.iloc[0]["WAPE %"]

c = st.columns(3)
ui.kpi(c[0], "Model test WAPE", f"{model_wape:.2f}%", "lower is better; zone-day level")
ui.kpi(c[1], "Best baseline WAPE", f"{best_base:.2f}%", tbl.iloc[1:].loc[tbl.iloc[1:]['WAPE %'].idxmin(), 'Method'])
rel = 100 * (best_base - model_wape) / best_base
ui.kpi(c[2], "Relative error reduction", f"{rel:.0f}%" if rel > 0 else "none",
       "vs best baseline on the test period" if rel > 0 else "model did not beat the best baseline")

st.subheader("Test-period accuracy vs baselines")
st.dataframe(tbl, hide_index=True, width="stretch",
             column_config={"WAPE %": st.column_config.NumberColumn(format="%.2f"),
                            "MAE (trips)": st.column_config.NumberColumn(format="%.1f"),
                            "RMSE (trips)": st.column_config.NumberColumn(format="%.1f"),
                            "Bias %": st.column_config.NumberColumn(format="%+.2f"),
                            "Zone-days": st.column_config.NumberColumn(format="localized")})
st.caption("WAPE = sum of absolute errors / sum of actual pickups. It is used instead of MAPE because MAPE is "
           "unstable for low-volume zone-days. Bias = (forecast - actual) / actual, summed.")

st.subheader("Accuracy by zone volume")
tiers = met["test_by_volume_tier"]
tier_rows = [{"Volume tier": t, **{NAMES[k]: v[k]["wape_pct"] for k in NAMES}, "Zone-days": v["model_forecast"]["n"]}
             for t, v in tiers.items()]
tdf = pd.DataFrame(tier_rows)
order = ["high (>=500/day)", "medium (100-499/day)", "low (10-99/day)"]
tdf["o"] = tdf["Volume tier"].map({t: i for i, t in enumerate(order)})
tdf = tdf.sort_values("o").drop(columns="o")
fig = go.Figure()
for i, k in enumerate(NAMES.values()):
    fig.add_bar(x=tdf["Volume tier"], y=tdf[k], name=k, marker_color=ui.SERIES[i], marker_cornerradius=4,
                hovertemplate="%{x}<br>" + k + ": %{y:.1f}% WAPE<extra></extra>")
fig.update_layout(barmode="group", yaxis_title="WAPE % (test period)", title="Error is much higher for quieter zones")
ui.chart(fig, 340, key="tier")

st.subheader("Actual vs forecast for one zone")
z = data.zones().set_index("zone_id")["zone_label"]
vol = test.groupby("zone_id")["pickups"].mean().sort_values(ascending=False)
options = [int(i) for i in vol.index]
zid = st.selectbox("Zone (sorted by test-period volume)", options, format_func=lambda i: z.get(i, str(i)), key="fc_zone")
zt = test[test["zone_id"] == zid].sort_values("date")
fig = go.Figure()
fig.add_scatter(x=zt["date"], y=zt["pickups"], mode="lines", name="Actual", line=dict(color=ui.INK, width=2),
                hovertemplate="%{x|%a %d %b}<br>actual %{y:,.0f}<extra></extra>")
fig.add_scatter(x=zt["date"], y=zt["model_forecast"], mode="lines", name="Model forecast",
                line=dict(color=ui.SERIES[0], width=2), hovertemplate="model %{y:,.0f}<extra></extra>")
fig.add_scatter(x=zt["date"], y=zt["seasonal_naive_last_week"], mode="lines", name="Same day last week",
                line=dict(color=ui.SERIES[1], width=1.5), hovertemplate="baseline %{y:,.0f}<extra></extra>")
fig.update_layout(yaxis_title="Pickups per day", hovermode="x unified", title=z.get(zid, ""))
fig.update_yaxes(rangemode="tozero")
ui.chart(fig, 360, key="fc_line")
zerr = lambda col: 100 * (zt[col] - zt["pickups"]).abs().sum() / zt["pickups"].sum() if zt["pickups"].sum() else float("nan")  # noqa: E731
st.caption(f"This zone, test period: model WAPE {zerr('model_forecast'):.1f}%, "
           f"same-day-last-week WAPE {zerr('seasonal_naive_last_week'):.1f}%.")

st.subheader("Forward forecast")
nd = data.forecast_next_day()
if nd is not None and len(nd):
    d = nd["date"].iloc[0].date()
    ui.callout(f"Forecast for <b>{d}</b>, the day after the last published data. The actual outcome is not yet "
               "known in this dataset, so these numbers are unverified predictions.", warn=True)
    nd = nd.assign(zone=nd["zone_id"].map(z)).sort_values("model_forecast", ascending=False)
    st.dataframe(nd[["zone", "model_forecast", "seasonal_naive_last_week"]].head(20), hide_index=True,
                 width="stretch",
                 column_config={"zone": "Zone", "model_forecast": st.column_config.NumberColumn("Model forecast", format="%.0f"),
                                "seasonal_naive_last_week": st.column_config.NumberColumn("Same day last week", format="%.0f")})

with st.expander("How the model was selected (validation period)"):
    v = pd.DataFrame(met["validation_results"]).rename(columns={"candidate": "Candidate"})
    st.dataframe(v[["Candidate", "wape_pct", "mae", "rmse", "bias_pct", "n"]], hide_index=True, width="stretch")
    st.markdown(f"Selected: **{met['selected_model']}** (lowest validation WAPE). It was then refit on train + "
                "validation and scored once on the test period. Features use only pickups up to the previous day "
                "(lags 1/7/14/28, 7- and 28-day means, 7-day std) plus calendar facts known in advance "
                "(weekday, month, US public holiday, weekend) and the zone id.")

ui.footer()
