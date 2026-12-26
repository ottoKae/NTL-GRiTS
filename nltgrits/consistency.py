"""Matched-pixel consistency checks across daily, monthly and annual radiances."""

from datetime import date

import numpy as np

from .annual import write_table
from .boroughs import NAMES


def aggregate(values, good, days):
    """Monthly estimates require both month halves. Annual estimates require all months."""
    if (
        len(days) != len(values)
        or values.shape != good.shape
        or good.dtype != bool
        or values.ndim != 3
    ):
        raise ValueError("expected values and boolean selection on (date, row, col)")
    if not days or any(
        d.year != days[0].year or (i and d <= days[i - 1]) for i, d in enumerate(days)
    ):
        raise ValueError("expected one strictly increasing annual time axis")
    if np.any(good & (~np.isfinite(values) | (values < 0))):
        raise ValueError("invalid selected daily value")
    month = np.array([d.month for d in days])
    first = np.array([d.day <= 15 for d in days])
    means = np.full((13, *values.shape[1:]), np.nan)
    medians = np.full_like(means, np.nan)
    for j in range(13):
        m = month == j + 1 if j < 12 else month > 0
        if j == 12:
            keep = np.isfinite(means[:12]).all(axis=0)
        else:
            keep = (
                (good[m].sum(axis=0) >= 5)
                & good[m & first].any(axis=0)
                & good[m & ~first].any(axis=0)
            )
        if keep.any():
            data = values[m][:, keep].astype(float)
            data[~good[m][:, keep]] = np.nan
            means[j, keep] = np.nanmean(data, axis=0)
            medians[j, keep] = np.nanmedian(data, axis=0)
    return means, medians


def comparison(derived, official, mask):
    """Report derived minus official on an explicit finite support."""
    if (
        derived.shape != official.shape
        or mask.shape != official.shape
        or mask.dtype != bool
    ):
        raise ValueError("expected equal shapes and boolean mask")
    valid = mask & np.isfinite(derived) & np.isfinite(official)
    left, right = derived[valid].astype(float), official[valid].astype(float)
    err = left - right
    correlation = None
    if left.size >= 2 and np.ptp(left) > 0 and np.ptp(right) > 0:
        correlation = float(np.corrcoef(left, right)[0, 1])
    return dict(
        n=int(left.size),
        bias=float(err.mean()) if left.size else None,
        mae=float(np.abs(err).mean()) if left.size else None,
        rmse=float(np.sqrt(np.mean(err**2))) if left.size else None,
        pearson=correlation,
        derived_median=float(np.median(left)) if left.size else None,
        official_median=float(np.median(right)) if left.size else None,
    )


def combine_months(monthly, num):
    """Use the same twelve good composites for equal and count-based means."""
    if monthly.shape != num.shape or monthly.shape[0] != 12:
        raise ValueError("expected twelve aligned calendar months")
    ok = (np.isfinite(monthly) & (num > 0) & (num < 65535)).all(axis=0)
    avg = np.full(ok.shape, np.nan)
    weighted = np.full_like(avg, np.nan)
    if ok.any():
        v = monthly[:, ok].astype(float)
        avg[ok] = v.mean(axis=0)
        weighted[ok] = np.average(v, axis=0, weights=num[:, ok].astype(float))
    return avg, weighted


def export_consistency(
    output, days, rad, hq, snow_free, monthly, num, annual, codes, extent
):
    if not days or days[0].year != 2024 or not all(isinstance(d, date) for d in days):
        raise ValueError("expected the 2024 A2 experiment")
    if np.any(snow_free & ~hq):
        raise ValueError("snow-free days must be a subset of high-quality days")
    if (
        monthly.shape != (12, *codes.shape)
        or annual.shape != codes.shape
        or rad.shape[1:] != codes.shape
    ):
        raise ValueError("expected co-registered A2, A3, A4 and borough grid")
    hq_mean, hq_med = aggregate(rad, hq, days)
    sf_mean, sf_med = aggregate(rad, snow_free, days)
    a3_mean, a3_weighted = combine_months(monthly, num)
    derived = {
        "hq_mean": hq_mean,
        "hq_median": hq_med,
        "snow_free_mean": sf_mean,
        "snow_free_median": sf_med,
    }
    reference = np.concatenate([monthly, annual[None]])
    masks = {"NYC": codes > 0, **{name: codes == i for i, name in NAMES.items()}}
    rows = []
    for j in range(13):
        candidates = {k: v[j] for k, v in derived.items()}
        if j == 12:
            candidates.update(a3_equal_mean=a3_mean, a3_num_weighted=a3_weighted)
        period = f"2024-{j + 1:02}" if j < 12 else "2024"
        # All A2 methods share support. Both A3 aggregation methods require 12 valid months.
        for name, mask in masks.items():
            for method, field in candidates.items():
                restricted = method.startswith("a3_")
                common = mask & np.isfinite(a3_mean if restricted else sf_mean[j])
                rows.append(
                    dict(
                        region=name,
                        period=period,
                        reference="VNP46A3" if j < 12 else "VNP46A4",
                        estimator=method,
                        pixels=int(mask.sum()),
                        official_valid=int((mask & np.isfinite(reference[j])).sum()),
                        derived_valid=int((mask & np.isfinite(field)).sum()),
                        **comparison(field, reference[j], common),
                    )
                )
    write_table(output / "agreement.csv", rows)
    np.savez_compressed(
        output / "derived.npz",
        **derived,
        a3_equal_mean=a3_mean,
        a3_num_weighted=a3_weighted,
    )
    main = [r for r in rows if r["region"] == "NYC"]
    _plot(output, main, reference, sf_med, codes, extent)
    return dict(
        rows=len(rows),
        calendar_year=2024,
        unit="nW cm-2 sr-1",
        difference="derived minus official",
        reference_group="AllAngle_Composite_Snow_Free",
        monthly_support="A2 methods use common snow-free-qualified pixels within each month",
        annual_support="A2 means and medians pool days on 12 qualified months. A3 means use 12 valid composites.",
        city_annual=[r for r in main if r["period"] == "2024"],
    )


