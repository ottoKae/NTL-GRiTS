"""Retrospective checks for the 2024 NYC point, including spatial support."""

import csv
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import h5py
import numpy as np
import zarr

from .annual import write_table
from .blackmarble import (
    GROUP,
    QA,
    RAD,
    high_quality,
    read_grid,
    schema,
    temporal_metadata,
)
from .cube import checksums, sha256
from .inventory import BASE, parse_granule

_WIDTHS = (21, 28, 42)
_CENTER = (2, 2)
_A1 = {
    "a1_hour": "UTC_Time",
    "a1_radiance": "DNB_At_Sensor_Radiance",
    "a1_dnb_qa": "QF_DNB",
    "a1_cloud": "QF_Cloud_Mask",
    "sensor_zenith": "Sensor_Zenith",
    "sensor_azimuth": "Sensor_Azimuth",
    "solar_zenith": "Solar_Zenith",
    "glint_angle": "Glint_Angle",
    "moon_zenith": "Lunar_Zenith",
    "moon_azimuth": "Lunar_Azimuth",
    "moon_phase_angle": "Moon_Phase_Angle",
    "moon_percent": "Moon_Illumination_Fraction",
}
_A2 = {
    "a2_radiance": RAD,
    "a2_qa": QA,
    "a2_cloud": "QF_Cloud_Mask",
    "a2_snow": "Snow_Flag",
    "lunar_irradiance": "DNB_Lunar_Irradiance",
}


def _score(values, source, i, width):
    """Score a single pixel on the true calendar. Gaps remain NaN."""
    out = dict(
        raw=None,
        before_days=None,
        after_days=None,
        before_median=None,
        after_median=None,
        baseline_days=None,
        baseline_median=None,
        mad=None,
        score=None,
        candidate=None,
    )
    if not np.isfinite(values[i]):
        return dict(out, status="not_hq" if source[i] else "no_source")
    left = values[max(0, i - width) : i]
    right = values[i + 1 : i + 1 + width]
    left, right = left[np.isfinite(left)], right[np.isfinite(right)]
    n = len(left) + len(right)
    out.update(
        raw=float(values[i]),
        before_days=len(left),
        after_days=len(right),
        before_median=float(np.median(left)) if left.size else None,
        after_median=float(np.median(right)) if right.size else None,
        baseline_days=n,
    )
    if n < 10:
        return dict(out, status="insufficient_baseline")
    if not len(left) or not len(right):
        return dict(out, status="one_sided")
    ref = np.concatenate((left, right))
    med = float(np.median(ref))
    mad = float(np.median(np.abs(ref - med)))
    out.update(baseline_median=med, mad=mad)
    if mad == 0:
        return dict(out, status="zero_mad")
    score = (float(values[i]) - med) / (1.4826 * mad)
    return dict(out, status="scored", score=score, candidate=abs(score) > 3.5)


def _run(scores, i):
    """Only consecutive scored calendar dates establish observed persistence."""
    first = last = i

    def same(k):
        return scores[k]["candidate"] and scores[k]["score"] * scores[i]["score"] > 0

    while first > 0 and same(first - 1):
        first -= 1
    while last + 1 < len(scores) and same(last + 1):
        last += 1
    return dict(
        observed_run_days=last - first + 1,
        left_censored=first == 0 or scores[first - 1]["candidate"] is None,
        right_censored=last + 1 == len(scores) or scores[last + 1]["candidate"] is None,
    )


def _support(scored, radius):
    """Count same-direction anomalies against each pixel's own reference."""
    selected = [
        s for (r, c), s in scored.items() if max(abs(r - 2), abs(c - 2)) <= radius
    ]
    valid = [v for v in selected if v["status"] == "scored"]
    center = scored[_CENTER]
    sign = center["score"]
    coherent = None
    if sign is not None:
        coherent = sum(
            1
            for v in valid
            if v is not center and v["candidate"] and v["score"] * sign > 0
        )

    def middle(values):
        return float(np.median(values)) if values else None

    return dict(
        side=2 * radius + 1,
        hq_pixels=sum(v["raw"] is not None for v in selected),
        scored_pixels=len(valid),
        scored_neighbors=len(valid) - int(sign is not None),
        same_direction_neighbors=coherent,
        median_hq=middle([v["raw"] for v in selected if v["raw"] is not None]),
        median_of_pixel_deltas=middle([v["raw"] - v["baseline_median"] for v in valid]),
        target_minus_before=middle([v["raw"] - v["before_median"] for v in valid]),
        after_minus_before=middle(
            [v["after_median"] - v["before_median"] for v in valid]
        ),
    )


