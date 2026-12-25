"""Build a bounded, sparse A2 window directly from local archive granules."""

import csv
import hashlib
import json
import re
from calendar import isleap
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import h5py
import numpy as np
import zarr

from . import __version__
from .blackmarble import (
    A2,
    GAP,
    GROUP,
    QA,
    RAD,
    STEP,
    pixel_centers,
    read_grid,
    schema,
    temporal_metadata,
)
from .cube import sha256, source_path
from .inventory import parse_granule
from .locking import writer_lock
from .small_area import _regions, classify, window_geometry

POINT_LAYERS = {
    "ntl": RAD,
    "ntl_gap_filled": GAP,
    "mandatory_qa": QA,
    "latest_hq_days": "Latest_High_Quality_Retrieval",
    "snow_flag": "Snow_Flag",
    "cloud_mask": "QF_Cloud_Mask",
}


def _selection(manifest, roots, year, tile):
    by_day = {}
    with manifest.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        required = {"relative_path", "size_bytes", "url", "origin", "md5"}
        fields = reader.fieldnames or []
        if not required.issubset(fields) or len(fields) != len(set(fields)):
            raise ValueError(
                "expected unique manifest fields including "
                + ", ".join(sorted(required))
            )
        for r in reader:
            if None in r or any(not r[k] for k in required):
                raise ValueError("incomplete or misaligned source row")
            g = parse_granule(r["relative_path"], r["size_bytes"], r["url"])
            if g.product != "VNP46A2" or g.tile != tile or g.day.year != year:
                raise ValueError(f"expected VNP46A2 for {tile} in {year}: {g.name}")
            if g.day in by_day:
                raise ValueError(f"duplicate day: {g.day}")
            if r.get("date", str(g.day)) != str(g.day):
                raise ValueError(f"wrong label for {g.name}")
            origin = r["origin"]
            if origin not in roots or not re.fullmatch(r"[a-zA-Z0-9_.-]+", origin):
                raise ValueError(f"invalid or unknown archive alias for {g.name}")
            if not re.fullmatch(r"[a-fA-F0-9]{32}", r["md5"]):
                raise ValueError(f"invalid archive MD5 for {g.name}")
            path = source_path(Path(roots[origin]).resolve(strict=True), g)
            by_day[g.day] = (g, path, origin, r["md5"].lower())
    if not by_day:
        raise ValueError("no A2 sources in manifest")
    return [by_day[day] for day in sorted(by_day)]


