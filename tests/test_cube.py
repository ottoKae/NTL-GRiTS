"""Offline native-size fixtures. No sensor pixels or network requests."""

import csv
import sys
from calendar import monthrange
from datetime import date

import h5py
import numpy as np
import pyarrow.parquet as pq
import pytest

from nltgrits.__main__ import main
from nltgrits.blackmarble import (
    A2,
    GAP,
    GROUP,
    QA,
    RAD,
    REQUIRED,
    STEP,
    N,
    high_quality,
    locate,
)
from nltgrits.cube import build_batch, open_tile, point, sha256
from nltgrits.inventory import BASE, plan, select

START = date(2024, 1, 1)
END = date(2024, 12, 31)


def location(product="VNP46A2", day="001", tile="h10v04", year=2024):
    name = f"{product}.A{year}{day}.{tile}.002.2025100112233.h5"
    return f"{product}/{year}/{day}/{name}"


def listing(root, *paths):
    path = root / "inventory.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["relative_path", "size_bytes", "url"])
        for rel in paths:
            size = (root / rel).stat().st_size if (root / rel).exists() else 10
            writer.writerow([rel, size, BASE + rel])
    return path


def sample(root, product="VNP46A2", day="001", tile="h10v04", year=2024):
    rel = location(product, day, tile, year)
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    west = int(tile[1:3]) * 10 - 180
    north = 90 - int(tile[4:]) * 10
    with h5py.File(path, "x") as hdf:
        hdf.attrs["ShortName"] = np.bytes_(product)
        hdf.attrs["VersionID"] = "002"
        hdf.attrs["LocalGranuleID"] = path.name
        hdf.attrs["PlatformShortName"] = "SUOMI-NPP"
        hdf.attrs["ProductionTime"] = "2025-04-10 11:22:33.000"
        start = date.fromordinal(date(year, 1, 1).toordinal() + int(day) - 1)
        end = start
        if product == "VNP46A3":
            end = start.replace(day=monthrange(year, start.month)[1])
        elif product == "VNP46A4":
            end = date(year, 12, 31)
        hdf.attrs["RangeBeginningDate"] = start.isoformat()
        hdf.attrs["RangeEndingDate"] = end.isoformat()
        group = hdf.create_group(GROUP)
        offset = (np.arange(N) + 0.5) * STEP
        group["lat"] = north - offset
        group["lon"] = west + offset
        for name in sorted(REQUIRED[product]):
            dtype, fill, scale = A2.get(name, ("f4", -999.9, 1.0))
            unit = {
                "UTC_Time": "decimal hours",
                "QF_DNB": "flag, no units",
                "DNB_Lunar_Irradiance": "nWatts/cm^2",
                "Latest_High_Quality_Retrieval": "Number of Days",
                "DNB_Platform": "platform, no units",
                "Land_Water_Mask": "land water mask, no units",
            }.get(name, "nWatts/(cm^2 sr)" if dtype == "f4" else "flag, no units")
            if name == "QF_DNB":
                dtype, fill = "u2", 65535
            if name.endswith("_Num"):
                dtype, fill = "u2", 65535
                unit = "number of observations"
            if name.endswith("_Quality"):
                unit = "flag, no units"
            if name.endswith("_Quality") or name in {"DNB_Platform", "Land_Water_Mask"}:
                dtype, fill = "u1", 255
            ds = group.create_dataset(
                name, shape=(N, N), dtype=dtype, chunks=(600, 600), fillvalue=fill
            )
            ds.attrs["_FillValue"] = np.array([fill], dtype=dtype)
            ds.attrs["scale_factor"] = scale
            ds.attrs["offset"] = 0
            ds.attrs["units"] = unit
            if name == RAD:
                ds[0, :4] = [0, 20.5, fill, 7890.25]
                ds[-1, -1] = int(day)
            elif name == GAP:
                ds[0, :4] = [0, 2.0, 5.5, 7890.25]
            elif name == QA:
                ds[0, :4] = [0, 1, 255, 0]
                ds[-1, -1] = 0
            elif product == "VNP46A2" and name == "Snow_Flag":
                ds[0, :4] = [0, 1, 255, 1]
            elif product == "VNP46A2" and name == "QF_Cloud_Mask":
                ds[0, :4] = [0, 65535, 2, 1024]
            elif name.endswith("_Num"):
                ds[0, :3] = [11, 0, fill]
            else:
                ds[0, 0] = 11
    return rel


def run(root, path):
    return build_batch(select(path), root, root / "batch", START, END)


