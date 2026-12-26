"""Offline point and center-selected rectangular queries on a verified A2 window."""

import csv
import json
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import zarr

from .annual import POINT_LAYERS, write_table
from .blackmarble import GAP, QA, RAD, locate
from .cube import checksums, sha256
from .locking import writer_lock
from .quality import quality_layers
from .region_stats import site_records, summarize_regions
from .spatial import _axis


def _verify_files(window):
    manifest = window / "checksums.json"
    actual = checksums(window)
    if manifest.is_file():
        expected = json.loads(manifest.read_bytes())
    else:
        # Older annual reports recorded every output except run.json itself.
        report = json.loads((window / "run.json").read_bytes())
        if "window_checksums" in report:
            raise ValueError("missing A2 window checksum manifest")
        expected = report["outputs"]
        del actual["run.json"]
    if actual != expected:
        raise ValueError("A2 window checksum mismatch")


def open_a2(window):
    """Validate provenance, dates and spatial metadata of an annual subwindow."""
    window = Path(window)
    _verify_files(window)
    cube = zarr.open_group(window / "cube.zarr", mode="r")
    meta = json.loads((window / "window.json").read_bytes())
    if (
        dict(cube.attrs) != meta
        or meta["product"] != "VNP46A2"
        or meta["schema_version"] != "nltgrits-a2-window-v1"
        or meta["collection"] != "002"
        or sha256(window / "sources.csv") != meta["sources_sha256"]
    ):
        raise ValueError("expected a verified annual A2 window")
    days = [date(1970, 1, 1) + timedelta(days=int(n)) for n in cube["time"][:]]
    with (window / "sources.csv").open(encoding="utf8") as stream:
        if [(r["date"], int(r["time_index"])) for r in csv.DictReader(stream)] != [
            (str(d), i) for i, d in enumerate(days)
        ]:
            raise ValueError("A2 dates differ from source ledger")
    if (
        not days
        or len(days) != meta["source_days"]
        or any(d.year != meta["year"] for d in days)
    ):
        raise ValueError("inconsistent A2 study year")
    return cube, days


def _local_slice(half_span, first, last, offset):
    # Use the full-tile center convention, then translate to this cropped window.
    _, parts = _axis(half_span, first, last)
    ((_, source, _),) = parts
    return slice(int(source.start) - offset, int(source.stop) - offset)


def select_centers(cube, point=None, bbox=None):
    if (point is None) == (bbox is None):
        raise ValueError("select a point or a box")
    if point is not None:
        x, y = cube["x"][:], cube["y"][:]
        tile, r, c = locate(*point)
        i, j = r - cube.attrs["row_slice"][0], c - cube.attrs["col_slice"][0]
        if tile != cube.attrs["tile_id"] or not (0 <= i < len(y) and 0 <= j < len(x)):
            raise ValueError("point outside the window")
        return slice(i, i + 1), slice(j, j + 1)
    w, s, e, n = bbox
    left, right, bottom, top = cube.attrs["extent_west_east_south_north"]
    if not (
        left - 1e-12 <= w < e <= right + 1e-12
        and bottom - 1e-12 <= s < n <= top + 1e-12
    ):
        raise ValueError("box outside the window")
    return (
        _local_slice(90, -n, -s, cube.attrs["row_slice"][0]),
        _local_slice(180, w, e, cube.attrs["col_slice"][0]),
    )


def query(window, output, *, point=None, bbox=None):
    """Create a new report. Boxes include all pixel centers, including water."""
    window, output = Path(window), Path(output)
    if output.resolve().is_relative_to(window.resolve()):
        raise ValueError("keep the query outside the source window")
    cube, days = open_a2(window)
    rows, cols = select_centers(cube, point, bbox)
    raw = {k: cube[k][:, rows, cols] for k in POINT_LAYERS.values()}
    hq, sf, _ = quality_layers(
        days, raw[RAD], raw[GAP], raw[QA], raw["Snow_Flag"], raw["QF_Cloud_Mask"]
    )
    shape = raw[RAD].shape[1:]
    name = "point" if point is not None else "box"
    result = summarize_regions(
        days, raw[RAD], hq, sf, {name: np.ones(shape, dtype=bool)}
    )
    report = dict(
        point=point,
        bbox=bbox,
        units="nW cm-2 sr-1",
        year=days[0].year,
        tile=cube.attrs["tile_id"],
        source_ledger=cube.attrs["sources_sha256"],
        rows=[rows.start, rows.stop],
        cols=[cols.start, cols.stop],
        pixels=int(np.prod(shape)),
        description="All native centers in selection. No administrative or water mask.",
    )
    with writer_lock(output.with_name(f".{output.name}.lock")):
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        with TemporaryDirectory(dir=output.parent, prefix=".series-") as tmp:
            folder = Path(tmp) / "tables"
            folder.mkdir()
            if point is not None:
                report.update(
                    lon_center=float(cube["x"][cols.start]),
                    lat_center=float(cube["y"][rows.start]),
                )
                records = site_records(
                    [dict(id="point", row=0, col=0)], cube, raw, days, hq, sf
                )
                write_table(folder / "observations.csv", list(records))
            for k in ("daily", "monthly", "pairs"):
                write_table(folder / (k + ".csv"), result[k])
            report["outputs"] = checksums(folder)
            (folder / "run.json").write_text(
                json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf8"
            )
            _verify_files(window)
            folder.rename(output)
    return report
