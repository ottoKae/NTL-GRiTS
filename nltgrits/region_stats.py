"""Compare A2 regions on daily, monthly, paired and year-round pixel sets."""

from bisect import bisect_left, bisect_right
from calendar import isleap, monthrange
from datetime import date, timedelta

import numpy as np

from .annual import POINT_LAYERS
from .annual_stats import _PRIMARY, _THRESHOLDS, _median


def _quartiles(values):
    if not values.size:
        return None, None, None
    if values.size == 1:
        return (float(values[0]),) * 3
    return np.quantile(values, [0.25, 0.5, 0.75]).tolist()


def _month_grids(days, rad, rules):
    shape = (len(rules), 12, *rad.shape[1:])
    counts = np.zeros(shape, dtype=np.uint8)
    support = np.zeros_like(counts)
    medians = np.full(shape, np.nan)
    months = []
    for m in range(12):
        first = date(days[0].year, m + 1, 1)
        length = monthrange(first.year, first.month)[1]
        lo = bisect_left(days, first)
        mid = bisect_left(days, first.replace(day=16))
        hi = bisect_right(days, first.replace(day=length))
        months.append(
            dict(month=str(first)[:7], calendar_days=length, source_days=hi - lo)
        )
        for mode, valid in enumerate(rules):
            counts[mode, m] = valid[lo:hi].sum(axis=0, dtype=np.uint8)
            both = valid[lo:mid].any(axis=0) & valid[mid:hi].any(axis=0)
            support[mode, m] = np.where(both, counts[mode, m], 0)
            keep = support[mode, m] >= min(_THRESHOLDS)
            if keep.any():
                # Work on one month at a time, once for all overlapping regions.
                values = rad[lo:hi, keep].astype(float)
                values[~valid[lo:hi, keep]] = np.nan
                medians[mode, m, keep] = np.nanmedian(values, axis=0)
    return months, counts, support, medians


def _daily(calendar, base, values, valid):
    for label, index in calendar:
        count = fraction = q25 = median = q75 = None
        if index is not None:
            selected = values[index, valid[index]]
            count = selected.size
            fraction = count / base["pixels"]
            q25, median, q75 = _quartiles(selected)
        yield dict(
            **base,
            date=label,
            source=index is not None,
            valid=count,
            fraction=fraction,
            median=median,
            q25=q25,
            q75=q75,
        )


def _monthly(months, base, daily, counts, support, matched, values):
    fixed = support.min(axis=0) >= _PRIMARY
    matched_fixed = matched.min(axis=0) >= _PRIMARY
    start = 0
    for m, meta in enumerate(months):
        end = start + meta["calendar_days"]
        series = [r["median"] for r in daily[start:end] if r["median"] is not None]
        start = end
        low, _, high = _quartiles(np.asarray(series))
        selected = values[m, support[m] >= _PRIMARY]
        q25, median, q75 = _quartiles(selected)
        total = int(counts[m].sum())
        possible = base["pixels"] * meta["source_days"]
        yield dict(
            **base,
            **meta,
            valid=selected.size,
            fraction=selected.size / base["pixels"],
            median=median,
            q25=q25,
            q75=q75,
            daily_q25=low,
            daily_q75=high,
            valid_pixel_days=total,
            fraction_calendar=total / (base["pixels"] * meta["calendar_days"]),
            fraction_source=total / possible if possible else None,
            fixed_pixels=int(fixed.sum()),
            fixed_median=_median(values[m, fixed]),
            matched_fixed_pixels=int(matched_fixed.sum()),
            matched_fixed_median=_median(values[m, matched_fixed]),
        )


def _pairs(months, base, support, matched, values):
    annual = support.min(axis=0)
    matched_annual = matched.min(axis=0)
    for m, delta in enumerate(np.diff(values, axis=0)):
        pair = np.minimum(support[m], support[m + 1])
        matched_pair = np.minimum(matched[m], matched[m + 1])
        for threshold in _THRESHOLDS:
            common = delta[pair >= threshold]
            fixed = delta[annual >= threshold]
            shared = delta[matched_pair >= threshold]
            shared_fixed = delta[matched_annual >= threshold]
            yield dict(
                **base,
                month_from=months[m]["month"],
                month_to=months[m + 1]["month"],
                threshold=threshold,
                common_pixels=common.size,
                common_fraction=common.size / base["pixels"],
                median_change=_median(common),
                fixed_pixels=fixed.size,
                fixed_change=_median(fixed),
                matched_pixels=shared.size,
                matched_change=_median(shared),
                matched_fixed_pixels=shared_fixed.size,
                matched_fixed_change=_median(shared_fixed),
            )