def test_plan(tmp_path):
    path = listing(
        tmp_path,
        location(),
        location(day="002"),
        location(tile="h00v00"),
        location("VNP46A4", tile="h35v17"),
        "note.xml",
    )
    summary = plan(select(path))
    assert summary["VNP46A2"] == {
        "first_label": "2024-01-01",
        "last_label": "2024-01-02",
        "labels": 2,
        "distinct_tiles": 2,
        "granules": 3,
        "tiles_per_label_min": 1,
        "tiles_per_label_max": 2,
        "listed_bytes": 30,
    }
    assert len(list(select(path, "VNP46A2", START, START, ["h10v04"]))) == 1


@pytest.mark.parametrize(
    "bad",
    [
        location(day="000"),
        location(day="366", year=2023),
        location(tile="h36v00"),
        location(tile="h00v18"),
        location().replace(".002.", ".001."),
        "../" + location(),
        location().replace("/001/", "/002/"),
        location().replace("112233", "252233"),
    ],
)
def test_bad_granule(tmp_path, bad):
    with pytest.raises(ValueError, match="line 2"):
        plan(select(listing(tmp_path, bad)))


def test_reprocessing_ambiguity(tmp_path):
    rel = location(day="366")
    with pytest.raises(ValueError, match="duplicate"):
        plan(select(listing(tmp_path, rel, rel.replace("112233", "112234"))))


def test_build_checks_receipt_before_first_write_and_reuse(tmp_path):
    rel = sample(tmp_path)
    path = tmp_path / rel
    manifest = listing(tmp_path, rel)
    size = path.stat().st_size
    receipt = tmp_path / "_download_logs/fetch-test/files.csv"
    receipt.parent.mkdir(parents=True)
    receipt.write_text(
        "relative_path,status,size_bytes,sha256,url\n"
        f"{rel},downloaded,{size},{sha256(path)},{BASE + rel}\n",
        encoding="utf-8",
    )
    original = path.read_bytes()
    with h5py.File(path, "r+") as hdf:
        hdf[GROUP][RAD][0, 0] = 111.25
    assert path.stat().st_size == size
    with pytest.raises(ValueError, match="receipt SHA-256 mismatch"):
        run(tmp_path, manifest)
    assert not (tmp_path / "batch/h10v04").exists()
    assert not (tmp_path / "batch/catalog.parquet").exists()
    path.write_bytes(original)
    assert run(tmp_path, manifest)["reused_tiles"] == 0
    assert run(tmp_path, manifest)["reused_tiles"] == 1
    receipt.write_text(
        receipt.read_text(encoding="utf-8").replace(sha256(path), "0" * 64),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="receipt SHA-256 mismatch"):
        run(tmp_path, manifest)


def test_daily_roundtrip_and_restart(tmp_path):
    later = sample(tmp_path, day="061")
    earlier = sample(tmp_path, day="059")
    path = listing(tmp_path, later, earlier)
    root = tmp_path / "batch"
    assert run(tmp_path, path)["granules"] == 2
    catalog = pq.ParquetFile(root / "catalog.parquet").read().to_pylist()
    assert [row["source_path"] for row in catalog] == [earlier, later]
    assert [row["range_start"] for row in catalog] == ["2024-02-28", "2024-03-01"]
    assert [row["range_end"] for row in catalog] == ["2024-02-28", "2024-03-01"]
    assert catalog[0]["produced_at"] == "2025-04-10T11:22:33Z"
    assert [row["hq_pixels"] for row in catalog] == [3, 3]
    assert [row["finite_nonnegative_pixels"] for row in catalog] == [4, 4]
    assert catalog[0]["source_sha256"] == sha256(tmp_path / earlier)
    with open_tile(root, "h10v04", verify=True) as ds:
        assert ds.sizes == {"time": 2, "y": 2400, "x": 2400}
        assert ds.time.values.astype("datetime64[D]").tolist() == [
            date(2024, 2, 28),
            date(2024, 3, 1),
        ]
        assert ds[QA].dtype == np.dtype("u1")
        assert ds[RAD].dtype == np.dtype("f4")
        assert ds.x[0] == -80 + STEP / 2 and ds.y[0] == 50 - STEP / 2
        assert ds[RAD][:, -1, -1].values.tolist() == [59, 61]
        assert ds[GAP][0, 0, 2] == 5.5 and ds[RAD][0, 0, 2] < 0
        assert ds["DNB_Lunar_Irradiance"].attrs["source_scale_factor"] == 0.1
        assert ds["QF_Cloud_Mask"][0, 0, :4].values.tolist() == [0, 65535, 2, 1024]
        assert ds["Snow_Flag"][0, 0, :4].values.tolist() == [0, 1, 255, 1]
        mask = high_quality(ds[RAD][0, 0, :4], ds[QA][0, 0, :4])
        assert mask.values.tolist() == [True, False, False, True]
    stamp = (root / "catalog.parquet").stat().st_mtime_ns
    assert run(tmp_path, path)["reused_tiles"] == 1
    assert (root / "catalog.parquet").stat().st_mtime_ns == stamp
    with pytest.raises(ValueError, match="different selection"):
        run(tmp_path, listing(tmp_path, earlier))
    path = listing(tmp_path, later, earlier)
    with h5py.File(tmp_path / earlier, "r+") as hdf:
        hdf[GROUP][RAD][0, 0] = 9.0
    with pytest.raises(ValueError, match="source content changed"):
        run(tmp_path, path)
    with (root / "h10v04/cube.zarr/x/zarr.json").open("ab") as f:
        f.write(b" ")
    with pytest.raises(ValueError, match="integrity"):
        open_tile(root, "h10v04", verify=True)


