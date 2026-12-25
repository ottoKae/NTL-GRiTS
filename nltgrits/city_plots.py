"""NYC quality maps and time series from the same records as the CSV exports."""

from calendar import month_abbr
from collections import defaultdict
from datetime import date

import matplotlib as mpl
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import ListedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from .boroughs import NAMES
from .plotting import INK, MISSING, MUTED, ORANGE, TEAL, UNIT

_BLUE = "#385ea1"
_OUTSIDE = "#e7eef2"
_RULES = (("hq", "High quality (HQ)", TEAL), ("snow_free", "Snow-free HQ", ORANGE))
_ELIGIBLE = "Monthly pixels need ≥5 valid days, including days 1–15 and 16–end."


def _page(year, title, note, width, height):
    fig = Figure(figsize=(width, height), facecolor="white")
    FigureCanvasAgg(fig)
    for gap, label, size, color, weight in (
        (
            0.30,
            f"NASA BLACK MARBLE    /    VNP46A2    /    NEW YORK CITY    /    {year}",
            10,
            TEAL,
            "bold",
        ),
        (0.70, title, 20, INK, "bold"),
        (1.01, note, 10.5, MUTED, "normal"),
    ):
        fig.text(
            0.05, 1 - gap / height, label, fontsize=size, color=color, weight=weight
        )
    return fig


def _map(ax, extent, field, cmap, low, high):
    w, e, s, n = extent
    raster = ax.imshow(
        field,
        origin="upper",
        interpolation="nearest",
        extent=extent,
        aspect=1 / np.cos(np.radians((n + s) / 2)),
        cmap=cmap,
        vmin=low,
        vmax=high,
    )
    for axis, low, high, suffix in ((ax.xaxis, w, e, "W"), (ax.yaxis, s, n, "N")):
        ticks = np.linspace(low, high, 5)[1::2]
        axis.set_ticks(ticks, labels=[f"{abs(x):.2f}°{suffix}" for x in ticks])
    ax.tick_params(length=0, labelsize=8, pad=4, colors=MUTED)
    return raster


