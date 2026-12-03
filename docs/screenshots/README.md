# Screenshots

All images are real captures; none are mock-ups.

## Streamlit app (`overview.png` … `methodology.png`)

Captured on 2026-12-03 after the dark-theme redesign, with
`python scripts/capture_screenshots.py --url http://localhost:8501` (headless Chromium, 1440 px
wide, local Streamlit server). Each page loaded in 2-5 s with no exceptions. The replay counters
in `incoming_after_batch.png` include batches ingested earlier in the same local event store.

`incoming_after_batch.png` shows the Incoming Data Demo after one click on
"Ingest next replay batch", with the historical replay label visible.

## Power BI Desktop (`powerbi_*.png`)

Captured from Power BI Desktop with `scripts/capture_window.ps1` (Win32 `PrintWindow`, which
captures only the Power BI window), after refreshing the model with full data (65,455,099 trips).

All six pages were captured from the final generator version (2026-12-03), after
`validate_powerbi.py` reported 25/25 DAX-vs-SQL checks passed on the same model:
`powerbi_1_executive_overview.png` to `powerbi_6_scenario_methodology.png`.

Re-capture with `powershell -File scripts/capture_powerbi_pages.ps1` (optionally
`-Pages "forecast,method"`). It reopens Power BI once per page; the window must not be minimized.

Numbers in tables use the PC's regional format (here en-IN, e.g. 36,59,357). Power BI applies the
viewer's locale, so the same report shows 3,659,357 on an en-US machine.
