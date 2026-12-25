"""Read a bounded follow-up manifest on the existing A2 window lattice."""

import csv
import hashlib
import re
from datetime import date
from pathlib import Path

import h5py
import numpy as np
import zarr

from . import __version__
from .annual import _store, write_table
from .blackmarble import GROUP, comparable_layers, read_grid, schema, temporal_metadata
from .cube import sha256, source_path
from .inventory import parse_granule

CALENDAR = {
    "VNP46A1": [date(2024, 9, 15), date(2024, 10, 6), date(2024, 11, 13)],
    "VNP46A3": [date(y, m, 1) for y in range(2020, 2025) for m in range(1, 13)],
    "VNP46A4": [date(y, 1, 1) for y in range(2020, 2025)],
}
FREE = "AllAngle_Composite_Snow_Free"


def sources(manifest, roots, tile):
    """Require one versioned CMR asset per requested label and no extras."""
    entries = {p: {} for p in CALENDAR}
    with Path(manifest).open(encoding="utf-8-sig", newline="") as stream:
        table = csv.DictReader(stream, strict=True)
        keys = {
            "date",
            "product",
            "relative_path",
            "url",
            "size_bytes",
            "origin",
            "md5",
        }
        names = table.fieldnames or []
        if len(set(names)) != len(names) or not keys.issubset(names):
            raise ValueError("missing or duplicate manifest fields")
        for r in table:
            if None in r or not all(r[k] for k in keys):
                raise ValueError("incomplete manifest record")
            g = parse_granule(r["relative_path"], r["size_bytes"], r["url"])
            if (
                g.product not in CALENDAR
                or g.tile != tile
                or r["product"] != g.product
                or r["date"] != str(g.day)
                or g.day not in CALENDAR[g.product]
                or r["origin"] not in roots
                or not re.fullmatch("[0-9a-fA-F]{32}", r["md5"])
            ):
                raise ValueError(f"unexpected source identity: {g.name}")
            if g.day in entries[g.product]:
                raise ValueError(f"duplicate source date: {g.name}")
            root = Path(roots[r["origin"]]).resolve(strict=True)
            entries[g.product][g.day] = (
                g,
                source_path(root, g),
                r["origin"],
                r["md5"].lower(),
            )
    for product, days in CALENDAR.items():
        if sorted(entries[product]) != days:
            raise ValueError(f"incomplete {product} calendar")
    return entries


def _compatible(product, baseline, current):
    return comparable_layers(product, baseline) == comparable_layers(product, current)


def extract(folder, reference, product, entries):
    """Retain every original field, including all angle and snow strata."""
    attrs = reference.attrs
    axes = {k: reference[k][:] for k in ("x", "y", "source_lon", "source_lat")}
    days = CALENDAR[product]
    axes["time"] = np.array([(d - date(1970, 1, 1)).days for d in days], dtype="i4")
    rows, cols = slice(*attrs["row_slice"]), slice(*attrs["col_slice"])
    records = []
    for index, day in enumerate(days):
        g, path, origin, md5 = entries[day]
        if (g.day, g.product) != (day, product):
            raise ValueError("source key mismatch")
        archive = hashlib.md5(usedforsecurity=False)
        local = hashlib.sha256()
        with path.open("rb") as src:
            while buf := src.read(2**20):
                archive.update(buf)
                local.update(buf)
        if archive.hexdigest() != md5:
            raise ValueError(f"CMR MD5 mismatch: {g.name}")
        with h5py.File(path, "r") as f:
            x, y, grid = read_grid(f, g)
            if (
                grid["grid_id"] != attrs["source_grid_id"]
                or not np.array_equal(x[cols], axes["source_lon"])
                or not np.array_equal(y[rows], axes["source_lat"])
            ):
                raise ValueError(f"grid drift: {g.name}")
            temporal = temporal_metadata(f, g)
            fields = f[GROUP]
            layers = schema(fields, product)
            if index == 0:
                spec = layers
                units = {k: [] for k in layers}
                shape = (len(entries), len(axes["y"]), len(axes["x"]))
                data = {k: np.empty(shape, dtype=v["dtype"]) for k, v in layers.items()}
            elif not _compatible(product, spec, layers):
                raise ValueError(f"schema drift: {g.name}")
            for k in data:
                units[k].append(layers[k]["source_units"])
                data[k][index] = fields[k][rows, cols]
        if local.hexdigest() != sha256(path):
            raise ValueError(f"source changed during reading: {g.name}")
        records.append(
            dict(
                date=str(day),
                time_index=index,
                product=product,
                tile_id=g.tile,
                item_id=g.name,
                **temporal,
                origin=origin,
                relative_path=g.path,
                size_bytes=g.size,
                md5=md5,
                source_sha256=local.hexdigest(),
            )
        )
    folder.mkdir()
    for name, labels in units.items():
        if len(set(labels)) > 1:
            spec[name] = dict(spec[name], source_units_by_time=labels)
    write_table(folder / "sources.csv", records)
    spatial = (
        "tile_id",
        "source_grid_id",
        "source_registration",
        "crs",
        "transform",
        "width",
        "height",
        "extent_west_east_south_north",
        "row_slice",
        "col_slice",
        "bbox",
        "collection",
        "platform",
        "source_group",
    )
    meta = {k: attrs[k] for k in spatial}
    meta.update(
        schema_version="nltgrits-period-window-v1",
        software_version=__version__,
        product=product,
        value_encoding="raw",
        source_days=len(days),
        time_role={"VNP46A1": "day", "VNP46A3": "month", "VNP46A4": "year"}[product],
        sources_sha256=sha256(folder / "sources.csv"),
    )
    _store(folder, meta, axes, data, spec)
    return dict(
        product=product,
        periods=len(days),
        fields=len(spec),
        compared_values=sum(a.size for a in data.values()),
        source_bytes=sum(r["size_bytes"] for r in records),
        algorithms=sorted({r["algorithm"] for r in records}),
    )


def valid_composite(values, quality, num):
    """Keep good-quality physical values with a non-fill positive count."""
    if values.shape != quality.shape or values.shape != num.shape:
        raise ValueError("misaligned composite fields")
    return np.where(
        (quality == 0)
        & (num > 0)
        & (num != 65535)
        & np.isfinite(values)
        & (values >= 0),
        values.astype(float),
        np.nan,
    )


def read_free(folder):
    cube = zarr.open_group(folder / "cube.zarr", mode="r")
    counts = cube[FREE + "_Num"][:]
    return valid_composite(cube[FREE][:], cube[FREE + "_Quality"][:], counts), counts
