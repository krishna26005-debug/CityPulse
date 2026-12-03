"""Hypothetical vehicle allocation: totals, rounding, zero forecasts, constraints, invalid input."""
import numpy as np
import pandas as pd
import pytest

from citypulse.simulation.allocation import AllocationError, allocate, largest_remainder


def fc(values):
    return pd.Series(values, index=range(1, len(values) + 1), dtype=float)


@pytest.mark.parametrize("total", [0, 1, 7, 100, 999])
def test_totals_are_preserved(total):
    out, _ = allocate(fc([123.4, 55.5, 9.1, 0.7]), total)
    assert out["uniform_vehicles"].sum() == total and out["proportional_vehicles"].sum() == total


def test_proportional_follows_forecast():
    out, _ = allocate(fc([600, 300, 100]), 10)
    assert out.set_index("zone_id")["proportional_vehicles"].to_dict() == {1: 6, 2: 3, 3: 1}


def test_largest_remainder_rounding():
    # quotas 3.33, 3.33, 3.33 for total 10 -> one zone gets the extra; deterministic
    a = largest_remainder(np.array([1.0, 1.0, 1.0]), 10)
    assert sorted(a.tolist()) == [3, 3, 4] and a.sum() == 10
    b = largest_remainder(np.array([1.0, 1.0, 1.0]), 10)
    assert (a == b).all()


def test_minimum_per_zone():
    out, _ = allocate(fc([1000, 1, 1]), 20, min_per_zone=3)
    v = out.set_index("zone_id")["proportional_vehicles"]
    assert (v >= 3).all() and v.sum() == 20 and v[1] > v[2]


def test_infeasible_minimum_rejected():
    with pytest.raises(AllocationError, match="needs 9 vehicles"):
        allocate(fc([1, 2, 3]), 8, min_per_zone=3)


def test_all_zero_forecasts_fall_back_to_uniform():
    out, notes = allocate(fc([0, 0, 0]), 9)
    assert out["proportional_vehicles"].tolist() == [3, 3, 3] and "falls back" in notes[0]


def test_some_zero_forecasts_get_only_minimum():
    out, notes = allocate(fc([10, 0]), 5, min_per_zone=1)
    v = out.set_index("zone_id")["proportional_vehicles"]
    assert v[2] == 1 and v[1] == 4 and any("zero forecast" in n for n in notes)


@pytest.mark.parametrize("bad,kwargs", [
    (fc([1, -2]), {"total_vehicles": 5}),
    (fc([1, np.nan]), {"total_vehicles": 5}),
    (fc([1, 2]), {"total_vehicles": -1}),
    (fc([1, 2]), {"total_vehicles": 2.5}),
    (pd.Series(dtype=float), {"total_vehicles": 5}),
])
def test_invalid_inputs(bad, kwargs):
    with pytest.raises(AllocationError):
        allocate(bad, **kwargs)
