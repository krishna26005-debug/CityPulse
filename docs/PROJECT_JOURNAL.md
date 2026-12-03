# Project Journal

A running record of what was done, decided and found. All dates are 2026-12-03 unless stated.
No passwords, tokens or personal details are recorded here.

## Phase 0: Environment and source inspection

- Machine: Windows 11, Python 3.11.9 in `.venv`, Docker Desktop available, and Power BI Desktop
  (Microsoft Store) installed. No GitHub CLI and no cloud accounts were configured.
- Checked the TLC CloudFront files with HEAD requests. The newest published yellow-taxi month was
  **2026-09**; 2026-10 returned "not available". Chose 18 months, 2025-04 to 2026-09: enough for
  year-over-year comparison and a 3-month test window.
- Data directory outside OneDrive: `CITYPULSE_DATA_DIR=C:\Users\<user>\CityPulseData`. Raw data is
  about 1 GB, and OneDrive sync would lock files.
- Pinned versions: duckdb 2.0.1, pandas 3.1.2, pyarrow 26.0.1, numpy 2.4.6, scikit-learn 1.9.1,
  streamlit 1.68.0, plotly 7.2.0, holidays 0.110, geopandas 1.2.1, pytest 9.2.0, playwright 1.65.3.

## Phase 1: Acquisition

- `python scripts/download_data.py` fetched 18 trip files, the zone lookup and the shapefile.
  Each file is recorded in `source_manifest.json` with size, SHA-256, Last-Modified/ETag, row count
  and columns. A Parquet magic check and a size check guard against truncated downloads.
- Decision: re-check files with HEAD validators on refresh and re-download only on change. TLC
  occasionally republishes corrected files.

## Phase 2: Cleaning

- `python scripts/prepare_data.py` processed 18 months in **265 s**: 71,103,975 rows and
  65,455,099 eligible (92.06%).
- Decision: keep every row with flags instead of filtering, so exclusions are auditable and
  reconcilable.
- **Finding: recording change.** Excluded shares were 10–13% for Apr–Nov 2025 and about 5%
  afterwards. Investigated by month × payment_type × (fare ≤ 0):
  ```sql
  SELECT month, payment_type, count(*) FILTER (WHERE fare_amount <= 0 OR total_amount <= 0) * 100.0 / count(*)
  FROM read_parquet('processed/trips/*/*.parquet', hive_partitioning = true) GROUP BY ALL ORDER BY ALL;
  ```
  Records with payment_type 0 and fare ≤ 0 made up 2.9–8.3% of rows until Nov 2025 and about 0.02%
  from Dec 2025. Documented in the data-quality report, the app (Overview caption, Methodology) and
  the Power BI methodology page. No adjustment was made because the cause is undocumented.

Problems and fixes:
| Problem | Fix |
|---|---|
| Windows console crashed printing `→` (cp1252) | `scripts/_bootstrap.py` reconfigures stdout to UTF-8 |
| Window ordered by `file_row_number`, which is not visible in the window's scope | Aliased to `source_row_number` first |
| SQL-based DST day calculation was off by one | Replaced with Python `us_dst_change_days()` (tested) |
| SQL placeholder guard tripped on `{{` in a comment | Regex now matches only `{{name}}` |

## Phase 3: Warehouse and SQL analysis

- `python scripts/build_warehouse.py` takes **45 s** and produces 15/15 reconciliation checks
  passing. Fare totals match to the cent: 137,014,575,061 cents.
- Eight analysis queries go to `reports/sql_results/` (summary in its README).
- Decision: export aggregates (49 MB) rather than trips to the app and Power BI.
- Later, while writing the docs, found that a failed reconciliation was only logged and the
  artifacts were still exported. Changed it to a hard gate (`ReconciliationError`; artifacts are
  not overwritten) and added a test.

## Phase 4: Forecasting

- `python scripts/train_forecast.py` takes about 57 s. Validation WAPE:
  - hgb_large 8.46 (selected);
  - hgb_small 8.47;
  - ridge 10.16;
  - best baseline 12.36.
- Test WAPE 8.49% vs 13.59% for the seasonal naive baseline.
- Decisions:
  - WAPE as the primary metric, because MAPE is unstable for small zones;
  - a ≥ 10 pickups/day threshold for modelled zones;
  - Poisson loss for counts;
  - test scored once after selection.

## Phase 5: Allocation, contract and event store

- Allocation uses the largest-remainder method: whole vehicles, exact total, minimum per zone and
  validated inputs.
