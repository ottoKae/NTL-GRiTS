"""Calendar-aware quality counts for Collection 002 A2 windows."""

from calendar import isleap
from datetime import date

import numpy as np

from .small_area import classify


def quality_layers(days, rad, gap, qa, snow, cloud):
    """Return two retrieval masks and native-grid counts. Fill flags are unknown."""
    if not len(days) or any(
        d.year != days[0].year or (i and d <= days[i - 1]) for i, d in enumerate(days)
    ):
        raise ValueError("expected sorted, unique dates in one year")
    if (
        rad.ndim != 3
        or rad.shape[0] != len(days)
        or any(a.shape != rad.shape for a in (gap, qa, snow, cloud))
    ):
        raise ValueError("A2 layers must share dimensions (source day, y, x)")
    if cloud.dtype != np.uint16 or snow.dtype != np.uint8:
        raise ValueError("use raw uint16 cloud and uint8 snow flags")

    classes = classify(rad, gap, qa)
    hq = classes == 0
    valid = cloud != 65535
    ice = (cloud & 1024) != 0
    flagged = (snow == 1) | (valid & ice)
    clear_snow = hq & (snow == 0) & valid & ~ice
    cloudy = valid & (((cloud >> 6) & 3) >= 2)
    background = (cloud >> 1) & 7
    water = valid & ((background == 2) | (background == 3))
    year = days[0].year
    length = 365 + int(isleap(year))
    # Use calendar offsets, including missing source dates at either end.
    previous = np.full(rad.shape[1:], -1, dtype=np.int16)
    longest = np.zeros_like(previous)
    for day, selected in zip(days, hq, strict=True):
        i = (day - date(year, 1, 1)).days
        longest[selected] = np.maximum(longest[selected], i - previous[selected] - 1)
        previous[selected] = i
    longest = np.maximum(longest, length - 1 - previous)

    def count(mask):
        return mask.sum(axis=0, dtype=np.uint16)

    return (
        hq,
        clear_snow,
        dict(
            calendar_days=length,
            source_days=len(days),
            hq_days=count(hq),
            other_days=count(classes == 1),
            gap_only_days=count(classes == 2),
            missing_days=count(classes == 3),
            longest_gap=longest,
            snow_free_days=count(clear_snow),
            snow_days=count(hq & flagged),
            unknown_snow_days=count(hq & ~clear_snow & ~flagged),
            snow_disagreement_days=count(
                hq & valid & (snow <= 1) & ((snow == 1) != ice)
            ),
            qf_days=count(valid),
            cloud_days=count(cloudy),
            hq_cloud_days=count(hq & cloudy),
            water_days=count(water),
            coastal_days=count(valid & (background == 5)),
            land_days=count(valid & (background <= 1)),
        ),
    )
