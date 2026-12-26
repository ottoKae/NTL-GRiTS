"""Synthetic four-product example, including a missing day and a gap-filled zero."""

import csv
import hashlib
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import h5py
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_cube import END, START, listing, location, sample

from nltgrits.blackmarble import GROUP, QA, RAD, STEP
from nltgrits.catalog import create_index
from nltgrits.cube import build_batch, open_tile, query_signature, sha256
from nltgrits.inventory import PRODUCTS, select
from nltgrits.small_area import classify, extract

POINT = (-79.998, 49.998)
BBOX = (-80, 50 - 2 * STEP, -80 + 4 * STEP, 50)
LAST = date(2024, 1, 3)
COMPOSITE = "AllAngle_Composite_Snow_Free"


@pytest.fixture(scope="module")
def index(tmp_path_factory):
    root = tmp_path_factory.mktemp("four_products")
    batches = []
    for product in PRODUCTS:
        paths = [sample(root, product)]
        if product == "VNP46A2":
            paths.append(sample(root, day="003"))
            with h5py.File(root / paths[1], "r+") as hdf:
                for key in (RAD, QA):
                    layer = hdf[GROUP][key]
                    layer[0, :4] = layer.fillvalue
        elif product in ("VNP46A3", "VNP46A4"):
            with h5py.File(root / paths[0], "r+") as hdf:
                group = hdf[GROUP]
                group[COMPOSITE][0, 0] = 33.5 if product == "VNP46A3" else 44
                group[COMPOSITE + "_Num"][0, 0] = 5 if product == "VNP46A3" else 90
                group[COMPOSITE + "_Quality"][0, 0] = 1
        batch = root / "batches" / product
        build_batch(select(listing(root, *paths)), root, batch, START, END)
        batches.append(batch)
    release = root / "release"
    create_index(release, batches)
    return release


def test_classify_zero_quality_and_missing():
    result = classify(
        np.array([0, 2, 1, np.nan, np.nan]),
        np.array([np.nan, 5, np.nan, 0, np.nan]),
        np.array([0, 1, np.nan, 0, np.nan]),
    )
    assert result.dtype == np.uint8
    np.testing.assert_array_equal(result, [0, 1, 1, 2, 3])
    with pytest.raises(ValueError, match="same shape"):
        classify(np.zeros(2), np.zeros(2), np.zeros(1))


def test_display_bounds_do_not_modify_samples(monkeypatch, tmp_path):
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path / "mpl"))
    pytest.importorskip("matplotlib")
    from examples.small_area import scale

    assert scale(np.array([np.nan]))["ticks"] == []
    assert scale(np.array([np.nan, 0]))["ticks"] == [0]
    values = np.zeros(200)
    values[-1] = 10
    assert scale(values)["vmax"] == 10
    values[1:-1] = 1
    assert scale(values)["vmax"] == 1 and values[-1] == 10


