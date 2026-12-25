"""Read bounded native windows without resampling or global raster allocation."""

from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import xarray as xr

from .blackmarble import (
    A1_FLAG_UNITS,
    A1_FLAGS,
    STEP,
    N,
    comparable_layers,
    frame_encoding,
)
from .cube import open_tile, query_signature
from .inventory import period_start


def _axis(half_span, first, last):
    """Split a center-selected global axis into source and destination slices."""
    # Match the operation order of pixel_centers for exact xarray alignment.
    origins = np.arange(-half_span, half_span, 10)[:, None]
    centers = (origins + (np.arange(N) + 0.5) * STEP).ravel()
    bounds = np.asarray([first, last])
    indices = np.searchsorted(centers, bounds)
    # Accept exact global center fractions too, without widening the window.
    previous = (indices - half_span * 240 - 0.5) / 240
    begin, end = indices - ((indices > 0) & (previous == bounds))
    ranges = [(begin, end)] if first < last else [(begin, len(centers)), (0, end)]
    parts = []
    offset = 0
    for lo, hi in ranges:
        while lo < hi:
            tile, start = divmod(lo, N)
            length = min(N - start, hi - lo)
            parts.append(
                (tile, slice(start, start + length), slice(offset, offset + length))
            )
            offset += length
            lo += length
    if not parts:
        raise ValueError("window contains no pixel centers")
    return np.concatenate([centers[a:b] for a, b in ranges]), parts


def _sources(outputs, tiles, start, end):
    filters = [("tile_id", "in", list(tiles))]
    if start is not None:
        filters.append(("date", ">=", start))
    if end is not None:
        filters.append(("date", "<=", end))
    groups = defaultdict(list)
    seen = set()
    for root in outputs:
        table = pq.read_table(
            Path(root) / "catalog.parquet",
            partitioning=None,
            filters=filters,
            columns=[
                "tile_id",
                "product",
                "date",
                "time_index",
                "item_id",
                "source_sha256",
            ],
        )
        for row in table.to_pylist():
            tile = row["tile_id"]
            key = tile, period_start(row["product"], row["date"])
            if key in seen:
                raise ValueError(f"overlapping source period: {tile} {key[1]}")
            seen.add(key)
            groups[root, tile].append(row)
    if not groups:
        raise ValueError("no published granules in this window and date range")
    return groups


def _allocate(x, y, tiles, groups, layer, max_bytes, unit_width=0):
    days = sorted({row["date"] for rows in groups.values() for row in rows})
    ids = max(len(row["item_id"]) for rows in groups.values() for row in rows)
    times = np.asarray(days, dtype="datetime64[D]")
    names = np.asarray(list(tiles))
    pixels = len(x) * len(y)
    # Count raw samples, validity, tile lookup, provenance strings and coordinates.
    size = (
        pixels * (len(days) * (layer.dtype.itemsize + 1) + 2)
        + len(days) * len(tiles) * (ids + 64 + unit_width) * 4
        + names.nbytes
        + times.nbytes
        + x.nbytes
        + y.nbytes
    )
    if size > max_bytes:
        raise ValueError(f"window needs {size} bytes, exceeds max_bytes={max_bytes}")
    shape = (len(days), len(y), len(x))
    raw = np.full(shape, layer.attrs["source_fill_value"], dtype=layer.dtype)
    source_shape = len(days), len(tiles)
    ds = xr.Dataset(
        {
            layer.name: (("time", "y", "x"), raw, layer.attrs),
            "valid": (("time", "y", "x"), np.zeros(shape, dtype=bool)),
            "tile_index": (("y", "x"), np.empty(shape[1:], dtype="i2")),
            "item_id": (("time", "tile"), np.full(source_shape, "", dtype=f"U{ids}")),
            "source_sha256": (("time", "tile"), np.full(source_shape, "", dtype="U64")),
        },
        coords={"time": times, "tile": names, "x": x, "y": y},
    )
    if unit_width:
        ds["source_units"] = (
            ("time", "tile"),
            np.full(source_shape, "", dtype=f"U{unit_width}"),
        )
    for index, pieces in enumerate(tiles.values()):
        for _, _, dy, dx in pieces:
            ds.tile_index.values[dy, dx] = index
    return ds, {day: i for i, day in enumerate(days)}


