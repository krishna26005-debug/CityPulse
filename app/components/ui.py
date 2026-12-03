"""Shared look and feel: palette, Plotly template, KPI cards, badges and formatting."""
from __future__ import annotations

import html

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

# Validated categorical order (dataviz reference palette, DARK-mode steps; all >= 4.7:1 on the card surface).
SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
# Sequential blue for dark surfaces: near-zero recedes toward the surface (dark), high values are bright.
BLUE_SEQ = ["#0e3d7e", "#1757ac", "#2370cd", "#338ced", "#6aabf1", "#9dc8f7", "#cce3fd"]
DIVERGING = [[0.0, "#338ced"], [0.5, "#383838"], [1.0, "#eb6263"]]   # blue <-> red, neutral grey midpoint
BG, SURFACE, SURFACE2 = "#0b1019", "#131a26", "#1a2333"              # page, card / chart, raised
INK, INK2, GRID, AXIS = "#e6e9ef", "#9aa4b2", "#232c3b", "#3a4558"
SERIES_MUTED = "#3f5f86"                                             # context line (e.g. daily values under an average)
STATUS = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d"}

FONT = '"Inter", system-ui, -apple-system, "Segoe UI", sans-serif'

pio.templates["citypulse"] = go.layout.Template(
    layout=dict(
        font=dict(family=FONT, color=INK, size=12),
        paper_bgcolor="rgba(0,0,0,0)",   # the panel behind the chart provides the surface (#131a26)
        plot_bgcolor="rgba(0,0,0,0)",
        colorway=SERIES,
        margin=dict(l=18, r=22, t=64, b=28),
        title=dict(font=dict(size=15, color=INK, weight=600), x=0.012, xanchor="left", y=0.97, yanchor="top",
                   yref="container"),
        xaxis=dict(automargin=True, showgrid=False, linecolor=AXIS, tickcolor=AXIS, ticks="outside", zeroline=False,
                   tickfont=dict(color=INK2), title=dict(font=dict(color=INK2))),
        yaxis=dict(automargin=True, gridcolor=GRID, zeroline=False, linecolor=AXIS, tickfont=dict(color=INK2),
                   title=dict(font=dict(color=INK2))),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1,
                    font=dict(color=INK2), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor=SURFACE2, bordercolor=AXIS, font=dict(family=FONT, color=INK)),
        hovermode="closest",
        bargap=0.25,
        bargroupgap=0.06,
        coloraxis=dict(colorbar=dict(outlinewidth=0, tickfont=dict(color=INK2), title=dict(font=dict(color=INK2)))),
        geo=dict(bgcolor="rgba(0,0,0,0)"),
    )
)
pio.templates.default = "citypulse"

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, .stApp {font-family: "Inter", system-ui, -apple-system, "Segoe UI", sans-serif;}
[data-testid="stIconMaterial"], .material-symbols-rounded {font-family: "Material Symbols Rounded" !important;}
.stApp {
  background:
    radial-gradient(1200px 500px at 85% -10%, rgba(51,140,237,0.10), transparent 60%),
    radial-gradient(900px 400px at -10% 0%, rgba(0,168,136,0.06), transparent 55%),
    #0b1019;
}
.block-container {padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1320px;}
h1, h2, h3 {letter-spacing: -0.015em; color: #f2f4f8;}
h2 {font-size: 1.35rem !important; font-weight: 650 !important; margin-top: 1.6rem !important;}
h3 {font-size: 1.1rem !important; font-weight: 600 !important;}
hr {border-color: #232c3b;}

/* page header */
.cp-hero {
  position: relative; overflow: hidden;
  background: linear-gradient(135deg, #14213a 0%, #121a29 55%, #0f1622 100%);
  border: 1px solid #24314a; border-radius: 16px;
  padding: 26px 30px 22px 30px; margin-bottom: 18px;
  box-shadow: 0 10px 30px rgba(0,0,0,0.25);
}
.cp-hero::after {
  content: ""; position: absolute; right: -60px; top: -80px; width: 320px; height: 320px;
  background: radial-gradient(circle, rgba(51,140,237,0.28) 0%, transparent 65%);
}
.cp-hero .eyebrow {color: #6aabf1; font-size: 0.74rem; font-weight: 700; letter-spacing: .14em;
  text-transform: uppercase; margin-bottom: 6px;}
.cp-hero h1 {font-size: 2.05rem !important; font-weight: 750 !important; margin: 0 0 6px 0 !important;
  padding: 0 !important; color: #f5f7fb;}
.cp-hero .sub {color: #a9b3c1; font-size: 1.0rem; margin: 0 0 12px 0; max-width: 860px; line-height: 1.5;}
.cp-sub {color: #a9b3c1; font-size: 1.0rem; margin-top: 0;}

/* KPI cards */
.cp-card {
  position: relative; background: linear-gradient(180deg, #172031 0%, #131a26 100%);
  border: 1px solid #24304a; border-radius: 14px; padding: 16px 18px 14px 18px; height: 100%;
  box-shadow: 0 6px 18px rgba(0,0,0,0.22); transition: border-color .15s ease, transform .15s ease;
}
.cp-card::before {content: ""; position: absolute; left: 18px; right: 18px; top: 0; height: 2px;
  border-radius: 0 0 2px 2px; background: linear-gradient(90deg, #338ced, rgba(51,140,237,0));}
.cp-card:hover {border-color: #335078; transform: translateY(-1px);}
.cp-card .label {color: #8d98a8; font-size: 0.72rem; font-weight: 650; text-transform: uppercase;
  letter-spacing: .09em; margin-bottom: 6px;}
.cp-card .value {font-size: 1.75rem; font-weight: 720; color: #f5f7fb; line-height: 1.2;
  font-variant-numeric: tabular-nums; letter-spacing: -0.01em;}
.cp-card .note {color: #8d98a8; font-size: 0.78rem; margin-top: 4px;}

/* badges */
.cp-badge {display: inline-block; padding: 3px 11px; border-radius: 999px; font-size: 0.74rem;
  font-weight: 600; margin-right: 6px; border: 1px solid transparent; letter-spacing: .01em;}
.cp-badge.hist {background: rgba(51,140,237,0.14); color: #9dc8f7; border-color: rgba(51,140,237,0.40);}
.cp-badge.replay {background: rgba(231,102,36,0.14); color: #f7b08a; border-color: rgba(231,102,36,0.45);}
.cp-badge.sandbox {background: rgba(152,135,239,0.15); color: #c4b9f7; border-color: rgba(152,135,239,0.45);}
.cp-badge.forecast {background: rgba(0,168,136,0.14); color: #7fdcc6; border-color: rgba(0,168,136,0.45);}
.cp-badge.scenario {background: rgba(210,142,5,0.15); color: #f2c66b; border-color: rgba(210,142,5,0.45);}

/* callouts */
.cp-callout {border: 1px solid #24304a; border-left: 3px solid #338ced; background: rgba(51,140,237,0.07);
  padding: 12px 16px; border-radius: 10px; margin: 6px 0 14px 0; color: #dfe4ec; line-height: 1.55;}
.cp-callout.warn {border-left-color: #e76624; background: rgba(231,102,36,0.08);}
.cp-def {color: #8d98a8; font-size: 0.85rem;}

/* charts and tables sit on raised panels */
[data-testid="stPlotlyChart"] {background: #131a26; border-radius: 14px; outline: 1px solid #222c3d;
  outline-offset: -1px; box-shadow: 0 6px 18px rgba(0,0,0,0.20);}
[data-testid="stDataFrame"] {border: 1px solid #222c3d; border-radius: 12px; overflow: hidden;}
[data-testid="stExpander"] details {border-color: #222c3d !important; border-radius: 12px !important;
  background: #111824;}

/* sidebar */
[data-testid="stSidebar"] {border-right: 1px solid #1d2636;}
[data-testid="stSidebarNav"] a {border-radius: 8px;}
[data-testid="stSidebarNav"] a[aria-current="page"] {background: rgba(51,140,237,0.16) !important;}
.cp-brand {display: flex; align-items: center; gap: 10px; margin: 4px 0 2px 0;}
.cp-brand .mark {width: 34px; height: 34px; border-radius: 9px; display: grid; place-items: center;
  background: linear-gradient(135deg, #338ced, #00a888); color: #fff; font-weight: 800; font-size: 0.95rem;
  box-shadow: 0 4px 14px rgba(51,140,237,0.35);}
.cp-brand .name {font-weight: 750; font-size: 1.12rem; color: #f5f7fb; letter-spacing: -0.01em; line-height: 1.1;}
.cp-brand .tag {color: #8d98a8; font-size: 0.74rem;}
.cp-status {display: flex; align-items: center; gap: 8px; padding: 8px 10px; border-radius: 10px;
  background: #131a26; border: 1px solid #222c3d; font-size: 0.82rem; color: #cfd6e0; margin: 6px 0;}
.cp-dot {width: 8px; height: 8px; border-radius: 50%; flex: none;}
.cp-dot.current {background: #0aac23; box-shadow: 0 0 0 3px rgba(10,172,35,0.18);}
.cp-dot.stale {background: #fbb315; box-shadow: 0 0 0 3px rgba(251,179,21,0.18);}
.cp-dot.unknown {background: #9aa4b2;}
.cp-side-meta {color: #8d98a8; font-size: 0.78rem; line-height: 1.55;}
.cp-side-meta a {color: #6aabf1; text-decoration: none;}
.cp-footer {margin-top: 2.5rem; padding-top: 14px; border-top: 1px solid #1d2636; color: #6f7a8b;
  font-size: 0.78rem;}
</style>
"""

BADGES = {
    "historical": ("hist", "Historical TLC data"),
    "replay": ("replay", "Historical replay - simulated live updates"),
    "sandbox": ("sandbox", "Sandbox test events - not real trips"),
    "forecast": ("forecast", "Forecast"),
    "scenario": ("scenario", "Hypothetical scenario"),
}


def apply_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def hero(title: str, subtitle_md: str = "", eyebrow: str = "", badge_kinds: tuple[str, ...] = ()) -> None:
    """Page header banner. `subtitle_md` may contain simple inline HTML (it is not escaped)."""
    bits = [f'<div class="eyebrow">{html.escape(eyebrow)}</div>' if eyebrow else "",
            f"<h1>{html.escape(title)}</h1>",
            f'<p class="sub">{subtitle_md}</p>' if subtitle_md else "",
            " ".join(badge(k) for k in badge_kinds)]
    st.markdown(f'<div class="cp-hero">{"".join(bits)}</div>', unsafe_allow_html=True)


def footer() -> None:
    st.markdown('<div class="cp-footer">CityPulse · Source: NYC Taxi &amp; Limousine Commission trip records '
                '(historical, published monthly) · Independent portfolio project, not affiliated with NYC TLC.</div>',
                unsafe_allow_html=True)


def badge(kind: str, text: str | None = None) -> str:
    cls, default = BADGES[kind]
    return f'<span class="cp-badge {cls}">{html.escape(text or default)}</span>'


def badges(*kinds: str) -> None:
    st.markdown(" ".join(badge(k) for k in kinds), unsafe_allow_html=True)


def kpi(col, label: str, value: str, note: str = "") -> None:
    col.markdown(
        f'<div class="cp-card"><div class="label">{html.escape(label)}</div>'
        f'<div class="value">{html.escape(value)}</div>'
        f'<div class="note">{html.escape(note)}</div></div>',
        unsafe_allow_html=True,
    )


def callout(text_md: str, warn: bool = False) -> None:
    st.markdown(f'<div class="cp-callout{" warn" if warn else ""}">{text_md}</div>', unsafe_allow_html=True)


def fmt_int(x) -> str:
    return f"{x:,.0f}"


def fmt_compact(x: float) -> str:
    x = float(x)
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(x) >= div:
            return f"{x / div:.2f}{suf}"
    return f"{x:,.0f}"


def fmt_pct(x: float, signed: bool = True) -> str:
    return f"{x:+.1f}%" if signed else f"{x:.1f}%"


def chart(fig, height: int = 360, key: str | None = None) -> None:
    fig.update_layout(height=height)
    # theme=None: use the CityPulse template as-is (Streamlit's own chart theme would override its colours)
    st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False}, key=key)
