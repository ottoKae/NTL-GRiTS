"""Calendar, paired support, independent A1 coordinates, and fill-safe decoding."""

from datetime import date, timedelta

import h5py
import numpy as np
import pytest
from test_cube import sample

from nltgrits.annual_stats import _anomalies
from nltgrits.blackmarble import GROUP, grid_metadata
from nltgrits.events import _A1, _read_a1, _run, _score, _support, _times


def test_all_statuses_and_score_match_annual():
    series = np.full(366, np.nan)
    series[1:6] = [1, 2, 3, 4, 5]
    series[6] = 30
    series[7:12] = [6, 7, 8, 9, 10]
    series[60:73] = 5
    present = np.isfinite(series)
    present[12] = True
    days = [date(2024, 1, 1) + timedelta(days=int(d)) for d in np.flatnonzero(present)]
    old = list(_anomalies(2024, days, series[present], np.isfinite(series[present])))
    for i, r in enumerate(old):
        score = _score(series, present, i, 28)
        assert {k: v for k, v in score.items() if k in r} == {
            k: v for k, v in r.items() if k != "date"
        }
    point = _score(series, present, 6, 21)
    assert point["before_median"] == 3 and point["after_median"] == 8
    assert point["candidate"] and point["score"] == pytest.approx(24.5 / (1.4826 * 2.5))
    assert _score(series, present, 6, 4)["status"] == "insufficient_baseline"
    assert _score(series, present, 63, 42)["status"] == "zero_mad"
    assert _score(series, present, 60, 28)["status"] == "one_sided"
    assert _score(series, present, 12, 28)["status"] == "not_hq"
    assert _score(series, present, 13, 28)["status"] == "no_source"


def test_neighbor_denominators_and_observed_run():
    a = dict(
        status="scored",
        raw=22,
        baseline_median=2,
        score=7,
        candidate=True,
        before_median=5,
        after_median=11,
    )
    b = dict(a, score=-5, raw=1, baseline_median=6)
    c = dict(a, candidate=None, score=None, status="zero_mad")
    result = _support(
        {(2, 2): a, (3, 2): b, (2, 1): dict(a), (1, 1): c, (0, 0): dict(a)}, 1
    )
    assert result["hq_pixels"] == 4 and result["scored_neighbors"] == 2
    assert result["same_direction_neighbors"] == 1
    assert result["target_minus_before"] == 17 and result["after_minus_before"] == 6
    assert _run([b, a, a, c, a], 1) == dict(
        observed_run_days=2, left_censored=False, right_censored=True
    )
    assert _run([a], 0)["left_censored"]


def test_zoneinfo_calendar_and_invalid_utc():
    assert _times(date(2024, 9, 15), 2.5) == (
        "2024-09-15T02:30:00+00:00",
        "2024-09-14T22:30:00-04:00",
    )
    assert _times(date(2024, 11, 13), 7)[1] == "2024-11-13T02:00:00-05:00"
    assert _times(date(2024, 11, 13), None) == (None, None)
    with pytest.raises(ValueError, match="UTC"):
        _times(date(2024, 9, 15), 24)


def test_a1_native_pixel_and_scaled_geometry(tmp_path):
    path = tmp_path / sample(tmp_path, "VNP46A1", day="259")
    d = date(2024, 9, 15)
    roi = (slice(2226, 2231), slice(1436, 1441))
    with h5py.File(path, "r+") as f:
        g = f[GROUP]
        grid = grid_metadata("h10v04", g["lon"][:], g["lat"][:])
        for name in set(_A1.values()) - set(g):
            layer = g.create_dataset(
                name, shape=(2400, 2400), dtype="i2", chunks=(16, 16), fillvalue=-32768
            )
            layer.attrs.update(
                _FillValue=-32768,
                scale_factor=0.01,
                units="percentage"
                if name == "Moon_Illumination_Fraction"
                else "degrees",
            )
        g["UTC_Time"][2228, 1438] = 6.5
        g["DNB_At_Sensor_Radiance"][2228, 1438] = 0.0
        g["Sensor_Zenith"][2228, 1438] = 1234
    with pytest.raises(ValueError, match="grid differs"):
        _read_a1(d, path, "unrelated", "h10v04", roi)
    px, src = _read_a1(d, path, grid["grid_id"], "h10v04", roi)
    assert src["item_id"] == path.name
    assert len(px) == 25 and px[(2, 2)]["a1_new_york"] == "2024-09-15T02:30:00-04:00"
    assert px[(2, 2)]["a1_radiance"] == 0 and px[(2, 2)][
        "sensor_zenith"
    ] == pytest.approx(12.34)
    assert px[(1, 1)]["sensor_zenith"] is None and px[(1, 1)]["a1_utc"] is None
