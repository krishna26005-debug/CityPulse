# Forecast Evaluation

Source of every number: `artifacts/forecast/forecast_metrics.json` (written by
`python scripts/train_forecast.py`, run on 2026-12-03, random seed 42).

## Task

| Item | Definition |
|---|---|
| Target | Eligible yellow-taxi pickups per taxi zone per NYC-local calendar day |
| Horizon | Next day; forecast issued at the end of the previous day |
| Geography | 204 zones whose average was >= 10 pickups/day in the training period |
| Excluded | 57 low-volume zones (plus 264 Unknown / 265 Outside NYC) |
| Unit | Trips (pickups) |

## Chronological split (no shuffling)

| Split | Dates | Zone-days | Use |
|---|---|---:|---|
| Train | 2025-04-29 to 2026-03-31 | 68,748 | fitting (first 28 days dropped: lag warm-up) |
| Validation | 2026-04-01 to 2026-06-30 | 18,564 | choosing the model |
| Test | 2026-07-01 to 2026-09-30 | 18,768 | reported once, after selection |

## Features (all available at prediction time)

Lags of 1, 7, 14 and 28 days; 7- and 28-day rolling means and 7-day rolling std computed on the
series shifted by one day; weekday, month, weekend flag, US public holiday flag (known in
advance); zone id as a categorical feature. Unit tests prove that changing pickups on day D or
later does not change the features for day D.

## Model selection (validation period)

| Candidate | WAPE % | MAE |
|---|---:|---:|
| HistGradientBoosting, Poisson loss, 600 iter / 63 leaves (**selected**) | **8.46** | 50.87 |
| HistGradientBoosting, Poisson loss, 300 iter / 31 leaves | 8.47 | 50.98 |
| Ridge regression on log features | 10.16 | 61.09 |
| Baseline: same day last week | 12.36 | 74.35 |
| Baseline: 7-day moving average | 17.95 | 107.99 |
| Baseline: previous day | 18.41 | 110.78 |

The two boosting settings are practically tied on validation (8.46 vs 8.47). The selected
configuration was refit on train + validation and scored once on the test period.

## Test-period results (zone-day level, 18,768 zone-days)

| Method | MAE (trips) | RMSE (trips) | WAPE % | Bias % |
|---|---:|---:|---:|---:|
| **Model** | **45.79** | **119.87** | **8.49** | -0.23 |
| Same day last week | 73.30 | 208.29 | 13.59 | -0.96 |
| Previous day | 95.91 | 258.26 | 17.78 | -0.24 |
| 7-day moving average | 99.42 | 260.47 | 18.43 | -0.58 |

The model's WAPE is 5.10 percentage points lower than the best baseline (a 38% relative
reduction in absolute error).

### By zone volume (test WAPE %)

| Tier (training avg) | Zone-days | Model | Same day last week | Previous day | 7-day avg |
|---|---:|---:|---:|---:|---:|
| High (>= 500/day) | 4,416 | 7.62 | 12.59 | 16.33 | 16.97 |
| Medium (100-499/day) | 3,680 | 13.17 | 17.74 | 28.80 | 30.24 |
| Low (10-99/day) | 10,672 | 28.86 | 41.19 | 41.04 | 39.32 |

Error grows sharply as volume falls. For low-volume zones even the model's error is about 29% of
actual pickups; percentage metrics such as MAPE would be unstable there (division by small or zero
counts), which is why WAPE is used.

### Citywide daily total (sum over the 204 modeled zones)

| Method | WAPE % |
|---|---:|
| Model | 4.72 |
| 7-day moving average | 8.91 |
| Previous day | 9.06 |
| Same day last week | 9.91 |

### By weekday (model test WAPE %)

Mon 8.26, Tue 7.73, Wed 7.11, Thu 8.80, Fri 8.78, Sat 10.08, Sun 8.60. Saturdays are hardest.

## Forward forecast

A next-day forecast for 2026-10-01 is saved in `artifacts/forecast/forecast_next_day.parquet`.
The October 2026 TLC file was not published at run time, so it **cannot yet be verified**.

## Limitations

- Completed pickups are observed activity, not demand: they are capped by taxi supply and do not
  include people who could not get a taxi.
- The model is evaluated on one three-month test window (summer 2026); performance in other
  seasons, holidays or unusual events may differ.
- The recording change around December 2025 (see `DATA_QUALITY_REPORT.md`) sits inside the
  training window and may slightly bias lag features for zones with many payment_type 0 trips.
- Only next-day forecasts are evaluated; multi-day horizons are not.
- No prediction intervals are produced.
