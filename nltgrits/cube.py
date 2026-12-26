"""Build and read single-writer, immutable batches of native Black Marble tiles."""

import csv
import hashlib
import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import h5py
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import zarr

from . import __version__
from .blackmarble import (
    A1_FLAGS,
    GAP,
    GROUP,
    QA,
    RAD,
    N,
    comparable_layers,
    digest,
    frame_encoding,
    grid_metadata,
    high_quality,
    locate,
    pixel_centers,
    read_grid,
    schema,
    temporal_metadata,
)
from .download import _receipt_hashes
from .inventory import BASE, period_start, plan
from .locking import writer_lock
from .metadata import check_profile, tile_metadata

VERSION = "nltgrits-native-v3"
READABLE = {"nltgrits-native-v1", "nltgrits-native-v2", VERSION}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checksums(folder):
    return {
        f.relative_to(folder).as_posix(): sha256(f)
        for f in folder.rglob("*")
        if f.is_file() and f != folder / "checksums.json"
    }


def source_path(root, g):
    path = (root / g.path).resolve(strict=True)
    if (
        not path.is_relative_to(root)
        or not path.is_file()
        or path.stat().st_size != g.size
    ):
        raise ValueError(f"invalid local path or size: {g.path}")
    return path


def init_store(folder, entries, grid, x, y, layers):
    product = entries[0].product
    signature = digest([VERSION, product, "002", layers])
    store = zarr.open_group(folder / "cube.zarr", mode="w-", zarr_format=3)
    store.attrs.update(
        **grid,
        product=product,
        collection="002",
        platform="SUOMI-NPP",
        processing_signature=signature,
        schema_version=VERSION,
        value_encoding="raw",
        source_group=GROUP,
    )
    days = np.array([(g.day - date(1970, 1, 1)).days for g in entries], dtype="i4")
    cx, cy = pixel_centers(grid, x, y)
    for name, dimension, vector, units in [
        ("time", "time", days, "days since 1970-01-01"),
        ("x", "x", cx, "degrees_east"),
        ("y", "y", cy, "degrees_north"),
        ("source_lon", "x", x, "degrees_east"),
        ("source_lat", "y", y, "degrees_north"),
    ]:
        array = store.create_array(
            name, data=vector, dimension_names=(dimension,), attributes={"units": units}
        )
        np.testing.assert_array_equal(array[:], vector)
    for name, meta in layers.items():
        store.create_array(
            name,
            shape=(len(entries), N, N),
            dtype=meta["dtype"],
            dimension_names=("time", "y", "x"),
            chunks=(1, 600, 600),
            shards=(1, N, N),
            compressors=[zarr.codecs.ZstdCodec(level=5, checksum=True)],
            fill_value=meta["source_fill_value"],
            attributes=meta,
        )
    return store, signature


def _source_checksum(path, g, receipts):
    checksum = sha256(path)
    if g.path in receipts and checksum != receipts[g.path]:
        raise ValueError(f"receipt SHA-256 mismatch: {g.name}")
    return checksum


def write_tile(folder, root, entries, receipts):
    rows = []
    for index, g in enumerate(entries):
        path = source_path(root, g)
        before = _source_checksum(path, g, receipts)
        with h5py.File(path, "r") as hdf:
            temporal = temporal_metadata(hdf, g)
            x, y, grid = read_grid(hdf, g)
            group = hdf[GROUP]
            layers = schema(group, g.product)
            comparable = comparable_layers(g.product, layers)
            if index == 0:
                store, signature = init_store(folder, entries, grid, x, y, layers)
                reference = grid, comparable
                initial = layers
                labels = (
                    {k: [] for k in A1_FLAGS.intersection(layers)}
                    if g.product == "VNP46A1"
                    else {}
                )
            elif (grid, comparable) != reference:
                raise ValueError(f"grid or layer schema changed: {g.name}")
            for name in labels:
                labels[name].append(layers[name]["source_units"])
            row = dict(
                **grid,
                item_id=g.name,
                product=g.product,
                collection="002",
                **temporal,
                date=g.day,
                time_index=index,
                zarr_path=f"{g.tile}/cube.zarr",
                processing_signature=signature,
                schema_version=VERSION,
                source_path=g.path,
                source_url=BASE + g.path,
                source_bytes=g.size,
                source_sha256=before,
            )
            for name in layers:
                data = group[name][:]
                if g.product == "VNP46A2" and name == RAD:
                    row["finite_nonnegative_pixels"] = int(
                        np.count_nonzero(np.isfinite(data) & (data >= 0))
                    )
                    row["hq_pixels"] = int(
                        np.count_nonzero(high_quality(data, group[QA][:]))
                    )
                store[name][index] = data
                if not np.array_equal(store[name][index], data, equal_nan=True):
                    raise ValueError(f"round-trip mismatch: {g.name} / {name}")
            rows.append(row)
        if sha256(path) != before:
            raise ValueError(f"source changed while reading: {g.name}")
    # A homogeneous tile keeps its original v3 signature. Bind any varying
    # source labels to the mixed tile's signature, including their order.
    varying = {k: v for k, v in labels.items() if len(set(v)) > 1}
    if varying:
        for name, values in varying.items():
            store[name].attrs["source_units_by_time"] = values
            initial[name] = dict(initial[name], source_units_by_time=values)
        signature = digest([VERSION, entries[0].product, "002", initial])
        store.attrs["processing_signature"] = signature
        for row in rows:
            row["processing_signature"] = signature
    store.attrs.update(**tile_metadata(entries[0].product, rows, grid, initial))
    pq.write_table(pa.Table.from_pylist(rows), folder / "catalog.parquet")
    (folder / "checksums.json").write_text(
        json.dumps(checksums(folder), sort_keys=True), encoding="utf-8"
    )


