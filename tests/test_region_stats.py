"""Synthetic checks of quality, calendar, paired and fixed spatial support."""

import json
from datetime import date

import numpy as np
import pytest

from nltgrits.annual_stats import summarize
from nltgrits.region_stats import summarize_regions


def test_overlapping_masks_leap_coverage_and_missing_values():
    days = [date(2024, 2, d) for d in (1, 3, 6, 9, 15, 16, 29)]
    rad = np.array(
        [
            [0, 10, 40],
            [2, 10, 40],
            [4, 10, 40],
            [6, 10, 40],
            [8, 10, 40],
            [10, 10, -1],
            [np.nan, -1, -1],
        ],
        dtype="f4",
    )[:, None, :]
    masks = {"all": np.ones((1, 3), bool), "point": np.array([[True, False, False]])}
    result = summarize_regions(days, rad, rad >= 0, rad >= 0, masks)
    daily = result["daily"]
    assert len(daily) == 366 * 2 * 2
    assert not daily[0]["source"] and daily[0]["fraction"] is None
    assert daily[31]["source"] and daily[31]["median"] == 10
    assert daily[31]["q25"] == 5 and daily[31]["q75"] == 25
    assert daily[59]["source"] and daily[59]["date"] == "2024-02-29"
    assert daily[59]["fraction"] == 0 and daily[59]["median"] is None
    assert daily[732 + 31]["region"] == "point" and daily[732 + 31]["median"] == 0
    jan, feb = result["monthly"][:2]
    assert jan["source_days"] == 0 and jan["fraction_source"] is None
    assert jan["fraction_calendar"] == 0 and jan["median"] is None
    assert feb["calendar_days"] == 29 and feb["source_days"] == 7
    assert feb["valid_pixel_days"] == 17
    assert (
        feb["fraction_calendar"] == 17 / (29 * 3) and feb["fraction_source"] == 17 / 21
    )
    assert feb["valid"] == 2 and feb["fraction"] == 2 / 3
    assert feb["median"] == 7.5 and feb["q25"] == 6.25 and feb["q75"] == 8.75
    point = result["monthly"][25]
    assert point["daily_q25"] == 2.5 and point["daily_q75"] == 7.5
    assert point["median"] == 5 and point["fixed_median"] is None
    assert result["maps"].shape == result["counts"].shape == (2, 12, 1, 3)
    np.testing.assert_array_equal(result["counts"][0, 1], [[6, 6, 5]])
    np.testing.assert_array_equal(result["maps"][1, 1], [[5, 10, np.nan]])
    for table in ("daily", "monthly", "pairs"):
        json.dumps(result[table], allow_nan=False)


def test_matched_and_fixed_support_retain_rule_specific_values():
    days = [date(2023, m, d) for m in range(1, 13) for d in (1, 2, 3, 4, 5, 16, 17, 18)]
    rad = np.zeros((len(days), 1, 4), dtype="f4")
    rad[8:16, 0] = [10, 20, 30, 40]
    rad[8:11, 0, 0] = 0
    hq = np.ones_like(rad, dtype=bool)
    hq[-8:, 0, 3] = False  # Fourth cell fails annual coverage in both modes.
    clean = hq.copy()
    clean[11:14, 0, 0] = False  # First cell has a different snow-free median.
    clean[-8:, 0, 1] = False  # Second cell fails annual coverage only snow-free.
    clean[8:, 0, 2] = False  # Third cell fails all snow-free pairs.
    result = summarize_regions(days, rad, hq, clean, {"test": hq[0]})
    assert len(result["pairs"]) == 66
    base, snow = result["pairs"][1], result["pairs"][34]
    assert base["threshold"] == snow["threshold"] == 5
    assert base["month_from"] == "2023-01" and base["month_to"] == "2023-02"
    assert base["common_pixels"] == 4 and base["median_change"] == 25
    assert snow["common_pixels"] == 3 and snow["median_change"] == 20
    assert base["fixed_pixels"] == 3 and base["fixed_change"] == 20
    assert base["matched_pixels"] == snow["matched_pixels"] == 3
    assert base["matched_fixed_pixels"] == snow["matched_fixed_pixels"] == 1
    assert base["matched_fixed_change"] == 10 and snow["matched_fixed_change"] == 0
    assert result["pairs"][2]["matched_fixed_change"] is None
    assert result["monthly"][1]["matched_fixed_median"] == 10
    assert result["monthly"][13]["matched_fixed_median"] == 0
    assert result["monthly"][1]["fixed_median"] == 20


def test_two_dimensional_subregion_agrees_with_annual_reference():
    rng = np.random.default_rng(12)
    days = [date(2023, m, d) for m in range(1, 13) for d in range(1, 24, 2)]
    rad = rng.random((len(days), 5, 6), dtype="f4")
    hq = rng.random(rad.shape) < 0.7
    clean = hq & (rng.random(rad.shape) < 0.75)
    mask = np.zeros((5, 6), bool)
    mask[1:4, 1:5] = True
    out = summarize_regions(days, rad, hq, clean, {"rect": mask})
    for mode, valid in enumerate((hq, clean)):
        ref = summarize(2023, days, rad[:, 1:4, 1:5], valid[:, 1:4, 1:5], (0, 0))
        np.testing.assert_array_equal(
            out["maps"][mode, :, 1:4, 1:5], ref["monthly_maps"]
        )
        for i, row in enumerate(ref["monthly"]):
            got = out["monthly"][12 * mode + i]
            assert got["median"] == row["region_median"]
            assert got["valid"] == row["eligible_pixels"]
        for i, row in enumerate(ref["pairs"]):
            got = out["pairs"][33 * mode + i]
            assert got["common_pixels"] == row["common_pixels"]
            assert got["median_change"] == row["median_change"]
            assert (
                out["pairs"][i]["matched_pixels"]
                == out["pairs"][33 + i]["common_pixels"]
            )


def test_invalid_calendar_masks_and_radiance():
    days = [date(2024, 1, d) for d in (1, 2)]
    rad = np.array([0, -1])[:, None, None]
    hq = rad >= 0
    full = np.ones_like(hq)
    masks = {"test": full[0]}
    for dates in (days[::-1], [days[0]] * 2, [days[0], date(2025, 1, 2)], []):
        with pytest.raises(ValueError, match="dates"):
            summarize_regions(dates, rad, hq, hq, masks)
    with pytest.raises(ValueError, match="subset"):
        summarize_regions(days, rad, hq, full, masks)
    with pytest.raises(ValueError, match="radiance"):
        summarize_regions(days, rad, full, full, masks)
    with pytest.raises(ValueError, match="aligned"):
        summarize_regions(days, rad, hq, hq[:1], masks)
    for bad in ({}, {"": full[0]}, {"test": rad[0]}, {"test": hq[1]}, {"test": hq}):
        with pytest.raises(ValueError, match="masks"):
            summarize_regions(days, rad, hq, hq, bad)