def _decode(v, attrs):
    v = v.item()
    if not np.isfinite(v) or v == attrs["source_fill_value"]:
        return None
    if attrs["source_scale_factor"] == 1 and attrs["source_offset"] == 0:
        return v
    return v * attrs["source_scale_factor"] + attrs["source_offset"]


def _times(label, hour):
    if hour is None:
        return None, None
    if not 0 <= hour < 24:
        raise ValueError("invalid A1 decimal UTC hour")
    utc = datetime.combine(label, datetime.min.time(), tzinfo=UTC) + timedelta(
        hours=hour
    )
    return utc.isoformat(timespec="seconds"), utc.astimezone(
        ZoneInfo("America/New_York")
    ).isoformat(timespec="seconds")


def _read_a1(label, path, grid_id, tile, roi):
    rel = f"VNP46A1/{label:%Y/%j}/{path.name}"
    g = parse_granule(rel, str(path.stat().st_size), BASE + rel)
    if g.tile != tile or g.day != label:
        raise ValueError("candidate A1 tile or date mismatch")
    digest = sha256(path)
    with h5py.File(path, "r") as f:
        temporal_metadata(f, g)
        _, _, grid = read_grid(f, g)
        if grid["grid_id"] != grid_id:
            raise ValueError("candidate A1 grid differs from A2")
        group = f[GROUP]
        attrs = schema(group, g.product)
        if missing := set(_A1.values()) - attrs.keys():
            raise ValueError(f"missing A1 geometry for event review: {sorted(missing)}")
        data = {key: group[var][roi] for key, var in _A1.items()}
    if sha256(path) != digest:
        raise ValueError("A1 input changed during extraction")
    pixels = {}
    for pos in np.ndindex(data["a1_hour"].shape):
        row = {key: _decode(a[pos], attrs[_A1[key]]) for key, a in data.items()}
        utc, local = _times(label, row["a1_hour"])
        pixels[pos] = dict(a1_utc=utc, a1_new_york=local, **row)
    return pixels, dict(item_id=g.name, sha256=digest)


def _window(path):
    if checksums(path) != json.loads((path / "checksums.json").read_bytes()):
        raise ValueError("invalid window checksums")
    cube = zarr.open_group(path / "cube.zarr", mode="r")
    meta = dict(cube.attrs)
    p = meta["point"]
    if (
        meta["schema_version"] != "nltgrits-a2-window-v1"
        or meta["product"] != "VNP46A2"
        or meta["year"] != 2024
        or meta["tile_id"] != "h10v04"
        or meta["collection"] != "002"
        or meta["sources_sha256"] != sha256(path / "sources.csv")
        or (p["window_row"], p["window_col"]) != (56, 70)
        or (meta["row_slice"][0] + 56, meta["col_slice"][0] + 70) != (2228, 1438)
    ):
        raise ValueError("expected the 2024 NYC borough window and default point")
    first = date(2024, 1, 1)
    calendar = [first + timedelta(days=i) for i in range(366)]
    offsets = cube["time"][:].astype(int) - (first - date(1970, 1, 1)).days
    if (
        not len(offsets)
        or offsets.min() < 0
        or offsets.max() >= 366
        or (np.diff(offsets) <= 0).any()
    ):
        raise ValueError("window time axis must be increasing and in 2024")
    with (path / "sources.csv").open(encoding="utf8") as f:
        sources = list(csv.DictReader(f))
    if [r["date"] for r in sources] != [str(calendar[k]) for k in offsets]:
        raise ValueError("source ledger dates differ from window")
    index = dict(zip(offsets, range(len(offsets)), strict=True))
    raw = {key: cube[k][:, 54:59, 68:73] for key, k in _A2.items()}
    attrs = {key: cube[k].attrs.asdict() for key, k in _A2.items()}
    data = np.full((366, 5, 5), np.nan)
    rad = raw["a2_radiance"]
    data[offsets] = np.where(high_quality(rad, raw["a2_qa"]), rad, np.nan)
    return calendar, index, sources, raw, attrs, data, cube


