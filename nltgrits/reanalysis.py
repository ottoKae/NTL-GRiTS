"""Recompute single study stages from a frozen local multi-product report."""

import json
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import zarr

from .blackmarble import GAP, QA, RAD
from .consistency import export_consistency
from .cube import checksums, sha256
from .locking import writer_lock
from .multiyear import CALENDAR, read_free
from .quality import quality_layers
from .trends import export_trends
from .window_series import open_a2


def _inputs(report):
    metadata = json.loads((report / "run.json").read_bytes())
    hashes = checksums(report)
    del hashes["run.json"]
    if hashes != metadata["outputs"]:
        raise ValueError("report files differ from run.json")
    with np.load(report / "trends/slopes.npz") as data:
        x, y, codes = (data[k] for k in ("x", "y", "codes"))
    for product in ("VNP46A3", "VNP46A4"):
        cube = zarr.open_group(report / product / "cube.zarr", mode="r")
        if (
            cube.attrs["product"] != product
            or cube.attrs["tile_id"] != metadata["tile"]
            or not np.array_equal(cube["x"][:], x)
            or not np.array_equal(cube["y"][:], y)
            or [date(1970, 1, 1) + timedelta(days=int(n)) for n in cube["time"][:]]
            != CALENDAR[product]
        ):
            raise ValueError(f"unexpected time or grid for {product}")
    monthly, num = read_free(report / "VNP46A3")
    annual, _ = read_free(report / "VNP46A4")
    return metadata, x, y, codes, monthly, num, annual


def replay(report, output, window=None):
    """Recompute E4 with the original A2 window or E6 from the stored A3/A4."""
    report, output = Path(report), Path(output)
    sources = [report] if window is None else [report, Path(window)]
    if any(output.resolve().is_relative_to(p.resolve()) for p in sources):
        raise ValueError("write outside the input directories")
    meta, x, y, codes, monthly, num, annual = _inputs(report)
    with writer_lock(output.with_name(f".{output.name}.lock")):
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        with TemporaryDirectory(dir=output.parent, prefix=".replay-") as tmp:
            folder = Path(tmp) / "output"
            folder.mkdir()
            if window is None:
                summary = export_trends(
                    folder,
                    CALENDAR["VNP46A3"],
                    monthly,
                    CALENDAR["VNP46A4"],
                    annual,
                    codes,
                    x,
                    y,
                )
            else:
                cube, days = open_a2(window)
                if (
                    sha256(Path(window) / "checksums.json") != meta["a2_window_sha256"]
                    or not np.array_equal(cube["x"][:], x)
                    or not np.array_equal(cube["y"][:], y)
                ):
                    raise ValueError("A2 and composite inputs are not paired")
                rad = cube[RAD][:]
                hq, sf, _ = quality_layers(
                    days,
                    rad,
                    cube[GAP][:],
                    cube[QA][:],
                    cube["Snow_Flag"][:],
                    cube["QF_Cloud_Mask"][:],
                )
                summary = export_consistency(
                    folder,
                    days,
                    rad,
                    hq,
                    sf,
                    monthly[-12:],
                    num[-12:],
                    annual[-1],
                    codes,
                    meta["extent"],
                )
            folder.rename(output)
    return summary