def summarize_regions(days, rad, hq, snow_free, masks):
    """Summarize one year for named, potentially overlapping boolean masks.

    Inputs are the observed source dates and aligned [day, y, x] arrays.
    Maps and raw valid-day counts use [rule, month, y, x], with HQ first.
    A monthly median requires five days including both halves of the month.
    Monthly q25/q75 summarize pixels. Daily_q25/daily_q75 summarize all
    nonempty daily regional medians in the month, before the monthly threshold.

    Fixed sets meet the stated threshold in every month. Matched sets qualify
    under both rules, retaining each rule's own radiance medians on those cells.
    """
    if not len(days) or any(
        type(day) is not date or day.year != days[0].year or (i and day <= days[i - 1])
        for i, day in enumerate(days)
    ):
        raise ValueError("expected increasing source dates from one year")
    rad, hq, snow_free = map(np.asarray, (rad, hq, snow_free))
    rules = (hq, snow_free)
    if (
        rad.ndim != 3
        or len(rad) != len(days)
        or rad.dtype.kind not in "iuf"
        or any(a.shape != rad.shape or a.dtype != bool for a in rules)
    ):
        raise ValueError(
            "expected numeric radiance and aligned boolean masks [day, y, x]"
        )
    if np.any(snow_free & ~hq):
        raise ValueError("snow-free selections must be a subset of HQ")
    if np.any(hq & (~np.isfinite(rad) | (rad < 0))):
        raise ValueError("HQ requires finite nonnegative radiance")
    if not masks or any(
        not isinstance(name, str)
        or not name.strip()
        or mask.shape != rad.shape[1:]
        or mask.dtype != bool
        or not mask.any()
        for name, mask in masks.items()
    ):
        raise ValueError("expected named, nonempty boolean masks aligned with the grid")

    first = date(days[0].year, 1, 1)
    indices = {day: i for i, day in enumerate(days)}
    calendar = []
    for n in range(365 + isleap(first.year)):
        day = first + timedelta(days=n)
        calendar.append((str(day), indices.get(day)))

    months, counts, support, medians = _month_grids(days, rad, rules)
    daily, monthly, pairs = [], [], []
    for region, mask in masks.items():
        values = rad[:, mask].astype(float, copy=False)
        # Snow-free selections are nested, so their support is the intersection.
        matched = support[1][:, mask]
        for i, mode in enumerate(("hq", "snow_free")):
            base = dict(region=region, mode=mode, pixels=values.shape[1])
            rows = list(_daily(calendar, base, values, rules[i][:, mask]))
            n, v = support[i][:, mask], medians[i][:, mask]
            daily.extend(rows)
            monthly.extend(
                _monthly(months, base, rows, counts[i][:, mask], n, matched, v)
            )
            pairs.extend(_pairs(months, base, n, matched, v))
    medians[support < _PRIMARY] = np.nan
    return dict(daily=daily, monthly=monthly, pairs=pairs, maps=medians, counts=counts)


def site_records(sites, cube, raw, days, hq, sf):
    fills = {key: cube[key].attrs["source_fill_value"] for key in POINT_LAYERS.values()}
    index = {day: i for i, day in enumerate(days)}
    start = date(days[0].year, 1, 1)
    size = (date(start.year + 1, 1, 1) - start).days
    for site in sites:
        i, j = site["row"], site["col"]
        for offset in range(size):
            day = start + timedelta(days=offset)
            t = index.get(day)
            row = dict(site=site["id"], date=str(day), source=t is not None)
            for name, key in POINT_LAYERS.items():
                v = raw[key][t, i, j].item() if t is not None else None
                if v is not None and (v == fills[key] or not np.isfinite(v)):
                    v = None
                row[name] = v
            row.update(
                hq=bool(hq[t, i, j]) if t is not None else None,
                snow_free=bool(sf[t, i, j]) if t is not None else None,
            )
            yield row