def _quality(year, extent, codes, layers):
    fig = _page(
        year,
        "Observation quality across New York",
        f"{layers['source_days']} source dates across {layers['calendar_days']} calendar days. Counts cover the full window. Each bar shows days. The two HQ maps share a scale.",
        15,
        10,
    )
    grid = fig.add_gridspec(
        2, 4, left=0.069, right=0.97, top=0.836, bottom=0.166, wspace=0.31, hspace=0.55
    )
    boroughs = ListedColormap(
        [_OUTSIDE, "#755397", "#4188bb", TEAL, "#c98527", "#b55259"]
    )
    ax = fig.add_subplot(grid[0, 0])
    _map(ax, extent, codes, boroughs, -0.5, 5.5)
    ax.set_title("Boroughs by pixel center", loc="left")
    w, e, s, n = extent
    for k in NAMES:
        y, x = np.where(codes == k)
        if len(x):
            near = np.argmin((x - x.mean()) ** 2 + (y - y.mean()) ** 2)
            ax.text(
                w + (e - w) * (x[near] + 0.5) / codes.shape[1],
                n - (n - s) * (y[near] + 0.5) / codes.shape[0],
                str(k),
                color="white",
                weight="bold",
                ha="center",
                va="center",
                bbox=dict(
                    boxstyle="circle,pad=0.2", facecolor=INK, edgecolor="white", lw=0.8
                ),
            )
    panels = (
        ("hq_days", "High-quality days"),
        ("snow_free_days", "Snow-free HQ days"),
        ("snow_days", "HQ with snow or ice"),
        ("gap_only_days", "Gap-filled only"),
        ("longest_gap", "Longest run without HQ"),
        ("cloud_days", "Cloudy or probably cloudy"),
        ("water_days", "Water background"),
    )
    for i, (key, title) in enumerate(panels, 1):
        ax = fig.add_subplot(grid[i // 4, i % 4])
        scale = layers["hq_days"] if key == "snow_free_days" else layers[key]
        hi = max(1, int(scale.max()))
        raster = _map(ax, extent, layers[key], "viridis", 0, hi)
        ax.set_title(title, loc="left")
        bar = fig.colorbar(
            raster,
            cax=ax.inset_axes([0, -0.145, 1, 0.03]),
            orientation="horizontal",
            ticks=np.unique(np.linspace(0, hi, 4).round()),
        )
        bar.ax.tick_params(length=0, labelsize=8, colors=MUTED)
    fig.text(
        0.05,
        0.069,
        "      ".join(f"{k}   {name}" for k, name in NAMES.items()),
        weight="bold",
    )
    fig.text(
        0.05,
        0.035,
        "Runs include days without a file. Cloud and water labels come from the daily cloud mask. Background classes can disagree with administrative boundaries.",
        color=MUTED,
    )
    return fig


def _change(year, extent, codes, maps):
    # Take the intersection before subtraction to isolate changes in the snow rule.
    shared = (codes > 0) & np.isfinite(maps[:, 10:12]).all(axis=(0, 1))
    changes = maps[:, 11] - maps[:, 10]
    values = changes[:, shared]
    cap = max(1.0, np.ceil(np.percentile(abs(values), 99))) if values.size else 1.0
    fig = _page(
        year,
        "November to December, pixel by pixel",
        f"December minus November monthly median in {UNIT}.     {shared.sum():,} of {(codes > 0).sum():,} borough pixels qualify in both months under both rules.",
        13,
        8.6,
    )
    grid = fig.add_gridspec(
        1, 2, left=0.075, right=0.95, bottom=0.215, top=0.80, wspace=0.19
    )
    cmap = mpl.colormaps["RdBu_r"].with_extremes(bad="#8998a9")
    for i, (_, name, color) in enumerate(_RULES):
        ax = fig.add_subplot(grid[i])
        raster = _map(ax, extent, np.where(shared, changes[i], np.nan), cmap, -cap, cap)
        raster.set_alpha((codes > 0).astype(float))
        ax.set_facecolor(_OUTSIDE)
        ax.set_title(name, loc="left", color=color)
        label = (
            f"Median   {np.median(values[i]):+.2f}"
            if values.size
            else "No matched pixels"
        )
        ax.set_title(label, loc="right", fontsize=10, color=MUTED)
    bar = fig.colorbar(
        raster,
        cax=fig.add_axes([0.24, 0.123, 0.52, 0.019]),
        orientation="horizontal",
        extend="both",
    )
    bar.ax.tick_params(labelsize=9, colors=MUTED)
    fig.text(
        0.05,
        0.05,
        f"Blue   decrease    /    Red   increase    /    Dark gray   excluded    /    Light gray   outside boroughs    /    Color limits ±{cap:g} (rounded absolute P99).",
        color=MUTED,
        fontsize=9.5,
    )
    return fig


def _grid(ax, dates, label):
    ax.grid(axis="y", color=MISSING, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.set_xticks(dates, [month_abbr[i] for i in (1, 4, 7, 10)])
    ax.tick_params(length=0, labelsize=8.5, colors=MUTED, labelbottom=label, pad=5)


def _districts(year, stats):
    fig = _page(
        year,
        "Five boroughs through the year",
        f"Radiance in {UNIT}.   {_ELIGIBLE}   Pale daily bands mark dates without a source file.",
        15.6,
        11.3,
    )
    grid = fig.add_gridspec(
        5,
        4,
        left=0.151,
        right=0.97,
        top=0.80,
        bottom=0.123,
        wspace=0.28,
        hspace=0.32,
        width_ratios=(1.0, 1.0, 1.35, 1.35),
    )
    start = date(year, 1, 1)
    ticks = [(date(year, m, 1) - start).days for m in (1, 4, 7, 10)]
    groups = defaultdict(list)
    for table in ("daily", "monthly", "pairs"):
        for r in stats[table]:
            if r["region"] in NAMES.values() and r.get("threshold", 5) == 5:
                groups[table, r["region"], r["mode"]].append(r)
    columns = []
    for j, name in enumerate(NAMES.values()):
        axes = [
            fig.add_subplot(grid[j, i], sharey=columns[i] if j else None)
            for i in range(4)
        ]
        if not j:
            columns = axes
            for ax, title in zip(
                axes,
                (
                    "Monthly median",
                    "Monthly change",
                    "Daily median  /  HQ",
                    "Daily coverage  /  HQ",
                ),
                strict=True,
            ):
                ax.set_title(title, loc="left", pad=12)
        monthly, pairs, daily, coverage = axes
        for ax in axes:
            _grid(ax, [1, 4, 7, 10] if ax in axes[:2] else ticks, j == 4)
        for i, (key, label, color) in enumerate(_RULES):
            m = groups["monthly", name, key]
            p = groups["pairs", name, key]
            monthly.plot(
                range(1, 13),
                [r["matched_fixed_median"] for r in m],
                color=color,
                marker="o" if not i else "s",
                ms=4,
                ls="--" if i else "-",
                lw=1.2,
                label=label,
                mfc="white" if i else color,
            )
            pairs.plot(
                np.arange(2, 13) + (i - 0.5) * 0.28,
                [r["matched_change"] for r in p],
                color=color,
                marker="o" if not i else "s",
                ms=4,
                ls="none",
            )
        monthly.set_xlim(0.5, 12.5)
        pairs.set_xlim(0.5, 12.5)
        pairs.axhline(0, color=MUTED, lw=0.7, zorder=1)
        day = groups["daily", name, "hq"]
        xx = np.arange(len(day))
        daily.scatter(
            xx, np.asarray([r["median"] for r in day], float), s=4, c=TEAL, linewidths=0
        )
        coverage.bar(
            xx, np.asarray([r["fraction"] for r in day], float), width=1, color=TEAL
        )
        coverage.set_ylim(0, 1)
        coverage.set_yticks([0, 0.5, 1])
        coverage.yaxis.set_major_formatter(PercentFormatter(1))
        for ax in (daily, coverage):
            ax.set_xlim(-0.5, len(xx) - 0.5)
            for x, r in enumerate(day):
                if not r["source"]:
                    ax.axvspan(x - 0.5, x + 0.5, color=MISSING, lw=0, zorder=-1)
        y = monthly.get_position().y0 + 0.055
        counts = [r["matched_pixels"] for r in p]
        fig.text(0.03, y + 0.02, name, fontsize=11.5, weight="bold")
        fig.text(
            0.03,
            y - 0.004,
            f"Fixed   {m[0]['matched_fixed_pixels']:,}",
            fontsize=9,
            color=MUTED,
        )
        fig.text(
            0.03,
            y - 0.024,
            f"Paired   {min(counts):,}–{max(counts):,}",
            fontsize=9,
            color=MUTED,
        )
    for ax in (columns[0], columns[2]):
        ax.set_ylim(0, max(1, ax.get_ylim()[1]))
    fig.legend(
        *columns[0].get_legend_handles_labels(),
        loc="upper left",
        bbox_to_anchor=(0.041, 0.894),
        frameon=False,
        ncol=2,
    )
    fig.text(
        0.05,
        0.05,
        "Fixed   pixels eligible in all 12 months under both rules.    Paired   range of shared pixel counts by month pair, also matched across rules.",
        color=MUTED,
    )
    fig.text(
        0.05,
        0.025,
        "Change is the median pixel difference from the previous month. Daily summaries use that day’s HQ pixels. Coverage uses all borough pixels as denominator.",
        color=MUTED,
    )
    return fig


def _sites(year, stats, sites):
    rows = defaultdict(list)
    for row in stats["monthly"]:
        if row["mode"] == "hq":
            rows[row["region"]].append(row)
    size = (len(sites) + 1) // 2
    height = 3.3 + size * 1.9
    fig = _page(
        year,
        "Monthly light at three neighborhood scales",
        f"Monthly HQ medians in {UNIT}.   {_ELIGIBLE}   Neighborhoods can straddle land types.",
        14,
        height,
    )
    top = 1 - 2.1 / height
    grid = fig.add_gridspec(
        size,
        2,
        left=0.085,
        right=0.96,
        top=top,
        bottom=0.97 / height,
        hspace=0.65,
        wspace=0.20,
    )
    max_y = 0
    x = np.arange(1, 13)
    for j, site in enumerate(sites):
        ax = fig.add_subplot(grid[j // 2, j % 2])
        key = site["id"]
        ax.set_title(
            f"{site['category']}    /    {site['label']}",
            loc="left",
            fontsize=10.6,
            pad=10,
        )
        n = sum(r["median"] is not None for r in rows[key])
        ax.set_title(f"Center   {n}/12", loc="right", fontsize=9, color=MUTED, pad=10)
        _grid(ax, [1, 4, 7, 10], True)
        ax.set_xticks(x, list(month_abbr)[1:])
        ax.set_xlim(0.5, 12.5)
        for suffix, label, offset, marker, color in (
            ("", "Center", -0.15, "o", TEAL),
            ("_3x3", "3 × 3", 0, "s", ORANGE),
            ("_5x5", "5 × 5", 0.15, "^", _BLUE),
        ):
            cell = rows[key + suffix]
            y = [r["median"] for r in cell]
            ax.plot(
                x + offset,
                y,
                ls="none",
                marker=marker,
                ms=4.6,
                color=color,
                label=label,
            )
            if suffix == "_5x5":
                ax.vlines(
                    x + offset,
                    np.asarray([r["q25"] for r in cell], float),
                    np.asarray([r["q75"] for r in cell], float),
                    color=color,
                    lw=1.3,
                    zorder=1,
                )
            max_y = max(max_y, *(r["q75"] or 0 for r in cell))
    ticks = [i for i in (0, 5, 25, 100, 500, 2000, 10000) if i <= max_y]
    for ax in fig.axes:
        ax.set_yscale("asinh", linear_width=4.0)
        ax.set_yticks(ticks, labels=[str(i) for i in ticks])
        ax.set_ylim(-0.9, max(1, max_y * 1.35))
        ax.minorticks_off()
    fig.legend(
        *fig.axes[0].get_legend_handles_labels(),
        loc="upper left",
        bbox_to_anchor=(0.041, 1 - 1.13 / height),
        frameon=False,
        ncol=3,
    )
    fig.text(
        0.05,
        0.37 / height,
        "Common asinh scale, linear near zero. Blue intervals span the middle 50% of qualifying pixel medians in each 5 × 5 window. Missing estimates are blank.",
        color=MUTED,
    )
    return fig


def draw(folder, year, extent, codes, layers, stats, sites):
    """Render four PNGs from pixel counts and matching region summaries."""
    with mpl.rc_context(
        {
            "font.family": "DejaVu Sans",
            "text.color": INK,
            "axes.titlecolor": INK,
            "axes.titlesize": 11,
            "axes.titleweight": "bold",
            "axes.titlepad": 9,
            "axes.spines.top": False,
            "axes.spines.bottom": False,
            "axes.spines.left": False,
            "axes.spines.right": False,
        }
    ):
        for name, make, args in (
            ("quality", _quality, (extent, codes, layers)),
            ("districts", _districts, (stats,)),
            ("sites", _sites, (stats, sites)),
            ("change", _change, (extent, codes, stats["maps"])),
        ):
            fig = make(year, *args)
            fig.savefig(folder / f"{name}.png", dpi=160)
            fig.clear()