def _read(entries, meta, x, y):
    rows, cols = slice(*meta["row_slice"]), slice(*meta["col_slice"])
    sources = []
    for t, (g, path, origin, md5) in enumerate(entries):
        # Check the archive checksum and retain a portable SHA-256 in the same pass.
        archive, local = hashlib.md5(usedforsecurity=False), hashlib.sha256()
        with path.open("rb") as f:
            while block := f.read(1024 * 1024):
                archive.update(block)
                local.update(block)
        if archive.hexdigest() != md5:
            raise ValueError(f"archive MD5 mismatch: {g.name}")
        with h5py.File(path, "r") as hdf:
            temporal = temporal_metadata(hdf, g)
            lon, lat, grid = read_grid(hdf, g)
            group = hdf[GROUP]
            layers = schema(group, g.product)
            if t == 0:
                cx, cy = pixel_centers(grid, lon, lat)
                # Equivalent computations of a cell center may round differently.
                if not (
                    np.allclose(cx[cols], x, atol=1e-12, rtol=0)
                    and np.allclose(cy[rows], y, atol=1e-12, rtol=0)
                ):
                    raise ValueError("source centers differ from selected window")
                x[:], y[:] = cx[cols], cy[rows]
                pos = meta["point"]
                pos.update(
                    lon_center=float(x[pos["window_col"]]),
                    lat_center=float(y[pos["window_row"]]),
                )
                raw_x, raw_y = lon[cols], lat[rows]
                reference = grid, layers
                shape = (len(entries), len(y), len(x))
                data = {key: np.empty(shape, layers[key]["dtype"]) for key in A2}
                meta.update(
                    source_grid_id=grid["grid_id"],
                    source_registration=grid["source_registration"],
                )
            elif (grid, layers) != reference:
                raise ValueError(f"grid or layer schema changed: {g.name}")
            for key in data:
                data[key][t] = group[key][rows, cols]
        if sha256(path) != local.hexdigest():
            raise ValueError(f"source changed during extraction: {g.name}")
        sources.append(
            dict(
                date=str(g.day),
                time_index=t,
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
    return sources, data, layers, raw_x, raw_y


def _store(folder, meta, axes, data, layers):
    store = zarr.open_group(folder / "cube.zarr", mode="w-", zarr_format=3)
    store.attrs.update(meta)
    for name, vector in axes.items():
        dim = {"source_lon": "x", "source_lat": "y"}.get(name, name)
        unit = {
            "x": "degrees_east",
            "y": "degrees_north",
            "time": "days since 1970-01-01",
        }[dim]
        store.create_array(
            name, data=vector, dimension_names=(dim,), attributes={"units": unit}
        )
    for name, array in data.items():
        store.create_array(
            name,
            data=array,
            dimension_names=("time", "y", "x"),
            chunks=(min(16, len(array)), *array.shape[1:]),
            compressors=[zarr.codecs.ZstdCodec(level=5, checksum=True)],
            fill_value=layers[name]["source_fill_value"],
            attributes=layers[name],
        )
    for name, values in {**axes, **data}.items():
        if not np.array_equal(store[name][:], values, equal_nan=True):
            raise ValueError(f"window round-trip mismatch: {name}")


def write_table(path, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _calendar(meta, days, sources, data, layers):
    classes = classify(data[RAD], data[GAP], data[QA])
    # Match the precision of adjacent-day differences without copying the year.
    frames = (frame.astype(float) for frame in data[RAD])
    regions = _regions(frames, classes, sources, layers[RAD]["source_units"])
    pos = meta["point"]
    i, j = pos["window_row"], pos["window_col"]
    observed = {}
    for t, (day, region) in enumerate(zip(days, regions, strict=True)):
        row = dict(date=str(day), source=True)
        row.update(region)
        for key, variable in POINT_LAYERS.items():
            val = data[variable][t, i, j].item()
            row[key] = (
                None
                if val == layers[variable]["source_fill_value"] or not np.isfinite(val)
                else val
            )
        row["high_quality"] = bool(classes[t, i, j] == 0)
        observed[day] = row
    first = date(meta["year"], 1, 1)
    empty = dict.fromkeys(observed[days[0]])
    calendar = []
    for n in range(365 + isleap(first.year)):
        day = first + timedelta(days=n)
        calendar.append(observed.get(day, dict(empty, date=str(day), source=False)))
    return calendar, classes


def build_window(manifest, roots, output, year, point, bbox):
    """Verify a single year of local A2 files, then publish the native subwindow."""
    manifest, output = Path(manifest), Path(output)
    meta, x, y, extent = window_geometry(point, bbox)
    stamp = sha256(manifest)
    entries = _selection(manifest, roots, year, meta["tile_id"])
    if len(x) * len(y) * (len(entries) * 24 + 256) > 512 * 1024**2:
        raise ValueError("window too large for the in-memory annual example")
    days = [g.day for g, *_ in entries]
    meta.update(
        software_version=__version__,
        schema_version="nltgrits-a2-window-v1",
        product="VNP46A2",
        collection="002",
        platform="SUOMI-NPP",
        year=year,
        crs="EPSG:4326",
        transform=[STEP, 0, extent[0], 0, -STEP, extent[3]],
        width=len(x),
        height=len(y),
        extent_west_east_south_north=list(extent),
        source_group=GROUP,
        value_encoding="raw",
        source_days=len(days),
        manifest_sha256=stamp,
    )
    with writer_lock(output.with_name(f".{output.name}.lock")):
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        sources, data, layers, raw_x, raw_y = _read(entries, meta, x, y)
        daily, classes = _calendar(meta, days, sources, data, layers)
        time = np.array([(d - date(1970, 1, 1)).days for d in days], dtype="i4")
        axes = dict(x=x, y=y, source_lon=raw_x, source_lat=raw_y, time=time)
        with TemporaryDirectory(dir=output.parent, prefix=".annual-") as tmp:
            folder = Path(tmp) / "window"
            folder.mkdir()
            write_table(folder / "sources.csv", sources)
            write_table(folder / "daily.csv", daily)
            meta["sources_sha256"] = sha256(folder / "sources.csv")
            _store(folder, meta, axes, data, layers)
            (folder / "window.json").write_text(
                json.dumps(meta, indent=2) + "\n", encoding="utf-8"
            )
            if sha256(manifest) != stamp:
                raise ValueError("manifest changed during extraction")
            folder.rename(output)
    return dict(meta=meta, days=days, daily=daily, rad=data[RAD], classes=classes)
