"""Synthetic five-year seasonal signals, ties, gaps and independent rank checks."""

import csv
import json
from datetime import date
from itertools import combinations, permutations

import numpy as np
import pytest

from nltgrits.trends import _spatial, _split, _trend, export_trends

MONTHS = [date(y, m, 1) for y in range(2020, 2025) for m in range(1, 13)]
CODES = np.arange(6, dtype=np.uint8).reshape((2, 3))
X = -74 + np.arange(3) / 240
Y = 40.75 - np.arange(2) / 240


def test_annual_blocks_exact_sen_and_ties():
    values = np.arange(12) * 25 + np.arange(5)[:, None] * 3.0
    values[:, 1] = np.nan
    s = _trend(values)
    assert s["score"] == 110 and s["seasons"] == 11 and s["pairs"] == 110
    assert (
        s["sen"]
        == s["lower95"]
        == s["upper95"]
        == s["omit_2020"]
        == s["omit_2022"]
        == 3
    )
    assert s["p_year_blocks"] == 2 / 120
    zero = _trend(np.zeros((5, 1)))
    assert zero["sen"] == 0 and zero["p_year_blocks"] == 1
    empty = _trend(np.full((5, 12), np.nan))
    assert empty["sen"] is None and empty["score"] is None and not empty["seasons"]
    assert _split(values, 3)["split_after"] is None


def test_direct_reordering_of_years():
    v = np.array([[7, 9], [7, 3], [5, 3], [11, 2], [13, 1]])
    ix = list(combinations(range(5), 2))
    seq = [(v[j] - v[i]) / (j - i) for i, j in ix]
    slope = _trend(v)
    assert slope["sen"] == np.median(seq)

    def rank(a):
        return sum(int(np.sign(a[j, k] - a[i, k])) for i, j in ix for k in (0, 1))

    actual = rank(v)
    assert actual == slope["score"]
    p = (
        sum(
            abs(rank(v[list(order)])) >= abs(actual) for order in permutations(range(5))
        )
        / 120
    )
    assert p == slope["p_year_blocks"]
    assert slope["lower95"] <= slope["sen"] <= slope["upper95"]


def test_incompatible_rates_can_exclude_every_common_slope():
    values = np.arange(5)[:, None] * np.array([1] * 9 + [2] * 3)
    result = _trend(values)
    assert result["sen"] == 1
    assert result["lower95"] is result["upper95"] is None


def test_split_after_detrending():
    v = np.arange(12) + np.arange(5)[:, None] * 2.0
    assert _split(v, 2)["split_after"] is None
    v[2:] += 5
    s = _split(v, 2)
    assert (
        s["split_after"] == "2021-12"
        and s["residual_shift"] == 5
        and s["tied_splits"] == 1
    )


def test_seasonal_coverage_and_elapsed_time():
    a = np.zeros((5, 12, 2, 3))
    a[:, :, 0, 1] = 50 - 2 * np.arange(5)[:, None]
    a[1, 4, 0, 1:] = np.nan
    a[3, 4, 0, 2] = np.nan
    a[1:4, 0, 1, 1] = np.nan
    b = np.zeros((5, 2, 3))
    b[2, 1, 2] = np.nan
    grids = _spatial(a, b, CODES)
    np.testing.assert_array_equal(grids["min_years"], [[0, 4, 3], [5, 2, 5]])
    np.testing.assert_array_equal(
        grids["sen_a3"], [[np.nan, -2.0, 0.0], [0.0, np.nan, 0.0]]
    )
    np.testing.assert_array_equal(
        grids["matched"], [[False, True, False], [True, False, False]]
    )
    assert grids["pairs"][0, 1] == 116
    assert grids["pairs"][0, 2] == 113
    assert np.isnan(grids["sen_a4"][1, 2])


def test_cannot_shift_calendar_or_use_fills(tmp_path):
    a = np.zeros((60, 2, 3))
    with pytest.raises(ValueError, match="month"):
        export_trends(tmp_path, MONTHS[::-1], a, MONTHS[::12], a[::12], CODES, X, Y)
    with pytest.raises(ValueError, match="grid"):
        export_trends(tmp_path, MONTHS, a, MONTHS[::12], a[::12], CODES, X, Y[::-1])
    a[1, 0, 0] = -999.9
    with pytest.raises(ValueError, match="nonnegative"):
        export_trends(tmp_path, MONTHS, a, MONTHS[::12], a[::12], CODES, X, Y)


def test_export_seasons_and_stl(tmp_path):
    pytest.importorskip("matplotlib")
    pytest.importorskip("statsmodels")

    def table(name):
        with (tmp_path / f"{name}.csv").open(encoding="utf8") as stream:
            return list(csv.DictReader(stream))

    # Mask one March in Manhattan and the high-valued outlier in one April.
    a = np.arange(60)[:, None, None].astype(float) + np.array([[0, 1, 2], [3, 4, 50]])
    b = 100 - np.arange(5)[:, None, None] + np.zeros((5, 2, 3))
    a[2, 0, 1] = np.nan
    a[15, 1, 2] = np.nan
    result = export_trends(tmp_path, MONTHS, a, MONTHS[::12], b, CODES, X, Y)
    assert result["rows"] == dict(
        monthly=360, annual=30, estimates=18, splits=6, sensitivity=18
    )
    assert json.loads((tmp_path / "summary.json").read_bytes()) == result
    monthly = table("monthly")
    assert monthly[2]["calendar_pixels"] == "4" and monthly[2]["fixed_pixels"] == "3"
    assert monthly[0]["yoy_paired"] == ""
    assert float(monthly[14]["calendar_median"]) == 17.5
    assert float(monthly[12]["calendar_yoy_paired"]) == 12
    for r in monthly[:60]:
        assert float(r["calendar_median"]) == pytest.approx(
            sum(float(r[k]) for k in ("stl_seasonal", "stl_trend", "stl_residual"))
        )
    assert all(not r["stl_trend"] for r in monthly[60:120])
    assert not monthly[74]["calendar_median"]
    assert float(table("annual")[1]["yoy_paired"]) == -1
    assert table("annual")[1]["matched_pixels"] == "3"
    assert float(table("estimates")[0]["sen"]) == 12.0
    assert float(table("estimates")[2]["sen"]) == -1.0
    assert [r["matched_pixels"] for r in table("sensitivity")[:3]] == ["5", "5", "3"]
    assert (tmp_path / "series.png").is_file() and (tmp_path / "slopes.png").is_file()
    with np.load(tmp_path / "slopes.npz") as g:
        np.testing.assert_array_equal(g["codes"], CODES)
        assert np.isnan(g["sen_a3"][0, 0])
    with pytest.raises(FileExistsError):
        export_trends(tmp_path, MONTHS, a, MONTHS[::12], b, CODES, X, Y)
