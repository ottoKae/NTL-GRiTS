"""Replay one synthetic tile using the CLI; requires no satellite files or network."""

import argparse
import csv
import hashlib
import io
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import h5py
import numpy as np
import pyarrow.parquet as pq
import zarr

# Documented Collection 002 values, intentionally independent of the parser.
RAD = "DNB_BRDF-Corrected_NTL"
GAP = "Gap_Filled_DNB_BRDF-Corrected_NTL"
QA = "Mandatory_Quality_Flag"
FIELDS = {
    RAD: ("f4", -999.9, 1, "nWatts/(cm^2 sr)"),
    GAP: ("f4", -999.9, 1, "nWatts/(cm^2 sr)"),
    QA: ("u1", 255, 1, "Flag, no units"),
    "Snow_Flag": ("u1", 255, 1, "Flag, no units"),
    "DNB_Lunar_Irradiance": ("u2", 65535, 0.1, "nWatts/cm^2"),
    "Latest_High_Quality_Retrieval": ("u1", 255, 1, "Number of Days"),
    "QF_Cloud_Mask": ("u2", 65535, 1, "Flag, no units"),
}
GROUP = "HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields"


def make_file(root, day, radiance, gap, quality):
    label = date(2024, 7, day)
    doy = label.strftime("%j")
    name = f"VNP46A2.A2024{doy}.h10v04.002.2025100112233.h5"
    rel = f"VNP46A2/2024/{doy}/{name}"
    path = root / rel
    path.parent.mkdir(parents=True)
    with h5py.File(path, "x") as f:
        f.attrs.update(
            ShortName="VNP46A2",
            VersionID="002",
            LocalGranuleID=name,
            PlatformShortName="SUOMI-NPP",
            RangeBeginningDate=str(label),
            RangeEndingDate=str(label),
            WestBoundingCoord=-80.0,
            EastBoundingCoord=-70.0,
            NorthBoundingCoord=50.0,
            SouthBoundingCoord=40.0,
            ProductionTime="2025-04-10 11:22:33.000",
        )
        group = f.create_group(GROUP)
        offset = np.arange(2400) / 240
        group["lon"] = -80 + offset
        group["lat"] = 50 - offset
        for key, (dtype, fill, scale, unit) in FIELDS.items():
            layer = group.create_dataset(
                key, (2400, 2400), dtype=dtype, chunks=(120, 120), fillvalue=fill
            )
            layer.attrs.update(
                _FillValue=np.dtype(dtype).type(fill),
                units=unit,
                scale_factor=scale,
                offset=0,
            )
        group[RAD][2228, 1438] = radiance
        group[GAP][2228, 1438] = gap
        group[QA][2228, 1438] = quality
    return (
        rel,
        path.stat().st_size,
        "https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/" + rel,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new, disposable directory")
    parser.add_argument(
        "--console", action="store_true", help="also test the installed wheel command"
    )
    args = parser.parse_args()
    root = args.destination.resolve()
    root.mkdir(parents=True)
    commands = [[sys.executable, "-m", "nltgrits"]]
    if args.console:
        import nltgrits

        assert "site-packages" in Path(nltgrits.__file__).resolve().parts
        commands.append(
            [
                str(
                    Path(sys.executable).with_name(
                        "nltgrits" + Path(sys.executable).suffix
                    )
                )
            ]
        )

    def invoke(*argv):
        outputs = [
            subprocess.check_output([*cmd, *map(str, argv)], text=True)
            for cmd in commands
        ]
        return outputs

    listing = root / "inventory.csv"
    with listing.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["relative_path", "size_bytes", "url"])
        for day, values in enumerate([(0, 0, 0), (-999.9, 20, 255), (8, 12, 1)], 1):
            writer.writerow(make_file(root, day, *values))
    scope = [
        "--product",
        "VNP46A2",
        "--start",
        "2024-07-01",
        "--end",
        "2024-07-03",
        "--tile",
        "h10v04",
    ]
    plans = invoke("plan", listing, *scope)
    assert len(set(plans)) == 1 and json.loads(plans[0])["VNP46A2"]["granules"] == 3
    batch = root / "batch"
    built = invoke("build", listing, *scope, "--raw-root", root, "--output", batch)
    assert [json.loads(r)["reused_tiles"] for r in built] == list(range(len(commands)))
    reports = invoke("inspect", batch, "--tile", "h10v04", "--verify")
    assert len(set(reports)) == 1
    meta = json.loads(reports[0])
    assert meta["time_bounds_utc"][-1] == ["2024-07-03", "2024-07-04"]
    assert meta["variables"][QA]["flag_values"] == list(range(6))
    from nltgrits.metadata import open_decoded_tile

    with open_decoded_tile(batch, "h10v04", verify=True) as ds:
        np.testing.assert_allclose(ds[RAD][:, 2228, 1438], [0, np.nan, 8])
        assert ds[QA][:, 2228, 1438].values.tolist() == [0, 255, 1]
    result = invoke("point", batch, "--lon", "-74.006", "--lat", "40.7128", "--verify")
    assert len(set(result)) == 1
    rows = list(csv.DictReader(io.StringIO(result[0])))
    assert [r["ntl"] for r in rows] == ["0.0", "", "8.0"]
    assert [r["high_quality"] for r in rows] == ["True", "False", "False"]
    assert rows[1]["ntl_gap_filled"] == "20.0"
    catalog = pq.ParquetFile(batch / "catalog.parquet").read().to_pylist()
    store = zarr.open_group(batch / "h10v04/cube.zarr", mode="r")
    assert store.attrs["source_registration"] == "upper_left"
    assert store["source_lon"][0] == -80 and store["source_lat"][0] == 50
    assert store["x"][0] == -80 + 1 / 480 and store["y"][0] == 50 - 1 / 480
    for r, source in zip(rows, catalog, strict=True):
        path = root / source["source_path"]
        assert r["item_id"] == path.name and r["date"] == str(source["date"])
        assert abs(float(r["lon_center"]) + 74.00625) < 1e-9
        assert abs(float(r["lat_center"]) - 40.71458333333333) < 1e-9
        assert r["source_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        with h5py.File(path, "r") as f:
            for name in FIELDS:
                src = f[GROUP][name]
                out = store[name]
                assert out.dtype == src.dtype
                np.testing.assert_array_equal(
                    out[source["time_index"], 2212:2244, 1422:1454],
                    src[2212:2244, 1422:1454],
                )
    print("Synthetic A2 window and provenance verified.")
    print(result[0], end="")


if __name__ == "__main__":
    main()
