"""Generate the CityPulse Power BI project (PBIP: TMDL semantic model + PBIR report) from code.

Usage (from project root):
    python scripts/build_powerbi_project.py                         # DataFolder = this repo's artifacts/ folder
    python scripts/build_powerbi_project.py --data-folder "D:\\x\\artifacts"
    python scripts/build_powerbi_project.py --placeholder           # write a placeholder path (for Git)

Then open powerbi/CityPulse.pbip in Power BI Desktop and click Refresh.
The model imports the compact Parquet artifacts (aggregates), not the 71M-row trip files.
"""
from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path

import pyarrow.parquet as pq

import _bootstrap  # noqa: F401
from citypulse.config import ROOT

PBI = ROOT / "powerbi"
NAME = "CityPulse"
SM = PBI / f"{NAME}.SemanticModel"
RP = PBI / f"{NAME}.Report"
ART = ROOT / "artifacts"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"
NS = uuid.UUID("6f0d5a3e-58a1-4c1e-9d8e-2a5b7d0c1e42")
PLACEHOLDER = r"C:\path\to\CityPulse\artifacts"


def tag(*parts: str) -> str:
    return str(uuid.uuid5(NS, "/".join(parts)))


def q(name: str) -> str:
    """Quote a TMDL object name when needed."""
    return name if name.replace("_", "").isalnum() else "'" + name.replace("'", "''") + "'"


# --------------------------------------------------------------------------- tables
# name -> (parquet file, [columns kept], extra M steps, computed columns {name: tmdl type}, column options)
TABLES = {
    "DimDate": dict(
        file="dim_date.parquet",
        cols=["date_key", "date", "year", "month_num", "month_short", "month_start", "year_month", "quarter",
              "iso_dow", "dow_short", "is_weekend", "week_start", "is_us_federal_holiday", "holiday_name"],
        steps=['AddDayType = Table.AddColumn(Selected, "day_type", each if [is_weekend] then "Weekend" else "Weekday", type text)'],
        computed={"day_type": "string"},
        opts={"date": {"isKey": True, "formatString": "yyyy-mm-dd"}, "dow_short": {"sortByColumn": "iso_dow"},
              "month_short": {"sortByColumn": "month_num"}},
        date_table=True),
    "DimTime": dict(
        file="dim_time.parquet", cols=["hour", "hour_label", "day_part", "day_part_order"],
        opts={"day_part": {"sortByColumn": "day_part_order"}, "hour_label": {"sortByColumn": "hour"}}),
    "DimPickupZone": dict(
        file="dim_zone.parquet", cols=["zone_id", "zone_name", "borough", "service_zone", "zone_label"]),
    "DimDropoffZone": dict(
        file="dim_zone.parquet", cols=["zone_id", "zone_name", "borough", "service_zone", "zone_label"]),
    "FactHourlyPickups": dict(
        file="agg_hourly_zone_trips.parquet",
        cols=["date_key", "pickup_hour", "pu_location_id", "trips", "fare_sum", "total_amount_sum", "distance_sum",
              "duration_min_sum"], hidden_keys=True),
    "FactZonePairMonthly": dict(
        file="agg_zone_pair_flows.parquet",
        cols=["month_start", "pu_location_id", "do_location_id", "trips", "fare_sum", "distance_sum", "duration_min_sum"],
        steps=['AddKey = Table.AddColumn(Selected, "month_key", each Date.Year([month_start]) * 10000 + '
               'Date.Month([month_start]) * 100 + 1, Int64.Type)'],
        computed={"month_key": "int64"}, hidden_keys=True),
    "FactMonthlyKPIs": dict(
        file="agg_monthly_kpis.parquet",
        cols=["month_start", "trips", "median_duration_min", "median_distance_mi", "median_fare"],
        steps=['AddKey = Table.AddColumn(Selected, "month_key", each Date.Year([month_start]) * 10000 + '
               'Date.Month([month_start]) * 100 + 1, Int64.Type)'],
        computed={"month_key": "int64"}, hidden_keys=True),
    "FactForecast": dict(
        file="forecast/forecast_test.parquet",
        cols=["zone_id", "date", "pickups", "model_forecast", "naive_previous_day", "seasonal_naive_last_week",
              "moving_average_7d"],
        steps=['AddKey = Table.AddColumn(Selected, "date_key", each Date.Year([date]) * 10000 + '
               'Date.Month([date]) * 100 + Date.Day([date]), Int64.Type)'],
        computed={"date_key": "int64"}, hidden_keys=True),
}

RELATIONSHIPS = [
    ("FactHourlyPickups", "date_key", "DimDate", "date_key"),
    ("FactHourlyPickups", "pickup_hour", "DimTime", "hour"),
    ("FactHourlyPickups", "pu_location_id", "DimPickupZone", "zone_id"),
    ("FactZonePairMonthly", "month_key", "DimDate", "date_key"),
    ("FactZonePairMonthly", "pu_location_id", "DimPickupZone", "zone_id"),
    ("FactZonePairMonthly", "do_location_id", "DimDropoffZone", "zone_id"),
    ("FactMonthlyKPIs", "month_key", "DimDate", "date_key"),
    ("FactForecast", "date_key", "DimDate", "date_key"),
    ("FactForecast", "zone_id", "DimPickupZone", "zone_id"),
]

