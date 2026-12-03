"""Taxi-zone reference data: lookup table and simplified official geometry.

Geometry comes from the official TLC `taxi_zones.zip` shapefile (NY State Plane, EPSG:2263).
It is reprojected to WGS84 and simplified so the web app stays light. Zones are areas:
the app never shows them as precise pickup points.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pandas as pd

from citypulse.utils.common import get_logger

log = get_logger(__name__)

UNKNOWN_ZONE_IDS = {264, 265}  # 264 = "Unknown", 265 = "Outside of NYC" in the TLC lookup


def load_zone_lookup(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df = df.rename(columns={"LocationID": "zone_id", "Borough": "borough", "Zone": "zone_name",
                            "service_zone": "service_zone"})
    df["zone_id"] = df["zone_id"].astype(int)
    for c in ("borough", "zone_name", "service_zone"):
        df[c] = df[c].fillna("Unknown").astype(str)
    df.loc[df["zone_id"] == 265, ["borough", "zone_name"]] = ["Outside NYC", "Outside of NYC"]
    df.loc[df["zone_id"] == 264, ["borough", "zone_name"]] = ["Unknown", "Unknown"]
    df["is_unknown_zone"] = df["zone_id"].isin(UNKNOWN_ZONE_IDS)
    df["zone_label"] = df["zone_name"] + " (" + df["borough"] + ")"
    return df[["zone_id", "zone_name", "borough", "service_zone", "zone_label", "is_unknown_zone"]]


def build_geojson(shapes_zip: Path, out_path: Path, tolerance_ft: float = 60.0) -> dict:
    """Convert the official shapefile to a simplified WGS84 GeoJSON keyed by zone_id."""
    import geopandas as gpd

    shapes_zip = Path(shapes_zip)
    extract_dir = shapes_zip.parent / "taxi_zones"
    with zipfile.ZipFile(shapes_zip) as zf:
        zf.extractall(extract_dir)
    shp = next(extract_dir.rglob("*.shp"))
    gdf = gpd.read_file(shp)
    gdf = gdf.rename(columns={"LocationID": "zone_id"})
    gdf["zone_id"] = gdf["zone_id"].astype(int)
    # A few zone IDs are split across several records in the shapefile: dissolve them.
    gdf = gdf[["zone_id", "geometry"]].dissolve(by="zone_id", as_index=False)
    gdf["geometry"] = gdf.geometry.simplify(tolerance_ft, preserve_topology=True)
    gdf = gdf.to_crs(epsg=4326)
    geo = json.loads(gdf.to_json(drop_id=True))
    for feat in geo["features"]:
        feat["id"] = int(feat["properties"]["zone_id"])
        # round coordinates to ~1 m to shrink the file
        feat["geometry"] = _round_coords(feat["geometry"], 5)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(geo, separators=(",", ":")), encoding="utf-8")
    log.info("Wrote %s zones to %s (%.0f KB)", len(geo["features"]), out_path, out_path.stat().st_size / 1024)
    return geo


def _round_coords(geom: dict, nd: int) -> dict:
    def rnd(x):
        if isinstance(x, (list, tuple)):
            return [rnd(v) for v in x]
        return round(x, nd)
    return {"type": geom["type"], "coordinates": rnd(geom["coordinates"])}
