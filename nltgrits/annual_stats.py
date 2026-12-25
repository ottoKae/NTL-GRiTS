"""Calendar coverage, paired monthly comparisons and exploratory A2 point flags."""

from bisect import bisect_left, bisect_right
from calendar import isleap, monthrange
from datetime import date, timedelta

import numpy as np

_PRIMARY = 5
_THRESHOLDS = (3, _PRIMARY, 8)


def _median(values):
    return float(np.median(values)) if values.size else None


def _anomalies(year, days, values, valid):
    """A two-sided, leave-one-out baseline on calendar days within this year."""
    start = date(year, 1, 1)
    series = np.full(365 + isleap(year), np.nan)
    present = np.zeros(series.size, dtype=bool)
    indices = [(d - start).days for d in days]
    present[indices] = True
    series[indices] = np.where(valid, values, np.nan)
    for i, target in enumerate(series):
        row = dict(
            date=str(start + timedelta(days=i)),
            raw=None,
            baseline_days=None,
            before_days=None,
            after_days=None,
            baseline_median=None,
            mad=None,
            score=None,
            candidate=None,
        )
        if not np.isfinite(target):
            row["status"] = "not_hq" if present[i] else "no_source"
            yield row
            continue
        before = series[max(i - 28, 0) : i]
        after = series[i + 1 : i + 29]
        before = before[np.isfinite(before)]
        after = after[np.isfinite(after)]
        n = before.size + after.size
        row.update(
            raw=float(target),
            before_days=before.size,
            after_days=after.size,
            baseline_days=n,
        )
        if n < 10:
            row["status"] = "insufficient_baseline"
        elif not before.size or not after.size:
            row["status"] = "one_sided"
        else:
            neighbors = np.concatenate((before, after))
            center = float(np.median(neighbors))
            mad = float(np.median(np.abs(neighbors - center)))
            row.update(baseline_median=center, mad=mad, status="zero_mad")
            if mad > 0:
                score = (float(target) - center) / (1.4826 * mad)
                row.update(status="scored", score=score, candidate=abs(score) > 3.5)
        yield row


def _daily_pairs(year, days, rad, hq):
    """Compare consecutive calendar dates without bridging a source gap."""
    indices = {day: i for i, day in enumerate(days)}
    for n in range(364 + isleap(year)):
        a = date(year, 1, 1) + timedelta(days=n)
        b = a + timedelta(days=1)
        i, j = indices.get(a), indices.get(b)
        row = dict(
            date_from=str(a),
            date_to=str(b),
            both_sources=i is not None and j is not None,
            common_pixels=None,
            common_fraction=None,
            unpaired_change=None,
            median_from=None,
            median_to=None,
            median_change=None,
        )
        if row["both_sources"]:
            common = hq[i] & hq[j]
            x, y = rad[i].astype(float), rad[j].astype(float)
            if hq[i].any() and hq[j].any():
                row["unpaired_change"] = _median(y[hq[j]]) - _median(x[hq[i]])
            left, right = x[common], y[common]
            row.update(
                common_pixels=left.size,
                common_fraction=left.size / common.size,
                median_from=_median(left),
                median_to=_median(right),
                median_change=_median(right - left),
            )
        yield row


def summarize(year, days, rad, hq, pixel):
    """Summarize observed label days. Monthly medians give each qualified pixel one vote.

    Three, five and eight observations all require coverage on days 1–15 and
    16–month end. Only the five-day threshold is used for the returned maps.
    """
    rad, hq = np.asarray(rad), np.asarray(hq)
    if (
        rad.ndim != 3
        or hq.shape != rad.shape
        or len(days) != len(rad)
        or hq.dtype != bool
        or rad.dtype.kind not in "iuf"
    ):
        raise ValueError("expected aligned numeric radiance and boolean HQ [day, y, x]")
    if any(
        type(d) is not date or d.year != year or (i and d <= days[i - 1])
        for i, d in enumerate(days)
    ):
        raise ValueError(
            "source days must be strictly increasing dates within the year"
        )
    height, width = rad.shape[1:]
    y, x = pixel
    if not (0 <= y < height and 0 <= x < width):
        raise ValueError("sample pixel outside window")
    pixels = height * width
    monthly, pairs = [], []
    previous = None
    maps = np.full((12, height, width), np.nan)
    for month in range(1, 13):
        length = monthrange(year, month)[1]
        first = date(year, month, 1)
        lo = bisect_left(days, first)
        mid = bisect_left(days, first.replace(day=16))
        hi = bisect_right(days, first.replace(day=length))
        mask, values = hq[lo:hi], rad[lo:hi]
        if np.any(mask & (~np.isfinite(values) | (values < 0))):
            raise ValueError("HQ requires finite nonnegative radiance")
        counts = mask.sum(axis=0, dtype=np.uint8)
        both = hq[lo:mid].any(axis=0) & hq[mid:hi].any(axis=0)
        support = np.where(both, counts, 0)
        # Compute once on the broadest eligible set, avoiding all-NaN reductions.
        eligible = support >= min(_THRESHOLDS)
        medians = np.full((height, width), np.nan)
        if eligible.any():
            data = values[:, eligible].astype(float)
            data[~mask[:, eligible]] = np.nan
            medians[eligible] = np.nanmedian(data, axis=0)
        main = support >= _PRIMARY
        maps[month - 1, main] = medians[main]
        total = int(counts.sum())
        label = first.isoformat()[:7]
        if previous is not None:
            previous_support, previous_medians = previous
            for threshold in _THRESHOLDS:
                common = (previous_support >= threshold) & (support >= threshold)
                a, b = previous_medians[common], medians[common]
                pairs.append(
                    dict(
                        month_from=monthly[-1]["month"],
                        month_to=label,
                        threshold=threshold,
                        common_pixels=a.size,
                        common_fraction=a.size / pixels,
                        median_from=_median(a),
                        median_to=_median(b),
                        median_change=_median(b - a),
                    )
                )
        previous = support, medians
        monthly.append(
            dict(
                month=label,
                calendar_days=length,
                source_days=hi - lo,
                missing_days=length - (hi - lo),
                pixels=pixels,
                hq_pixel_days=total,
                hq_fraction_calendar=total / (pixels * length),
                hq_fraction_source=total / (pixels * (hi - lo)) if hi > lo else None,
                eligible_pixels=int(main.sum()),
                eligible_fraction=float(main.mean()),
                region_median=_median(medians[main]),
                point_hq_days=int(counts[y, x]),
                point_median=float(medians[y, x]) if main[y, x] else None,
            )
        )
    return dict(
        monthly=monthly,
        pairs=pairs,
        daily_pairs=list(_daily_pairs(year, days, rad, hq)),
        monthly_maps=maps,
        hq_days=hq.sum(axis=0, dtype=np.uint16),
        anomalies=list(_anomalies(year, days, rad[:, y, x], hq[:, y, x])),
    )