def verify_tile(folder):
    expected = json.loads((folder / "checksums.json").read_text(encoding="utf-8"))
    if checksums(folder) != expected:
        raise ValueError(f"tile integrity failure: {folder.name}")
    return pq.ParquetFile(folder / "catalog.parquet").read()


def build_batch(selected, raw_root, output, start, end, tiles=None, *, on_stage=None):
    """Commit selection, tiles and catalog. A read-only observer may measure each stage."""
    output = Path(output).resolve()
    with writer_lock(output.with_name(f".{output.name}.lock")):
        return _build(selected, raw_root, output, start, end, tiles, on_stage)


def _build(selected, raw_root, output, start, end, tiles, on_stage):
    def publish(stage, destination):
        if on_stage is not None:
            on_stage(stage)
        stage.rename(destination)

    groups = defaultdict(list)
    for g in selected:
        groups[g.tile].append(g)
    stats = plan(g for group in groups.values() for g in group)
    if len(stats) != 1 or start.year != end.year or start > end:
        raise ValueError("select one product and one calendar year per batch")
    if tiles and set(tiles) != set(groups):
        raise ValueError(
            f"tiles absent from selection: {sorted(set(tiles) - set(groups))}"
        )
    root = Path(raw_root).resolve(strict=True)
    receipts = _receipt_hashes(root, (g for group in groups.values() for g in group))
    identity = hashlib.sha256()
    for tile in sorted(groups):
        entries = groups[tile]
        entries.sort(key=lambda g: g.day)
        if entries[0].day < start or entries[-1].day > end:
            raise ValueError("selection outside requested dates")
        for g in entries:
            source_path(root, g)
            identity.update(f"{g.path}\t{g.size}\n".encode())
    selection = {
        "schema": VERSION,
        "software_version": __version__,
        "start": str(start),
        "end": str(end),
        "selected_sha256": identity.hexdigest(),
        "listed": stats,
    }
    # Install both files together so a crash cannot publish a partial selection.
    with TemporaryDirectory(dir=output.parent, prefix=".selection-") as tmp:
        stage = Path(tmp) / "batch"
        stage.mkdir()
        with (stage / "inventory.csv").open(
            "x", newline="", encoding="utf-8"
        ) as stream:
            writer = csv.writer(stream)
            writer.writerow(["relative_path", "size_bytes", "url"])
            for tile in sorted(groups):
                writer.writerows((g.path, g.size, BASE + g.path) for g in groups[tile])
        selection["inventory_sha256"] = sha256(stage / "inventory.csv")
        (stage / "selection.json").write_text(
            json.dumps(selection, indent=2), encoding="utf-8", newline="\n"
        )
        if not output.exists():
            publish(stage, output)
        elif (
            not (output / "selection.json").is_file()
            or json.loads((output / "selection.json").read_text(encoding="utf-8"))
            != selection
            or not (output / "inventory.csv").is_file()
            or sha256(output / "inventory.csv") != selection["inventory_sha256"]
        ):
            raise ValueError(
                "different selection or unrelated output; choose a new directory"
            )

    tables = []
    reused = 0
    catalog = output / "catalog.parquet"
    for tile in sorted(groups):
        folder = output / tile
        if folder.resolve().parent != output:
            raise ValueError(f"tile directory outside output: {tile}")
        if folder.exists():
            table = verify_tile(folder)
            if table["item_id"].to_pylist() != [g.name for g in groups[tile]]:
                raise ValueError(f"source identities changed: {tile}")
            for g, checksum in zip(
                groups[tile], table["source_sha256"].to_pylist(), strict=True
            ):
                if _source_checksum(source_path(root, g), g, receipts) != checksum:
                    raise ValueError(f"source content changed: {g.name}")
            reused += 1
        else:
            if catalog.exists():
                raise ValueError(f"published tile missing: {tile}")
            with TemporaryDirectory(dir=output, prefix=f".{tile}-") as tmp:
                stage = Path(tmp) / tile
                stage.mkdir()
                write_tile(stage, root, groups[tile], receipts)
                table = verify_tile(stage)
                publish(stage, folder)
        tables.append(table)
    combined = pa.concat_tables(tables)
    if catalog.exists():
        if not pq.ParquetFile(catalog).read().equals(combined):
            raise ValueError("batch catalog differs from tile catalogs")
    else:
        with TemporaryDirectory(dir=output, prefix=".publish-") as tmp:
            stage = Path(tmp) / catalog.name
            pq.write_table(combined, stage)
            if not pq.ParquetFile(stage).read().equals(combined):
                raise ValueError("catalog round-trip mismatch")
            publish(stage, catalog)
    return {
        "catalog": str(catalog),
        "granules": combined.num_rows,
        "tiles": len(groups),
        "reused_tiles": reused,
    }


