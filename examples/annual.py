"""Export single-year A2 maps, daily records, paired changes and an offline viewer."""

import argparse
import base64
import gzip
import json
import sys
from calendar import month_abbr
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import zarr

from nltgrits.annual import build_window, write_table
from nltgrits.annual_stats import summarize
from nltgrits.blackmarble import GAP, QA, RAD
from nltgrits.cube import checksums, sha256
from nltgrits.locking import writer_lock

try:
    import matplotlib as mpl
    from matplotlib import dates as mdates
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.ticker import PercentFormatter

    from nltgrits.plotting import (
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
        'Install the optional plotting extra with pip install -e ".[plot]"'
    ) from None

PALE = "#eef1f5"
PURPLE = "#70569a"


def _axes(ax, title):
    ax.set_title(title, loc="left", color=INK, fontsize=12, pad=12, weight="bold")
    ax.tick_params(labelsize=9, length=0, pad=6, colors=MUTED)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=MISSING, lw=0.6)
    for spine in ax.spines.values():
        spine.set_visible(False)


def _series(data, stats, name):
    rows = data["daily"]
    year = data["meta"]["year"]
    pos = data["meta"]["point"]
    fig = sheet(data, name, "Daily light and observation quality", 13, 9.1)
    n_hq = sum(r["high_quality"] is True for r in rows)
    flags = [r for r in stats["anomalies"] if r["candidate"]]
    fig.text(
        0.05,
        0.875,
        f"{year}     /     {len(data['days'])} source dates     /     {n_hq} high-quality days at the sample pixel     /     {len(flags)} candidate outliers",
        color=MUTED,
        fontsize=11,
    )
    grid = fig.add_gridspec(
        3,
        1,
        left=0.085,
        right=0.965,
        bottom=0.12,
        top=0.793,
        hspace=0.56,
        height_ratios=[1.5, 1, 0.8],
    )
    a, b, c = [fig.add_subplot(grid[i]) for i in range(3)]
    dates = mdates.date2num([date.fromisoformat(r["date"]) for r in rows])
    for k, (ax, title) in enumerate(
        zip(
            (a, b, c),
            (
                "Sample pixel",
                "Daily median of high-quality pixels",
                "High-quality share of the full window",
            ),
            strict=True,
        )
    ):
        _axes(ax, title)
        ax.set_xlim(dates[0] - 0.5, dates[-1] + 0.5)
        ax.set_xticks([date(year, m, 15) for m in range(1, 13)], list(month_abbr)[1:])
        ax.tick_params(labelbottom=k == 2)
        for x, row in zip(dates, rows, strict=True):
            if not row["source"]:
                ax.axvspan(x - 0.5, x + 0.5, color=PALE, zorder=-3, lw=0)
        ax.set_ylabel(UNIT if k < 2 else "Pixels", fontsize=9, color=MUTED, labelpad=8)
        ax.set_ylim(bottom=0, auto=True)
    for label, color, marker, kind in [
        ("High quality", TEAL, "o", "hq"),
        ("Other retrieval", INK, "o", "other"),
        ("Gap-filled only", PURPLE, "x", "gap"),
    ]:
        xy = []
        for x, row in zip(dates, rows, strict=True):
            val = row["ntl"]
            if not row["source"]:
                continue
            if val is not None and val >= 0:
                current = "hq" if row["high_quality"] else "other"
            elif row["ntl_gap_filled"] is not None and row["ntl_gap_filled"] >= 0:
                val = row["ntl_gap_filled"]
                current = "gap"
            else:
                continue
            if current == kind:
                xy.append((x, val))
        a.plot(
            [x for x, _ in xy],
            [y for _, y in xy],
            marker=marker,
            ls="none",
            ms=4,
            color=color,
            mfc="none" if kind == "other" else color,
            mew=0.85,
            label=label,
            clip_on=False,
        )
    a.plot(
        [date.fromisoformat(r["date"]) for r in flags],
        [r["raw"] for r in flags],
        "o",
        mfc="none",
        mec=ORANGE,
        mew=1.35,
        ms=8,
        label="Candidate",
        clip_on=False,
    )
    handles = a.get_legend_handles_labels()[0] + [
        Patch(facecolor=PALE, label="No source")
    ]
    a.legend(
        handles=handles,
        loc="lower right",
        bbox_to_anchor=(1, 1.011),
        ncol=5,
        frameon=False,
        fontsize=9,
        handlelength=1.1,
        columnspacing=1.25,
    )
    b.plot(dates, [r["hq_median"] for r in rows], "o", color=INK, ms=3, clip_on=False)
    c.bar(
        dates,
        [r["hq_fraction"] if r["source"] else np.nan for r in rows],
        width=0.83,
        color=TEAL,
    )
    c.set_ylim(0, 1)
    c.yaxis.set_major_formatter(PercentFormatter(1))
    for ax in (a, b):
        ax.set_ylim(0, max(1, ax.get_ylim()[1] * 1.06))
    fig.text(
        0.05,
        0.032,
        f"Pixel center  ({pos['lon_center']:.6f}°, {pos['lat_center']:.6f}°)     /     Circles in orange mark values for review. Daily coverage varies.",
        color=MUTED,
        fontsize=10,
    )
    return fig


