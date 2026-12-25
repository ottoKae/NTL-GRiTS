"""Two synthetic archives, two available dates, one complete leap-year calendar."""

import csv
import hashlib
from datetime import date, timedelta

import h5py
import numpy as np
import pytest
import zarr
from test_cube import sample

from nltgrits.annual import build_window
from nltgrits.blackmarble import A2, GROUP, QA, RAD, STEP, N
from nltgrits.inventory import BASE

POINT = (-74.006, 40.7128)
ROWS, COLS = slice(2227, 2229), slice(1438, 1442)
BBOX = (-80 + 1438 * STEP, 50 - 2229 * STEP, -80 + 1442 * STEP, 50 - 2227 * STEP)
DATES = (date(2024, 2, 29), date(2024, 12, 31))


def entry(root, origin, path):
    data = (root / path).read_bytes()
    return dict(
        relative_path=path,
        size_bytes=len(data),
        url=BASE + path,
        md5=hashlib.md5(data, usedforsecurity=False).hexdigest(),
        origin=origin,
    )


@pytest.fixture(scope="module")
def archives(tmp_path_factory):
    roots, records = {}, []
    # Reverse the order so provenance and time alignment cannot follow CSV order.
    for origin, day in (("new", "366"), ("pilot", "060")):
        root = roots[origin] = tmp_path_factory.mktemp(origin)
        path = sample(root, day=day)
        with h5py.File(root / path, "r+") as hdf:
            hdf.attrs.update(
                WestBoundingCoord=-80,
                EastBoundingCoord=-70,
                NorthBoundingCoord=50,
                SouthBoundingCoord=40,
            )
            group = hdf[GROUP]
            group["lon"][:] = -80 + np.arange(N) * STEP
            group["lat"][:] = 50 - np.arange(N) * STEP
            for name in A2:
                layer = group[name]
                if day == "366" and name in (RAD, QA):
                    continue
                layer[2228, COLS] = layer[0, :4]
        records.append(entry(root, origin, path))
    return roots, records


def manifest(root, records):
    path = root / "input.csv"
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    return path


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def test_annual_cube_and_calendar(tmp_path, archives):
    roots, records = archives
    output = tmp_path / "window"
    args = manifest(tmp_path, records), roots, output, 2024, POINT, BBOX
    build_window(*args)
    cube = zarr.open_group(output / "cube.zarr", mode="r")
    np.testing.assert_array_equal(
        cube["time"][:], [(d - date(1970, 1, 1)).days for d in DATES]
    )
    centers = (np.arange(N) + 0.5) * STEP
    np.testing.assert_array_equal(cube["x"][:], -80 + centers[COLS])
    np.testing.assert_array_equal(cube["y"][:], 50 - centers[ROWS])
    sources = rows(output / "sources.csv")
    labels = list(map(str, DATES))
    assert [r["date"] for r in sources] == labels
    for i, (row, record) in enumerate(zip(sources, reversed(records), strict=True)):
        raw = roots[record["origin"]] / record["relative_path"]
        assert int(row["time_index"]) == i and row["item_id"] == raw.name
        assert row["origin"] == record["origin"] and row["md5"] == record["md5"]
        assert row["source_sha256"] == hashlib.sha256(raw.read_bytes()).hexdigest()
        with h5py.File(raw, "r") as hdf:
            g = hdf[GROUP]
            np.testing.assert_array_equal(cube["source_lon"][:], g["lon"][COLS])
            np.testing.assert_array_equal(cube["source_lat"][:], g["lat"][ROWS])
            for key in A2:
                assert cube[key].dtype == g[key].dtype and cube[key].shape == (2, 2, 4)
                np.testing.assert_array_equal(cube[key][i], g[key][ROWS, COLS])

    daily = rows(output / "daily.csv")
    assert [row["date"] for row in daily] == [
        str(date(2024, 1, 1) + timedelta(days=i)) for i in range(366)
    ]
    assert [row["date"] for row in daily if row["source"] == "True"] == labels
    for row in daily:
        if row["date"] not in labels:
            assert row["source"] == "False"
            assert all(
                value == ""
                for key, value in row.items()
                if key not in ("source", "date")
            )
    leap, last = daily[59], daily[-1]
    assert [leap["item_id"], last["item_id"]] == [s["item_id"] for s in sources]
    assert float(leap["ntl"]) == 0 and leap["high_quality"] == "True"
    assert int(leap["mandatory_qa"]) == 0
    assert [int(leap[k]) for k in ("hq", "other", "gap_only", "missing")] == [
        2,
        1,
        1,
        4,
    ]
    assert float(leap["hq_fraction"]) == 0.25
    assert float(leap["hq_median"]) == 3945.125
    assert (
        last["ntl"] == last["mandatory_qa"] == "" and float(last["ntl_gap_filled"]) == 0
    )
    assert last["high_quality"] == "False" and last["hq_median"] == ""
    assert int(last["gap_only"]) == 4 and float(last["hq_fraction"]) == 0
    with pytest.raises(FileExistsError):
        build_window(*args)
    assert rows(output / "daily.csv") == daily


