# Power BI Guide

The Power BI report is a **Power BI Project (PBIP)** generated as text:
- a TMDL semantic model;
- a PBIR report.

It lives in `powerbi/`. It imports the same Parquet aggregates the web app uses, so both show the
same numbers.

**Verification status (2026-12-03).** The project was opened in Power BI Desktop (Microsoft Store
version) on Windows 11, where:
- the model refreshed with full data;
- **25 of 25 DAX-vs-SQL checks passed** (`powerbi/validation/validation_results.json`);
- all six pages rendered (screenshots in `docs/screenshots/powerbi_*.png`).

Not done: publishing to the Power BI Service. That needs a Power BI account and the owner's
authorisation.

## Open the report

1. Install Power BI Desktop (free, Windows).
2. Make sure `artifacts/` holds the exported Parquet files (they are committed to the repo).
3. Generate the project with your local path:
   ```
   python scripts/build_powerbi_project.py
   ```
   This writes `powerbi/CityPulse.pbip` and sets the `DataFolder` parameter to your `artifacts/`
   folder. The committed version uses a placeholder path (`--placeholder`). To change it later in
   Power BI, go to **Transform data → Edit parameters → DataFolder**.
4. Open `powerbi/CityPulse.pbip` and click **Refresh**. The first refresh takes about 2–3 minutes,
   mostly for the 2.0M-row hourly fact.

If the report shows "Some of the tables have incomplete or no data", the model has not been
refreshed yet. Click **Refresh now**.

## Semantic model

```
DimDate (548) ──1:*── FactHourlyPickups (2,027,680) ──*:1── DimPickupZone (265)
   │  │                                                      │
   │  └──1:*── FactMonthlyKPIs (18)                           ├──1:*── FactForecast (18,768)
   │                                                          │
   └──1:*── FactZonePairMonthly (686,469) ──*:1───────────────┘
                     │
                     └──*:1── DimDropoffZone (265)

DimTime (24) ──1:*── FactHourlyPickups
DimDate ──1:*── FactForecast
```

- All 9 relationships are one-to-many and filter in a single direction, from dimension to fact.
- `DimPickupZone` and `DimDropoffZone` are two copies of the zone dimension (role-playing), so
  pickup and drop-off filters never interfere.
- `FactZonePairMonthly` and `FactMonthlyKPIs` have monthly grain. They join `DimDate` on the first
  day of the month, so filter them by month, not by weekday.
- `_Measures` is a measure-only table: 33 measures in 5 display folders.

| Folder | Measures |
|---|---|
| 1 Volume | Total Trips, Days in Period, Avg Trips per Day, Weekend Trips, Weekend Share %, Pickup Share %, Pickup Zone Rank |
| 2 Period comparison | Trips Previous Month, Trips MoM %, Trips Same Period Last Year, Trips YoY % |
| 3 Trip profile | Total Fare, Avg Fare per Trip, Avg Total Amount per Trip, Avg Trip Distance (mi), Avg Trip Duration (min), Avg Speed (mph), Median Trip Duration (min) |
| 4 Zone flows | Zone Pair Trips, Drop-offs, Avg Fare per Pair Trip |
| 5 Forecast | Actual Pickups (test), Model Forecast, Seasonal Naive Forecast, Previous Day Forecast, three Abs Error measures, three WAPE % measures, WAPE Gain vs Seasonal Naive (pts), Model Bias % |

### Measure rules

- **Averages are ratios of sums**, so they are correct under any filter:
  `Avg Fare per Trip = DIVIDE([Total Fare], [Total Trips])`. A pre-computed average is never
  averaged again.
- **Per-day averages use calendar days**: `Days in Period = COUNTROWS(DimDate)`. Days without trips
  still count.
- **Period comparisons** use time intelligence on `DimDate[date]` (DimDate is marked as the date table; 548 contiguous days).
  `Trips MoM %` and `Trips YoY %` return blank unless exactly one month is in context and the
  comparison month exists. Without this guard, the Total row showed +5.9% and +196.6%, which
  compared the whole period with a shifted window.
