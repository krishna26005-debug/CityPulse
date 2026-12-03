from datetime import datetime, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from citypulse.live.replay import REPLAY_SOURCE, load_replay_events, replay_batches
from components import data, ui

ui.hero("Incoming data demo",
        "New trip events pass through the data contract, de-duplication, corrections and conflict checks "
        "before they reach the dashboard.", eyebrow="Ingestion pipeline", badge_kinds=("replay", "sandbox"))
ui.callout(
    "<b>Historical replay - simulated live updates.</b> This page re-sends official TLC trips from "
    "<b>30 Sep 2026, 17:00-19:59</b> through the same validation and de-duplication path that any new data would use. "
    "Event timestamps are therefore historical even though ingestion happens now. <b>This is not current NYC taxi "
    "activity</b>, and no real-time source is connected.", warn=True)


@st.cache_data(show_spinner=False)
def replay_events() -> pd.DataFrame:
    return load_replay_events()


events = replay_events()


def snapshot() -> dict:
    with data.event_store() as s:
        cur = s.current_events()
        runs = s.status()["runs"]
        cursor = s.get_cursor(REPLAY_SOURCE)
        recent = s.recent_runs(15)
        rejects = s.con.execute(
            "SELECT source_name, reason, count(*) n FROM rejected_events GROUP BY ALL ORDER BY n DESC").df()
    return {"events": cur, "runs": runs, "cursor": cursor, "recent": recent, "rejects": rejects}


def ingest_replay(batch_size: int, n_batches: int = 1) -> None:
    before = snapshot()["events"]
    with data.event_store() as s:
        res = replay_batches(s, events, batch_size=batch_size, max_batches=n_batches)
    after = snapshot()["events"]
    st.session_state["last_change"] = {"before": before, "after": after, "results": [r.as_dict() for r in res],
                                       "at": datetime.now(timezone.utc)}


# ---------------------------------------------------------------- controls
c1, c2, c3, c4 = st.columns([1.3, 1, 1, 1])
batch = c1.select_slider("Batch size", [50, 100, 250, 500, 1000], value=250, key="in_batch")
if c2.button("Ingest next replay batch", type="primary", width="stretch"):
    try:
        ingest_replay(batch)
    except RuntimeError as e:
        st.warning(f"{e}. Try again in a moment.")
if c3.button("Ingest sandbox sample", width="stretch",
             help="Synthetic test events (data/sample/sandbox_events.csv) covering duplicates, rejections, a "
                  "correction and a conflict. Not real trips."):
    from citypulse.config import ROOT

    with data.event_store() as s:
        r = s.ingest_file(ROOT / "data" / "sample" / "sandbox_events.csv", "sandbox")
    st.session_state["sandbox_result"] = r.as_dict()
if c4.button("Reset demo data", width="stretch"):
    with data.event_store() as s:
        s.reset_source(REPLAY_SOURCE)
        s.reset_source("sandbox")
    st.session_state.pop("last_change", None)
    st.session_state.pop("sandbox_result", None)
    st.rerun()

auto = st.toggle("Auto-replay: ingest one batch every 5 seconds", key="in_auto")
REFRESH_S = 5
st.caption(f"Dashboard refresh interval while auto-replay is on: {REFRESH_S} s. "
           f"Event store: `{data.PATHS.events_db.name}` (DuckDB file). On a hosted demo the server's disk may be "
           "temporary, so replayed events can disappear when the app restarts; locally they persist across restarts.")


