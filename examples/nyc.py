"""Build an A2 window or export the independent NYC borough and site analysis."""

import argparse
import base64
import csv
import gzip
import json
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import zarr

from nltgrits import __version__
from nltgrits.annual import POINT_LAYERS, build_window, write_table
from nltgrits.blackmarble import GAP, QA, RAD, locate
from nltgrits.boroughs import NAMES, rasterize
from nltgrits.cube import checksums, sha256
from nltgrits.locking import writer_lock
from nltgrits.quality import quality_layers
from nltgrits.region_stats import site_records, summarize_regions
from nltgrits.small_area import window_geometry

BBOX = (-74.30, 40.45, -73.65, 40.95)
POINT = (-74.006, 40.7128)
SITE_FILE = Path(__file__).with_name("nyc_sites.csv")
RULES = ("hq", "snow_free")


def masks_for_sites(sites, codes, meta, x, y):
    """Use full native neighborhoods, including water and adjacent boroughs."""
    masks = {"NYC": codes > 0, **{name: codes == i for i, name in NAMES.items()}}
    for site in sites:
        lon, lat = (float(site[k]) for k in ("lon", "lat"))
        tile, row, col = locate(lon, lat)
        i, j = row - meta["row_slice"][0], col - meta["col_slice"][0]
        if tile != meta["tile_id"] or not (2 <= i < len(y) - 2 and 2 <= j < len(x) - 2):
            raise ValueError(
                f"site outside window or incomplete neighborhood: {site['id']}"
            )
        site.update(
            lon=lon,
            lat=lat,
            row=i,
            col=j,
            lon_center=float(x[j]),
            lat_center=float(y[i]),
            borough=NAMES.get(int(codes[i, j]), "Outside"),
        )
        for radius, suffix in enumerate(("", "_3x3", "_5x5")):
            name = site["id"] + suffix
            if name in masks:
                raise ValueError(f"duplicate region {name}")
            mask = np.zeros_like(codes, dtype=bool)
            mask[i - radius : i + radius + 1, j - radius : j + radius + 1] = True
            masks[name] = mask
            if radius:
                site["outside" + suffix] = int((codes[mask] == 0).sum())
                site["same_code" + suffix] = int((codes[mask] == codes[i, j]).sum())
    return masks


def quality_rows(masks, layers):
    for name, mask in masks.items():
        n = int(mask.sum())
        row = dict(
            region=name,
            pixels=n,
            calendar_pixel_days=n * layers["calendar_days"],
            source_pixel_days=n * layers["source_days"],
        )
        row.update(
            {
                key: int(a[mask].sum())
                for key, a in layers.items()
                if isinstance(a, np.ndarray) and key != "longest_gap"
            }
        )
        row.update(
            median_hq_days=float(np.median(layers["hq_days"][mask])),
            median_longest_gap=float(np.median(layers["longest_gap"][mask])),
            max_longest_gap=int(layers["longest_gap"][mask].max()),
            hq_calendar_fraction=row["hq_days"] / row["calendar_pixel_days"],
            gap_only_source_fraction=row["gap_only_days"] / row["source_pixel_days"],
            water_qf_fraction=row["water_days"] / row["qf_days"]
            if row["qf_days"]
            else None,
        )
        yield row


def _pack(array, dtype):
    data = np.asarray(array, dtype=dtype).tobytes(order="C")
    return base64.b64encode(gzip.compress(data, compresslevel=4, mtime=0)).decode(
        "ascii"
    )


