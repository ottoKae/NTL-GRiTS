"""Exploratory five-year NYC analysis of screened VNP46A3 and VNP46A4 composites."""

import json
from datetime import date
from itertools import permutations
from pathlib import Path

import numpy as np

from .annual import write_table
from .boroughs import NAMES

_YEARS = range(2020, 2025)
_I, _J = np.triu_indices(5, 1)
_RANKS = np.array(list(permutations(range(5))))
_SIGNS = np.sign(_RANKS[:, _J] - _RANKS[:, _I])


def _median(a):
    good = a[np.isfinite(a)]
    return float(np.median(good)) if good.size else None


def _slopes(values):
    """Differences per year, comparing only equal calendar months."""
    distance = (_J - _I).reshape((10,) + (1,) * (values.ndim - 1))
    return (values[_J] - values[_I]) / distance


def _year_test(slopes):
    """Enumerate 5! whole-year permutations; invert the two-sided score test."""

    # Each of the ten pairs of years contributes its sum of signs across months.
    # The ordering of the five year blocks is permuted jointly for all months.
    def scores(signs):
        totals = signs.sum(axis=-1) @ _SIGNS.T
        observed = totals[..., 0]
        return observed, np.mean(abs(totals) >= abs(observed[..., None]), axis=-1)

    s, p = scores(np.sign(slopes))
    # At slope b, the signs are sign(slope_ij - b). Test all unique slopes
    # (even indices) plus every open interval between consecutive slopes (odd).
    # With five complete years the exterior tails have p=2/120.
    knots = np.unique(slopes)
    positions = 2 * np.searchsorted(knots, slopes)
    grid = np.arange(2 * len(knots) - 1)
    _, probabilities = scores(np.sign(positions - grid[:, None, None]))
    accepted = np.flatnonzero(probabilities > 0.05)
    # Perfect but conflicting monotone changes across seasons can reject every
    # common rate. Keep the Sen statistic while reporting an empty interval.
    return dict(
        score=int(s),
        p_year_blocks=float(p),
        lower95=float(knots[accepted[0] // 2]) if accepted.size else None,
        upper95=float(knots[(accepted[-1] + 1) // 2]) if accepted.size else None,
    )


def _trend(values):
    """Sen slope on balanced seasons and leave-one-year-out estimates."""
    seasons = values[:, np.isfinite(values).all(axis=0)]
    slopes = _slopes(seasons)
    out = dict(
        seasons=seasons.shape[1],
        pairs=slopes.size,
        sen=None,
        score=None,
        p_year_blocks=None,
        lower95=None,
        upper95=None,
        **{f"omit_{year}": None for year in _YEARS},
    )
    if slopes.size:
        out.update(sen=float(np.median(slopes)), **_year_test(slopes))
        for k, year in enumerate(_YEARS):
            out[f"omit_{year}"] = float(np.median(slopes[(_I != k) & (_J != k)]))
    return out


def _split(values, slope):
    """Rank one exploratory level shift with at least one year per side."""
    out = dict(split_after=None, tied_splits=0, rank_score=None, residual_shift=None)
    if slope is None or not np.isfinite(values).all():
        return out
    z = values - slope * np.arange(5)[:, None]
    residual = (z - np.median(z, axis=0)).ravel()
    if np.ptp(residual) <= 64 * np.finfo(float).eps * max(1.0, float(values.max())):
        return out
    # The within-prefix terms cancel, leaving only comparisons to later dates.
    scores = np.sign(residual[None, :] - residual[:, None]).sum(axis=1).cumsum()
    cuts = np.arange(12, 49)
    candidates = abs(scores[cuts - 1])
    if candidates.max() > 0:
        k = int(cuts[candidates.argmax()])
        out.update(
            split_after=f"{2020 + (k - 1) // 12:04d}-{(k - 1) % 12 + 1:02d}",
            tied_splits=int((candidates == candidates.max()).sum()),
            rank_score=int(scores[k - 1]),
            residual_shift=float(np.median(residual[k:]) - np.median(residual[:k])),
        )
    return out


def _spatial(a3, a4, codes):
    """Seasonal slope on pixels with at least three years per calendar month."""
    inside = codes != 0
    have = np.isfinite(a3).sum(axis=0)
    minimum = np.where(inside, have.min(axis=0), 0).astype("u1")
    eligible = minimum >= 3
    slope3 = np.full(codes.shape, np.nan)
    pairs = np.zeros_like(minimum)
    if eligible.any():
        differences = _slopes(a3[:, :, eligible])
        slope3[eligible] = np.nanmedian(differences, axis=(0, 1))
        pairs[eligible] = np.isfinite(differences).sum(axis=(0, 1))
    slope4 = np.full(codes.shape, np.nan)
    full = inside & np.isfinite(a4).all(axis=0)
    if full.any():
        slope4[full] = np.median(_slopes(a4[:, full]), axis=0)
    return dict(
        min_years=minimum,
        pairs=pairs,
        sen_a3=slope3,
        sen_a4=slope4,
        matched=(minimum >= 4) & full,
        months_valid=np.where(inside, np.isfinite(a3).sum((0, 1)), 0).astype("u1"),
        years_valid=np.where(inside, np.isfinite(a4).sum(0), 0).astype("u1"),
    )


def _sensitivity(name, mask, grids):
    for n in (3, 4, 5):
        selected = mask & (grids["min_years"] >= n)
        both = selected & np.isfinite(grids["sen_a4"])
        u, v = grids["sen_a3"][both], grids["sen_a4"][both]
        yield dict(
            region=name,
            min_years=n,
            pixels=int(mask.sum()),
            a3_pixels=int(selected.sum()),
            a3_sen_median=_median(grids["sen_a3"][selected]),
            matched_pixels=int(both.sum()),
            matched_a3_sen_median=_median(u),
            matched_a4_sen_median=_median(v),
            median_a3_minus_a4=_median(u - v),
            same_direction=int(((u * v) > 0).sum()),
            either_zero=int(((u == 0) | (v == 0)).sum()),
        )


def _series(a3, a4, months, name):
    """Summarize one region. Last axis is the selected set of native pixels."""
    from statsmodels.tsa.seasonal import STL

    base = dict(region=name, pixels=a4.shape[1])
    season = np.isfinite(a3).all(axis=0)
    full = season.all(axis=0)
    full4 = np.isfinite(a4).all(axis=0)
    both = full & full4
    fixed = int(full.sum())
    calendar = np.full((5, 12), np.nan)
    if fixed:
        constant = np.median(a3[:, :, full], axis=2)
    else:
        constant = np.full_like(calendar, np.nan)
    for m, keep in enumerate(season):
        if keep.any():
            calendar[:, m] = np.median(a3[:, m][:, keep], axis=1)
    # Keep missing months visible. No imputation or STL across a gap.
    parts = None
    if np.isfinite(calendar).all():
        parts = STL(
            calendar.ravel(), period=12, seasonal=7, trend=23, low_pass=13, robust=True
        ).fit()
    monthly = []
    for i, d in enumerate(months):
        y, m = divmod(i, 12)
        vals = a3[y, m]
        diff = vals - a3[y - 1, m] if y else None
        q = season[m]
        monthly.append(
            dict(
                **base,
                month=d.strftime("%Y-%m"),
                valid=int(np.isfinite(vals).sum()),
                median=_median(vals),
                calendar_pixels=int(q.sum()),
                calendar_median=float(calendar[y, m]) if q.any() else None,
                fixed_pixels=fixed,
                fixed_median=float(constant[y, m]) if fixed else None,
                yoy_pixels=int(np.isfinite(diff).sum()) if y else None,
                yoy_paired=_median(diff) if y else None,
                calendar_yoy_paired=_median(diff[q]) if y else None,
                stl_trend=float(parts.trend[i]) if parts else None,
                stl_seasonal=float(parts.seasonal[i]) if parts else None,
                stl_residual=float(parts.resid[i]) if parts else None,
            )
        )
    annual = []
    for y, year in enumerate(_YEARS):
        diff = a4[y] - a4[y - 1] if y else None
        # A3 annual summaries are medians across twelve months, per pixel.
        by_month = np.median(a3[y][:, both], axis=0) if both.any() else np.empty(0)
        annual.append(
            dict(
                **base,
                year=year,
                valid=int(np.isfinite(a4[y]).sum()),
                median=_median(a4[y]),
                fixed_pixels=int(full4.sum()),
                fixed_median=_median(a4[y, full4]),
                yoy_pixels=int(np.isfinite(diff).sum()) if y else None,
                yoy_paired=_median(diff) if y else None,
                matched_pixels=int(both.sum()),
                matched_a3_median=_median(by_month),
                matched_a4_median=_median(a4[y, both]),
                paired_a3_minus_a4=_median(by_month - a4[y, both]),
            )
        )
    a4_fixed = np.asarray([r["fixed_median"] for r in annual], dtype=float)[:, None]
    estimates = []
    for label, values, support in (
        ("A3_calendar", calendar, season.sum(axis=1)),
        ("A3_fixed", constant, [fixed]),
        ("A4_fixed", a4_fixed, [int(full4.sum())]),
    ):
        estimates.append(
            dict(
                **base,
                series=label,
                min_pixels=int(min(support)),
                max_pixels=int(max(support)),
                **_trend(values),
            )
        )
    diagnostic = dict(**base, **_split(calendar, estimates[0]["sen"]))
    return monthly, annual, estimates, diagnostic


def _draw(output, tables, grids, codes, x, y):
    import matplotlib as mpl
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D
    from matplotlib.ticker import MaxNLocator

    from .plotting import INK, MISSING, MUTED, ORANGE, TEAL, UNIT

    def page(title, note, h):
        fig = Figure(figsize=(14, h))
        FigureCanvasAgg(fig)
        for top, label, size, weight, color in (
            (
                0.35,
                "NASA BLACK MARBLE    /    NEW YORK CITY    /    ALL ANGLES, SNOW-FREE    /    2020–2024",
                10,
                "bold",
                TEAL,
            ),
            (0.78, title, 19, "bold", INK),
            (1.11, note, 10, "normal", MUTED),
        ):
            fig.text(
                0.05, 1 - top / h, label, fontsize=size, color=color, weight=weight
            )
        return fig

    fig = page(
        "Monthly light at locations shared across years",
        f"VNP46A3   /   Radiance in {UNIT}   /   For each calendar month, the same pixels contribute in all five years. Support may differ by month.",
        9.6,
    )
    axes = fig.subplots(3, 2, sharex=True, sharey=True)
    fig.subplots_adjust(
        left=0.086, right=0.949, top=0.788, bottom=0.116, hspace=0.55, wspace=0.15
    )
    v = [
        r["calendar_median"]
        for r in tables["monthly"]
        if r["calendar_median"] is not None
    ]
    for ax, stat in zip(
        axes.ravel(),
        [r for r in tables["estimates"] if r["series"] == "A3_calendar"],
        strict=True,
    ):
        name = stat["region"]
        rows = [r for r in tables["monthly"] if r["region"] == name]
        sen = stat["sen"]
        label = f"Sen {sen:+.2f} / year" if sen is not None else "No comparable months"
        n = f"{stat['min_pixels']:,}–{stat['max_pixels']:,} pixels"
        ax.set_title(name, loc="left", weight="bold", fontsize=12, color=INK, pad=9)
        ax.set_title(n + "     " + label, loc="right", fontsize=9.5, color=MUTED, pad=9)
        ax.spines[:].set_visible(False)
        ax.set_axisbelow(True)
        ax.tick_params(labelsize=9, colors=MUTED, length=0, pad=6)
        ax.set_xticks(np.arange(0, 60, 12) + 5.5, list(_YEARS))
        ax.set_xticks(np.arange(0.0, 61, 12) - 0.5, minor=True)
        ax.tick_params(which="minor", length=0)
        ax.set_xlim(-0.5, 59.5)
        ax.grid(axis="y", color=MISSING, linewidth=0.6)
        ax.grid(which="minor", axis="x", color=MISSING, linewidth=0.6)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
        ax.plot(
            range(60),
            [r["calendar_median"] for r in rows],
            "o-",
            color=TEAL,
            ms=2.6,
            lw=1,
        )
        ax.plot(range(60), [r["stl_trend"] for r in rows], color=ORANGE, lw=2)
        ax.plot(
            range(60),
            [r["fixed_median"] for r in rows],
            color="#3558a3",
            lw=0.95,
            ls="--",
        )
    if v:
        axes.flat[0].set_ylim(bottom=0)
    fig.legend(
        handles=[
            Line2D(
                [], [], color=TEAL, marker="o", lw=1, ms=4, label="Same-month median"
            ),
            Line2D([], [], color=ORANGE, lw=2, label="Robust STL trend"),
            Line2D(
                [], [], color="#3558a3", lw=1, ls="--", label="60-month fixed pixels"
            ),
        ],
        ncol=3,
        loc="upper left",
        frameon=False,
        bbox_to_anchor=(0.043, 0.87),
        fontsize=10,
    )
    fig.text(
        0.05,
        0.032,
        "Sen uses same-month pairs. Pixel counts give the range over 12 calendar months. Gaps are unfilled. STL requires all 60 regional values.",
        fontsize=10,
        color=MUTED,
    )
    fig.savefig(output / "series.png", dpi=160)
    fig.clear()

    shared = grids["matched"]
    values = np.concatenate([grids[k][shared] for k in ("sen_a3", "sen_a4")])
    cap = float(np.ceil(np.percentile(abs(values), 99))) if values.size else 0.0
    cap = max(1.0, cap)
    fig = page(
        "Seasonal and annual slopes on a common footprint",
        f"{shared.sum():,} of {(codes > 0).sum():,} city pixels have ≥4 valid years per calendar month and all five VNP46A4 values. Slopes in {UNIT} per year.",
        6.75,
    )
    axes = fig.subplots(1, 3)
    fig.subplots_adjust(left=0.068, right=0.965, top=0.755, bottom=0.204, wspace=0.28)
    dx, dy = np.diff(x)[0] / 2, -np.diff(y)[0] / 2
    extent = (x[0] - dx, x[-1] + dx, y[-1] - dy, y[0] + dy)
    for k, (label, layer) in enumerate(
        (
            ("A3   /   Seasonal Sen slope", "sen_a3"),
            ("A4   /   Annual Sen slope", "sen_a4"),
            ("A3   /   Fewest years in any month", "min_years"),
        )
    ):
        ax = axes[k]
        slope = k < 2
        image = np.where(shared, grids[layer], np.nan) if slope else grids[layer]
        cmap = (
            mpl.colormaps["RdBu_r" if slope else "viridis"]
            .resampled(256 if slope else 6)
            .with_extremes(bad="#a6b4c0")
        )
        a = ax.imshow(
            image,
            cmap=cmap,
            origin="upper",
            interpolation="nearest",
            vmin=-cap if slope else -0.5,
            vmax=cap if slope else 5.5,
            extent=extent,
            aspect=1 / np.cos(np.deg2rad(np.mean(y))),
            alpha=(codes > 0).astype(float),
        )
        ax.set_facecolor("#e6edf2")
        ax.spines[:].set_visible(False)
        ax.set_title(label, loc="left", fontsize=11, color=INK, weight="bold", pad=11)
        for axis, lo, hi, direction in (
            (ax.xaxis, *extent[:2], "W"),
            (ax.yaxis, *extent[2:], "N"),
        ):
            ticks = np.linspace(lo, hi, 5)[1::2]
            axis.set_ticks(ticks, labels=[f"{abs(z):.2f}°{direction}" for z in ticks])
        ax.tick_params(colors=MUTED, labelsize=8, length=0, pad=3)
        box = ax.get_position()
        cb = fig.colorbar(
            a,
            cax=fig.add_axes([box.x0 + 0.008, 0.125, box.width - 0.016, 0.019]),
            orientation="horizontal",
            extend="both" if slope else "neither",
            ticks=np.linspace(-cap, cap, 5) if slope else range(6),
        )
        cb.ax.tick_params(labelsize=8, length=2)
    fig.text(
        0.05,
        0.026,
        f"Blue denotes decreases, red increases. Slope colors stop at ±{cap:g} (rounded absolute P99, minimum 1). Gray marks excluded cells. Pale blue marks areas outside NYC.",
        color=MUTED,
        fontsize=9.5,
    )
    fig.savefig(output / "slopes.png", dpi=160)
    fig.clear()
    return cap


def export_trends(output, months, monthly, years, annual, codes, x, y):
    """Write the five-year study from filtered, aligned composites. NaN means absent."""
    expected = [date(y, m, 1) for y in _YEARS for m in range(1, 13)]
    if list(months) != expected or list(years) != expected[::12]:
        raise ValueError("expected every 2020–2024 month and year in order")
    x, y, monthly, annual = (
        np.asarray(v, dtype=float) for v in (x, y, monthly, annual)
    )
    codes = np.asarray(codes)
    for axis, step in ((x, 1 / 240), (y, -1 / 240)):
        if (
            axis.ndim != 1
            or axis.size < 2
            or not np.allclose(np.diff(axis), step, atol=1e-9, rtol=0)
        ):
            raise ValueError(
                "expected ascending x and descending y on the 15 arcsecond grid"
            )
    if (
        codes.shape != (len(y), len(x))
        or not np.isin(codes, [0, *NAMES]).all()
        or any(not (codes == k).any() for k in NAMES)
    ):
        raise ValueError("expected aligned NYC codes with all five boroughs")
    for arr, t in ((monthly, 60), (annual, 5)):
        if arr.shape != (t, *codes.shape) or (arr < 0).any() or np.isinf(arr).any():
            raise ValueError(
                "expected aligned nonnegative composites with NaN for missing values"
            )
    output = Path(output)
    if any(output.iterdir()):
        raise FileExistsError("trend output directory must be empty")
    a3 = monthly.reshape(5, 12, *codes.shape)
    grids = _spatial(a3, annual, codes)
    regions = {"NYC": codes > 0, **{v: codes == k for k, v in NAMES.items()}}
    tables = {
        k: [] for k in ("monthly", "annual", "estimates", "splits", "sensitivity")
    }
    for name, mask in regions.items():
        rows, yr, stats, diagnostic = _series(
            a3[:, :, mask], annual[:, mask], expected, name
        )
        tables["monthly"].extend(rows)
        tables["annual"].extend(yr)
        tables["estimates"].extend(stats)
        tables["splits"].append(diagnostic)
        tables["sensitivity"].extend(_sensitivity(name, mask, grids))
    cap = _draw(output, tables, grids, codes, x, y)
    for label, records in tables.items():
        write_table(output / f"{label}.csv", records)
    np.savez_compressed(output / "slopes.npz", x=x, y=y, codes=codes, **grids)
    summary = dict(
        period=["2020-01", "2024-12"],
        units="nW cm-2 sr-1 per year",
        rows={k: len(v) for k, v in tables.items()},
        city=tables["estimates"][:3],
        maps=dict(
            min_years_per_month=4,
            annual_years=5,
            shared_pixels=int(grids["matched"].sum()),
            color_limit=cap,
        ),
        scope="Exploratory. Permutation inference assumes exchangeable year blocks. Splits are descriptive only.",
    )
    (output / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf8"
    )
    return summary