def _tile_catalog(root, tile):
    rows = pq.read_table(
        root / "catalog.parquet", partitioning=None, filters=[("tile_id", "=", tile)]
    )
    if not rows.num_rows:
        raise KeyError(tile)
    for key in (
        "zarr_path",
        "product",
        "grid_id",
        "processing_signature",
        "schema_version",
        "platform",
        "collection",
    ):
        if len(pc.unique(rows[key])) != 1:
            raise ValueError(f"conflicting catalog {key}")
    if rows["time_index"].to_pylist() != list(range(rows.num_rows)):
        raise ValueError("catalog time_index mismatch")
    if rows["schema_version"][0].as_py() not in READABLE:
        raise ValueError("unknown catalog schema version")
    dates = rows["date"].to_pylist()
    if dates != sorted(set(dates)):
        raise ValueError("invalid time axis")
    return rows


def _open(root, tile, rows, verify):
    import xarray as xr

    path = (root / rows["zarr_path"][0].as_py()).resolve()
    if (
        path != root.resolve() / tile / "cube.zarr"
        or path.parent.parent != root.resolve()
    ):
        raise ValueError("invalid catalog path")
    if verify and not verify_tile(path.parent).equals(rows):
        raise ValueError("tile and batch catalogs differ")
    ds = xr.open_zarr(
        path,
        chunks=None,
        consolidated=False,
        mask_and_scale=False,
        use_zarr_fill_value_as_mask=False,
    )
    try:
        if rows["schema_version"][0].as_py() == VERSION:
            ds = ds.set_coords(["source_lon", "source_lat"])
            x, y = ds.source_lon.values, ds.source_lat.values
            grid = grid_metadata(tile, x, y)
            cx, cy = pixel_centers(grid, x, y)
            if not np.array_equal(ds.x.values, cx) or not np.array_equal(
                ds.y.values, cy
            ):
                raise ValueError("native grid axes and pixel centers disagree")
        else:
            grid = grid_metadata(tile, ds.x.values, ds.y.values)
            if grid.pop("source_registration") != "center":
                raise ValueError("legacy axes must contain pixel centers")
        if any(
            ds.attrs.get(key) != value or any(v != value for v in rows[key].to_pylist())
            for key, value in grid.items()
        ):
            raise ValueError("catalog and Zarr grid mismatch")
        if any(
            ds.attrs.get(key) != rows[key][0].as_py()
            for key in (
                "product",
                "processing_signature",
                "schema_version",
                "platform",
                "collection",
            )
        ) or not np.array_equal(
            ds.time.values.astype("datetime64[D]"),
            np.asarray(rows["date"].to_pylist(), dtype="datetime64[D]"),
        ):
            raise ValueError("catalog and Zarr identity or time mismatch")
        if ds.attrs["product"] == "VNP46A1" and ds.attrs["schema_version"] == VERSION:
            layers = {name: layer.attrs for name, layer in ds.data_vars.items()}
            if (
                digest([VERSION, "VNP46A1", "002", layers])
                != ds.attrs["processing_signature"]
            ):
                raise ValueError("incompatible A1 encoding or source labels")
            for name, attrs in layers.items():
                frame_encoding("VNP46A1", name, attrs, 0, ds.sizes["time"])
        if ds.attrs["schema_version"] == VERSION:
            check_profile(ds.attrs, rows.to_pylist(), ds.data_vars)
    except Exception:
        ds.close()
        raise
    return ds


