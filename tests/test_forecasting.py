"""Forecasting: lag correctness, leakage prevention, splits, baselines, metrics, artifacts."""
import numpy as np
import pandas as pd
import pytest

from citypulse.forecasting.features import (
    FEATURE_COLUMNS,
    add_features,
    baseline_predictions,
    complete_grid,
    metrics,
    split_by_date,
)
from conftest import ROOT


def toy(days=60, zones=(1, 2)):
    dates = pd.date_range("2026-01-01", periods=days, freq="D")
    rows = [{"zone_id": z, "date": d, "pickups": float(100 * z + i)} for z in zones for i, d in enumerate(dates)]
    return pd.DataFrame(rows)


def test_lag_and_rolling_values():
    f = add_features(toy()).set_index(["zone_id", "date"])
    r = f.loc[(1, pd.Timestamp("2026-01-31"))]  # day index 30 -> pickups 130
    assert r["pickups"] == 130
    assert r["lag_1"] == 129 and r["lag_7"] == 123 and r["lag_14"] == 116 and r["lag_28"] == 102
    assert r["roll_mean_7"] == pytest.approx(np.mean(range(123, 130)))  # days D-7..D-1, excludes D
    assert r["roll_mean_28"] == pytest.approx(np.mean(range(102, 130)))


def test_zones_do_not_leak_into_each_other():
    f = add_features(toy()).set_index(["zone_id", "date"])
    first_z2 = f.loc[(2, pd.Timestamp("2026-01-01"))]
    assert np.isnan(first_z2["lag_1"])  # not zone 1's last value


def test_no_future_leakage():
    base = toy()
    target = pd.Timestamp("2026-02-10")
    perturbed = base.copy()
    perturbed.loc[perturbed["date"] >= target, "pickups"] = 10_000.0  # change day D and later
    a = add_features(base).set_index(["zone_id", "date"]).loc[(1, target), FEATURE_COLUMNS]
    b = add_features(perturbed).set_index(["zone_id", "date"]).loc[(1, target), FEATURE_COLUMNS]
    pd.testing.assert_series_equal(a, b)


def test_calendar_features_and_holiday():
    f = add_features(toy(days=40)).set_index(["zone_id", "date"])
    jan1 = f.loc[(1, pd.Timestamp("2026-01-01"))]
    assert jan1["is_holiday"] == 1 and jan1["dow"] == 3  # Thursday
    assert f.loc[(1, pd.Timestamp("2026-01-03")), "is_weekend"] == 1


def test_complete_grid_fills_zero_days():
    daily = pd.DataFrame({"zone_id": [1, 1], "date": pd.to_datetime(["2026-01-01", "2026-01-03"]), "pickups": [5, 7]})
    g = complete_grid(daily, [1, 2], pd.Timestamp("2026-01-01"), pd.Timestamp("2026-01-03"))
    assert len(g) == 6
    assert g[(g.zone_id == 1) & (g.date == "2026-01-02")]["pickups"].item() == 0
    assert g[g.zone_id == 2]["pickups"].sum() == 0


def test_chronological_splits_are_disjoint_and_ordered():
    f = add_features(toy(days=120))
    s = split_by_date(f, "2026-02-28", "2026-03-31", "2026-04-30")
    assert s["train"]["date"].max() < s["validation"]["date"].min()
    assert s["validation"]["date"].max() < s["test"]["date"].min()
    assert len(s["train"]) + len(s["validation"]) + len(s["test"]) == len(f)


def test_baselines_equal_their_definitions():
    f = add_features(toy())
    b = baseline_predictions(f)
    assert (b["naive_previous_day"].dropna() == f["lag_1"].dropna()).all()
    assert (b["seasonal_naive_last_week"].dropna() == f["lag_7"].dropna()).all()
    assert (b["moving_average_7d"].dropna() == f["roll_mean_7"].dropna()).all()


def test_metrics_known_values():
    m = metrics(np.array([10, 20, 30]), np.array([12, 18, 30]))
    assert m["mae"] == pytest.approx(4 / 3) and m["rmse"] == pytest.approx(np.sqrt(8 / 3))
    assert m["wape_pct"] == pytest.approx(100 * 4 / 60) and m["bias_pct"] == pytest.approx(0.0)


def test_metrics_zero_and_empty_inputs():
    m = metrics(np.array([0, 0]), np.array([1, 2]))
    assert np.isnan(m["wape_pct"]) and m["mae"] == 1.5
    e = metrics(np.array([]), np.array([]))
    assert e["n"] == 0 and np.isnan(e["mae"])


ART = ROOT / "artifacts" / "forecast"


@pytest.mark.skipif(not (ART / "model.joblib").exists(), reason="forecast artifacts not built")
def test_saved_artifacts_load_and_respect_split():
    import joblib

    from citypulse.utils.common import read_json

    meta = read_json(ART / "forecast_metrics.json")
    test = pd.read_parquet(ART / "forecast_test.parquet")
    assert pd.to_datetime(test["date"]).min() > pd.Timestamp(meta["splits"]["validation"]["end"])
    assert meta["selection_metric"].startswith("validation")
    assert len(test) == meta["test_overall"]["model_forecast"]["n"]
    assert (test["model_forecast"] >= 0).all()
    model = joblib.load(ART / "model.joblib")
    X = add_features(toy()).dropna(subset=FEATURE_COLUMNS)[FEATURE_COLUMNS]
    pred = model.predict(X)
    assert pred.shape == (len(X),) and np.isfinite(pred).all()
    nd = pd.read_parquet(ART / "forecast_next_day.parquet")
    assert len(nd) == meta["zones_modeled"] and nd["date"].nunique() == 1