def _plot(output, rows, reference, estimate, codes, extent):
    from matplotlib import colormaps
    from matplotlib.figure import Figure

    from .plotting import INK, MUTED, ORANGE, TEAL, UNIT

    fig = Figure(figsize=(13, 8.7))
    fig.text(
        0.055,
        0.954,
        "NTL-GRiTS     /     NYC     /     2024     /     ALL ANGLES",
        color=TEAL,
        weight="bold",
    )
    fig.text(
        0.055,
        0.897,
        "Daily summaries against official composites",
        color=INK,
        weight="bold",
        size=20,
    )
    fig.text(
        0.055,
        0.856,
        "A2 minus A3 or A4 in "
        + UNIT
        + ".   All four A2 methods use the same pixels within each period.   Points show separate months.",
        color=MUTED,
    )
    grid = fig.add_gridspec(
        3,
        2,
        left=0.095,
        right=0.955,
        bottom=0.165,
        top=0.754,
        hspace=0.6,
        wspace=0.35,
        width_ratios=[1.2, 1],
    )
    axes = [fig.add_subplot(grid[i, 0]) for i in range(3)]
    colors = [TEAL, "#434770", ORANGE, "#983860"]
    for k, method in enumerate(
        ["hq_mean", "hq_median", "snow_free_mean", "snow_free_median"]
    ):
        values = [r for r in rows if r["estimator"] == method and r["period"] != "2024"]
        for axis, field in zip(axes[:2], ("bias", "rmse"), strict=True):
            axis.scatter(
                np.arange(1, 13) + 0.15 * (k - 1.5),
                [r[field] if r[field] is not None else np.nan for r in values],
                color=colors[k],
                marker="os^D"[k],
                s=27,
                label=method.replace("hq", "HQ").replace("_", " "),
            )
    axes[2].bar(np.arange(1, 13), [r["n"] for r in values], color="#48778b", width=0.65)
    for axis, name in zip(
        axes, ["Mean difference", "RMSE", "Matched pixels"], strict=True
    ):
        axis.set_axisbelow(True)
        axis.spines[:].set_visible(False)
        axis.grid(axis="y", color="#dbe3e7")
        axis.set_xlim(0.4, 12.6)
        axis.set_xticks(range(1, 13))
        axis.set_title(name, loc="left", fontsize=11, color=INK, weight="bold")
        axis.tick_params(length=0, colors=MUTED)
    axes[0].axhline(0, color=MUTED, lw=0.8)
    axes[2].set_xlabel("Month", color=MUTED)
    fig.legend(
        *axes[0].get_legend_handles_labels(),
        loc="upper left",
        bbox_to_anchor=(0.054, 0.845),
        frameon=False,
        ncol=4,
        fontsize=10,
    )
    ax = fig.add_subplot(grid[:, 1])
    mask = (codes > 0) & np.isfinite(estimate[12]) & np.isfinite(reference[12])
    diff = np.where(mask, estimate[12] - reference[12], np.nan)
    cap = max(1, np.ceil(np.quantile(abs(diff[mask]), 0.99))) if mask.any() else 1
    img = ax.imshow(
        diff,
        extent=extent,
        origin="upper",
        aspect=1 / np.cos(np.radians(np.mean(extent[2:]))),
        interpolation="nearest",
        cmap=colormaps["RdBu_r"].with_extremes(bad="#939fa6"),
        vmin=-cap,
        vmax=cap,
        alpha=(codes > 0).astype(float),
    )
    ax.set_facecolor("#eef2f4")
    ax.spines[:].set_visible(False)
    ax.set_xticks([-74.2, -74.0, -73.8], ["74.2°W", "74.0°W", "73.8°W"])
    ax.set_yticks([40.55, 40.7, 40.85], ["40.55°N", "40.70°N", "40.85°N"])
    ax.tick_params(length=0, labelsize=9, colors=MUTED)
    ax.set_title(
        "A2 snow-free annual median minus A4",
        weight="bold",
        loc="left",
        pad=12,
        fontsize=11,
        color=INK,
    )
    fig.colorbar(
        img, ax=ax, orientation="horizontal", extend="both", fraction=0.048, pad=0.083
    )
    fig.text(
        0.055,
        0.066,
        "A2 pixels need ≥5 days covering both halves of the month. Annual comparison requires all 12 months. Only good, nonempty official composites are retained.",
        color=MUTED,
        fontsize=9.4,
    )
    fig.text(
        0.055,
        0.037,
        f"Map   /   {mask.sum():,} matched pixels.  Gray marks exclusions, pale gray is outside NYC.  Blue is lower, red higher.  Scale clipped at ±{cap:g} (rounded absolute P99).",
        color=MUTED,
        fontsize=9.4,
    )
    fig.savefig(output / "consistency.png", dpi=160)
