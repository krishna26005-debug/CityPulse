"""Leakage-safe feature construction for next-day zone pickup forecasting.

Forecast target: number of eligible yellow-taxi pickups in zone z on calendar day D
(NYC local date). The forecast is issued at the end of day D-1, so every feature for
row (z, D) may only use pickups observed on days <= D-1, plus calendar facts about D
(weekday, month, public holiday) that are known in advance.
"""
from __future__ import annotations

import holidays
import numpy as np
import pandas as pd

LAGS = (1, 7, 14, 28)
ROLL_WINDOWS = (7, 28)
FEATURE_COLUMNS = (
    [f"lag_{k}" for k in LAGS]
    + [f"roll_mean_{w}" for w in ROLL_WINDOWS]
    + ["roll_std_7", "dow", "month", "is_holiday", "is_weekend", "zone_code"]
)


def complete_grid(daily: pd.DataFrame, zones: list[int], start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Every (zone, date) in range; days without observed pickups get 0 (a real zero count)."""
    idx = pd.MultiIndex.from_product(
        [zones, pd.date_range(start, end, freq="D")], names=["zone_id", "date"]
    )
    s = daily.set_index(["zone_id", "date"])["pickups"]
    s = s[s.index.isin(idx)]
    out = s.reindex(idx, fill_value=0).reset_index()
    out["pickups"] = out["pickups"].astype(float)
    return out


def add_features(grid: pd.DataFrame) -> pd.DataFrame:
    """Add lag/rolling/calendar features. Requires columns zone_id, date, pickups.

    All history-based features are computed on the series shifted by one day, so the
    value for day D never contains pickups from day D or later.
    """
    df = grid.sort_values(["zone_id", "date"]).reset_index(drop=True).copy()
    g = df.groupby("zone_id", sort=False)["pickups"]
    for k in LAGS:
        df[f"lag_{k}"] = g.shift(k)
    prev = g.shift(1)  # history available at prediction time
    pg = prev.groupby(df["zone_id"], sort=False)
    for w in ROLL_WINDOWS:
        df[f"roll_mean_{w}"] = pg.transform(lambda s, w=w: s.rolling(w, min_periods=w).mean())
    df["roll_std_7"] = pg.transform(lambda s: s.rolling(7, min_periods=7).std())
    years = range(df["date"].dt.year.min(), df["date"].dt.year.max() + 2)
    hol = holidays.country_holidays("US", years=years, categories=("public",))
    df["dow"] = df["date"].dt.dayofweek
    df["month"] = df["date"].dt.month
    df["is_weekend"] = (df["dow"] >= 5).astype(int)
    df["is_holiday"] = df["date"].dt.date.map(lambda d: d in hol).astype(int)
    df["zone_code"] = df["zone_id"].astype(int)
    return df


def baseline_predictions(df: pd.DataFrame) -> pd.DataFrame:
    """Simple benchmarks every model must be compared against."""
    return pd.DataFrame(
        {
            "naive_previous_day": df["lag_1"],
            "seasonal_naive_last_week": df["lag_7"],
            "moving_average_7d": df["roll_mean_7"],
        },
        index=df.index,
    )


def split_by_date(df: pd.DataFrame, train_end: str, validation_end: str, test_end: str) -> dict[str, pd.DataFrame]:
    d = df["date"]
    return {
        "train": df[d <= train_end],
        "validation": df[(d > train_end) & (d <= validation_end)],
        "test": df[(d > validation_end) & (d <= test_end)],
    }


def metrics(y: np.ndarray, p: np.ndarray) -> dict:
    y = np.asarray(y, float)
    p = np.asarray(p, float)
    err = p - y
    denom = np.abs(y).sum()
    return {
        "n": int(len(y)),
        "mae": float(np.mean(np.abs(err))) if len(y) else float("nan"),
        "rmse": float(np.sqrt(np.mean(err ** 2))) if len(y) else float("nan"),
        "wape_pct": float(100 * np.abs(err).sum() / denom) if denom > 0 else float("nan"),
        "bias_pct": float(100 * err.sum() / denom) if denom > 0 else float("nan"),
    }
