"""Check temporal aggregation and comparisons with explicit denominators."""

import csv
from datetime import date

import numpy as np
import pytest

from nltgrits.consistency import (
    aggregate,
    combine_months,
    comparison,
    export_consistency,
)
from nltgrits.multiyear import valid_composite


def test_valid_composite_and_month_weights():
    v = np.array([0, 9, -999.9, 8, 7, 5, np.inf])
    q = np.array([0, 1, 0, 2, 0, 0, 0])
    num = np.array([5, 1, 1, 1, 65535, 0, 4], dtype="u2")
    good = valid_composite(v, q, num)
    assert good[0] == 0 and np.isnan(good[1:]).all()
    with pytest.raises(ValueError):
        valid_composite(v, q, num[:-1])
    x = np.zeros((12, 1, 3))
    n = np.ones_like(x)
    x[-1] = 12
    n[-1] = 11
    n[2, 0, 1] = 0
    x[3, 0, 2] = np.nan
    a, b = combine_months(x, n)
    np.testing.assert_equal(a, [[1, np.nan, np.nan]])
    np.testing.assert_equal(b, [[6, np.nan, np.nan]])
    with pytest.raises(ValueError):
        combine_months(x[:11], n[:11])


def test_pair_metrics():
    x = np.array([1, 4, 0, np.nan, 8])
    y = np.array([3, 3, 5, 6, 9])
    r = comparison(x, y, np.array([1, 1, 0, 1, 0], dtype=bool))
    assert r["n"] == 2 and r["pearson"] is None
    assert (
        r["bias"] == -0.5
        and r["mae"] == 1.5
        and r["rmse"] == pytest.approx(np.sqrt(2.5))
    )
    r = comparison(x, y, np.zeros(5, bool))
    assert r["n"] == 0 and r["bias"] is None and r["rmse"] is None


def sample():
    days = [date(2024, m, d) for m in range(1, 13) for d in (1, 2, 3, 4, 5, 16)]
    v = np.ones((len(days), 2, 3))
    v[-1] = 73
    return days, v


def test_november_only_first_half_loses_annual():
    days, v = sample()
    valid = np.ones_like(v, bool)
    valid[-7, 0, 1] = False
    mean, med = aggregate(v, valid, days)
    assert mean[12, 0, 0] == 2 and med[12, 0, 0] == 1
    assert np.isnan(mean[10, 0, 1]) and np.isnan(med[12, 0, 1])
    assert mean[11, 0, 1] == 13
    with pytest.raises(ValueError, match="strictly"):
        aggregate(days=days[::-1], values=v, good=valid)


def test_export_common_masks(tmp_path):
    pytest.importorskip("matplotlib")
    days, v = sample()
    hq = np.ones_like(v, bool)
    sf = hq.copy()
    sf[-7, 0, 1] = False
    months = np.ones((12, 2, 3))
    months[0, 1, 2] = np.nan
    codes = np.arange(6).reshape(2, 3)
    summary = export_consistency(
        tmp_path,
        days,
        v,
        hq,
        sf,
        months,
        np.ones_like(months),
        months[1],
        codes,
        (-74.3, -73.65, 40.45, 40.95),
    )
    assert summary["rows"] == 324
    with (tmp_path / "agreement.csv").open() as f:
        rows = [r for r in csv.DictReader(f) if r["region"] == "NYC"]
    assert len(rows) == 54
    assert [int(r["n"]) for r in rows if r["period"] == "2024"] == [4] * 6
    assert float(rows[-6]["bias"]) == 1
    assert float(rows[-5]["bias"]) == 0
    assert (tmp_path / "consistency.png").is_file()