def export_events(output, window, a1_files):
    """Export point scores and 5×5 evidence for all primary 28-day candidates."""
    output = Path(output)
    calendar, index, sources, raw, attrs, data, cube = _window(Path(window))
    present = [i in index for i in range(len(calendar))]
    center = data[:, 2, 2]
    scores = {
        w: [
            dict(date=str(day), half_window=w, **_score(center, present, i, w))
            for i, day in enumerate(calendar)
        ]
        for w in _WIDTHS
    }
    candidates = [i for i, s in enumerate(scores[28]) if s["candidate"]]
    if not candidates or {calendar[i] for i in candidates} != set(a1_files):
        raise ValueError("supply one A1 file for each primary candidate")
    layers = cube.attrs
    x, y = cube["x"][:], cube["y"][:]
    pixels, regions, summary = [], [], []
    a1_sources = {}
    for i in candidates:
        day = calendar[i]
        t = index[i]
        a1, ref = _read_a1(
            day,
            Path(a1_files[day]),
            layers["source_grid_id"],
            layers["tile_id"],
            (slice(2226, 2231), slice(1436, 1441)),
        )
        a1_sources[str(day)] = ref
        checks = {}
        for w in _WIDTHS:
            records = {
                pos: _score(data[(slice(None), *pos)], present, i, w)
                for pos in np.ndindex((5, 5))
            }
            checks[w] = records
            for radius in range(3):
                regions.append(
                    dict(date=str(day), half_window=w, **_support(records, radius))
                )
        for pos, a in a1.items():
            r, c = pos
            record = {
                key: _decode(values[t, r, c], attrs[key]) for key, values in raw.items()
            }
            cloud = record["a2_cloud"]
            pixel = dict(
                date=str(day),
                row=54 + r,
                col=68 + c,
                lon=float(x[68 + c]),
                lat=float(y[54 + r]),
                a1_item_id=ref["item_id"],
                a2_item_id=sources[t]["item_id"],
                **a,
                **record,
                a2_water_code=(cloud >> 1) & 7 if cloud is not None else None,
                a2_cloud_confidence=(cloud >> 6) & 3 if cloud is not None else None,
                a2_snow_qf=(cloud >> 10) & 1 if cloud is not None else None,
                **{f"score_{w}": checks[w][pos]["score"] for w in _WIDTHS},
            )
            pixels.append(pixel)
            if pos == _CENTER:
                # Every scored candidate has HQ values on both sides by construction.
                prev = np.flatnonzero(np.isfinite(center[:i]))[-1]
                nxt = i + 1 + np.flatnonzero(np.isfinite(center[i + 1 :]))[0]
                summary.append(
                    dict(
                        **pixel,
                        **_run(scores[28], i),
                        all_widths=all(checks[w][pos]["candidate"] for w in _WIDTHS),
                        previous_hq_date=str(calendar[prev]),
                        previous_hq=float(center[prev]),
                        next_hq_date=str(calendar[nxt]),
                        next_hq=float(center[nxt]),
                    )
                )
    for name, rows in (
        ("scores", sum(scores.values(), [])),
        ("evidence", summary),
        ("neighborhoods", regions),
        ("a1_pixels", pixels),
    ):
        write_table(output / f"{name}.csv", rows)
    _plot(output, data, candidates, calendar, summary, scores[28])
    return dict(
        source_days=len(index),
        point_hq_days=int(np.isfinite(center).sum()),
        a1_sources=a1_sources,
        a2_ledger_sha256=layers["sources_sha256"],
        half_windows={
            str(w): dict(
                scored=sum(s["score"] is not None for s in rows),
                candidates=[s["date"] for s in rows if s["candidate"]],
            )
            for w, rows in scores.items()
        },
        all_widths=[s["date"] for s in summary if s["all_widths"]],
    )


