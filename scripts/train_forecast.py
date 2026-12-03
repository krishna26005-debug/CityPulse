"""Train and evaluate next-day zone pickup forecasts (never run by the app).

Usage: python scripts/train_forecast.py
"""
import _bootstrap  # noqa: F401
from citypulse.forecasting.train import run


def main() -> None:
    m = run()
    print(f"Selected on validation: {m['selected_model']}")
    for k, s in m["splits"].items():
        print(f"  {k:<10} {s['start']} .. {s['end']}  rows={s['rows']:,}")
    print("Test period (zone-day level):")
    for name, r in m["test_overall"].items():
        print(f"  {name:<26} MAE {r['mae']:8.2f}  RMSE {r['rmse']:8.2f}  WAPE {r['wape_pct']:6.2f}%  bias {r['bias_pct']:+.2f}%")


if __name__ == "__main__":
    main()
