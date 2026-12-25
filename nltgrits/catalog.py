"""Immutable release directories next to the batches they reference."""

import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from . import __version__
from .cube import READABLE, open_tile, sha256
from .inventory import PRODUCTS, TILE, inventory, period_start
from .locking import writer_lock

FORMAT = "nltgrits-index-v1"
FIELDS = (
    "platform",
    "product",
    "collection",
    "tile_id",
    "date",
    "range_start",
    "range_end",
    "produced_at",
    "item_id",
    "source_path",
    "source_sha256",
    "grid_id",
    "processing_signature",
    "schema_version",
    "zarr_path",
    "time_index",
)


def batch_table(batch, verify=True):
    """Require a complete batch, including the exact local source selection."""
    batch = Path(batch)
    selection = json.loads((batch / "selection.json").read_text(encoding="utf-8"))
    schema = selection["schema"]
    if schema not in READABLE:
        raise ValueError("unsupported batch schema")
    table = pq.ParquetFile(batch / "catalog.parquet").read()
    if not table.num_rows or table["schema_version"].unique().to_pylist() != [schema]:
        raise ValueError("empty or mixed schema batch")
    products = table["product"].unique().to_pylist()
    if len(products) != 1 or products != list(selection["listed"]):
        raise ValueError("product mismatch")
    product = products[0]
    if table.num_rows != selection["listed"][product]["granules"]:
        raise ValueError("incomplete published batch")
    if schema != "nltgrits-native-v1":
        manifest = batch / "inventory.csv"
        if sha256(manifest) != selection["inventory_sha256"]:
            raise ValueError("frozen inventory changed")
        keys = ["source_path", "source_bytes", "tile_id", "date", "item_id"]
        records = zip(*(table[k].to_pylist() for k in keys), strict=True)
        for source, row in zip(inventory(manifest), records, strict=True):
            if product != source.product or row != (
                source.path,
                source.size,
                source.tile,
                source.day,
                source.name,
            ):
                raise ValueError("batch catalog differs from frozen inventory")
    else:
        # Version 1 did not capture these fields. Leave unknowns null.
        for name in ("range_start", "produced_at"):
            table = table.append_column(
                name, pa.nulls(table.num_rows, type=pa.string())
            )
    for tile in table["tile_id"].unique().to_pylist():
        if not re.fullmatch(TILE, tile):
            raise ValueError(f"invalid tile: {tile}")
        if verify:
            with open_tile(batch, tile, verify=True):
                pass
        elif not (batch / tile / "cube.zarr" / "zarr.json").is_file():
            raise ValueError(f"missing published tile: {tile}")
    return table


def _batch_table(batch, relative, verify):
    table = batch_table(batch, verify)
    product = table["product"][0].as_py()
    dates = table["date"].to_pylist()
    periods = [period_start(product, d) for d in dates]
    return (
        table.select(FIELDS)
        .append_column("period", pa.array(periods))
        .append_column("batch_path", pa.repeat(pa.scalar(relative), table.num_rows))
    )


def _source_counts(path, year):
    """A source path and its calendar period both belong to a single year."""
    period = ["product", "tile_id", "period"]
    identity = ["source_path", "source_sha256"]
    rows = pq.read_table(
        path,
        partitioning=None,
        columns=period + identity,
        filters=[
            ("period", ">=", date(year, 1, 1)),
            ("period", "<=", date(year, 12, 31)),
        ],
    )
    unique = rows.group_by(identity, use_threads=False).aggregate([]).num_rows
    # Two pairs differ when either the path or the digest differs.
    counts = rows.group_by(period, use_threads=False).aggregate(
        [(key, "count_distinct") for key in identity]
    )
    conflicts = pc.or_(
        pc.greater(counts["source_path_count_distinct"], 1),
        pc.greater(counts["source_sha256_count_distinct"], 1),
    )
    return unique, pc.sum(conflicts).as_py()


def create_index(output, batches, *, verify=False):
    """Publish a new immutable index. Do not alter the source catalogs or arrays."""
    target = Path(output).resolve()
    root = target.parent
    sources = {}
    with (
        writer_lock(root / f".{target.name}.lock"),
        TemporaryDirectory(dir=root) as tmp,
    ):
        if target.exists():
            raise FileExistsError(f"index target exists: {target}")
        stage = Path(tmp) / "release"
        stage.mkdir()
        filename = stage / "index.parquet"
        count = 0
        years = set()
        writer = None
        try:
            for path in batches:
                batch = Path(path).resolve(strict=True)
                rel = batch.relative_to(root).as_posix()
                if rel == "." or rel in sources:
                    raise ValueError(
                        "expected distinct batch directories below index parent"
                    )
                checksum = sha256(batch / "catalog.parquet")
                rows = _batch_table(batch, rel, verify)
                if sha256(batch / "catalog.parquet") != checksum:
                    raise ValueError("batch changed while indexing")
                if writer is None:
                    writer = pq.ParquetWriter(filename, rows.schema)
                writer.write_table(rows)
                years.update(pc.year(rows["period"]).unique().to_pylist())
                sources[rel] = checksum
                count += rows.num_rows
        finally:
            if writer is not None:
                writer.close()
        if not count or pq.ParquetFile(filename).metadata.num_rows != count:
            raise ValueError("empty or incomplete release")
        unique = conflicts = 0
        for year in years:
            n_sources, n_conflicts = _source_counts(filename, year)
            unique += n_sources
            conflicts += n_conflicts
        info = {
            "format": FORMAT,
            "software_version": __version__,
            "rows": count,
            "unique_sources": unique,
            "duplicate_rows": count - unique,
            "conflicting_periods": conflicts,
            "batches": sources,
            "verified_tiles": verify,
            "index_sha256": sha256(filename),
        }
        (stage / "release.json").write_text(
            json.dumps(info, indent=2), encoding="utf-8"
        )
        stage.rename(target)
    return info


def query_index(index, product, *, tiles=None, start=None, end=None):
    """Return all matching candidates, including conflicting product periods."""
    if product not in PRODUCTS:
        raise ValueError(f"invalid product: {product}")
    if tiles is not None:
        tiles = list(tiles)
        if any(not re.fullmatch(TILE, tile) for tile in tiles):
            raise ValueError("invalid native tile")
    root = Path(index).resolve()
    meta = json.loads((root / "release.json").read_text(encoding="utf-8"))
    path = root / "index.parquet"
    if meta["format"] != FORMAT or sha256(path) != meta["index_sha256"]:
        raise ValueError("unrecognized or altered index")
    if start and end and start > end:
        raise ValueError("start must be <= end")
    filters = [("product", "=", product)]
    if tiles is not None:
        filters.append(("tile_id", "in", tiles))
    if start:
        filters.append(("date", ">=", start))
    if end:
        filters.append(("date", "<=", end))
    table = pq.read_table(path, partitioning=None, filters=filters)
    for rel in table["batch_path"].unique().to_pylist():
        batch = (root.parent / rel).resolve()
        if (
            batch.relative_to(root.parent).as_posix() != rel
            or rel not in meta["batches"]
            or sha256(batch / "catalog.parquet") != meta["batches"][rel]
        ):
            raise ValueError(f"stale release: {rel}")
    return table


def indexed_batches(index, product, *, tiles=None, start=None, end=None):
    rows = query_index(index, product, tiles=tiles, start=start, end=end)
    if not rows.num_rows:
        raise ValueError("no matching index entries")
    return [
        Path(index).resolve().parent / path
        for path in rows["batch_path"].unique().to_pylist()
    ]