def open_tile(output, tile, *, verify=False):
    """Open one committed native tile in raw mode. Optional full-file integrity audit."""
    root = Path(output)
    return _open(root, tile, _tile_catalog(root, tile), verify)


def query_signature(ds):
    """Use the same logical encoding for older and mixed-label A1 tiles."""
    product = ds.attrs["product"]
    if product != "VNP46A1" or ds.attrs["schema_version"] != VERSION:
        return ds.attrs["processing_signature"]
    layers = {
        name: frame_encoding(product, name, layer.attrs, 0, ds.sizes["time"])
        for name, layer in ds.data_vars.items()
    }
    return digest([VERSION, product, "002", comparable_layers(product, layers)])


def _sample(layer, index):
    raw = layer.values[index].item()
    if not np.isfinite(raw) or raw == layer.attrs["source_fill_value"]:
        return None
    return raw


def point(outputs, lon, lat, *, verify=False, start=None, end=None, variable=None):
    """Read the A2 report, or one unscaled native variable from any one product."""
    if start and end and start > end:
        raise ValueError("start must be <= end")
    tile, row, col = locate(lon, lat)
    series = {}
    identity = None
    for output in outputs:
        root = Path(output)
        rows = _tile_catalog(root, tile)
        with _open(root, tile, rows, verify) as ds:
            product = ds.attrs["product"]
            if variable is None and product != "VNP46A2":
                raise ValueError("point requires VNP46A2")
            if variable is not None and variable not in ds.data_vars:
                raise ValueError(f"unknown scientific variable: {variable}")
            key = product, ds.attrs["grid_id"], query_signature(ds)
            if identity is not None and identity != key:
                raise ValueError("incompatible grids or encodings across batches")
            identity = key
            pixel = (
                ds[
                    [variable]
                    if variable is not None
                    else [
                        RAD,
                        GAP,
                        QA,
                        "Latest_High_Quality_Retrieval",
                        "Snow_Flag",
                        "QF_Cloud_Mask",
                    ]
                ]
                .isel(y=row, x=col)
                .sel(
                    time=slice(str(start) if start else None, str(end) if end else None)
                )
                .load()
            )
            selected = [
                s
                for s in rows.to_pylist()
                if (not start or s["date"] >= start) and (not end or s["date"] <= end)
            ]
            for i, source in enumerate(selected):
                day = source["date"].isoformat()
                period = period_start(product, source["date"])
                if period in series:
                    raise ValueError(f"overlapping {product} period: {period}")

                values = {
                    name: _sample(layer, i) for name, layer in pixel.data_vars.items()
                }
                record = {
                    "date": day,
                    "tile_id": tile,
                    "row": row,
                    "col": col,
                    "lon_center": pixel.x.item(),
                    "lat_center": pixel.y.item(),
                }
                if variable is None:
                    rad, qa = values[RAD], values[QA]
                    record.update(
                        ntl=rad,
                        ntl_gap_filled=values[GAP],
                        mandatory_qa=qa,
                        high_quality=bool(rad is not None and high_quality(rad, qa)),
                        latest_hq_days=values["Latest_High_Quality_Retrieval"],
                        snow_flag=values["Snow_Flag"],
                        cloud_mask=values["QF_Cloud_Mask"],
                    )
                else:
                    encoding = frame_encoding(
                        product,
                        variable,
                        pixel[variable].attrs,
                        source["time_index"],
                        ds.sizes["time"],
                    )
                    record.update(
                        product=product,
                        variable=variable,
                        raw=values[variable],
                        range_start=source.get("range_start"),
                        range_end=source["range_end"],
                        **{
                            k: v for k, v in encoding.items() if k.startswith("source_")
                        },
                    )
                record.update(
                    item_id=source["item_id"], source_sha256=source["source_sha256"]
                )
                series[period] = record
    if not series:
        raise ValueError("no matching point dates")
    return [series[key] for key in sorted(series)]
