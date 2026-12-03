"""CityPulse - Urban Mobility Demand & Operations Analytics (Streamlit entry point).

Run from the project root:  streamlit run app/app.py
"""
from __future__ import annotations

import html
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "src", ROOT / "app"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="CityPulse - NYC Taxi Operations Analytics", page_icon=":material/monitoring:",
                   layout="wide", initial_sidebar_state="expanded")

from components import data, ui  # noqa: E402

GITHUB_URL = "https://github.com/krishna26005-debug/CityPulse"

ui.apply_css()

missing = data.missing_artifacts()
if missing:
    st.error("CityPulse could not find its prepared data artifacts: " + ", ".join(missing))
    st.info("Run the pipeline first (see README): `python scripts/run_pipeline.py`")
    st.stop()

# ---------------------------------------------------------------- shared sidebar
months = data.months_list()
# "period" is plain session state shared by all pages; the slider has its own key and copies into it.
if "period" not in st.session_state or not all(m in months for m in st.session_state["period"]):
    st.session_state["period"] = (months[0], months[-1])


def _sync_period() -> None:
    st.session_state["period"] = tuple(st.session_state["period_widget"])

with st.sidebar:
    st.markdown('<div class="cp-brand"><div class="mark">CP</div><div><div class="name">CityPulse</div>'
                '<div class="tag">NYC taxi operations analytics</div></div></div>', unsafe_allow_html=True)
    st.write("")
    st.select_slider("Analysis period (pickup month)", options=months, value=st.session_state["period"],
                     key="period_widget", on_change=_sync_period,
                     help="Applies to historical pages. Trips are dated by pickup time (NYC local).")
    fr = data.freshness_info()
    status = data.refresh_status()
    st.markdown(f'<div class="cp-status"><span class="cp-dot {html.escape(fr["state"])}"></span>'
                f'{html.escape(fr["message"])}</div>', unsafe_allow_html=True)
    meta = [f"<b>Source</b> · <a href='https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page' target='_blank'>"
            "NYC TLC Trip Record Data</a> (yellow taxi)",
            f"<b>Coverage</b> · {months[0]} to {months[-1]}"]
    if status.get("last_successful_refresh_at"):
        meta.append(f"<b>Last refresh</b> · {status['last_successful_refresh_at'][:16].replace('T', ' ')} UTC")
    meta.append("Published monthly with a delay - not real-time data.")
    if GITHUB_URL:
        meta.append(f"<a href='{html.escape(GITHUB_URL)}' target='_blank'>Source code on GitHub</a>")
    st.markdown('<div class="cp-side-meta">' + "<br>".join(meta) + "</div>", unsafe_allow_html=True)

pages = [
    st.Page("views/overview.py", title="Executive Overview", icon=":material/dashboard:", default=True),
    st.Page("views/geography.py", title="Geographic Patterns", icon=":material/map:"),
    st.Page("views/time_patterns.py", title="Time & Trip Patterns", icon=":material/schedule:"),
    st.Page("views/forecasts.py", title="Forecasts", icon=":material/trending_up:"),
    st.Page("views/allocation.py", title="Allocation Scenario", icon=":material/local_taxi:"),
    st.Page("views/incoming.py", title="Incoming Data Demo", icon=":material/sensors:"),
    st.Page("views/methodology.py", title="Methodology & Data Quality", icon=":material/fact_check:"),
]
st.navigation(pages).run()