@pytest.mark.parametrize("product", ["VNP46A1", "VNP46A3", "VNP46A4"])
def test_other_native_layers(tmp_path, product):
    rel = sample(tmp_path, product)
    run(tmp_path, listing(tmp_path, rel))
    with open_tile(tmp_path / "batch", "h10v04", verify=True) as ds:
        assert ds.attrs["product"] == product
        assert set(ds.data_vars) == REQUIRED[product]
        for name in ds.data_vars:
            assert ds[name][0, 0, 0] == 11
            if name.endswith("_Num"):
                assert ds[name][0, 0, :3].values.tolist() == [11, 0, 65535]


def test_interrupted_batch_and_grid_validation(tmp_path):
    first = sample(tmp_path, tile="h00v01")
    last = sample(tmp_path, tile="h35v15")
    with h5py.File(tmp_path / last, "r+") as hdf:
        hdf[GROUP]["lon"][0] = 170
    path = listing(tmp_path, last, first)
    with pytest.raises(ValueError, match="lon"):
        run(tmp_path, path)
    assert (tmp_path / "batch/h00v01/catalog.parquet").is_file()
    assert not (tmp_path / "batch/catalog.parquet").exists()
    with h5py.File(tmp_path / last, "r+") as hdf:
        hdf[GROUP]["lon"][0] = 170 + STEP / 2
    report = run(tmp_path, path)
    assert report["reused_tiles"] == 1 and report["tiles"] == 2
    with open_tile(tmp_path / "batch", "h35v15") as ds:
        assert ds.x[-1] == pytest.approx(180 - STEP / 2)


def test_encoding_drift_and_truncation(tmp_path):
    rel = sample(tmp_path)
    with h5py.File(tmp_path / rel, "r+") as hdf:
        hdf[GROUP][RAD].attrs["scale_factor"] = 0.1
    path = listing(tmp_path, rel)
    with pytest.raises(ValueError, match="incompatible"):
        run(tmp_path, path)
    with (tmp_path / rel).open("ab") as stream:
        stream.write(b"x")
    with pytest.raises(ValueError, match="size"):
        run(tmp_path, path)


def test_global_pixel_edges():
    assert locate(-180, 90) == ("h00v00", 0, 0)
    assert locate(0, 0) == ("h18v09", 0, 0)
    assert locate(179.99999, -89.99999) == ("h35v17", 2399, 2399)
    assert locate(-80, 50) == ("h10v04", 0, 0)
    for lon, lat in [(180, 0), (0, -90), (0, float("nan"))]:
        with pytest.raises(ValueError):
            locate(lon, lat)


def test_cli_point_across_years(tmp_path, monkeypatch, capsys):
    path = listing(tmp_path, sample(tmp_path, day="366"), sample(tmp_path, year=2025))

    def cli(*args):
        monkeypatch.setattr(sys, "argv", ["nltgrits", *map(str, args)])
        main()
        return capsys.readouterr().out

    assert '"granules": 2' in cli("plan", path)
    batches = []
    for label in ("2025-01-01", "2024-12-31"):
        batch = tmp_path / label
        cli(
            "build",
            path,
            "--product",
            "VNP46A2",
            "--start",
            label,
            "--end",
            label,
            "--raw-root",
            tmp_path,
            "--output",
            batch,
            "--all-tiles",
        )
        batches.append(batch)
    data = cli("point", *batches, "--lon", -80, "--lat", 50, "--verify")
    records = list(csv.DictReader(data.splitlines()))
    assert [r["date"] for r in records] == ["2024-12-31", "2025-01-01"]
    assert all(r["ntl"] == "0.0" and r["high_quality"] == "True" for r in records)
    gap = point(batches, -79.99, 49.999)[0]
    assert gap["ntl"] is None and gap["ntl_gap_filled"] == 5.5
    assert gap["high_quality"] is False and gap["mandatory_qa"] is None
    assert gap["item_id"].startswith("VNP46A2.A2024366")
    with pytest.raises(ValueError, match="overlapping"):
        point(batches * 2, -80, 50)
