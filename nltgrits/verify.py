"""Audit a published batch against local HDF5 files, without the cube reader."""

import csv
import hashlib
import json
from datetime import date
from itertools import groupby
from operator import attrgetter
from pathlib import Path

import h5py
import numpy as np
import pyarrow.parquet as pq
import zarr

from .blackmarble import (
    GROUP,
    QA,
    RAD,
    digest,
    frame_encoding,
    read_grid,
    scalar,
    temporal_metadata,
)
from .cube import READABLE, VERSION, sha256, source_path, verify_tile
from .inventory import BASE, PATH, Granule, doy, inventory, plan
from .metadata import check_profile

V1 = "nltgrits-native-v1"


def _records(path):
    for batch in pq.ParquetFile(path).iter_batches(batch_size=512):
        yield from batch.to_pylist()


def _sources(batch, version):
    if version != V1:
        yield from inventory(batch / "inventory.csv")
        return
    # v1 only froze the sorted path-and-size hash. Recover names from the catalog.
    for row in _records(batch / "catalog.parquet"):
        path = row["source_path"]
        m = PATH.fullmatch(path)
        if not m:
            raise ValueError(f"invalid source path: {path}")
        yield Granule(path, row["source_bytes"], m["p"], doy(m["y"], m["d"]), m["t"])


def _check(actual, expected, context):
    for key, value in expected.items():
        if actual.get(key) != value:
            raise ValueError(f"{context}: {key} mismatch")


def _encoding(layer):
    attrs = layer.attrs
    return {
        "dtype": layer.dtype.name,
        "source_fill_value": layer.dtype.type(scalar(attrs["_FillValue"])).item(),
        "source_scale_factor": float(scalar(attrs.get("scale_factor", 1))),
        "source_offset": float(scalar(attrs.get("add_offset", attrs.get("offset", 0)))),
        "source_units": str(scalar(attrs.get("units", ""))),
    }


def _pixels(group, saved, index, g, name, report):
    """Read corresponding strips independently, including native QA bit fields."""
    raw = group[name]
    quality = g.product == "VNP46A2" and name == RAD
    valid_count = hq_count = 0
    for start in range(0, len(raw), 600):
        rows = slice(start, start + 600)
        a, b = raw[rows], saved[index, rows, :]
        missing = a == saved.fill_value
        if not np.array_equal(missing, b == saved.fill_value):
            raise ValueError(
                f"{g.name}: {name} fill positions mismatch at row block {start}"
            )
        if not np.array_equal(a, b, equal_nan=True):
            raise ValueError(f"{g.name}: {name} values mismatch at row block {start}")
        report["pixel_values"] += a.size
        report["fill_values"] += int(missing.sum())
        if quality:
            valid = np.isfinite(a) & (a >= 0)
            valid_count += int(valid.sum())
            hq_count += int((valid & (group[QA][rows] == 0)).sum())
    report["layer_frames"] += 1
    if quality:
        return dict(finite_nonnegative_pixels=valid_count, hq_pixels=hq_count)
    return {}


def _coordinates(hdf, arrays, g, version):
    _, _, grid = read_grid(hdf, g)
    group = hdf[GROUP]
    x, y = group["lon"][:], group["lat"][:]
    coordinates = {}
    if version == VERSION:
        coordinates.update(source_lon=("x", x), source_lat=("y", y))
        if grid["source_registration"] == "upper_left":
            # The source may accumulate small rounding errors along each axis.
            # Independently derive centers from the tile edges at 15 arcseconds.
            delta = np.arange(0.5, 2400) * (15 / 3600)
            x = int(g.tile[1:3]) * 10 - 180 + delta
            y = 90 - int(g.tile[4:]) * 10 - delta
    elif grid.pop("source_registration") != "center":
        raise ValueError(f"{g.name}: legacy grid requires pixel centers")
    coordinates.update(x=("x", x), y=("y", y))
    for name, (dim, expected) in coordinates.items():
        a = arrays.get(name)
        unit = "degrees_east" if dim == "x" else "degrees_north"
        if (
            a is None
            or a.metadata.dimension_names != (dim,)
            or a.dtype != np.dtype("<f8")
            or dict(a.attrs) != {"units": unit}
            or not np.array_equal(a[:], expected)
        ):
            raise ValueError(f"{g.name}: {name} coordinate mismatch")
    return grid, set(coordinates)