@pytest.mark.parametrize(
    "issue, expected",
    [
        ("duplicate", "duplicate day"),
        ("year", "expected VNP46A2"),
        ("point", "point outside"),
        ("tile", "single tile"),
        ("md5", "MD5 mismatch"),
        ("size", "path or size"),
        ("origin", "archive alias"),
        ("missing", None),
    ],
)
def test_invalid_annual_inputs_are_not_published(tmp_path, archives, issue, expected):
    roots, original = archives
    records = [r.copy() for r in original]
    point, bbox = POINT, BBOX
    if issue == "duplicate":
        records.append(records[0])
    elif issue == "year":
        roots = dict(roots, previous=tmp_path)
        records.append(entry(tmp_path, "previous", sample(tmp_path, year=2023)))
    elif issue == "point":
        point = (-74.1, 40.7)
    elif issue == "tile":
        bbox = (BBOX[0], BBOX[1], -69.999, BBOX[3])
    elif issue == "md5":
        records[0]["md5"] = "0" * 32
    elif issue == "size":
        records[0]["size_bytes"] += 1
    elif issue == "origin":
        records[0]["origin"] = "unlisted"
    elif issue == "missing":
        roots = dict(roots, new=tmp_path)
    output = tmp_path / "window"
    error = FileNotFoundError if issue == "missing" else ValueError
    with pytest.raises(error, match=expected):
        build_window(manifest(tmp_path, records), roots, output, 2024, point, bbox)
    assert not output.exists()


def test_daily_median_keeps_precision_and_point_retains_negative(tmp_path):
    path = sample(tmp_path)
    pair = np.array([1, np.nextafter(np.float32(1), np.float32(2))], dtype="f4")
    with h5py.File(tmp_path / path, "r+") as hdf:
        group = hdf[GROUP]
        group["lon"][:] = -80 + (np.arange(N) + 0.5) / 240
        group["lat"][:] = 50 - (np.arange(N) + 0.5) / 240
        group[RAD][0, :3] = [-0.125, *pair]
        group[QA][0, :3] = 0
    src = manifest(tmp_path, [entry(tmp_path, "archive", path)])
    result = build_window(
        src,
        {"archive": tmp_path},
        tmp_path / "out",
        2024,
        (-79.998, 49.998),
        (-80, 50 - STEP, -80 + 3 * STEP, 50),
    )
    first = result["daily"][0]
    assert first["ntl"] == -0.125 and first["high_quality"] is False
    assert first["hq"] == 2 and first["hq_median"] == 1 + 2**-24


def test_equivalent_center_rounding_preserves_registered_axis(tmp_path):
    path = sample(tmp_path)
    x = -80 + (np.arange(N) + 0.5) / 240
    with h5py.File(tmp_path / path, "r+") as hdf:
        hdf[GROUP]["lon"][:] = x
        hdf[GROUP]["lat"][:] = 50 - (np.arange(N) + 0.5) / 240
    src = manifest(tmp_path, [entry(tmp_path, "archive", path)])
    build_window(
        src,
        {"archive": tmp_path},
        tmp_path / "out",
        2024,
        (-79.998, 49.998),
        (-80, 50 - STEP, -70, 50),
    )
    cube = zarr.open_group(tmp_path / "out" / "cube.zarr", mode="r")
    np.testing.assert_array_equal(cube["x"][:], x)