def test_small_area_series_and_sources(index):
    data = extract(index, POINT, BBOX, START, LAST, START, 2024)
    points = data["points"]
    first, last = data["regions"]
    assert [p["date"] for p in points] == ["2024-01-01", "2024-01-03"]
    assert points[0]["ntl"] == 0 and points[0]["high_quality"]
    assert points[1]["ntl"] is None and not points[1]["high_quality"]
    assert points[1]["ntl_gap_filled"] == 0
    meta = data["meta"]
    assert meta["tile_id"] == "h10v04" and len(meta["sources"]) == 5
    assert meta["row_slice"] == [0, 2] and meta["col_slice"] == [0, 4]
    assert meta["point"]["window_row"] == meta["point"]["window_col"] == 0
    assert data["extent"] == pytest.approx((BBOX[0], BBOX[2], BBOX[1], BBOX[3]))
    np.testing.assert_equal(data["daily"][0, 0], [0, 20.5, np.nan, 7890.25])
    assert np.isnan(data["daily"][1]).all()
    np.testing.assert_array_equal(
        data["classes"],
        [[[0, 1, 2, 0], [3, 3, 3, 3]], [[2, 2, 2, 2], [3, 3, 3, 3]]],
    )
    for row, point, day in zip(data["regions"], points, ("001", "003"), strict=True):
        assert row["pixels"] == row["retrieved"] + row["gap_only"] + row["missing"] == 8
        assert row["retrieved"] == row["hq"] + row["other"]
        assert row["hq_fraction"] == row["hq"] / 8
        for name in ("date", "tile_id", "item_id", "source_sha256"):
            assert row[name] == point[name]
        source = index.parent / location(day=day)
        assert row["item_id"] == source.name
        assert row["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert [first[k] for k in ("hq", "other", "gap_only", "missing")] == [2, 1, 1, 4]
    assert first["hq_median"] == 3945.125
    assert last["hq"] == 0 and last["gap_only"] == 4 and last["hq_median"] is None

    products = data["products"]
    assert [p["product"] for p in products] == list(PRODUCTS)
    assert [p["variable"] for p in products] == [
        "DNB_At_Sensor_Radiance",
        RAD,
        COMPOSITE,
        COMPOSITE,
    ]
    assert [p["raw"] for p in products] == [11, 0, 33.5, 44]
    assert all(p["units"] and str(p["range_start"]) == str(START) for p in products)
    assert [str(p["range_end"]) for p in products[2:]] == ["2024-01-31", "2024-12-31"]
    assert [(p["num"], p["quality"]) for p in products[2:]] == [(5, 1), (90, 1)]
    assert data["overview"].shape == (4, 2, 4)
    np.testing.assert_array_equal(data["overview"][:, 0, 0], [11, 0, 33.5, 44])
    assert np.isnan(data["overview"][:, 1]).all()


def test_reject_outside_point_and_overlapping_products(index):
    with pytest.raises(ValueError, match="point outside"):
        extract(index, (-79.5, 49.998), BBOX, START, LAST, START, 2024)
    with pytest.raises(ValueError, match="missing VNP46A3"):
        extract(index, POINT, BBOX, START, LAST, date(2024, 2, 1), 2024)
    root = index.parent
    batches = [root / "batches" / product for product in PRODUCTS]
    replay = root / "replay"
    build_batch(select(batches[1] / "inventory.csv"), root, replay, START, END)
    duplicate = root / "overlap"
    create_index(duplicate, [*batches, replay])
    with pytest.raises(ValueError, match="duplicate VNP46A2"):
        extract(duplicate, POINT, BBOX, START, LAST, START, 2024)


def test_mixed_a1_units_keep_exact_index_identity(index):
    root = index.parent
    raw = root / "mixed"
    paths = [sample(raw, "VNP46A1", day) for day in ("001", "002")]
    with h5py.File(raw / paths[0], "r+") as hdf:
        hdf[GROUP]["QF_DNB"].attrs["units"] = "class flags"
    batch = raw / "batch"
    build_batch(select(listing(raw, *paths)), raw, batch, START, END)
    release = root / "mixed-release"
    info = create_index(release, [batch, *(root / "batches" / p for p in PRODUCTS[1:])])
    data = extract(release, POINT, BBOX, START, LAST, START, 2024)
    with open_tile(batch, "h10v04") as tile:
        signature = query_signature(tile)
        assert (
            data["meta"]["sources"][0]["processing_signature"]
            == tile.attrs["processing_signature"]
        )
        assert signature != tile.attrs["processing_signature"]
    assert data["products"][0]["raw"] == 11
    # A normalized signature in the source index must still be rejected.
    path = release / "index.parquet"
    table = pq.read_table(path)
    values = table["processing_signature"].to_pylist()
    values[0] = signature
    col = table.schema.get_field_index("processing_signature")
    pq.write_table(
        table.set_column(col, "processing_signature", pa.array(values)), path
    )
    info["index_sha256"] = sha256(path)
    (release / "release.json").write_text(json.dumps(info), encoding="utf8")
    with pytest.raises(ValueError, match="A1 source signature"):
        extract(release, POINT, BBOX, START, LAST, START, 2024)


def test_small_area_cli(index, tmp_path, monkeypatch):
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path / "mpl"))
    monkeypatch.setenv("MPLBACKEND", "Agg")
    pytest.importorskip("matplotlib")
    repo = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("PYTHONPATH", str(repo))
    out = tmp_path / "report"
    cmd = [
        sys.executable,
        str(repo / "examples/small_area.py"),
        "--index",
        str(index),
        "--output",
        str(out),
        "--point",
        *map(str, POINT),
        "--bbox",
        *map(str, BBOX),
        "--start",
        str(START),
        "--end",
        str(LAST),
        "--month",
        "2024-01",
        "--year",
        "2024",
    ]
    subprocess.run(cmd, check=True)
    names = {
        "a2_point.csv",
        "a2_region.csv",
        "products_at_point.csv",
        "products.png",
        "a2_slices.png",
        "a2_series.png",
    }
    assert {p.name for p in out.iterdir()} == names | {"run.json"}
    record = (out / "run.json").read_bytes()
    meta = json.loads(record)
    assert meta["calendar_days"] == 3 and meta["point_hq_days"] == 1
    assert meta["a2_dates"] == ["2024-01-01", "2024-01-03"]
    assert json.loads(record)["outputs"] == {
        name: hashlib.sha256((out / name).read_bytes()).hexdigest() for name in names
    }
    for image in out.glob("*.png"):
        assert image.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    def rows(name):
        with (out / name).open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    start, end = rows("a2_point.csv")
    assert float(start["ntl"]) == 0 and end["ntl"] == ""
    assert float(end["ntl_gap_filled"]) == 0
    first, last = rows("a2_region.csv")
    assert float(first["hq_median"]) == 3945.125 and last["hq_median"] == ""
    assert [r["product"] for r in rows("products_at_point.csv")] == list(PRODUCTS)
    assert subprocess.run(cmd, capture_output=True).returncode != 0
    assert (out / "run.json").read_bytes() == record