@st.fragment(run_every=REFRESH_S if auto else None)
def live_panel() -> None:
    if auto:
        try:
            ingest_replay(batch)
        except RuntimeError:
            st.caption("Event store busy; will retry on the next tick.")
    snap = snapshot()
    ev = snap["events"]
    rep = ev[ev["source_mode"] == "replay"]
    runs = snap["runs"].set_index("source_name") if len(snap["runs"]) else pd.DataFrame()

    def run_val(src, col):
        return int(runs.loc[src, col]) if src in getattr(runs, "index", []) else 0

    k = st.columns(5)
    ui.kpi(k[0], "Replay events received", f"{run_val(REPLAY_SOURCE, 'received'):,}",
           f"cursor {snap['cursor']:,} of {len(events):,}")
    ui.kpi(k[1], "Accepted", f"{run_val(REPLAY_SOURCE, 'accepted'):,}", "stored as current events")
    ui.kpi(k[2], "Duplicates ignored", f"{run_val(REPLAY_SOURCE, 'duplicates'):,}", "same event id + content")
    ui.kpi(k[3], "Rejected", f"{run_val(REPLAY_SOURCE, 'rejected'):,}", "failed the data contract")
    latest = rep["pickup_ts"].max() if len(rep) else None
    ui.kpi(k[4], "Latest replayed pickup", latest.strftime("%H:%M:%S") if latest is not None else "-",
           f"historical time, {latest:%d %b %Y}" if latest is not None else "no replay events yet")

    last_ing = snap["recent"]["finished_at"].max() if len(snap["recent"]) else None
    if last_ing is not None and not pd.isna(last_ing):
        age = (pd.Timestamp.now(tz="UTC").tz_localize(None) - pd.Timestamp(last_ing)).total_seconds()
        msg = f"Last successful ingestion: {pd.Timestamp(last_ing):%Y-%m-%d %H:%M:%S} UTC ({age:,.0f} s ago)."
        if age > 600:
            st.warning(msg + " No new events for over 10 minutes - the feed is idle (stale).", icon=":material/schedule:")
        else:
            st.success(msg, icon=":material/check_circle:")
    else:
        st.info("No events ingested yet. Press **Ingest next replay batch** to start.")

    lc = st.session_state.get("last_change")
    if lc:
        b, a = lc["before"], lc["after"]
        b_rep, a_rep = b[b["source_mode"] == "replay"], a[a["source_mode"] == "replay"]
        added = len(a_rep) - len(b_rep)
        top_zone_now = a_rep["pu_location_id"].value_counts()
        zname = data.zones().set_index("zone_id")["zone_label"]
        if added > 0 and len(top_zone_now):
            zid = int(top_zone_now.index[0])
            zb = int((b_rep["pu_location_id"] == zid).sum())
            za = int((a_rep["pu_location_id"] == zid).sum())
            ui.callout(f"<b>Last ingestion changed the dashboard:</b> replay trips {len(b_rep):,} -> <b>{len(a_rep):,}</b> "
                       f"(+{added:,}); pickups in {zname.get(zid, zid)} {zb:,} -> <b>{za:,}</b>.")
        elif lc["results"]:
            ui.callout("Last ingestion added no new events (replay finished, or everything was a duplicate).")

    if len(rep):
        c1, c2 = st.columns(2)
        with c1:
            per5 = rep.set_index("pickup_ts").resample("5min").size()
            x = per5.index + pd.Timedelta(minutes=2.5)  # centre bars on their 5-minute bucket
            fig = go.Figure(go.Bar(x=x, y=per5.values, width=5 * 60 * 1000 * 0.85, marker_color=ui.SERIES[0],
                                   marker_cornerradius=4,
                                   hovertemplate="%{x|%H:%M}<br>%{y:,} replayed pickups<extra></extra>"))
            fig.update_layout(title="Replayed pickups per 5 minutes (historical pickup time)",
                              yaxis_title="Pickups", xaxis_title="30 Sep 2026 (historical)")
            fig.update_xaxes(range=[events["pickup_ts"].min().floor("h"), events["pickup_ts"].max().ceil("h")],
                             tickformat="%H:%M")
            ui.chart(fig, 300, key="rep_ts")
        with c2:
            zn = data.zones().set_index("zone_id")["zone_label"]
            top = rep["pu_location_id"].value_counts().head(10).rename_axis("zone_id").reset_index(name="pickups")
            top["zone"] = top["zone_id"].map(zn)
            fig = go.Figure(go.Bar(y=top["zone"], x=top["pickups"], orientation="h", marker_color=ui.SERIES[0],
                                   marker_cornerradius=4, hovertemplate="%{y}<br>%{x:,} pickups<extra></extra>"))
            fig.update_layout(title="Top pickup zones in replayed events", xaxis_title="Pickups")
            fig.update_yaxes(autorange="reversed")
            ui.chart(fig, 300, key="rep_zones")

    st.subheader("Ingestion status by source")
    if len(snap["runs"]):
        st.dataframe(snap["runs"], hide_index=True, width="stretch")
    st.caption("Real-source mode: no authorized real-time source is connected (see config/sources.toml).")


live_panel()

sr = st.session_state.get("sandbox_result")
if sr:
    st.subheader("Sandbox sample result")
    st.caption("Synthetic test events - not real trips.")
    st.json(sr, expanded=False)

with st.expander("Recent ingestion runs and rejection reasons"):
    snap = snapshot()
    st.dataframe(snap["recent"], hide_index=True, width="stretch")
    st.dataframe(snap["rejects"], hide_index=True, width="stretch")

ui.footer()