def read_window(
    outputs,
    *,
    variable,
    west,
    south,
    east,
    north,
    start=None,
    end=None,
    verify=False,
    max_bytes=512 * 1024**2,
):
    """Load one raw variable at centers in [west, east) × (south, north].

    Longitudes run eastward, wrapping at 180°. Dates are inclusive product labels.
    Output dates are the union of available labels, with explicit per-tile sources.
    """
    if not (
        -180 <= west < 180
        and -180 <= east <= 180
        and west != east
        and -90 <= south < north <= 90
    ):
        raise ValueError("invalid geographic window")
    if start is not None and end is not None and start > end:
        raise ValueError("start must be <= end")
    x, cols = _axis(180, west, east)
    neg_y, rows = _axis(90, -north, -south)
    y = -neg_y
    # Even one uint8 layer needs one validity byte and a two-byte tile index.
    if not isinstance(max_bytes, int) or len(x) * len(y) * 4 > max_bytes:
        raise ValueError("max_bytes must accommodate at least one window layer")
    tiles = defaultdict(list)
    for v, sy, dy in rows:
        for h, sx, dx in cols:
            tiles[f"h{h:02d}v{v:02d}"].append((sy, sx, dy, dx))
    groups = _sources(outputs, tiles, start, end)
    indexes = {tile: i for i, tile in enumerate(tiles)}
    grids = {}
    result = None
    for (root, tile), items in groups.items():
        with open_tile(root, tile, verify=verify) as ds:
            if variable not in ds.data_vars or ds[variable].dims != ("time", "y", "x"):
                raise ValueError(f"unknown scientific variable: {variable}")
            layer = ds[variable]
            identity = {
                key: ds.attrs[key]
                for key in (
                    "crs",
                    "product",
                    "platform",
                    "collection",
                )
            }
            identity["processing_signature"] = query_signature(ds)
            product = identity["product"]
            attrs = frame_encoding(product, variable, layer.attrs, 0, ds.sizes["time"])
            attrs = comparable_layers(product, {variable: attrs})[variable]
            if result is None:
                width = 0
                if product == "VNP46A1" and variable in A1_FLAGS:
                    width = max(map(len, (*A1_FLAG_UNITS, attrs["source_units"])))
                result, times = _allocate(x, y, tiles, groups, layer, max_bytes, width)
                result[variable].attrs = attrs
                result.attrs = identity
                result.x.attrs["units"] = "degrees_east"
                result.y.attrs["units"] = "degrees_north"
            elif (
                identity != result.attrs
                or layer.dtype != result[variable].dtype
                or attrs != result[variable].attrs
            ):
                raise ValueError("incompatible product or encoding across tiles")
            if grids.setdefault(tile, ds.attrs["grid_id"]) != ds.attrs["grid_id"]:
                raise ValueError(f"incompatible native grid: {tile}")
            for item in items:
                t = times[item["date"]]
                for field in ("item_id", "source_sha256"):
                    result[field].values[t, indexes[tile]] = item[field]
                if product == "VNP46A1" and variable in A1_FLAGS:
                    result.source_units.values[t, indexes[tile]] = frame_encoding(
                        product,
                        variable,
                        layer.attrs,
                        item["time_index"],
                        ds.sizes["time"],
                    )["source_units"]
                for sy, sx, dy, dx in tiles[tile]:
                    data = layer.isel(time=item["time_index"], y=sy, x=sx).values
                    result[variable].values[t, dy, dx] = data
                    result.valid.values[t, dy, dx] = np.isfinite(data) & (
                        data != layer.attrs["source_fill_value"]
                    )
    return result