def _viewer(folder, report, sites, codes, layers, raw, days, stats):
    # Use the original masks and radiance layers for arbitrary pixel queries.
    arrays = dict(
        rad=_pack(raw[RAD], "<f4"),
        gap=_pack(raw[GAP], "<f4"),
        qa=_pack(raw[QA], "u1"),
        snow=_pack(raw["Snow_Flag"], "u1"),
        cloud=_pack(raw["QF_Cloud_Mask"], "<u2"),
        maps=_pack(stats["maps"], "<f8"),
        codes=_pack(codes, "u1"),
        counts=_pack(stats["counts"], "u1"),
    )
    for name in (
        "hq_days",
        "snow_free_days",
        "longest_gap",
        "gap_only_days",
        "cloud_days",
        "snow_days",
        "water_days",
    ):
        arrays[name] = _pack(layers[name], "<u2")
    daily = {}
    monthly = {}
    for row in stats["daily"]:
        daily.setdefault(row["region"] + "/" + row["mode"], []).append(
            [row[k] for k in ("median", "valid", "q25", "q75")]
        )
    for row in stats["monthly"]:
        monthly.setdefault(row["region"] + "/" + row["mode"], []).append(
            [
                row[k]
                for k in (
                    "median",
                    "valid",
                    "matched_fixed_median",
                    "matched_fixed_pixels",
                    "q25",
                    "q75",
                )
            ]
        )
    payload = dict(
        meta=report,
        sites=sites,
        boroughs=NAMES,
        dates=list(map(str, days)),
        arrays=arrays,
        daily=daily,
        monthly=monthly,
        pairs=[r for r in stats["pairs"] if r["threshold"] == 5],
    )
    page = Path(__file__).with_name("nyc_viewer.html").read_text("utf8")
    data = json.dumps(payload, allow_nan=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    (folder / "viewer.html").write_text(page.replace("@@CITY@@", data), encoding="utf8")


def load_window(path):
    stored = json.loads((path / "checksums.json").read_bytes())
    if checksums(path) != stored:
        raise ValueError("window files differ from checksums.json")
    meta = json.loads((path / "window.json").read_bytes())
    cube = zarr.open_group(path / "cube.zarr", mode="r")
    expected, x, y, extent = window_geometry(POINT, BBOX)
    if (
        dict(cube.attrs) != meta
        or meta["schema_version"] != "nltgrits-a2-window-v1"
        or meta["product"] != "VNP46A2"
        or meta["collection"] != "002"
        or tuple(meta["bbox"]) != BBOX
        or meta["year"] != 2024
        or any(meta[k] != expected[k] for k in ("tile_id", "row_slice", "col_slice"))
        or tuple(meta["extent_west_east_south_north"]) != extent
        or not np.allclose(cube["x"][:], x, atol=1e-12, rtol=0)
        or not np.allclose(cube["y"][:], y, atol=1e-12, rtol=0)
        or sha256(path / "sources.csv") != meta["sources_sha256"]
    ):
        raise ValueError("expected the 2024 NYC A2 window and matching source ledger")
    days = [date(1970, 1, 1) + timedelta(days=int(d)) for d in cube["time"][:]]
    if (
        not days
        or len(days) != meta["source_days"]
        or any(d.year != meta["year"] for d in days)
    ):
        raise ValueError("source dates outside the study year or incorrect count")
    with (path / "sources.csv").open(encoding="utf8") as stream:
        if [(r["date"], int(r["time_index"])) for r in csv.DictReader(stream)] != [
            (str(d), i) for i, d in enumerate(days)
        ]:
            raise ValueError("source ledger and time axis disagree")
    return cube, meta, days


def export(folder, window, boundary):
    from nltgrits.city_plots import draw

    boundary_hash = sha256(boundary)
    site_hash = sha256(SITE_FILE)
    window_hash = sha256(window / "checksums.json")
    cube, meta, days = load_window(window)
    x, y = cube["x"][:], cube["y"][:]
    codes = rasterize(boundary, x, y)
    with SITE_FILE.open(encoding="utf-8-sig", newline="") as f:
        sites = list(csv.DictReader(f))
    masks = masks_for_sites(sites, codes, meta, x, y)
    raw = {key: cube[key][:] for key in POINT_LAYERS.values()}
    hq, sf, layers = quality_layers(
        days, raw[RAD], raw[GAP], raw[QA], raw["Snow_Flag"], raw["QF_Cloud_Mask"]
    )
    stats = summarize_regions(days, raw[RAD], hq, sf, masks)
    write_table(folder / "sites.csv", sites)
    write_table(
        folder / "site_daily.csv", list(site_records(sites, cube, raw, days, hq, sf))
    )
    write_table(folder / "quality.csv", list(quality_rows(masks, layers)))
    for key in ("daily", "monthly", "pairs"):
        write_table(folder / (key + ".csv"), stats[key])
    np.savez_compressed(
        folder / "grids.npz",
        x=x,
        y=y,
        codes=codes,
        **layers,
        monthly=stats["maps"],
        counts=stats["counts"],
    )
    extent = meta["extent_west_east_south_north"]
    draw(folder, meta["year"], extent, codes, layers, stats, sites)
    maps = stats["maps"]
    changes = np.diff(maps, axis=1)

    def upper(values):
        finite = values[np.isfinite(values)]
        return max(1, int(np.ceil(np.quantile(finite, 0.99)))) if finite.size else 1

    report = dict(
        software_version=__version__,
        year=meta["year"],
        tile=meta["tile_id"],
        extent=extent,
        source_days=len(days),
        calendar_days=layers["calendar_days"],
        width=len(x),
        height=len(y),
        window_sha256=window_hash,
        source_ledger_sha256=meta["sources_sha256"],
        boundary_sha256=boundary_hash,
        boundary_label="纽约市规划局 24D 边界"
        if boundary_hash
        == "93f5441d8d655f7da29bc548ef9c19d1663b551db2074a1ba6b0ff2bb287c075"
        else "用户提供的五区边界",
        site_list_sha256=site_hash,
        borough_codes=NAMES,
        pixels={name: int(a.sum()) for name, a in masks.items()},
        units="nW cm-2 sr-1",
        rules=RULES,
        thresholds=[3, 5, 8],
        monthly_min=5,
        monthly_rule="Pixel median with >=5 valid days covering days 1-15 and 16-end. Equal pixel weights.",
        snow_free_rule="HQ and Snow_Flag=0 and nonfill QF_Cloud_Mask bit 10=0.",
        hq_rule="Finite nonnegative A2 daily retrieval with Mandatory_Quality_Flag=0.",
        map_ceiling=upper(maps),
        change_ceiling=upper(np.abs(changes)),
    )
    _viewer(folder, report, sites, codes, layers, raw, days, stats)
    if (
        sha256(boundary) != boundary_hash
        or sha256(SITE_FILE) != site_hash
        or sha256(window / "checksums.json") != window_hash
        or checksums(window) != json.loads((window / "checksums.json").read_bytes())
    ):
        raise ValueError("source changed during analysis")
    report["outputs"] = checksums(folder)
    (folder / "run.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    for key in ("manifest", "new", "pilot"):
        build.add_argument("--" + key, type=Path, required=True)
    analyze = commands.add_parser("analyze")
    for key in ("window", "boundary"):
        analyze.add_argument("--" + key, type=Path, required=True)
    for cmd in (build, analyze):
        cmd.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output
    with writer_lock(output.with_name(f".{output.name}.lock")):
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        with TemporaryDirectory(dir=output.parent, prefix=".nyc-") as tmp:
            folder = Path(tmp) / "output"
            if args.command == "build":
                build_window(
                    args.manifest,
                    dict(new=args.new, pilot=args.pilot),
                    folder,
                    2024,
                    POINT,
                    BBOX,
                )
                (folder / "checksums.json").write_text(
                    json.dumps(checksums(folder), sort_keys=True, indent=2),
                    encoding="utf8",
                )
            else:
                folder.mkdir()
                export(folder, args.window, args.boundary)
            folder.rename(output)
    print(output)


if __name__ == "__main__":
    main()
