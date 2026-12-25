"""Export four native-grid maps, an A2 calendar and source-linked sample tables."""

import argparse
import csv
import json
import math
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from nltgrits import __version__
from nltgrits.cube import sha256
from nltgrits.small_area import extract

try:
    import matplotlib as mpl
    from matplotlib import dates as mdates
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    from nltgrits.plotting import (
        CATEGORIES,
        INK,
        MISSING,
        MUTED,
        ORANGE,
        TEAL,
        UNIT,
        map_key,
        map_panel,
        scale,
        sheet,
    )
except ModuleNotFoundError as exc:
    if exc.name != "matplotlib":
        raise
    raise SystemExit(
        'Install plotting dependencies with pip install -e ".[plot]"'
    ) from None

TITLES = [
    "At-sensor radiance",
    "Corrected radiance",
    "Monthly, all angles, snow-free",
    "Annual, all angles, snow-free",
]


def products_figure(data, name, bounds):
    fig = sheet(data, name, "Four views of nighttime light", 10, 11.9, "VNP46A1–A4")
    grid = fig.add_gridspec(
        2, 2, left=0.10, right=0.96, bottom=0.116, top=0.851, hspace=0.295, wspace=0.23
    )
    for i, (row, image) in enumerate(
        zip(data["products"], data["overview"], strict=True)
    ):
        ax = fig.add_subplot(grid[i // 2, i % 2])
        raster = map_panel(ax, data, image, bounds)
        period = row["range_start"]
        if period != row["range_end"]:
            period = f"{period}  –  {row['range_end']}"
        ax.annotate(
            f"{row['product'][-2:]}   {TITLES[i]}",
            xy=(0, 1),
            xycoords="axes fraction",
            xytext=(0, 25),
            textcoords="offset points",
            fontsize=12,
            weight="bold",
        )
        ax.annotate(
            period,
            xy=(0, 1),
            xycoords="axes fraction",
            xytext=(0, 8),
            textcoords="offset points",
            fontsize=10,
            color=MUTED,
        )
    map_key(fig, raster, bounds, y=0.71, extra=False)
    fig.legend(
        handles=[
            Line2D(
                [],
                [],
                ls="none",
                marker="o",
                mfc="white",
                mec=INK,
                label="Sample pixel",
            ),
            Patch(facecolor=MISSING, label="Missing radiance"),
        ],
        loc="lower left",
        bbox_to_anchor=(0.04, 0.002),
        frameon=False,
        handlelength=1,
        ncol=2,
        fontsize=9,
    )
    return fig


def slices_figure(data, name, bounds):
    n = len(data["points"])
    cols = min(n, 5)
    blocks = math.ceil(n / cols)
    width = max(10, 1.6 + 3.05 * cols)
    height = 2.5 + blocks * 7.1
    fig = sheet(data, name, "Daily retrievals and quality", width, height)
    grid = fig.add_gridspec(
        2 * blocks,
        cols,
        left=1.12 / width,
        right=1 - 0.34 / width,
        bottom=1.43 / height,
        top=1 - 1.45 / height,
        wspace=0.07,
        hspace=0.32,
    )
    for i, row in enumerate(data["regions"]):
        block, col = divmod(i, cols)
        a = fig.add_subplot(grid[2 * block, col])
        b = fig.add_subplot(grid[2 * block + 1, col])
        raster = map_panel(
            a, data, data["daily"][i], bounds, left=col == 0, bottom=False
        )
        map_panel(b, data, data["classes"][i], left=col == 0)
        a.set_title(row["date"], fontsize=11, weight="bold", pad=10)
        b.set_title(
            f"{row['hq_fraction']:.1%} high quality", fontsize=10, color=TEAL, pad=8
        )
        if not col:
            a.set_ylabel("Radiance", weight="bold", labelpad=8)
            b.set_ylabel("Pixel status", weight="bold", labelpad=8)
    map_key(fig, raster, bounds, y=0.86, extra=True)
    fig.text(
        0.05,
        1 - 0.99 / height,
        "One column per available date    /    Gray in the top row marks missing retrievals    /    ○  Sample pixel",
        fontsize=10,
        color=MUTED,
    )
    return fig


def series_figure(data, name):
    meta = data["meta"]
    dates = [date.fromisoformat(row["date"]) for row in data["points"]]
    start, end = (date.fromisoformat(meta[k]) for k in ("start", "end"))
    days = (end - start).days + 1
    fig = sheet(data, name, "Daily radiance and observation coverage", 13.5, 9.1)
    axes = fig.subplots(3, 1, sharex=True, gridspec_kw={"height_ratios": [1.2, 1, 1]})
    fig.subplots_adjust(left=0.09, right=0.96, bottom=0.115, top=0.79, hspace=0.54)
    fig.text(
        0.05,
        0.874,
        f"{start}  –  {end}     /     {len(dates)} of {days} dates in sample     /     "
        f"{days - len(dates)} without a local file",
        fontsize=11,
        color=MUTED,
    )
    x = mdates.date2num(dates)
    lo, hi = mdates.date2num([start, end])
    gaps = [
        (a + 0.5, b - 0.5)
        for a, b in zip([lo - 1, *x], [*x, hi + 1], strict=True)
        if b - a > 1
    ]
    for ax, title in zip(
        axes,
        [
            "Pixel radiance",
            "Median of high-quality pixels",
            "High-quality share of all window pixels",
        ],
        strict=True,
    ):
        ax.set_title(title, loc="left", fontsize=12, weight="bold", pad=10)
        ax.grid(axis="y", linewidth=0.7, color="#d8dfe5", zorder=0)
        ax.set_axisbelow(True)
        ax.tick_params(colors=MUTED, length=0, pad=7)
        for a, b in gaps:
            ax.axvspan(a, b, color="#f0f3f6", lw=0, zorder=-2)
        ax.set_xlim(lo - 0.85, hi + 0.85)
    if gaps:
        a, b = max(gaps, key=lambda g: g[1] - g[0])
        if b - a > 0.27 * (days + 1):
            label = (
                f"{int(b - a)} days without a local file"
                if b - a > 1
                else "No local file"
            )
            axes[0].text(
                (a + b) / 2,
                0.5,
                label,
                ha="center",
                va="center",
                color=MUTED,
                bbox=dict(facecolor="#f0f3f6", edgecolor="none", pad=3),
                transform=axes[0].get_xaxis_transform(),
            )
    for ax in axes[:2]:
        ax.set_ylabel(UNIT, fontsize=10, color=MUTED, labelpad=8)
    sym = [("o", TEAL, TEAL), ("o", INK, "white"), ("x", ORANGE, ORANGE)]
    handles = [
        Line2D([], [], marker=m, mfc=fc, mec=c, mew=1.8, ms=8, ls="none", label=label)
        for (m, c, fc), label in zip(sym, CATEGORIES[:3], strict=True)
    ]
    handles.append(Patch(facecolor="#f0f3f6", label="No local file"))
    axes[0].legend(
        handles=handles,
        loc="lower right",
        bbox_to_anchor=(1, 1),
        frameon=False,
        ncol=4,
        handletextpad=0.4,
        columnspacing=1.4,
        fontsize=10,
    )
    region = data["regions"]
    for t, row, stats in zip(x, data["points"], region, strict=True):
        val = row["ntl"]
        if val is None or val < 0:
            val = row["ntl_gap_filled"]
            category = 2
        else:
            category = 0 if row["high_quality"] else 1
        if val is not None and val >= 0:
            m, c, fc = sym[category]
            axes[0].plot(
                t, val, marker=m, mfc=fc, mec=c, mew=2, ms=9, ls="none", clip_on=False
            )
        if stats["hq_median"] is not None:
            axes[1].plot(
                t, stats["hq_median"], marker="D", color=INK, ms=7, clip_on=False
            )
        if days <= 32:
            for ax, v in zip(axes[:2], (val, stats["hq_median"]), strict=True):
                if v is not None and 0 <= v < 1000:
                    ax.annotate(
                        f"{v:.1f}",
                        (t, v),
                        xytext=(0, 9),
                        textcoords="offset points",
                        ha="center",
                        color=INK,
                        fontsize=8,
                    )
        if not stats["hq"]:
            axes[2].plot(t, 0, marker="_", ms=12, mew=3, color=TEAL, clip_on=False)
    for ax in axes[:2]:
        if not ax.lines:
            ax.text(
                0.5,
                0.24,
                "No qualifying values",
                transform=ax.transAxes,
                ha="center",
                color=MUTED,
            )
        ax.set_ylim(bottom=0, top=max(1, ax.get_ylim()[1] * 1.24))
    axes[2].bar(x, [r["hq_fraction"] * 100 for r in region], width=0.62, color=TEAL)
    axes[2].set_ylim(0, 100)
    axes[2].set_yticks([0, 25, 50, 75, 100], labels=["0%", "25%", "50%", "75%", "100%"])
    step = max(1, math.ceil((days - 1) / 8))
    ticks = np.arange(lo, hi + 1, step)
    if hi - ticks[-1] >= step * 0.65:
        ticks = np.append(ticks, hi)
    if len(dates) <= 8 and days <= 32 and start.year == end.year:
        axes[2].set_xticks(x)
        axes[2].xaxis.set_major_formatter(mdates.DateFormatter("%d\n%b"))
    else:
        axes[2].set_xticks(ticks)
        axes[2].xaxis.set_major_formatter(
            mdates.DateFormatter("%d %b" if start.year == end.year else "%d %b %Y")
        )
    p = meta["point"]
    fig.text(
        0.05,
        0.025,
        f"Pixel center  ({p['lon_center']:.6f}°, {p['lat_center']:.6f}°)     /     "
        f"Window  {region[0]['pixels']:,} pixels     /     Daily coverage varies",
        fontsize=10,
        color=MUTED,
    )
    return fig


def write_results(folder, data, args, index_meta):
    for file, key in [
        ("a2_point.csv", "points"),
        ("a2_region.csv", "regions"),
        ("products_at_point.csv", "products"),
    ]:
        records = data[key]
        with (folder / file).open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
    bounds = {"products": scale(data["overview"]), "a2_slices": scale(data["daily"])}
    with mpl.rc_context(
        {
            "font.family": "DejaVu Sans",
            "text.color": INK,
            "axes.labelcolor": INK,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "axes.spines.bottom": False,
        }
    ):
        for label, make in [
            ("products", products_figure),
            ("a2_slices", slices_figure),
            ("a2_series", series_figure),
        ]:
            fig = (
                make(data, args.name, bounds[label])
                if label in bounds
                else make(data, args.name)
            )
            fig.savefig(folder / f"{label}.png", dpi=180)
            fig.clear()
    report = {
        **data["meta"],
        "name": args.name,
        "software_version": __version__,
        "index_sha256": index_meta["index_sha256"],
        "index_format": index_meta["format"],
        "index_software_version": index_meta.get("software_version"),
        "python": sys.version.split()[0],
        "matplotlib": mpl.__version__,
        "numpy": np.__version__,
        "calendar_days": (args.end - args.start).days + 1,
        "a2_dates": [row["date"] for row in data["points"]],
        "point_hq_days": sum(row["high_quality"] for row in data["points"]),
        "extent_west_east_south_north": list(data["extent"]),
        "classes": CATEGORIES,
        "hq_rule": "Finite nonnegative A2 retrieval with Mandatory_Quality_Flag == 0",
        "scales": bounds,
        "outputs": {p.name: sha256(p) for p in sorted(folder.iterdir())},
    }
    (folder / "run.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New directory")
    parser.add_argument(
        "--point", nargs=2, type=float, metavar=("LON", "LAT"), required=True
    )
    parser.add_argument(
        "--bbox", nargs=4, type=float, metavar=("W", "S", "E", "N"), required=True
    )
    parser.add_argument(
        "--start", type=date.fromisoformat, required=True, help="A1 and first A2 label"
    )
    parser.add_argument(
        "--end", type=date.fromisoformat, required=True, help="Last A2 calendar day"
    )
    parser.add_argument("--month", required=True, help="A3 calendar month, YYYY-MM")
    parser.add_argument("--year", type=int, required=True, help="A4 calendar year")
    parser.add_argument("--name", default="", help="Short area label in the figures")
    args = parser.parse_args()
    try:
        target = args.output.absolute()
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"output already exists: {target}")
        month = date.fromisoformat(args.month + "-01")
        index_meta = json.loads(
            (args.index / "release.json").read_text(encoding="utf-8")
        )
        data = extract(
            args.index, args.point, args.bbox, args.start, args.end, month, args.year
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent, prefix=".small-area-") as tmp:
            folder = Path(tmp) / "results"
            folder.mkdir()
            write_results(folder, data, args, index_meta)
            folder.rename(target)
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))
    print(target / "run.json")


if __name__ == "__main__":
    main()