H = "FactHourlyPickups"
MEASURES = [
    # (name, expression, format, folder, description)
    ("Total Trips", f"SUM({H}[trips])", "#,0", "1 Volume", "Eligible completed trips (observed activity), dated by pickup."),
    ("Days in Period", "COUNTROWS(DimDate)", "#,0", "1 Volume", "Calendar days in the current date filter."),
    ("Avg Trips per Day", "DIVIDE([Total Trips], [Days in Period])", "#,0", "1 Volume",
     "Trips / calendar days (days with no trips count in the denominator)."),
    ("Weekend Trips", "CALCULATE([Total Trips], DimDate[is_weekend] = TRUE())", "#,0", "1 Volume", ""),
    ("Weekend Share %", "DIVIDE([Weekend Trips], [Total Trips])", "0.0%", "1 Volume", ""),
    ("Pickup Share %", "DIVIDE([Total Trips], CALCULATE([Total Trips], ALL(DimPickupZone)))", "0.00%", "1 Volume",
     "Share of trips in the current filter that start in the zone(s) in context."),
    ("Pickup Zone Rank", "IF(HASONEVALUE(DimPickupZone[zone_label]), "
     "RANKX(ALL(DimPickupZone[zone_label]), [Total Trips], , DESC, Dense))", "0", "1 Volume", ""),
    ("Trips Previous Month", "CALCULATE([Total Trips], DATEADD(DimDate[date], -1, MONTH))", "#,0", "2 Period comparison", ""),
    ("Trips MoM %", "VAR prev = [Trips Previous Month]\nRETURN IF(HASONEVALUE(DimDate[year_month]) && NOT ISBLANK(prev),\n    DIVIDE([Total Trips] - prev, prev))",
     "+0.0%;-0.0%;0.0%", "2 Period comparison",
     "Change vs the previous month. Blank unless exactly one month is in context (avoids misleading totals)."),
    ("Trips Same Period Last Year", "CALCULATE([Total Trips], SAMEPERIODLASTYEAR(DimDate[date]))", "#,0",
     "2 Period comparison", ""),
    ("Trips YoY %", "VAR prev = [Trips Same Period Last Year]\nRETURN IF(HASONEVALUE(DimDate[year_month]) && NOT ISBLANK(prev),\n    DIVIDE([Total Trips] - prev, prev))",
     "+0.0%;-0.0%;0.0%", "2 Period comparison", "Blank unless one month is in context and last year is in the data."),
    ("Total Fare", f"SUM({H}[fare_sum])", "$#,0", "3 Trip profile", "Sum of metered fare_amount (no tips, tolls, surcharges)."),
    ("Avg Fare per Trip", "DIVIDE([Total Fare], [Total Trips])", "$#,0.00", "3 Trip profile", ""),
    ("Avg Total Amount per Trip", f"DIVIDE(SUM({H}[total_amount_sum]), [Total Trips])", "$#,0.00", "3 Trip profile",
     "Includes surcharges, tolls and card tips."),
    ("Avg Trip Distance (mi)", f"DIVIDE(SUM({H}[distance_sum]), [Total Trips])", "0.00", "3 Trip profile", ""),
    ("Avg Trip Duration (min)", f"DIVIDE(SUM({H}[duration_min_sum]), [Total Trips])", "0.0", "3 Trip profile", ""),
    ("Avg Speed (mph)", f"DIVIDE(SUM({H}[distance_sum]), SUM({H}[duration_min_sum]) / 60)", "0.0", "3 Trip profile",
     "Trip-weighted: total miles / total trip hours."),
    ("Median Trip Duration (min)", "IF(HASONEVALUE(DimDate[year_month]), MAX(FactMonthlyKPIs[median_duration_min]))",
     "0.0", "3 Trip profile", "Exact monthly median from SQL; shown only when one month is in context."),
    ("Zone Pair Trips", "SUM(FactZonePairMonthly[trips])", "#,0", "4 Zone flows",
     "Trips by pickup and drop-off zone (monthly grain; filter by month)."),
    ("Drop-offs", "[Zone Pair Trips]", "#,0", "4 Zone flows", "Use with DimDropoffZone."),
    ("Avg Fare per Pair Trip", "DIVIDE(SUM(FactZonePairMonthly[fare_sum]), [Zone Pair Trips])", "$#,0.00", "4 Zone flows", ""),
    ("Actual Pickups (test)", "SUM(FactForecast[pickups])", "#,0", "5 Forecast", "Test period 2026-07-01..2026-09-30."),
    ("Model Forecast", "SUM(FactForecast[model_forecast])", "#,0", "5 Forecast", ""),
    ("Seasonal Naive Forecast", "SUM(FactForecast[seasonal_naive_last_week])", "#,0", "5 Forecast", "Same day last week."),
    ("Previous Day Forecast", "SUM(FactForecast[naive_previous_day])", "#,0", "5 Forecast", ""),
    ("Model Abs Error", "SUMX(FactForecast, ABS(FactForecast[model_forecast] - FactForecast[pickups]))", "#,0", "5 Forecast", ""),
    ("Seasonal Naive Abs Error", "SUMX(FactForecast, ABS(FactForecast[seasonal_naive_last_week] - FactForecast[pickups]))",
     "#,0", "5 Forecast", ""),
    ("Previous Day Abs Error", "SUMX(FactForecast, ABS(FactForecast[naive_previous_day] - FactForecast[pickups]))",
     "#,0", "5 Forecast", ""),
    ("Model WAPE %", "DIVIDE([Model Abs Error], [Actual Pickups (test)])", "0.00%", "5 Forecast", ""),
    ("Seasonal Naive WAPE %", "DIVIDE([Seasonal Naive Abs Error], [Actual Pickups (test)])", "0.00%", "5 Forecast", ""),
    ("Previous Day WAPE %", "DIVIDE([Previous Day Abs Error], [Actual Pickups (test)])", "0.00%", "5 Forecast", ""),
    ("WAPE Gain vs Seasonal Naive (pts)", "([Seasonal Naive WAPE %] - [Model WAPE %]) * 100", "0.00", "5 Forecast",
     "Percentage points; positive = model more accurate."),
    ("Model Bias %", "DIVIDE([Model Forecast] - [Actual Pickups (test)], [Actual Pickups (test)])", "+0.00%;-0.00%;0.00%",
     "5 Forecast", ""),
]

