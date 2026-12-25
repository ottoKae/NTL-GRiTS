from datetime import date

import numpy as np
import pytest

from nltgrits.quality import quality_layers


def test_calendar_and_fill_disjoint():
    days = [date(2024, 1, 2), date(2024, 2, 29), date(2024, 12, 31)]
    rad = np.array([[[0, -999.9]], [[8, np.nan]], [[1, 2]]])
    gap = np.ones_like(rad)
    gap[0, 0, 1] = -999.9
    qa = np.zeros_like(rad, dtype="u1")
    qa[-1, 0, 1] = 1
    cloud = np.array([[[6, 65535]], [[1024 | 128, 10]], [[65535, 4]]], dtype="u2")
    snow = np.zeros_like(rad, dtype="u1")
    hq, sf, m = quality_layers(days, rad, gap, qa, snow, cloud)
    assert hq[:, 0, 0].tolist() == [True, True, True]
    assert sf[:, 0, 0].tolist() == [True, False, False]
    assert m["longest_gap"].tolist() == [[305, 366]]
    assert m["calendar_days"] == 366 and m["source_days"] == 3
    for name in (
        "water_days",
        "qf_days",
        "other_days",
        "coastal_days",
        "missing_days",
        "gap_only_days",
        "unknown_snow_days",
        "snow_disagreement_days",
        "cloud_days",
        "hq_cloud_days",
    ):
        expected = dict(
            water_days=[1, 1],
            qf_days=[2, 2],
            other_days=[0, 1],
            coastal_days=[0, 1],
            missing_days=[0, 1],
            gap_only_days=[0, 1],
        ).get(name, [1, 0])
        assert m[name].tolist() == [expected], name
    with pytest.raises(ValueError, match="dates"):
        quality_layers(days[::-1], rad, gap, qa, snow, cloud)


def test_ends_and_snow():
    x = np.ones((1, 1, 2))
    flags = np.array([[[1, 255]]], dtype="u1")
    _, sf, m = quality_layers(
        [date(2023, 12, 29)], x, x, x * 0, flags, np.zeros_like(x, dtype="u2")
    )
    assert m["longest_gap"].tolist() == [[362, 362]]
    assert not sf.any() and m["snow_days"].tolist() == [[1, 0]]
    assert m["unknown_snow_days"].tolist() == [[0, 1]]
