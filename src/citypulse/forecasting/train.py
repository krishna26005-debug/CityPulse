"""Train, select and evaluate next-day zone pickup forecasts.

Protocol
--------
1. Chronological split: train (<= train_end), validation, test (from config).
2. Baselines: previous day, same day last week, 7-day moving average.
3. Candidates: HistGradientBoosting (Poisson loss) with a few settings, and a Ridge
   regression on log1p features. Preprocessing (scaler) is fitted on training rows only.
4. The candidate with the lowest validation WAPE is selected. The test period is NOT
   used for any choice.
5. The selected configuration is refit on train + validation and evaluated once on test.
6. A forward next-day forecast is produced for the day after the last observed date.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from citypulse.config import Paths, get_paths, load_config
from citypulse.forecasting.features import (
    FEATURE_COLUMNS,
    add_features,
    baseline_predictions,
    complete_grid,
    metrics,
    split_by_date,
)
from citypulse.utils.common import get_logger, utc_now_iso, write_json_atomic

log = get_logger(__name__)
SEED = 42


@dataclass
class Candidate:
    name: str
    kind: str
    params: dict

    def build(self):
        if self.kind == "hgb":
            return HistGradientBoostingRegressor(
                loss="poisson", random_state=SEED,
                categorical_features=[FEATURE_COLUMNS.index("zone_code")], **self.params)
        if self.kind == "ridge":
            return make_pipeline(StandardScaler(), Ridge(**self.params))
        raise ValueError(self.kind)

    # Ridge works on log1p(count) features and target; HGB uses raw counts with Poisson loss.
    def transform_x(self, X: pd.DataFrame) -> pd.DataFrame:
        if self.kind != "ridge":
            return X
        X = X.copy()
        for c in X.columns:
            if c.startswith(("lag_", "roll_")):
                X[c] = np.log1p(X[c])
        X = pd.get_dummies(X, columns=["dow"], prefix="dow", dtype=float)
        return X.drop(columns=["zone_code"])

    def fit(self, X, y):
        self.model = self.build()
        Xt = self.transform_x(X)
        self.columns_ = list(Xt.columns)
        self.model.fit(Xt, np.log1p(y) if self.kind == "ridge" else y)
        return self

    def predict(self, X):
        Xt = self.transform_x(X).reindex(columns=self.columns_, fill_value=0.0)
        p = self.model.predict(Xt)
        if self.kind == "ridge":
            p = np.expm1(p)
        return np.clip(p, 0, None)


CANDIDATES = [
    Candidate("hgb_poisson_small", "hgb", {"max_iter": 300, "learning_rate": 0.05, "max_leaf_nodes": 31,
                                            "min_samples_leaf": 40, "l2_regularization": 1.0}),
    Candidate("hgb_poisson_large", "hgb", {"max_iter": 600, "learning_rate": 0.05, "max_leaf_nodes": 63,
                                            "min_samples_leaf": 20, "l2_regularization": 1.0}),
    Candidate("ridge_log_lags", "ridge", {"alpha": 1.0}),
]


def volume_tier(avg: float) -> str:
    if avg >= 500:
        return "high (>=500/day)"
    if avg >= 100:
        return "medium (100-499/day)"
    return "low (10-99/day)"


def load_daily(paths: Paths) -> pd.DataFrame:
    df = pd.read_parquet(paths.artifacts_dir / "agg_daily_zone_trips.parquet",
                         columns=["pickup_date", "zone_id", "pickups"])
    df = df.rename(columns={"pickup_date": "date"})
    df["date"] = pd.to_datetime(df["date"])
    return df


def run(paths: Paths | None = None) -> dict:
    paths = paths or get_paths()
    fc = load_config()["forecast"]
    out_dir = paths.artifacts_dir / "forecast"
    out_dir.mkdir(parents=True, exist_ok=True)

    daily = load_daily(paths)
    start, end = daily["date"].min(), daily["date"].max()
    train_mask = daily["date"] <= fc["train_end"]
    n_train_days = daily.loc[train_mask, "date"].nunique()
    zone_avg = daily[train_mask].groupby("zone_id")["pickups"].sum() / n_train_days
    zone_avg = zone_avg[~zone_avg.index.isin([264, 265])]
    zones = sorted(zone_avg[zone_avg >= fc["min_avg_daily_pickups"]].index.astype(int))
    excluded = sorted(set(zone_avg.index.astype(int)) - set(zones))
    log.info("Forecast zones: %d (excluded low-volume: %d)", len(zones), len(excluded))

    grid = complete_grid(daily, zones, start, end)
    feats = add_features(grid)
    feats = feats.dropna(subset=FEATURE_COLUMNS).reset_index(drop=True)  # warm-up days dropped
    splits = split_by_date(feats, fc["train_end"], fc["validation_end"], fc["test_end"])
    tr, va, te = splits["train"], splits["validation"], splits["test"]

    # --- model selection on validation only ---
    selection = []
    for cand in CANDIDATES:
        cand.fit(tr[FEATURE_COLUMNS], tr["pickups"].to_numpy())
        m = metrics(va["pickups"], cand.predict(va[FEATURE_COLUMNS]))
        selection.append({"candidate": cand.name, **m})
        log.info("validation %-20s WAPE %.2f%%  MAE %.2f", cand.name, m["wape_pct"], m["mae"])
    for name, col in baseline_predictions(va).items():
        selection.append({"candidate": f"baseline:{name}", **metrics(va["pickups"], col)})
    model_rows = [r for r in selection if not r["candidate"].startswith("baseline:")]
    best_name = min(model_rows, key=lambda r: r["wape_pct"])["candidate"]
    best = next(c for c in CANDIDATES if c.name == best_name)
    log.info("Selected on validation: %s", best_name)

    # --- refit on train+validation, evaluate once on test ---
    trva = pd.concat([tr, va])
    final = Candidate(best.name, best.kind, best.params).fit(trva[FEATURE_COLUMNS], trva["pickups"].to_numpy())
    test = te[["zone_id", "date", "pickups"]].copy()
    test["model_forecast"] = final.predict(te[FEATURE_COLUMNS])
    test = test.join(baseline_predictions(te))
    test["zone_avg_train"] = test["zone_id"].map(zone_avg)
    test["volume_tier"] = test["zone_avg_train"].map(volume_tier)

    methods = ["model_forecast", "naive_previous_day", "seasonal_naive_last_week", "moving_average_7d"]
    test_overall = {m: metrics(test["pickups"], test[m]) for m in methods}
    by_tier = {
        tier: {m: metrics(g["pickups"], g[m]) for m in methods}
        for tier, g in test.groupby("volume_tier")
    }
    # citywide (sum over modeled zones) daily totals
    city = test.groupby("date")[["pickups"] + methods].sum()
    city_metrics = {m: metrics(city["pickups"], city[m]) for m in methods}
    by_dow = {
        int(d): {m: metrics(g["pickups"], g[m])["wape_pct"] for m in methods}
        for d, g in test.groupby(test["date"].dt.dayofweek)
    }
    per_zone = (
        test.assign(abs_err=(test["model_forecast"] - test["pickups"]).abs(),
                    abs_err_s7=(test["seasonal_naive_last_week"] - test["pickups"]).abs())
        .groupby("zone_id")
        .agg(actual=("pickups", "sum"), abs_err=("abs_err", "sum"), abs_err_s7=("abs_err_s7", "sum"),
             avg_daily=("pickups", "mean"))
    )
    per_zone["wape_model_pct"] = 100 * per_zone["abs_err"] / per_zone["actual"]
    per_zone["wape_seasonal_naive_pct"] = 100 * per_zone["abs_err_s7"] / per_zone["actual"]
    per_zone = per_zone.reset_index()

    # --- forward next-day forecast (day after the last observed date) ---
    next_day = end + pd.Timedelta(days=1)
    ext = pd.concat([grid, pd.DataFrame({"zone_id": zones, "date": next_day, "pickups": np.nan})])
    ext_feats = add_features(ext)
    fwd = ext_feats[ext_feats["date"] == next_day].copy()
    fwd["model_forecast"] = final.predict(fwd[FEATURE_COLUMNS])
    fwd = fwd[["zone_id", "date", "model_forecast"]].join(baseline_predictions(ext_feats.loc[fwd.index]))

    # --- save artifacts ---
    test.to_parquet(out_dir / "forecast_test.parquet", index=False)
    fwd.to_parquet(out_dir / "forecast_next_day.parquet", index=False)
    per_zone.to_parquet(out_dir / "forecast_zone_errors.parquet", index=False)
    joblib.dump(final, out_dir / "model.joblib")
    meta = {
        "created_at": utc_now_iso(),
        "target": "eligible yellow-taxi pickups per taxi zone per NYC-local calendar day",
        "horizon": "next day (issued at end of previous day)",
        "data_period": [start.date().isoformat(), end.date().isoformat()],
        "splits": {
            name: {"start": s["date"].min().date().isoformat(), "end": s["date"].max().date().isoformat(),
                   "rows": int(len(s)), "days": int(s["date"].nunique())}
            for name, s in splits.items()
        },
        "zones_modeled": len(zones),
        "zones_excluded_low_volume": excluded,
        "min_avg_daily_pickups": fc["min_avg_daily_pickups"],
        "features": FEATURE_COLUMNS,
        "candidates": [{"name": c.name, "kind": c.kind, "params": c.params} for c in CANDIDATES],
        "selected_model": best_name,
        "selection_metric": "validation WAPE (lower is better)",
        "validation_results": selection,
        "test_overall": test_overall,
        "test_by_volume_tier": by_tier,
        "test_citywide_daily_total": city_metrics,
        "test_wape_by_weekday": by_dow,
        "next_day_forecast_date": next_day.date().isoformat(),
        "random_seed": SEED,
    }
    write_json_atomic(out_dir / "forecast_metrics.json", json.loads(json.dumps(meta, default=float)))
    return meta