TYPE_MAP = {"int8": "int64", "int16": "int64", "int32": "int64", "int64": "int64", "double": "double",
            "float": "double", "string": "string", "large_string": "string", "bool": "boolean",
            "date32[day]": "dateTime", "timestamp[us]": "dateTime", "timestamp[ns]": "dateTime", "timestamp[ms]": "dateTime"}


def column_types(file: str, cols: list[str]) -> dict[str, str]:
    schema = pq.read_schema(ART / file)
    return {c: TYPE_MAP[str(schema.field(c).type)] for c in cols}


def m_expression(spec: dict) -> str:
    cols = ", ".join(f'"{c}"' for c in spec["cols"])
    folder = spec["file"].replace("/", "\\")
    lines = [f'Source = Parquet.Document(File.Contents(DataFolder & "\\{folder}"))',
             f"Selected = Table.SelectColumns(Source, {{{cols}}})"]
    lines += spec.get("steps", [])
    last = lines[-1].split("=")[0].strip()
    body = ",\n".join("\t\t\t\t    " + ln for ln in lines)
    return f"\t\t\t\tlet\n{body}\n\t\t\t\tin\n\t\t\t\t    {last}"


def table_tmdl(name: str, spec: dict) -> str:
    types = column_types(spec["file"], spec["cols"])
    types.update(spec.get("computed", {}))
    out = [f"table {name}", f"\tlineageTag: {tag(name)}"]
    if spec.get("date_table"):
        out.append("\tdataCategory: Time")
    out.append("")
    key_like = {"date_key", "pu_location_id", "do_location_id", "pickup_hour", "month_key", "zone_id", "month_start"}
    for col, typ in types.items():
        o = spec.get("opts", {}).get(col, {})
        out.append(f"\tcolumn {q(col)}")
        out.append(f"\t\tdataType: {typ}")
        if o.get("isKey"):
            out.append("\t\tisKey")
        if "formatString" in o:
            out.append(f"\t\tformatString: {o['formatString']}")
        elif typ == "int64":
            out.append("\t\tformatString: 0")
        elif typ == "dateTime":
            out.append("\t\tformatString: yyyy-mm-dd")
        if spec.get("hidden_keys") and col in key_like:
            out.append("\t\tisHidden")
        out.append(f"\t\tlineageTag: {tag(name, col)}")
        out.append("\t\tsummarizeBy: none" if (typ != "double" or col in key_like) else "\t\tsummarizeBy: sum")
        out.append(f"\t\tsourceColumn: {col}")
        if "sortByColumn" in o:
            out.append(f"\t\tsortByColumn: {o['sortByColumn']}")
        out.append("")
    out += [f"\tpartition {name} = m", "\t\tmode: import", "\t\tsource =", m_expression(spec), ""]
    return "\n".join(out) + "\n"


def measures_tmdl() -> str:
    out = ["table _Measures", f"\tlineageTag: {tag('_Measures')}", ""]
    for name, expr, fmt, folder, desc in MEASURES:
        if desc:
            out.append(f"\t/// {desc}")
        if "\n" in expr:
            body = "\n".join("\t\t\t" + ln for ln in expr.split("\n"))
            out.append(f"\tmeasure {q(name)} =\n{body}")
        else:
            out.append(f"\tmeasure {q(name)} = {expr}")
        out.append(f'\t\tformatString: {fmt}')
        out.append(f"\t\tdisplayFolder: {folder}")
        out.append(f"\t\tlineageTag: {tag('_Measures', name)}")
        out.append("")
    out += ["\tcolumn Placeholder", "\t\tdataType: string", "\t\tisHidden", f"\t\tlineageTag: {tag('_Measures', 'ph')}",
            "\t\tsummarizeBy: none", "\t\tisNameInferred", "\t\tsourceColumn: [Placeholder]", "",
            "\tpartition _Measures = calculated", "\t\tmode: import", '\t\tsource = ROW("Placeholder", BLANK())', ""]
    return "\n".join(out) + "\n"


def clean_generated(root: Path, keep: tuple[str, ...] = (".pbi",)) -> None:
    """Delete previously generated files (not folders: cloud-sync tools can lock empty folders).
    Power BI's own .pbi cache/settings folders are kept."""
    if not root.exists():
        return
    for f in root.rglob("*"):
        if f.is_file() and not any(k in f.parts for k in keep):
            f.unlink()


def write(path: Path, text: str | dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, dict):
        text = json.dumps(text, indent=2)
    path.write_text(text, encoding="utf-8", newline="\n")


def build_semantic_model(data_folder: str) -> None:
    clean_generated(SM)
    write(SM / "definition.pbism", {"version": "4.0", "settings": {}})
    d = SM / "definition"
    write(d / "database.tmdl", "database\n\tcompatibilityLevel: 1567\n")
    write(d / "model.tmdl", "\n".join([
        "model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
        "\tsourceQueryCulture: en-US", "\tdataAccessOptions", "\t\tlegacyRedirects", "\t\treturnErrorValuesAsNull", "",
        "annotation __PBI_TimeIntelligenceEnabled = 0", ""] +
        [f"ref table {t}" for t in TABLES] + ["ref table _Measures", ""]))
    esc = data_folder.replace('"', '""')
    write(d / "expressions.tmdl",
          f'expression DataFolder = "{esc}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
          f"\tlineageTag: {tag('DataFolder')}\n\n"
          "\tannotation PBI_ResultType = Text\n")
    for name, spec in TABLES.items():
        write(d / "tables" / f"{name}.tmdl", table_tmdl(name, spec))
    write(d / "tables" / "_Measures.tmdl", measures_tmdl())
    rel = []
    for f_t, f_c, t_t, t_c in RELATIONSHIPS:
        rel += [f"relationship {tag('rel', f_t, f_c, t_t)}", f"\tfromColumn: {f_t}.{f_c}", f"\ttoColumn: {t_t}.{t_c}", ""]
    write(d / "relationships.tmdl", "\n".join(rel))


