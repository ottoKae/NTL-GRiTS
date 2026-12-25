"""Shared map scales, coordinates and labeling for offline example figures."""

import math

import matplotlib as mpl
import numpy as np
from matplotlib.colors import ListedColormap
from matplotlib.figure import Figure
from matplotlib.patches import Patch

INK = "#142439"
MUTED = "#465e72"
TEAL = "#00695e"
ORANGE = "#ba4716"
MISSING = "#d9e0e7"
COLORS = [TEAL, "#eba447", "#8881bf", MISSING]
CATEGORIES = ["High quality", "Other retrieval", "Gap-filled only", "Both missing"]
UNIT = "nW cm⁻² sr⁻¹"


def scale(values):
    """Choose shared display bounds without changing exported physical values."""
    valid = values[np.isfinite(values)]
    if not valid.size:
        return dict(vmin=0, vmax=1, note="No valid values", ticks=[])
    if not valid.any():
        return dict(vmin=0, vmax=1, note="All valid values are zero", ticks=[0])
    lo = min(float(valid.min()), 0.0)
    upper = float(np.percentile(valid, 99))
    if upper <= 0:
        hi = max(float(valid.max()), 0.0)
        return dict(vmin=lo, vmax=hi, note="Full range (P99 ≤ 0)", ticks=None)
    return dict(vmin=lo, vmax=upper, note=f"P99 cap  {upper:.2f}", ticks=None)


def sheet(data, name, title, width, height, product="VNP46A2"):
    fig = Figure(figsize=(width, height), dpi=180, facecolor="white")
    meta = data["meta"]
    ny = meta["row_slice"][1] - meta["row_slice"][0]
    nx = meta["col_slice"][1] - meta["col_slice"][0]
    header = f"NASA BLACK MARBLE    /    {product}    /    {meta['tile_id']}    /    15″    /    {nx} × {ny} pixels"
    fig.text(0.05, 1 - 0.29 / height, header, color=TEAL, fontsize=10, weight="bold")
    fig.text(0.05, 1 - 0.69 / height, title, fontsize=20, weight="bold")
    fig.text(0.95, 1 - 0.66 / height, name, ha="right", color=MUTED, fontsize=13)
    return fig


def map_panel(ax, data, image, bounds=None, *, left=True, bottom=True):
    west, east, south, north = data["extent"]
    if bounds is None:
        cmap = ListedColormap(COLORS)
        low, high = -0.5, 3.5
    else:
        cmap = mpl.colormaps["inferno"].with_extremes(bad=MISSING)
        low, high = bounds["vmin"], bounds["vmax"]
    raster = ax.imshow(
        image,
        extent=data["extent"],
        origin="upper",
        interpolation="nearest",
        cmap=cmap,
        vmin=low,
        vmax=high,
        aspect="equal",
    )
    marker = data["meta"]["point"]
    for color, size, weight in [(INK, 10, 3), ("white", 10, 1.4)]:
        ax.plot(
            marker["lon_center"],
            marker["lat_center"],
            marker="o",
            ms=size,
            mec=color,
            mew=weight,
            mfc="none",
            clip_on=False,
        )
    for axis, a, b, directions in [
        (ax.xaxis, west, east, "WE"),
        (ax.yaxis, south, north, "SN"),
    ]:
        # Keep labels inside each panel, including small user-selected windows.
        digits = max(1, math.ceil(-math.log10((b - a) / 2)))
        ticks = np.linspace(a, b, 5)[1::2]
        axis.set_ticks(
            ticks,
            labels=[f"{abs(x):.{digits}f}°{directions[int(x >= 0)]}" for x in ticks],
        )
    ax.tick_params(
        labelleft=left, labelbottom=bottom, length=0, pad=5, labelsize=9, colors=MUTED
    )
    ax.set_xlim(west, east)
    ax.set_ylim(south, north)
    return raster


def map_key(fig, raster, bounds, *, y, extra):
    height = fig.get_figheight()
    fig.text(
        0.05, y / height, f"Radiance  ({UNIT})", fontsize=10, weight="bold", va="center"
    )
    if bounds["ticks"] is None:
        cax = fig.add_axes([0.30, (y - 0.06) / height, 0.38, 0.12 / height])
        bar = fig.colorbar(raster, cax=cax, orientation="horizontal")
        bar.ax.tick_params(labelsize=9, length=3, colors=MUTED)
    elif bounds["ticks"]:
        fig.text(0.40, y / height, "■  0", va="center", color=raster.cmap(0.0))
    fig.text(0.95, y / height, bounds["note"], ha="right", va="center", color=MUTED)
    if extra:
        fig.legend(
            handles=[
                Patch(facecolor=c, label=s)
                for c, s in zip(COLORS, CATEGORIES, strict=True)
            ],
            loc="lower center",
            bbox_to_anchor=(0.5, 0.02 / height),
            ncol=4,
            handlelength=1,
            columnspacing=1.9,
            frameon=False,
        )