def _maps(data, stats, name, bounds):
    year = data["meta"]["year"]
    fig = sheet(data, name, "Monthly medians of daily A2 radiance", 13, 12.4)
    fig.text(
        0.05,
        0.915,
        f"{year}    /    At least 5 high-quality days per pixel, including both halves of the month. Gray marks excluded pixels.",
        color=MUTED,
    )
    grid = fig.add_gridspec(
        3, 4, top=0.854, bottom=0.118, left=0.085, right=0.96, wspace=0.15, hspace=0.34
    )
    for k, (info, image) in enumerate(
        zip(stats["monthly"], stats["monthly_maps"], strict=True)
    ):
        ax = fig.add_subplot(grid[k // 4, k % 4])
        raster = map_panel(ax, data, image, bounds, left=k % 4 == 0, bottom=k >= 8)
        ax.set_title(month_abbr[k + 1], loc="left", weight="bold", fontsize=12, pad=9)
        ax.set_title(
            f"{info['eligible_fraction']:.1%} eligible",
            loc="right",
            color=TEAL,
            fontsize=9,
            pad=9,
        )
    map_key(fig, raster, bounds, y=0.65, extra=False)
    fig.text(
        0.05,
        0.009,
        "Ring = sample pixel     /     Each map uses the same display scale. These summaries are derived from A2 daily files.",
        color=MUTED,
        fontsize=9,
    )
    return fig


def _comparison(data, stats, name):
    year = data["meta"]["year"]
    fig = sheet(data, name, "Month-to-month changes on common pixels", 13, 9)
    fig.text(
        0.05,
        0.87,
        f"{year}    /    For each adjacent pair, subtract the earlier monthly median from the later one at each shared pixel.",
        color=MUTED,
    )
    grid = fig.add_gridspec(
        3,
        1,
        left=0.093,
        right=0.966,
        bottom=0.137,
        top=0.776,
        hspace=0.65,
        height_ratios=(1, 1.3, 0.8),
    )
    a, b, c = [fig.add_subplot(grid[i]) for i in range(3)]
    _axes(a, "Monthly median across eligible pixels")
    _axes(b, "Median of paired pixel differences")
    _axes(c, "Share of pixels eligible in both months")
    a.set_ylabel(UNIT, fontsize=9, color=MUTED)
    b.set_ylabel(UNIT, fontsize=9, color=MUTED)
    a.set_xticks(range(1, 13), list(month_abbr)[1:])
    a.set_xlim(0.5, 12.5)
    a.plot(
        range(1, 13),
        [r["region_median"] for r in stats["monthly"]],
        "o",
        ms=6,
        color=INK,
        clip_on=False,
    )
    a.set_ylim(0, max(1, a.get_ylim()[1] * 1.18))
    b.axhline(0, color=MUTED, lw=0.8)
    handles = []
    for threshold, color, marker, offset in [
        (3, PURPLE, "v", -0.18),
        (5, TEAL, "o", 0),
        (8, ORANGE, "^", 0.18),
    ]:
        values = [r for r in stats["pairs"] if r["threshold"] == threshold]
        x = np.arange(11) + offset
        for ax, field in [(b, "median_change"), (c, "common_fraction")]:
            ax.plot(
                x,
                [v[field] for v in values],
                marker=marker,
                ls="none",
                color=color,
                ms=6,
                clip_on=False,
            )
        handles.append(
            Line2D(
                [],
                [],
                marker=marker,
                ls="none",
                color=color,
                label=f"≥ {threshold} days",
            )
        )
    b.legend(
        handles=handles,
        ncol=3,
        loc="lower right",
        bbox_to_anchor=(1, 1.01),
        handlelength=1,
        frameon=False,
        fontsize=9,
    )
    for ax in [b, c]:
        ax.set_xlim(-0.5, 10.5)
        ax.set_xticks(
            range(11),
            [f"{month_abbr[k]}–{month_abbr[k + 1]}" for k in range(1, 12)],
            fontsize=8.5,
        )
    c.set_ylim(0, 1)
    c.yaxis.set_major_formatter(PercentFormatter(1))
    fig.text(
        0.05,
        0.035,
        "Top row uses ≥ 5 days. All thresholds require observations on days 1–15 and 16–end. No common pixels means no paired estimate.",
        fontsize=9.5,
        color=MUTED,
    )
    return fig


def _viewer(folder, data, stats, name, bounds):
    def pack(array, dtype):
        raw = np.asarray(array, dtype=dtype).tobytes(order="C")
        return base64.b64encode(gzip.compress(raw, compresslevel=4, mtime=0)).decode(
            "ascii"
        )

    cube = zarr.open_group(folder / "cube.zarr", mode="r")
    study = dict(
        meta=data["meta"],
        name=name,
        dates=list(map(str, data["days"])),
        bounds=bounds,
        radiance_fill=cube[RAD].attrs["source_fill_value"],
        colors=mpl.colormaps["inferno"](np.linspace(0, 1, 256), bytes=True)[
            :, :3
        ].tolist(),
        arrays=dict(
            rad=pack(data["rad"], "<f4"),
            gap=pack(cube[GAP][:], "<f4"),
            qa=pack(cube[QA][:], "u1"),
            maps=pack(stats["monthly_maps"], "<f4"),
        ),
    )
    page = Path(__file__).with_name("annual_viewer.html").read_text("utf-8")
    payload = json.dumps(study, separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )
    (folder / "viewer.html").write_text(
        page.replace("@@STUDY@@", payload), encoding="utf-8"
    )


def export(folder, args, roots):
    data = build_window(args.manifest, roots, folder, args.year, args.point, args.bbox)
    meta = data["meta"]
    data["extent"] = meta["extent_west_east_south_north"]
    p = meta["point"]
    stats = summarize(
        args.year,
        data["days"],
        data["rad"],
        data["classes"] == 0,
        (p["window_row"], p["window_col"]),
    )
    for table in ("monthly", "pairs", "daily_pairs", "anomalies"):
        write_table(folder / f"{table}.csv", stats[table])
    bounds = scale(stats["monthly_maps"])
    with mpl.rc_context(
        {
            "font.family": "DejaVu Sans",
            "text.color": INK,
            "axes.labelcolor": INK,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.bottom": False,
            "axes.spines.left": False,
        }
    ):
        for key, make in (
            ("series", _series),
            ("comparison", _comparison),
            ("months", _maps),
        ):
            fig = (
                make(data, stats, args.name, bounds)
                if key == "months"
                else make(data, stats, args.name)
            )
            fig.savefig(folder / f"{key}.png", dpi=160)
            fig.clear()
    viewer_bounds = bounds
    if bounds["ticks"] is not None:
        # Sparse manifests can have daily retrievals yet no eligible monthly cells.
        viewer_bounds = scale(data["rad"][data["classes"] < 2])
    _viewer(folder, data, stats, args.name, viewer_bounds)
    report = dict(
        **meta,
        name=args.name,
        calendar_days=len(data["daily"]),
        python=sys.version.split()[0],
        matplotlib=mpl.__version__,
        numpy=np.__version__,
        zarr=zarr.__version__,
        point_hq_days=sum(r["high_quality"] is True for r in data["daily"]),
        hq_pixel_days=int(stats["hq_days"].sum()),
        point_scored=sum(r["status"] == "scored" for r in stats["anomalies"]),
        point_candidates=[r["date"] for r in stats["anomalies"] if r["candidate"]],
        hq_rule="Finite nonnegative retrieval with Mandatory_Quality_Flag == 0",
        monthly_rule="Median of >=5 HQ days, with days 1–15 and 16–end both present. Paired sensitivity at 3, 5 and 8.",
        screening_rule="HQ only. Other HQ dates within ±28 days in this year, n>=10 and both sides. Absolute deviation >3.5 * 1.4826 * MAD, MAD>0.",
        display_scale=bounds,
        viewer_scale=viewer_bounds,
        window_checksums="checksums.json",
        outputs=checksums(folder),
    )
    run = folder / "run.json"
    run.write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    hashes = {**report["outputs"], run.name: sha256(run)}
    (folder / report["window_checksums"]).write_text(
        json.dumps(hashes, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--root", action="append", required=True, metavar="ALIAS=PATH")
    parser.add_argument("--year", required=True, type=int)
    parser.add_argument(
        "--point", nargs=2, type=float, required=True, metavar=("LON", "LAT")
    )
    parser.add_argument(
        "--bbox",
        nargs=4,
        type=float,
        required=True,
        metavar=("WEST", "SOUTH", "EAST", "NORTH"),
    )
    parser.add_argument("--name", default="")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if (
        not 1 <= args.year <= 9999
        or len(args.name) > 18
        or (args.name and not args.name.isprintable())
    ):
        parser.error(
            "use a valid year and a short printable name (up to 18 characters)"
        )
    roots = {}
    for arg in args.root:
        alias, _, path = arg.partition("=")
        if not alias or not path or alias in roots:
            parser.error("expected unique --root ALIAS=PATH")
        roots[alias] = Path(path)
    out = args.output
    try:
        with writer_lock(out.with_name(f".{out.name}.lock")):
            if out.exists() or out.is_symlink():
                raise FileExistsError(out)
            with TemporaryDirectory(dir=out.parent, prefix=".report-") as tmp:
                folder = Path(tmp) / "annual"
                export(folder, args, roots)
                folder.rename(out)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(out / "run.json")


if __name__ == "__main__":
    main()