# --------------------------------------------------------------------------- report (PBIR)
def lit(v) -> dict:
    return {"expr": {"Literal": {"Value": v}}}


def measure(name: str, label: str | None = None) -> dict:
    f = {"Measure": {"Expression": {"SourceRef": {"Entity": "_Measures"}}, "Property": name}}
    if label:
        f["_label"] = label
    return f


def column(table: str, col: str, label: str | None = None) -> dict:
    """A column reference. `label` gives the visual column a display name; it is required when one visual
    shows two columns with the same name (e.g. pickup and drop-off zone_label), which otherwise clash."""
    f = {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": col}}
    if label:
        f["_label"] = label
    return f


def proj(field: dict) -> dict:
    field = dict(field)
    label = field.pop("_label", None)
    kind = "Measure" if "Measure" in field else "Column"
    ent = field[kind]["Expression"]["SourceRef"]["Entity"]
    prop = field[kind]["Property"]
    out = {"field": field, "queryRef": f"{ent}.{prop}", "nativeQueryRef": label or prop}
    if label:
        out["displayName"] = label
    return out


# ---- design tokens (report look: dark sidebar, dark KPI tiles with gold values, white cards on a light canvas)
SIDEBAR = "#34323f"
TILE = "#35333f"
GOLD = "#ffc845"
INK_DARK = "#26252e"
MUTED = "#6e6c7a"
CANVAS = "#e9e8ee"
CARD = "#ffffff"
NAV_IDLE = "#4a4857"
GOLD_LINE = "#d49b00"       # deeper gold for lines on white cards
PAGE_TITLES = [("overview", "Overview"), ("geography", "Geography"), ("time", "Time patterns"),
               ("forecast", "Forecasts"), ("detail", "Monthly table"), ("method", "Methodology")]
X0, W = 212, 1052          # content area to the right of the sidebar


def color(hex_: str) -> dict:
    return {"solid": {"color": lit(f"'{hex_}'")}}


SMALL_AXIS = {"categoryAxis": [{"properties": {"fontSize": lit("8D"), "showAxisTitle": lit("false")}}],
              "valueAxis": [{"properties": {"fontSize": lit("8D"), "showAxisTitle": lit("false")}}]}


def clean_columns(units: str = "1000000D") -> dict:
    """Bars with value labels instead of a value axis and gridlines (the reference look)."""
    return {"labels": [{"properties": {"show": lit("true"), "color": color(INK_DARK), "fontSize": lit("8D"),
                                       "labelDisplayUnits": lit(units), "labelPrecision": lit("1L")}}],
            "valueAxis": [{"properties": {"show": lit("false"), "gridlineShow": lit("false")}}],
            "categoryAxis": [{"properties": {"fontSize": lit("9D"), "showAxisTitle": lit("false"),
                                             "maxMarginFactor": lit("45L")}}]}


def clean_line(line_color: str = GOLD_LINE, labels: bool = True) -> dict:
    o = {"valueAxis": [{"properties": {"show": lit("false"), "gridlineShow": lit("false")}}],
         "categoryAxis": [{"properties": {"fontSize": lit("9D"), "showAxisTitle": lit("false")}}],
         "lineStyles": [{"properties": {"showMarker": lit("true"), "markerSize": lit("4D"), "strokeWidth": lit("2L")}}],
         "dataPoint": [{"properties": {"fill": color(line_color)}}]}
    if labels:
        o["labels"] = [{"properties": {"show": lit("true"), "color": color(INK_DARK), "fontSize": lit("8D")}}]
    return o


def grid(size: int, pad: int = 3) -> dict:
    return {"grid": [{"properties": {"textSize": lit(f"{size}D"), "rowPadding": lit(f"{pad}D")}}]}


def chrome(title: str | None = None, subtitle: str | None = None, bg: str = CARD, shadow: bool = True,
           radius: int = 12) -> dict:
    """Container formatting shared by every visual: rounded card, optional title + subtitle."""
    vco = {
        "background": [{"properties": {"show": lit("true"), "color": color(bg), "transparency": lit("0D")}}],
        "border": [{"properties": {"show": lit("true"), "color": color(bg), "radius": lit(f"{radius}D")}}],
        "dropShadow": [{"properties": {"show": lit("true" if shadow else "false"), "preset": lit("'BottomRight'"),
                                       "color": color("#000000"), "transparency": lit("88D")}}],
        "padding": [{"properties": {"top": lit("10D"), "bottom": lit("8D"), "left": lit("12D"), "right": lit("12D")}}],
        "visualHeader": [{"properties": {"show": lit("false")}}],
    }
    if title:
        vco["title"] = [{"properties": {"show": lit("true"), "text": lit("'" + title.replace("'", "''") + "'"),
                                        "fontColor": color(INK_DARK), "fontSize": lit("12D"), "bold": lit("true"),
                                        "fontFamily": lit("'Segoe UI Semibold'")}}]
    else:
        vco["title"] = [{"properties": {"show": lit("false")}}]
    if subtitle:
        vco["subTitle"] = [{"properties": {"show": lit("true"), "text": lit("'" + subtitle.replace("'", "''") + "'"),
                                           "fontColor": color(MUTED), "fontSize": lit("9D")}}]
    return vco


class Page:
    def __init__(self, pid: str, title: str):
        self.pid, self.title, self.visuals = pid, title, []

    def _container(self, prefix: str, x, y, w, h, visual: dict) -> None:
        vid = f"{self.pid}_{prefix}{len(self.visuals):02d}"
        self.visuals.append({"$schema": f"{SCHEMA}/visualContainer/1.8.0/schema.json", "name": vid,
                             "position": {"x": x, "y": y, "z": len(self.visuals) * 1000, "height": h, "width": w,
                                          "tabOrder": len(self.visuals) * 1000},
                             "visual": visual})

    def add(self, vtype: str, x, y, w, h, roles: dict[str, list[dict]], title: str | None = None,
            sort: tuple[dict, str] | None = None, objects: dict | None = None, subtitle: str | None = None,
            vco: dict | None = None) -> None:
        visual = {"visualType": vtype,
                  "query": {"queryState": {r: {"projections": [proj(f) for f in fs]} for r, fs in roles.items()}},
                  "drillFilterOtherVisuals": True}
        if sort:
            sf = {k: v for k, v in sort[0].items() if k != "_label"}
            visual["query"]["sortDefinition"] = {"sort": [{"field": sf, "direction": sort[1]}], "isDefaultSort": False}
        if objects:
            visual["objects"] = objects
        visual["visualContainerObjects"] = vco or chrome(title, subtitle)
        self._container("v", x, y, w, h, visual)

    def text(self, x, y, w, h, paragraphs: list[tuple], spaced: bool = False, bg: str | None = None,
             shadow: bool = False) -> None:
        """paragraphs: (text, bold, size[, color])."""
        if spaced:  # blank line between paragraphs
            paragraphs = [q for para in paragraphs for q in (para, (" ", False, 6))][:-1]
        paras = []
        for para in paragraphs:
            t, b, s = para[:3]
            c = para[3] if len(para) > 3 else INK_DARK
            runs = t if isinstance(t, list) else [(t, c)]   # list of (text, color) = several runs in one line
            paras.append({"textRuns": [{"value": rt, "textStyle": {"fontWeight": "bold" if b else "normal",
                                                                    "fontSize": f"{s}pt", "color": rc}}
                                       for rt, rc in runs]})
        vco = chrome(None, None, bg=bg, shadow=shadow) if bg else {
            "background": [{"properties": {"show": lit("false")}}],
            "border": [{"properties": {"show": lit("false")}}],
            "dropShadow": [{"properties": {"show": lit("false")}}],
            "visualHeader": [{"properties": {"show": lit("false")}}]}
        self._container("t", x, y, w, h, {"visualType": "textbox",
                                          "objects": {"general": [{"properties": {"paragraphs": paras}}]},
                                          "visualContainerObjects": vco})

    NO_CHROME = {"background": [{"properties": {"show": lit("false")}}],
                 "border": [{"properties": {"show": lit("false")}}],
                 "dropShadow": [{"properties": {"show": lit("false")}}],
                 "title": [{"properties": {"show": lit("false")}}],
                 "visualHeader": [{"properties": {"show": lit("false")}}]}

    def shape(self, x, y, w, h, fill: str, radius_pct: int = 0) -> None:
        # Shape/button formatting: 'show' sits in an entry without a selector; per-state values use selector 'default'.
        d = {"id": "default"}
        self._container("s", x, y, w, h, {
            "visualType": "shape",
            "objects": {"shape": [{"properties": {"tileShape": lit("'rectangleRounded'" if radius_pct else "'rectangle'"),
                                                  "roundEdge": lit(f"{radius_pct}L")}}],
                        "fill": [{"properties": {"show": lit("true")}},
                                 {"properties": {"fillColor": color(fill), "transparency": lit("0D")}, "selector": d}],
                        "outline": [{"properties": {"show": lit("false")}}],
                        "rotation": [{"properties": {"shapeAngle": lit("0L")}}]},
            "visualContainerObjects": dict(self.NO_CHROME)})

    def nav_button(self, x, y, w, h, label: str, target: str, active: bool) -> None:
        fill, fg = (CARD, INK_DARK) if active else (NAV_IDLE, "#e9e8ee")
        d = {"id": "default"}
        self._container("n", x, y, w, h, {
            "visualType": "actionButton",
            "objects": {
                "icon": [{"properties": {"show": lit("false")}}],
                "text": [{"properties": {"show": lit("true")}},
                         {"properties": {"text": lit(f"'{label}'"), "fontColor": color(fg), "fontSize": lit("12D"),
                                         "bold": lit("true" if active else "false"),
                                         "fontFamily": lit("'Segoe UI Semibold'" if active else "'Segoe UI'"),
                                         "horizontalAlignment": lit("'left'"), "leftMargin": lit("18D")},
                          "selector": d}],
                "fill": [{"properties": {"show": lit("true")}},
                         {"properties": {"fillColor": color(fill), "transparency": lit("0D")}, "selector": d}],
                "outline": [{"properties": {"show": lit("false")}}],
                "shape": [{"properties": {"tileShape": lit("'rectangleRounded'"), "roundEdge": lit("10L")}}],
            },
            "visualContainerObjects": {
                **self.NO_CHROME,
                "visualLink": [{"properties": {"show": lit("true"), "type": lit("'PageNavigation'"),
                                               "navigationSection": lit(f"'{target}'")}}],
            }})

    def frame(self, heading: str) -> None:
        """Inset rounded sidebar (brand, page buttons, source note) and the page heading."""
        self.shape(8, 8, 184, 704, SIDEBAR, radius_pct=3)
        self.text(22, 24, 164, 70, [([("City", "#ffffff"), ("Pulse", GOLD)], True, 22),
                                     ("NYC taxi operations analytics", False, 9, "#b9b7c4")])
        self.shape(28, 100, 144, 3, GOLD)
        for i, (pid, label) in enumerate(PAGE_TITLES):
            self.nav_button(20, 128 + i * 56, 160, 44, label, pid, pid == self.pid)
        self.text(22, 626, 164, 80, [("Source: NYC TLC trip records", False, 8, "#b9b7c4"),
                                      ("Historical, published monthly.", False, 8, "#b9b7c4"),
                                      ("Not real-time data.", False, 8, "#b9b7c4")])
        self.text(X0 - 4, 10, 560, 48, [(heading, True, 20, INK_DARK)])

    def kpis(self, y, measures: list[tuple[str, str]], h=96) -> None:
        """Dark KPI tiles: (measure, label). Gold value, white label."""
        gap = 12
        w = (W - gap * (len(measures) - 1)) // len(measures)
        for i, (m, label) in enumerate(measures):
            self.add("card", X0 + i * (w + gap), y, w, h, {"Values": [measure(m)]},
                     objects={"labels": [{"properties": {"color": color(GOLD), "fontSize": lit("28D"),
                                                         "fontFamily": lit("'Segoe UI Semibold'")}}],
                              "categoryLabels": [{"properties": {"show": lit("true"), "color": color("#ffffff"),
                                                                 "fontSize": lit("10D")}}]},
                     vco=chrome(None, None, bg=TILE, radius=12))
            # card category label shows the measure name; keep the measure names readable (see MEASURES)

    def slicer(self, x, y, w, h, field: dict, title: str) -> None:
        """Dropdown slicer styled as a dark tile: gold label, white value, gold underline."""
        self.add("slicer", x, y, w, h, {"Values": [field]},
                 objects={"data": [{"properties": {"mode": lit("'Dropdown'")}}],
                          "header": [{"properties": {"show": lit("true"), "text": lit("'" + title.upper() + "'"),
                                                     "fontColor": color(GOLD), "textSize": lit("8D"),
                                                     "bold": lit("true"), "outlineStyle": lit("'None'")}}],
                          "items": [{"properties": {"fontColor": color("#ffffff"), "background": color(TILE),
                                                    "textSize": lit("11D"), "outlineStyle": lit("'BottomOnly'"),
                                                    "outlineColor": color(GOLD)}}],
                          "general": [{"properties": {"outlineColor": color(GOLD)}}]},
                 vco={**chrome(None, None, bg=TILE, radius=12, shadow=True),
                      "padding": [{"properties": {"top": lit("6D"), "bottom": lit("4D"),
                                                  "left": lit("14D"), "right": lit("14D")}}]})

    def reset_button(self, x, y, w, h) -> None:
        """'Reset filters' button using Power BI's built-in Clear all slicers action."""
        d, hov = {"id": "default"}, {"id": "hover"}
        self._container("r", x, y, w, h, {
            "visualType": "actionButton",
            "objects": {
                "icon": [{"properties": {"show": lit("false")}}],
                "text": [{"properties": {"show": lit("true")}},
                         {"properties": {"text": lit("'↺  Reset filters'"), "fontColor": color("#ffffff"),
                                         "fontSize": lit("10D"), "fontFamily": lit("'Segoe UI Semibold'"),
                                         "horizontalAlignment": lit("'center'")},
                          "selector": d}],
                "fill": [{"properties": {"show": lit("true")}},
                         {"properties": {"fillColor": color("#6b6880"), "transparency": lit("0D")}, "selector": d},
                         {"properties": {"fillColor": color("#827f98"), "transparency": lit("0D")}, "selector": hov}],
                "outline": [{"properties": {"show": lit("false")}}],
                "shape": [{"properties": {"tileShape": lit("'rectangleRounded'"), "roundEdge": lit("12L")}}],
            },
            "visualContainerObjects": {
                **self.NO_CHROME,
                "visualLink": [{"properties": {"show": lit("true"), "type": lit("'ClearAllSlicers'")}}],
                "dropShadow": [{"properties": {"show": lit("true"), "preset": lit("'BottomRight'"),
                                               "color": color("#000000"), "transparency": lit("85D")}}],
            }})

    def filters(self, items: list[tuple[dict, str, int]]) -> None:
        """Right-aligned filter bar in the header row: slicer tiles, then a Reset filters button."""
        gap, y, h, reset_w = 10, 6, 58, 128
        x = X0 + W - reset_w
        self.reset_button(x, y + 8, reset_w, h - 16)
        for field, title, w in reversed(items):
            x -= gap + w
            self.slicer(x, y, w, h, field, title)


def pages() -> list[Page]:
    m_sub = "Eligible completed trips by pickup month (observed activity, not total demand)."
    p1 = Page("overview", "Executive Overview")
    p1.frame("NYC Yellow-Taxi Operations")
    p1.filters([(column("DimDate", "year_month"), "Month", 150), (column("DimPickupZone", "borough"), "Pickup borough", 170)])
    p1.kpis(72, [("Total Trips", ""), ("Avg Trips per Day", ""), ("Avg Fare per Trip", ""),
                 ("Avg Trip Distance (mi)", ""), ("Avg Trip Duration (min)", ""), ("Weekend Share %", "")])
    p1.add("clusteredBarChart", X0, 182, 330, 262, {"Category": [column("DimPickupZone", "borough")],
                                                    "Y": [measure("Total Trips")]},
           objects=clean_columns(), title="Trips by pickup borough",
           subtitle="Manhattan dominates yellow-taxi pickups.", sort=(measure("Total Trips"), "Descending"))
    p1.add("clusteredColumnChart", X0 + 342, 182, W - 342, 262, {"Category": [column("DimDate", "month_start")],
                                                                 "Y": [measure("Total Trips")]},
           objects=clean_columns(), title="Observed trips per month", subtitle=m_sub)
    p1.add("lineChart", X0, 456, W, 252, {"Category": [column("DimDate", "month_start")],
                                          "Y": [measure("Avg Fare per Trip")]},
           objects=clean_line(), title="Average fare per trip",
           vco={**chrome("Average fare per trip", "Metered fare_amount per eligible trip; excludes tips, tolls and "
                         "surcharges. Month-to-month detail is on the Monthly table page."),
                "padding": [{"properties": {"top": lit("10D"), "bottom": lit("10D"), "left": lit("34D"),
                                            "right": lit("40D")}}]},
           subtitle="Metered fare_amount per eligible trip; excludes tips, tolls and surcharges. "
                    "Month-to-month detail is on the Monthly table page.")

    p2 = Page("geography", "Geographic Activity")
    p2.frame("Where Trips Start and End")
    p2.filters([(column("DimDate", "year_month"), "Month", 160)])
    p2.add("clusteredBarChart", X0, 66, 270, 310, {"Category": [column("DimPickupZone", "borough")],
                                                   "Y": [measure("Total Trips")]},
           objects=clean_columns(), title="Pickups by borough", subtitle="Zones are areas, not GPS points.",
           sort=(measure("Total Trips"), "Descending"))
    p2.add("tableEx", X0 + 282, 66, 400, 310, {"Values": [column("DimPickupZone", "zone_label", "Pickup zone"),
                                                          measure("Total Trips", "Trips"), measure("Pickup Share %", "Share")]},
           objects=grid(9),
           title="Top pickup zones", subtitle="Ranked by trips in the selected period.",
           sort=(measure("Total Trips"), "Descending"))
    p2.add("tableEx", X0 + 694, 66, 358, 310, {"Values": [column("DimDropoffZone", "zone_label", "Drop-off zone"),
                                                          measure("Drop-offs", "Trips")]},
           objects=grid(9),
           title="Top drop-off zones", subtitle="Ranked by trips ending in the zone.",
           sort=(measure("Drop-offs"), "Descending"))
    p2.add("tableEx", X0, 388, W, 320, {"Values": [column("DimPickupZone", "zone_label", "Pickup zone"),
                                                   column("DimDropoffZone", "zone_label", "Drop-off zone"),
                                                   measure("Zone Pair Trips"), measure("Avg Fare per Pair Trip")]},
           objects={"columnWidth": [{"properties": {"value": lit(f"{wd}D")}, "selector": {"metadata": ref}}
                                    for ref, wd in [("DimPickupZone.zone_label", 340), ("DimDropoffZone.zone_label", 340),
                                                    ("_Measures.Zone Pair Trips", 150),
                                                    ("_Measures.Avg Fare per Pair Trip", 170)]]},
           title="Most common pickup -> drop-off zone pairs",
           subtitle="Origin and destination areas, not routes. Monthly grain: filter by month.",
           sort=(measure("Zone Pair Trips"), "Descending"))

    p3 = Page("time", "Time and Trip Patterns")
    p3.frame("When Do Trips Happen?")
    p3.filters([(column("DimDate", "year_month"), "Month", 160)])
    p3.add("pivotTable", X0, 66, W, 300, {"Rows": [column("DimDate", "dow_short", "Day")],
                                          "Columns": [column("DimTime", "hour")],
                                          "Values": [measure("Avg Trips per Day")]},
           objects=grid(8, 5), title="Average pickups per day by weekday and hour",
           subtitle="Calendar-day averages (days with no trips count). NYC local pickup hour.")
    p3.add("lineChart", X0, 378, 640, 330, {"Category": [column("DimTime", "hour")],
                                            "Y": [measure("Avg Trips per Day")],
                                            "Series": [column("DimDate", "day_type")]},
           objects={**SMALL_AXIS, "legend": [{"properties": {"showTitle": lit("false")}}],
                    "lineStyles": [{"properties": {"strokeWidth": lit("2L")}}]},
           title="Weekday vs weekend", subtitle="Average pickups per day in each hour (NYC local time).")
    p3.add("lineChart", X0 + 652, 378, W - 652, 330, {"Category": [column("DimTime", "hour")],
                                                      "Y": [measure("Avg Speed (mph)")]},
           objects=clean_line(labels=False) | {"valueAxis": [{"properties": {"fontSize": lit("8D"),
                                                                              "showAxisTitle": lit("false")}}]},
           title="Average speed (mph)", subtitle="Total miles / total trip hours, by pickup hour.")

    pd_ = Page("detail", "Monthly Table")
    pd_.frame("Month-by-Month Detail")
    pd_.filters([(column("DimPickupZone", "borough"), "Pickup borough", 170)])
    pd_.add("tableEx", X0, 72, W, 636, {"Values": [column("DimDate", "year_month", "Month"),
                                                   measure("Total Trips", "Trips"),
                                                   measure("Trips MoM %", "Trips MoM"),
                                                   measure("Trips YoY %", "Trips YoY"),
                                                   measure("Avg Fare per Trip", "Avg fare"),
                                                   measure("Avg Trip Distance (mi)", "Avg distance (mi)"),
                                                   measure("Median Trip Duration (min)", "Median duration (min)")]},
            objects={**grid(11, 5), "columnWidth": [
                {"properties": {"value": lit(f"{wd}D")}, "selector": {"metadata": ref}}
                for ref, wd in [("DimDate.year_month", 130), ("_Measures.Total Trips", 150),
                                ("_Measures.Trips MoM %", 130), ("_Measures.Trips YoY %", 130),
                                ("_Measures.Avg Fare per Trip", 140), ("_Measures.Avg Trip Distance (mi)", 150),
                                ("_Measures.Median Trip Duration (min)", 170)]]},
            title="Monthly comparison",
            subtitle="Eligible completed trips by pickup month. YoY across Dec 2025 partly reflects a recording "
                     "change (see Methodology).",
            sort=(column("DimDate", "year_month"), "Ascending"))

    p4 = Page("forecast", "Forecast Performance")
    p4.frame("Next-Day Pickup Forecasts")
    p4.filters([(column("DimPickupZone", "zone_label"), "Zone", 230)])
    p4.kpis(66, [("Model WAPE %", ""), ("Seasonal Naive WAPE %", ""), ("Previous Day WAPE %", ""),
                 ("WAPE Gain vs Seasonal Naive (pts)", ""), ("Model Bias %", "")])
    p4.add("lineChart", X0, 166, 500, 542, {"Category": [column("DimDate", "date")],
                                            "Y": [measure("Actual Pickups (test)"), measure("Model Forecast"),
                                                  measure("Seasonal Naive Forecast")]},
           objects=SMALL_AXIS, title="Actual vs forecast pickups",
           subtitle="Test period Jul-Sep 2026, scored once. Model chosen on the validation period only.")
    p4.add("tableEx", X0 + 512, 166, 540, 542, {"Values": [column("DimPickupZone", "zone_label", "Zone"),
                                                           measure("Actual Pickups (test)", "Actual"),
                                                           measure("Model WAPE %", "Model WAPE"),
                                                           measure("Seasonal Naive WAPE %", "Naive WAPE")]},
           objects=grid(9), title="Accuracy by zone", subtitle="WAPE = sum |error| / sum actual. Lower is better.",
           sort=(measure("Actual Pickups (test)"), "Descending"))

    p5 = Page("method", "Scenario and Methodology")
    p5.frame("Methodology, Scenario and Limitations")
    p5.text(X0, 66, W, 642, [
        ("Data source", True, 12),
        ("NYC Taxi & Limousine Commission (TLC) Trip Record Data, yellow taxi, pickup months 2025-04 to 2026-09 "
         "(18 monthly Parquet files), taxi-zone lookup and shapefile. Published monthly with a delay: not real-time.", False, 10, MUTED),
        ("Cleaning", True, 12),
        ("Every source row is kept with quality flags; analytics use eligible rows only (valid zones, 1 min-6 h "
         "duration, 0-100 mi distance, fare and total > $0, fare <= $1,000, pickup inside the file's month).", False, 10, MUTED),
        ("Model", True, 12),
        ("Aggregates built in DuckDB SQL and reconciled to the trip level (all checks passed). Averages are sum / trips, "
         "so they stay correct under any filter. Single-direction one-to-many relationships; pickup and drop-off are "
         "role-played zone dimensions. Zone-pair and monthly-KPI facts have monthly grain: filter them by month.", False, 10, MUTED),
        ("Forecasts", True, 12),
        ("Next-day pickups per zone for 204 zones averaging >= 10 pickups/day. Train Apr 2025-Mar 2026, validation "
         "Apr-Jun 2026 (model selection), test Jul-Sep 2026 (reported once).", False, 10, MUTED),
        ("Year-over-year caution", True, 12),
        ("Until Nov 2025, 3-8% of each month's records had payment type 0 (not recorded) and a zero or negative fare, "
         "so they are excluded; from Dec 2025 almost none do. Comparisons across that date partly reflect a recording "
         "change (e.g. Apr 2026 vs Apr 2025: +0.1% eligible trips, -3.5% source rows).", False, 10, MUTED),
        ("Allocation scenario", True, 12),
        ("The CityPulse web app offers a hypothetical split of a chosen fleet size across zones in proportion to "
         "forecast pickups. It does not model vehicle availability, travel time, driver behaviour or waiting times, "
         "and is not evidence of any operational improvement.", False, 10, MUTED),
        ("Limitations", True, 12),
        ("Completed trips are observed activity, not unmet demand, waiting time, driver availability or income. "
         "Yellow taxis are only part of NYC for-hire travel. Cash tips are not recorded. CityPulse is an independent "
         "portfolio project and is not affiliated with or endorsed by NYC TLC.", False, 10, MUTED),
    ], spaced=True, bg=CARD, shadow=True)
    return [p1, p2, p3, p4, pd_, p5]


def build_report() -> None:
    clean_generated(RP)
    write(RP / "definition.pbir", {"version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}})
    d = RP / "definition"
    write(d / "version.json", {"$schema": f"{SCHEMA}/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    theme_name = "CityPulse_theme.json"
    write(RP / "StaticResources" / "RegisteredResources" / theme_name,
          (PBI / "themes" / "citypulse_theme.json").read_text(encoding="utf-8"))
    write(d / "report.json", {
        "$schema": f"{SCHEMA}/report/1.3.0/schema.json",
        "themeCollection": {"customTheme": {"name": theme_name, "reportVersionAtImport": "5.61", "type": "RegisteredResources"}},
        "layoutOptimization": "None",
        "resourcePackages": [{"name": "RegisteredResources", "type": "RegisteredResources",
                              "items": [{"name": theme_name, "path": theme_name, "type": "CustomTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True},
    })
    ps = pages()
    write(d / "pages" / "pages.json", {"$schema": f"{SCHEMA}/pagesMetadata/1.1.0/schema.json",
                                       "pageOrder": [p.pid for p in ps], "activePageName": ps[0].pid})
    for p in ps:
        write(d / "pages" / p.pid / "page.json", {"$schema": f"{SCHEMA}/page/1.5.0/schema.json", "name": p.pid,
                                                  "displayName": p.title, "displayOption": "FitToPage",
                                                  "height": 720, "width": 1280,
                                                  "objects": {
                                                      "background": [{"properties": {"color": color(CANVAS),
                                                                                     "transparency": lit("0D")}}],
                                                      "outspace": [{"properties": {"color": color(CANVAS),
                                                                                   "transparency": lit("0D")}}]}})
        for v in p.visuals:
            write(d / "pages" / p.pid / "visuals" / v["name"] / "visual.json", v)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-folder", default=str(ART))
    ap.add_argument("--placeholder", action="store_true")
    a = ap.parse_args()
    folder = PLACEHOLDER if a.placeholder else str(Path(a.data_folder).resolve())
    build_semantic_model(folder)
    build_report()
    write(PBI / f"{NAME}.pbip", {"version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
                                 "settings": {"enableAutoRecovery": True}})
    gi = PBI / ".gitignore"
    write(gi, "**/.pbi/localSettings.json\n**/.pbi/cache.abf\n")
    print(f"Wrote {PBI / (NAME + '.pbip')}  (DataFolder = {folder})")
    print(f"Tables: {len(TABLES) + 1}, relationships: {len(RELATIONSHIPS)}, measures: {len(MEASURES)}, "
          f"pages: {len(pages())}")


if __name__ == "__main__":
    main()