def _plot(output, data, indices, calendar, summary, scores):
    from matplotlib import colormaps
    from matplotlib.figure import Figure
    from matplotlib.patches import Rectangle

    from .plotting import INK, MUTED, ORANGE, TEAL, UNIT

    n = len(indices)
    height = 2.25 * n + 2.2
    fig = Figure(figsize=(12, height), facecolor="white")
    fig.text(
        0.05,
        1 - 0.32 / height,
        "NASA BLACK MARBLE   /   VNP46A2   /   LOWER MANHATTAN   /   2024",
        color=TEAL,
        weight="bold",
        fontsize=10,
    )
    fig.text(
        0.05,
        1 - 0.70 / height,
        "Candidate dates at a single pixel",
        fontsize=20,
        weight="bold",
        color=INK,
    )
    fig.text(
        0.05,
        1 - 1.03 / height,
        f"Daily high-quality retrievals in {UNIT}.    Orange marks each candidate.    Dashed lines show the local reference median.",
        color=MUTED,
    )
    grid = fig.add_gridspec(
        n,
        3,
        top=1 - 1.41 / height,
        bottom=1.02 / height,
        left=0.06,
        right=0.91,
        hspace=0.56,
        wspace=0.22,
        width_ratios=[1.2, 2.9, 1.1],
    )
    cap = float(np.nanmax(np.concatenate([data[k].ravel() for k in indices])))
    top = 1.15 * max(1, cap, float(np.nanmax(data[:, 2, 2])))
    cmap = colormaps["inferno"].with_extremes(bad="#dbe3e7")
    for j, (k, row) in enumerate(zip(indices, summary, strict=True)):
        info = fig.add_subplot(grid[j, 0])
        info.axis("off")
        info.text(0, 0.92, str(calendar[k]), color=INK, weight="bold", fontsize=13)
        local = str(row["a1_new_york"])[11:19] if row["a1_new_york"] else "missing"
        info.text(0, 0.63, f"New York   {local}", color=MUTED)
        info.text(
            0, 0.40, f"Pixel   {row['a2_radiance']:.2f}", color=ORANGE, weight="bold"
        )
        info.text(0, 0.17, f"Robust score   {row['score_28']:+.2f}", color=MUTED)
        ax = fig.add_subplot(grid[j, 1])
        x = np.arange(max(-28, -k), min(29, len(calendar) - k))
        ax.axhline(scores[k]["baseline_median"], color=MUTED, lw=1, ls="--")
        ax.scatter(x, data[k + x, 2, 2], s=29, c=TEAL, zorder=2)
        ax.scatter(0, data[k, 2, 2], s=54, c=ORANGE, zorder=3)
        ax.set(xlim=(-29, 29), ylim=(0, top), xticks=np.arange(-28, 29, 7))
        ax.grid(axis="y", lw=0.6, color="#e5eaec")
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, labelsize=9, colors=MUTED, pad=5)
        raster = fig.add_subplot(grid[j, 2])
        im = raster.imshow(
            data[k],
            interpolation="nearest",
            origin="upper",
            vmin=0,
            vmax=max(1, cap),
            cmap=cmap,
        )
        raster.add_patch(
            Rectangle((1.5, 1.5), 1, 1, edgecolor="white", facecolor="none", lw=1.8)
        )
        raster.set_axis_off()
        if j == 0:
            ax.set_title(
                "Days from candidate date", fontsize=10, color=INK, weight="bold", pad=8
            )
            raster.set_title(
                "5 × 5 neighborhood", fontsize=10, color=INK, weight="bold", pad=8
            )
    bar = fig.colorbar(
        im, cax=fig.add_axes([0.921, 1.02 / height, 0.012, 1 - 2.43 / height])
    )
    bar.ax.tick_params(length=0, labelsize=9, colors=MUTED)
    bar.outline.set_visible(False)
    fig.text(
        0.05,
        0.47 / height,
        "Dates use A2 labels. Times use A1 pixel observations.    Squares are native 15″ cells, north up. White frame marks the target. Gray indicates no HQ.",
        fontsize=9,
        color=MUTED,
    )
    fig.savefig(output / "events.png", dpi=165)
    fig.clear()