- Event store bugs found by tests and fixed:
  | Problem | Fix |
  |---|---|
  | v1 and v2 of an event in the same batch were both stored as current; a re-run then hit a PK violation | Versions applied in ordered rounds within a transaction |
  | Corrections were marked "late" | Late only applies to first-seen events |
  | Re-sending an older version counted as "stale" | Compared with stored history: identical → duplicate |
  | A file missing required columns raised KeyError | Guard for an empty valid frame; the whole file is rejected with a reason |
  | DuckDB 2.0 "unfinished result" when reusing a connection | All statements routed through `_x()`, which fetches results |
- Sandbox run: received 12, accepted 4, corrections 1, duplicates 1, conflicts 1, rejected 5.
  Re-running the same file: duplicates 6, conflict 1, nothing new. Late file: 1 accepted, flagged late.
- Replay CLI: 5 batches advanced the cursor to 2,500 with no double counting. A crash-restart is
  covered by a test.

## Phase 6: Streamlit app

Seven pages:
- Overview;
- Geography;
- Time patterns;
- Forecasts;
- Allocation scenario;
- Incoming events;
- Methodology.

Problems and fixes:
| Problem | Fix |
|---|---|
| A `pages/` folder triggered Streamlit's legacy auto-navigation alongside `st.navigation` | Renamed to `app/views/` |
| The period selector lost its state between pages | Separate widget key plus an `on_change` sync into `session_state["period"]` |
| `count(*) days` failed (`days` is reserved in DuckDB) | Renamed to `n_days` / `day_n` |
| Weekday averages ignored days with zero trips | Denominator from `day_counts()` (calendar days) |
| The MapLibre map rendered blank (WebGL and tile access) | Switched to an SVG `px.choropleth` fitted to the zones |
| Chart legends overlapped titles | Template: legend at top-right; title in container coordinates |
| The replay 5-minute chart autoscaled to milliseconds | Fixed x-range and bar width |
| `use_container_width` deprecation warnings | Replaced with `width="stretch"` |

- Playwright browser check: clicking "Ingest next replay batch" moved the counters from 0 to 250,
  and Upper East Side South pickups from 0 to 18.

## Phase 7: Power BI

- `python scripts/build_powerbi_project.py` generates the PBIP (TMDL + PBIR): 9 tables,
  9 relationships, 33 measures, 5 pages.
- The model was opened in Power BI Desktop and refreshed through the local Analysis Services
  endpoint (TMSL `refresh full`, about 2.5 min).
- `python scripts/validate_powerbi.py` gave **25/25** DAX-vs-SQL checks passed.

