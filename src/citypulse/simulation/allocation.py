"""Hypothetical vehicle allocation across zones.

This is a planning *illustration*: it splits a user-chosen number of vehicles across
selected zones either uniformly or in proportion to forecast pickups. It does not model
vehicle availability, travel time between zones, trip duration, driver behaviour, or
passenger waiting time, and its output is not evidence of any operational improvement.

Rounding uses the largest-remainder (Hamilton) method so allocations are whole vehicles
and always sum exactly to the requested total.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


class AllocationError(ValueError):
    """Raised for inputs that cannot produce a valid allocation."""


def largest_remainder(weights: np.ndarray, total: int, tie_break: np.ndarray | None = None) -> np.ndarray:
    """Split integer `total` proportionally to non-negative `weights` (sum preserved exactly)."""
    weights = np.asarray(weights, dtype=float)
    if total == 0 or len(weights) == 0:
        return np.zeros(len(weights), dtype=int)
    s = weights.sum()
    if s <= 0:
        raise AllocationError("weights sum to zero")
    quotas = total * weights / s
    base = np.floor(quotas).astype(int)
    leftover = total - int(base.sum())
    remainders = quotas - base
    tb = np.zeros(len(weights)) if tie_break is None else np.asarray(tie_break, float)
    # sort by remainder desc, then tie-break desc, then index asc -> deterministic
    order = np.lexsort((np.arange(len(weights)), -tb, -remainders))
    base[order[:leftover]] += 1
    return base


def allocate(
    forecasts: pd.Series,
    total_vehicles: int,
    min_per_zone: int = 0,
) -> tuple[pd.DataFrame, list[str]]:
    """Return a per-zone table with uniform and forecast-proportional allocations.

    Parameters
    ----------
    forecasts : Series indexed by zone id with non-negative forecast pickups.
    total_vehicles : hypothetical fleet size to distribute (integer >= 0).
    min_per_zone : vehicles every selected zone receives before proportional sharing.

    Returns (table, notes). Notes explain any fallback that was applied.
    """
    notes: list[str] = []
    if forecasts is None or len(forecasts) == 0:
        raise AllocationError("Select at least one zone.")
    if isinstance(total_vehicles, bool) or not float(total_vehicles).is_integer():
        raise AllocationError("Total vehicles must be a whole number.")
    total_vehicles = int(total_vehicles)
    min_per_zone = int(min_per_zone)
    if total_vehicles < 0 or min_per_zone < 0:
        raise AllocationError("Vehicle counts cannot be negative.")
    f = pd.to_numeric(forecasts, errors="coerce").astype(float)
    if f.isna().any() or np.isinf(f).any():
        raise AllocationError("Forecasts contain missing or non-numeric values.")
    if (f < 0).any():
        raise AllocationError("Forecasts cannot be negative.")
    n = len(f)
    reserved = min_per_zone * n
    if reserved > total_vehicles:
        raise AllocationError(
            f"Minimum of {min_per_zone} per zone needs {reserved} vehicles for {n} zones, "
            f"but only {total_vehicles} are available."
        )
    remaining = total_vehicles - reserved
    ids = f.index.to_numpy()
    tie = f.to_numpy()

    uniform = min_per_zone + largest_remainder(np.ones(n), remaining, tie_break=tie)
    if f.sum() > 0:
        proportional = min_per_zone + largest_remainder(f.to_numpy(), remaining, tie_break=tie)
    else:
        proportional = uniform.copy()
        notes.append("All selected zones have a zero forecast, so the proportional plan falls back to uniform.")

    out = pd.DataFrame(
        {
            "zone_id": ids,
            "forecast_pickups": f.to_numpy(),
            "forecast_share_pct": 100 * f.to_numpy() / f.sum() if f.sum() > 0 else 0.0,
            "uniform_vehicles": uniform,
            "proportional_vehicles": proportional,
        }
    )
    out["difference"] = out["proportional_vehicles"] - out["uniform_vehicles"]
    with np.errstate(divide="ignore", invalid="ignore"):
        out["forecast_pickups_per_vehicle_uniform"] = np.where(
            out["uniform_vehicles"] > 0, out["forecast_pickups"] / out["uniform_vehicles"], math.nan)
        out["forecast_pickups_per_vehicle_proportional"] = np.where(
            out["proportional_vehicles"] > 0, out["forecast_pickups"] / out["proportional_vehicles"], math.nan)
    assert int(out["uniform_vehicles"].sum()) == total_vehicles
    assert int(out["proportional_vehicles"].sum()) == total_vehicles
    zero_fc = int((f == 0).sum())
    if zero_fc and f.sum() > 0:
        notes.append(f"{zero_fc} selected zone(s) have a zero forecast and receive only the minimum allocation.")
    return out.sort_values("forecast_pickups", ascending=False).reset_index(drop=True), notes