- **Medians** come from SQL (exact monthly medians) and show only when one month is selected.
  Medians cannot be re-aggregated.
- **WAPE** = Σ|error| ÷ Σ actual, built with `SUMX` over the forecast fact. It is not an average
  of per-zone percentages.

**YoY caution.** Until November 2025, 3–8% of records per month had payment type 0 and a fare
≤ $0 (excluded). From December 2025 almost none do. Year-over-year changes across that date
partly reflect a recording change. This is stated on the report's methodology page and in
`reports/DATA_QUALITY_REPORT.md`.

## Pages

| Page | Content |
|---|---|
| Executive Overview | Month and borough slicers; six KPI tiles; trips by borough; trips per month; average fare per month (data labels, no gridlines) |
| Geographic Activity | Pickups by borough; ranked pickup and drop-off zones; top zone pairs (origin → destination areas) |
| Time and Trip Patterns | Weekday × hour matrix; weekday vs weekend hourly lines; speed by hour |
| Forecast Performance | Model and baseline WAPE cards; actual vs forecast lines; accuracy by zone (zone slicer) |
| Monthly Table | One row per month: trips, MoM, YoY, average fare, average distance, median duration (borough slicer) |
| Scenario and Methodology | Source, cleaning, model, forecast split, allocation caveats, limitations |

### Design

Every page shares the same frame, generated by `scripts/build_powerbi_project.py`:
- an inset, rounded dark sidebar with the CityPulse mark, a gold divider, page buttons (the active page is
  white) and a source note that says the data is historical, not real-time;
- dark KPI tiles with gold values and white labels;
- a right-aligned filter bar: dropdown slicers as dark tiles with gold labels, and a "Reset filters"
  button that uses Power BI's built-in *Clear all slicers* action (no bookmarks needed);
- at most three or four visuals per page; detail tables have their own page;
- white rounded cards on a light canvas, each with a title and a one-line subtitle that states
  the definition or caveat;
- charcoal marks with gold as the second series, and tables with dark headers, banded rows and
  a gold-tint total row.

Tokens are at the top of the "design tokens" block in the generator; container formatting comes
from `chrome()`. The theme is `powerbi/themes/citypulse_theme.json`. It switches off borders and
shadows for buttons, shapes and text boxes, which would otherwise inherit the white card border.

The page buttons use Power BI page navigation. In Power BI Desktop's editing view, use
**Ctrl+click**; a plain click works in reading view and in the Power BI Service.

## Validation

With the report open and refreshed:

```
python scripts/validate_powerbi.py
```

The script:
1. finds the local Analysis Services port of the open Power BI Desktop instance;
2. runs 25 DAX queries through `scripts/pbi_dax.ps1`, which uses the ADOMD client shipped with
   Power BI Desktop;
3. compares each result with the same figure computed by DuckDB SQL.

The checks cover:
- totals and averages;
- monthly trips;
- MoM, YoY and the blank total;
- borough and zone values;
- a weekday-hour average;
- zone-pair counts;
- a median;
- forecast WAPE values.

Results go to `powerbi/validation/`. Latest run: 25/25 passed.

## Screenshots without touching the desktop

`scripts/capture_powerbi_pages.ps1` produces one screenshot per page. For each page it:
1. sets that page as active in `pages.json`;
2. reopens the project and refreshes it through the local endpoint;
3. captures the window with the Win32 `PrintWindow` API (`scripts/capture_window.ps1`).

It sends no keystrokes or clicks, and never captures other windows.

## Publishing (not done; needs your authorisation)

1. In Power BI Desktop, sign in, then choose **Home → Publish** and pick a workspace.
2. In the Service, set the dataset's data source credentials. Scheduled refresh of a local folder
   needs an on-premises data gateway. Alternatively, point `DataFolder` at a SharePoint or OneDrive
   location.
3. Do not use **Publish to web** for anything that should stay private: it makes the report public.