Problems and fixes:
| Problem | Fix |
|---|---|
| `Add-Type` could not load the ADOMD client | `Reflection.Assembly.LoadFrom` plus an AssemblyResolve handler |
| The Total row showed MoM +5.9% / YoY +196.6% (meaningless) | `HASONEVALUE(DimDate[year_month])` guard |
| OneDrive locked folders, so `rmtree` left a half-deleted project | Generator deletes files only (`clean_generated`) |
| The zone-pair table showed "Error fetching data" | Two columns both named `zone_label`; projections now get distinct display names |
| Subtitles overflowed and table columns were clipped | Taller text boxes; wider tables |
| A screen-copy screenshot captured another app's window, because Windows blocked the focus change while the machine was in use | **That image was deleted immediately.** Capture now uses `PrintWindow`, which renders only the Power BI window; keystrokes were dropped |
| UI Automation could not reliably select page tabs (the WebView's accessibility tree was intermittent) | `capture_powerbi_pages.ps1` sets the active page in `pages.json` and reopens per page |

## Phase 8: Refresh, Docker, CI

- `python scripts/refresh_data.py --no-new` re-verified 18 unchanged files, rebuilt and reconciled
  in about 50 s, and wrote `refresh_status.json`.
- Docker: `docker build -t citypulse:local .` succeeded. The container was healthy about 4 s after
  start.
- GitHub Actions workflow written. **Not run**: there is no remote repository yet.

## Phase 9: Documentation and final checks

- Wrote the docs and reports. Each figure was cross-checked against the artifacts and query outputs.
  This caught two errors before publication:
  - the quietest month is 2026-08 (3,152,426), not 2025-08;
  - the weekend night ratio is about 5.5× at 02:00–03:00.
- The refresh now records which month was probed and found unpublished (`last_probe`). A real run
  confirmed 2026-10 is not yet published.
- App screenshots were re-taken from the Docker container. The screenshot script now waits for the
  map's zone shapes, because one capture fired before the map drew.
- Privacy and secrets scan: no secrets. The Power BI `DataFolder` path (which contained the local
  user name) was replaced with a placeholder in the committed project.
- Final: `python -m pytest` gave 93 passed. Docker rebuilt and reported healthy, ran as a non-root
  user, and returned HTTP 200.
- Nothing was committed or pushed. That, and any public deployment, waits for the owner.

## Phase 10: Dark-theme redesign (on request)

- New dark theme (`.streamlit/config.toml`), Inter font, gradient page headers (`ui.hero`),
  raised KPI cards, chart panels, a sidebar brand mark with a data-freshness pill, and a page footer.
- Charts use the dark-mode steps of the same validated palette. Every series colour has
  4.7-6.3:1 contrast on the card surface (computed; the Node validator was unavailable). The
  sequential ramp is reversed for dark backgrounds, so low values recede.
- Problems and fixes:
  | Problem | Fix |
  |---|---|
  | A global font rule replaced the icon font, so icon names appeared as text | Font set on body only; icon font pinned |
  | Streamlit's built-in chart theme overrode the dark chart colours | `st.plotly_chart(..., theme=None)` |
  | Without that theme, axis labels were clipped | `automargin=True` in the template |
  | Charts were clipped by their panels | Transparent chart background; panel uses an outline instead of a border |
  | Style edits did not show until the server restarted (module cache) | Restart the server after editing `components/` |
- Checks: 93 tests pass; all 7 pages render with no exceptions, both locally and in the rebuilt
  Docker image.

## Phase 11: Power BI redesign (on request)

- Restyled the report after a reference dashboard supplied by the owner: dark sidebar navigation,
  dark KPI tiles with gold values, white rounded cards on a light canvas, titles with subtitles.
  The layout is still generated by `scripts/build_powerbi_project.py`; the model and measures
  are unchanged.
- Problems and fixes:
  | Problem | Fix |
  |---|---|
  | Page buttons rendered as empty boxes | Button/shape formatting needs `show` in an entry without a selector and the per-state values (text, fill) under `selector: default` |
  | White outlines around buttons and the divider | They inherited the theme's global white card border and shadow; the theme now switches these off for buttons, shapes and text boxes |
  | Slicer dropdowns clipped; long column names pushed table columns off-screen | Taller slicers with less padding; short display names for measures (`measure(name, label)`); 9 pt text in narrow tables |
  | Crowded month labels on the fare chart | Wider chart; 8 pt axis labels; axis titles off (the card title names the measure) |
- Second pass after the owner's feedback that the overview was still cluttered and the slicers
  unstyled:
  - the overview went down to three visuals, like the reference; the monthly MoM/YoY table moved to
    a new "Monthly table" page (now 6 pages), together with median duration from the time page;
  - charts show data labels instead of value axes and gridlines; month axes use a date axis, so
    labels are horizontal (Apr 2025, Jul 2025, ...);
  - slicers are dark tiles that match the KPI tiles; the KPI tiles and page buttons are larger; the
    sidebar is an inset rounded panel.
- Filter bar (third pass, on request): slicers with gold uppercase labels, larger values and a
  shadow, right-aligned by a `filters()` helper, plus a "Reset filters" button (Clear all slicers
  action). Power BI's built-in reset icon was too large at this size, so the label uses a ↺ glyph.
- Checks: `validate_powerbi.py` gave 25/25 on the final report; all six pages were re-captured
  into `docs/screenshots/`.

## Phase 12: Publication and deployment (2026-12-03/04)

- Pushed to https://github.com/krishna26005-debug/CityPulse. Before the push: the Power BI
  project was regenerated with the placeholder data folder; files to commit were scanned for
  names, e-mail addresses, local paths and secrets (none); an unused experimental script was
  removed. Commits use the owner's GitHub noreply address.
- GitHub Actions ran on each push: 3 runs, all successful (tests and docker jobs).
- A fresh clone, run without any local data directory, rendered all seven pages (AppTest).
- The owner deployed the app on Streamlit Community Cloud: https://citypulse-nyc.streamlit.app/. A Playwright check of the
  live app loaded all seven pages with no exceptions, and the replay button moved the counters
  from 0 to 250. (On Community Cloud the app is served inside a frame; the check used the
  direct app path `/~/+/`.)

## Status summary

| Item | Status |
|---|---|
| Data pipeline (download → clean → warehouse → forecast) | Done, run on real data |
| Reconciliation | 15/15 passed |
| Test suite | 93 passed (final run, 13.95 s) |
| Streamlit app (7 pages) | Done; tested with AppTest and a Playwright browser |
| Power BI | Generated, refreshed and validated (25/25); screenshots captured |
| Docker | Built and health check passed locally |
| GitHub Actions | 3 runs on `main`, all passed |
| Public deployment | https://citypulse-nyc.streamlit.app/ (verified) |
