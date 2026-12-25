"""Independent synthetic calendar, common-pixel and anomaly checks."""

import json
from datetime import date, timedelta

import numpy as np
import pytest

from nltgrits.annual_stats import summarize


def test_full_year_counts_and_double_precision_median():
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(366)]
    raw = np.ones((366, 1, 1), dtype="f4")
    raw[1::2] = np.nextafter(np.float32(1), np.float32(2))
    result = summarize(2024, days, raw, raw >= 0, (0, 0))
    assert result["hq_days"][0, 0] == 366
    assert result["monthly"][3]["point_median"] == 1 + 2**-24
    assert result["anomalies"][-1]["date"] == "2024-12-31"


def test_leap_february_and_half_month_rule():
    days = [date(2024, 2, d) for d in (1, 7, 9, 11, 15, 29)]
    rad = np.array(
        [[0, 99, 1], [2, 10, 1], [4, 10, 1], [6, 10, 1], [8, 10, 1], [10, 10, -999.9]],
        dtype="f4",
    )[:, None, :]
    hq = rad >= 0
    hq[0, 0, 1] = False
    result = summarize(2024, days, rad, hq, (0, 2))
    assert len(result["monthly"]) == 12 and len(result["anomalies"]) == 366
    assert result["monthly_maps"].shape == (12, 1, 3)
    jan, feb = result["monthly"][:2]
    assert jan["source_days"] == 0 and jan["missing_days"] == 31
    assert jan["hq_fraction_source"] is None and jan["hq_fraction_calendar"] == 0
    assert jan["region_median"] is None
    assert feb["month"] == "2024-02" and feb["missing_days"] == 23
    assert feb["hq_pixel_days"] == 16
    assert feb["hq_fraction_calendar"] == 16 / (29 * 3)
    assert feb["hq_fraction_source"] == 16 / (6 * 3)
    assert feb["eligible_pixels"] == 2 and feb["region_median"] == 7.5
    assert feb["point_hq_days"] == 5 and feb["point_median"] is None
    np.testing.assert_array_equal(result["monthly_maps"][1], [[5, 10, np.nan]])
    np.testing.assert_array_equal(result["hq_days"], [[6, 5, 5]])
    for key in ("monthly", "pairs", "anomalies"):
        json.dumps(result[key], allow_nan=False)


def test_paired_differences_and_thresholds():
    days = [date(2023, m, d) for m in (1, 2) for d in (1, 2, 3, 4, 5, 16, 17, 18)]
    rad = np.repeat([[0, 1, 5, 50, 90, 300], [1, 5, 0, 60, 20, 0]], 8, axis=0).astype(
        "f4"
    )[:, None, :]
    hq = np.ones_like(rad, dtype=bool)
    for start in (0, 8):
        hq[start + 4, 0, 3] = False
        hq[start + 6 : start + 8, 0, 3:] = False
        hq[start + 2 : start + 5, 0, 4] = False
    hq[8:, 0, 5] = False
    result = summarize(2023, days, rad, hq, (0, 0))
    assert len(result["pairs"]) == 33
    assert result["monthly"][0]["point_median"] == 0
    low, main, high, empty = result["pairs"][:4]
    assert [(r["threshold"], r["common_pixels"]) for r in (low, main, high)] == [
        (3, 5),
        (5, 4),
        (8, 3),
    ]
    assert main["common_fraction"] == 4 / 6 and main["median_change"] == 2.5
    assert high["median_from"] == high["median_to"] == 1
    assert high["median_change"] == 1  # median of [+1, +4, -5]
    assert empty["common_pixels"] == 0 and empty["median_change"] is None


def test_baseline_uses_calendar_distance_excluding_target():
    target = date(2024, 3, 1)
    days = [
        target + timedelta(days=d)
        for d in (-29, -28, -4, -3, -2, -1, 0, 1, 2, 3, 4, 28, 29)
    ]
    raw = np.array([999, 0, 1, 2, 3, 4, 50, 5, 6, 7, 8, 9, 999], dtype="f4")[
        :, None, None
    ]
    hq = np.ones_like(raw, dtype=bool)
    rows = summarize(2024, days, raw, hq, (0, 0))["anomalies"]
    assert rows[0]["status"] == "no_source" and rows[0]["baseline_days"] is None
    row = rows[60]
    assert row["date"] == "2024-03-01" and row["status"] == "scored"
    assert row["before_days"] == row["after_days"] == 5
    assert row["baseline_median"] == 4.5 and row["mad"] == 2.5
    assert row["score"] == pytest.approx((50 - 4.5) / (1.4826 * 2.5))
    assert row["candidate"] is True
    hq[5] = False
    rows = summarize(2024, days, raw, hq, (0, 0))["anomalies"]
    assert rows[59]["status"] == "not_hq" and rows[59]["raw"] is None
    assert (
        rows[60]["status"] == "insufficient_baseline" and rows[60]["baseline_days"] == 9
    )
    assert rows[60]["baseline_median"] is None and rows[60]["candidate"] is None


def test_one_sided_and_constant_baselines():
    days = [date(2023, 1, d) for d in range(1, 12)]
    raw = np.zeros((11, 1, 1), dtype="f4")
    raw[5] = 100
    rows = summarize(2023, days, raw, raw >= 0, (0, 0))["anomalies"]
    assert len(rows) == 365
    assert rows[0]["status"] == rows[10]["status"] == "one_sided"
    assert rows[0]["after_days"] == 10 and rows[0]["score"] is None
    assert rows[5]["status"] == "zero_mad" and rows[5]["mad"] == 0
    assert rows[5]["candidate"] is None and rows[5]["score"] is None


def test_invalid_observations_and_calendar():
    raw = np.array([1, -999.9], dtype="f4")[:, None, None]
    days = [date(2023, 1, d) for d in (1, 2)]
    with pytest.raises(ValueError, match="strictly increasing"):
        summarize(2023, days[::-1], raw, raw >= 0, (0, 0))
    with pytest.raises(ValueError, match="HQ"):
        summarize(2023, days, raw, np.ones_like(raw, dtype=bool), (0, 0))
    with pytest.raises(ValueError, match="pixel"):
        summarize(2023, days, raw, raw >= 0, (1, 0))


def test_consecutive_dates_do_not_bridge_gaps_or_imply_uniform_coverage():
    days = [date(2024, 1, d) for d in (1, 2, 4, 5)]
    rad = np.array([[[10, 1, 2]], [[9, 100, 8]], [[0, 8, 0]], [[0, 0, 3]]], dtype="f4")
    mask = np.array([[[1, 1, 0]], [[1, 0, 1]], [[0, 1, 0]], [[0, 0, 1]]], dtype=bool)
    pairs = summarize(2024, days, rad, mask, (0, 0))["daily_pairs"]
    assert len(pairs) == 365
    assert pairs[0]["common_pixels"] == 1
    assert pairs[0]["unpaired_change"] == 3 and pairs[0]["median_change"] == -1
    assert not pairs[1]["both_sources"] and pairs[1]["common_pixels"] is None
    assert pairs[2]["median_change"] is None
    assert pairs[3]["both_sources"] and pairs[3]["common_pixels"] == 0
    assert pairs[3]["median_change"] is None
