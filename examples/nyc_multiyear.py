"""Run the 2020–24 single-tile comparison, event checks and temporal analysis."""

import argparse
import base64
import csv
import gzip
import json
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import zarr

from nltgrits import __version__
from nltgrits.blackmarble import GAP, QA, RAD
from nltgrits.boroughs import NAMES, rasterize
from nltgrits.consistency import export_consistency
from nltgrits.cube import checksums, sha256
from nltgrits.events import export_events
from nltgrits.locking import writer_lock
from nltgrits.multiyear import CALENDAR, FREE, extract, read_free, sources
from nltgrits.quality import quality_layers
from nltgrits.trends import export_trends
from nltgrits.window_series import open_a2


def _pack(array, dtype):
    return base64.b64encode(
        gzip.compress(
            np.asarray(array, dtype=dtype).tobytes(), mtime=0, compresslevel=4
        )
    ).decode("ascii")


def _viewer(folder, report, codes, monthly, annual, mc, ac):
    def table(name):
        with (folder / "trends" / name).open(encoding="utf8") as f:
            return list(csv.DictReader(f))

    arrays = {
        "codes": _pack(codes, "u1"),
        "monthly": _pack(monthly, "<f4"),
        "annual": _pack(annual, "<f4"),
        "mc": _pack(mc, "<u2"),
        "ac": _pack(ac, "<u2"),
    }

    def limit(v):
        return (
            max(1, int(np.ceil(np.quantile(np.abs(v[np.isfinite(v)]), 0.99))))
            if np.isfinite(v).any()
            else 1
        )

    combined = np.concatenate([monthly, annual])
    levels = {
        "light": limit(combined),
        "change": limit(
            np.concatenate([monthly[12:] - monthly[:-12], np.diff(annual, axis=0)])
        ),
    }
    with np.load(folder / "trends" / "slopes.npz") as slopes:
        for name in ("sen_a3", "sen_a4"):
            data = np.where(slopes["matched"], slopes[name], np.nan)
            arrays[name] = _pack(data, "<f8")
            levels["slope"] = max(levels.get("slope", 1), limit(data))
        arrays["support"] = _pack(slopes["months_valid"], "u1")
    for k, p in (("mq", "VNP46A3"), ("aq", "VNP46A4")):
        cube = zarr.open_group(folder / p / "cube.zarr", mode="r")
        arrays[k] = _pack(cube[FREE + "_Quality"][:], "u1")
    payload = dict(
        shape=codes.shape,
        arrays=arrays,
        labels=NAMES,
        levels=levels,
        extent=report["extent"],
        monthly=table("monthly.csv"),
        annual=table("annual.csv"),
        estimates=table("estimates.csv"),
    )
    html = Path(__file__).with_name("multiyear.html").read_text("utf8")
    data = json.dumps(payload, allow_nan=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    (folder / "viewer.html").write_text(html.replace("@@DATA@@", data), encoding="utf8")


def run(folder, window, boundary, manifest, roots):
    import matplotlib
    import statsmodels

    report = dict(
        software_version=__version__,
        python=sys.version.split()[0],
        numpy=np.__version__,
        zarr=zarr.__version__,
        matplotlib=matplotlib.__version__,
        statsmodels=statsmodels.__version__,
        boundary_sha256=sha256(boundary),
        manifest_sha256=sha256(manifest),
        a2_window_sha256=sha256(window / "checksums.json"),
        platform="SUOMI-NPP",
        collection="002",
        composite_rule=f"{FREE} finite and nonnegative, Quality=0, Num=1..65534",
        products={},
    )
    cube, days = open_a2(window)
    if (
        cube.attrs["tile_id"] != "h10v04"
        or cube.attrs["row_slice"] != [2172, 2292]
        or cube.attrs["col_slice"] != [1368, 1524]
        or cube.attrs["year"] != 2024
    ):
        raise ValueError("supply the original NYC 2024 A2 window")
    x, y = cube["x"][:], cube["y"][:]
    codes = rasterize(boundary, x, y)
    report.update(
        a2_dates=len(days),
        tile=cube.attrs["tile_id"],
        extent=cube.attrs["extent_west_east_south_north"],
        borough_pixels={v: int((codes == k).sum()) for k, v in NAMES.items()},
    )
    by_product = sources(manifest, roots, report["tile"])
    for product, items in by_product.items():
        report["products"][product] = extract(folder / product, cube, product, items)
    for part in ("events", "consistency", "trends"):
        (folder / part).mkdir()
    a1 = {d: item[1] for d, item in by_product["VNP46A1"].items()}
    report["events"] = export_events(folder / "events", window, a1)
    with (folder / "VNP46A1" / "sources.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            if sha256(a1[date.fromisoformat(r["date"])]) != r["source_sha256"]:
                raise ValueError("A1 source changed during event analysis")
    monthly, mc = read_free(folder / "VNP46A3")
    annual, ac = read_free(folder / "VNP46A4")
    rad = cube[RAD][:]
    hq, sf, _ = quality_layers(
        days,
        rad,
        cube[GAP][:],
        cube[QA][:],
        cube["Snow_Flag"][:],
        cube["QF_Cloud_Mask"][:],
    )
    report["consistency"] = export_consistency(
        folder / "consistency",
        days,
        rad,
        hq,
        sf,
        monthly[-12:],
        mc[-12:],
        annual[-1],
        codes,
        report["extent"],
    )
    report["trends"] = export_trends(
        folder / "trends",
        CALENDAR["VNP46A3"],
        monthly,
        CALENDAR["VNP46A4"],
        annual,
        codes,
        x,
        y,
    )
    _viewer(folder, report, codes, monthly, annual, mc, ac)
    if (
        sha256(window / "checksums.json") != report["a2_window_sha256"]
        or checksums(window) != json.loads((window / "checksums.json").read_bytes())
        or sha256(manifest) != report["manifest_sha256"]
        or sha256(boundary) != report["boundary_sha256"]
    ):
        raise ValueError("inputs changed during analysis")
    report["outputs"] = checksums(folder)
    (folder / "run.json").write_text(
        json.dumps(report, allow_nan=False, indent=2) + "\n", encoding="utf8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("manifest", "new", "pilot", "window", "boundary", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    target = args.output
    with writer_lock(target.with_name("." + target.name + ".lock")):
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        with TemporaryDirectory(prefix=".multi-", dir=target.parent) as temp:
            folder = Path(temp) / "results"
            folder.mkdir()
            run(
                folder,
                args.window,
                args.boundary,
                args.manifest,
                {"new": args.new, "pilot": args.pilot},
            )
            folder.rename(target)
    print(target / "run.json")


if __name__ == "__main__":
    main()