def _frame(hdf, arrays, index, count, g, version, report):
    group = hdf[GROUP]
    layers = {
        name: _encoding(group[name]) for name in group if name not in {"lat", "lon"}
    }
    grid, coordinates = _coordinates(hdf, arrays, g, version)
    if set(arrays) != set(layers) | coordinates | {"time"}:
        raise ValueError(f"{g.name}: layer names mismatch")
    if version != V1:
        temporal = temporal_metadata(hdf, g)
    else:
        if scalar(hdf.attrs["RangeBeginningDate"]) != str(g.day):
            raise ValueError(f"{g.name}: legacy label mismatch")
        temporal = dict(
            platform="SUOMI-NPP",
            range_end=str(scalar(hdf.attrs.get("RangeEndingDate", ""))),
            algorithm=str(scalar(hdf.attrs.get("AlgorithmVersion", ""))),
        )
    metrics = {}
    for name, encoding in layers.items():
        raw, saved = group[name], arrays[name]
        fill = encoding["source_fill_value"]
        stored = dict(saved.attrs)
        if (
            saved.metadata.dimension_names != ("time", "y", "x")
            or saved.shape != (count, grid["height"], grid["width"])
            or raw.shape != saved.shape[1:]
            or saved.dtype.name != raw.dtype.name
            or saved.fill_value != fill
            or frame_encoding(g.product, name, stored, index, count) != encoding
        ):
            raise ValueError(f"{g.name}: {name} shape or encoding mismatch")
        # The signature covers the exact stored labels. The independent HDF5
        # comparison above checks each one against its own source frame.
        layers[name] = stored
        metrics.update(_pixels(group, saved, index, g, name, report))
    for key, value in metrics.items():
        report[key] = report.get(key, 0) + value
    signature = digest([version, g.product, "002", layers])
    common = dict(
        **grid,
        product=g.product,
        platform=temporal.pop("platform"),
        schema_version=version,
        collection="002",
        processing_signature=signature,
    )
    return common, temporal | metrics


def verify_batch(batch, raw_root):
    """Compare every published frame with its raw source and both catalog rows."""
    try:
        return _verify(
            Path(batch).resolve(strict=True), Path(raw_root).resolve(strict=True)
        )
    except (KeyError, csv.Error, TypeError) as exc:
        raise ValueError(f"invalid verification input: {exc}") from exc


def selection_sources(batch, info):
    """Check a frozen selection without requiring the raw files or reading pixels."""
    version = info["schema"]
    if version not in READABLE:
        raise ValueError("unsupported batch schema")
    if version != V1 and sha256(batch / "inventory.csv") != info["inventory_sha256"]:
        raise ValueError("frozen inventory changed")
    stats = plan(_sources(batch, version))
    start, end = date.fromisoformat(info["start"]), date.fromisoformat(info["end"])
    if len(stats) != 1 or stats != info["listed"] or start.year != end.year:
        raise ValueError("selection mismatch")
    identity = hashlib.sha256()
    for g in _sources(batch, version):
        if not start <= g.day <= end:
            raise ValueError("selection outside requested dates")
        identity.update(f"{g.path}\t{g.size}\n".encode())
        yield g
    if identity.hexdigest() != info["selected_sha256"]:
        raise ValueError("selected path or size mismatch")


def _verify(batch, root):
    info = json.loads((batch / "selection.json").read_text(encoding="utf-8"))
    version = info["schema"]
    catalog = batch / "catalog.parquet"
    rows = _records(catalog)
    report = dict(
        schema_version=version,
        catalog_sha256=sha256(catalog),
        tiles=0,
        granules=0,
        layer_frames=0,
        pixel_values=0,
        fill_values=0,
    )
    for tile, items in groupby(selection_sources(batch, info), attrgetter("tile")):
        entries = list(items)
        folder = batch / tile
        path = folder / "cube.zarr"
        if path.resolve() != path:
            raise ValueError(f"invalid tile path: {tile}")
        local = verify_tile(folder).to_pylist()
        store = zarr.open_group(path, mode="r", zarr_format=3, use_consolidated=False)
        arrays = dict(store.arrays())
        if "time" not in arrays or any(store.group_keys()):
            raise ValueError(f"{tile}: layer names mismatch")
        time = arrays["time"]
        expected = np.array([g.day for g in entries], dtype="datetime64[D]").astype(
            "i4"
        )
        if (
            time.metadata.dimension_names != ("time",)
            or time.dtype != expected.dtype
            or dict(time.attrs) != {"units": "days since 1970-01-01"}
            or not np.array_equal(time[:], expected)
            or np.any(np.diff(expected) <= 0)
        ):
            raise ValueError(f"{tile}: time mismatch")
        for i, (g, row) in enumerate(zip(entries, local, strict=True)):
            if next(rows, None) != row:
                raise ValueError(f"{g.name}: tile and batch catalogs differ")
            raw = source_path(root, g)
            checksum = sha256(raw)
            _check(
                row,
                dict(
                    item_id=g.name,
                    date=g.day,
                    time_index=i,
                    source_path=g.path,
                    source_url=BASE + g.path,
                    source_bytes=g.size,
                    source_sha256=checksum,
                    zarr_path=f"{tile}/cube.zarr",
                ),
                g.name,
            )
            with h5py.File(raw, "r") as hdf:
                common, details = _frame(
                    hdf, arrays, i, len(entries), g, version, report
                )
            _check(
                store.attrs,
                dict(**common, source_group=GROUP, value_encoding="raw"),
                tile,
            )
            _check(row, common | details, g.name)
            if sha256(raw) != checksum:
                raise ValueError(f"{g.name}: source changed during verification")
            report["granules"] += 1
        if version == VERSION:
            check_profile(
                store.attrs, local, [key for key, v in arrays.items() if v.ndim == 3]
            )
        report["tiles"] += 1
    if next(rows, None) is not None or sha256(catalog) != report["catalog_sha256"]:
        raise ValueError("extra or changed batch catalog rows")
    report["product"] = next(iter(info["listed"]))
    return report
