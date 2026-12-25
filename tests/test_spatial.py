"""Independent native seam values in otherwise sparse synthetic A2 tiles."""

from datetime import date

import h5py
import numpy as np
import pytest
import zarr
from test_cube import listing, run, sample

from nltgrits.blackmarble import GROUP, QA, RAD, STEP, N
from nltgrits.cube import open_tile, point, sha256
from nltgrits.spatial import read_window

SEAM = {"west": -0.004, "east": 0.004, "south": -0.004, "north": 0.004}


@pytest.fixture(scope="module")
def mosaic(tmp_path_factory):
    raw = tmp_path_factory.mktemp("seam")
    paths = []
    for tile, day, i, j, value in [
        ("h17v08", "001", -1, -1, 5),
        ("h18v08", "001", -1, 0, 0),
        ("h17v09", "001", 0, -1, -999.9),
        ("h18v08", "003", -1, 0, 9),
        ("h35v08", "001", -1, -1, 11),
        ("h00v08", "001", -1, 0, 12),
    ]:
        rel = sample(raw, day=day, tile=tile)
        with h5py.File(raw / rel, "r+") as hdf:
            if tile == "h17v08":
                # Original C2 files anchor their axes at the north-west corner.
                hdf.attrs.update(
                    WestBoundingCoord=-10,
                    NorthBoundingCoord=10,
                    EastBoundingCoord=0,
                    SouthBoundingCoord=0,
                )
                hdf[GROUP]["lon"][:] = -10 + np.arange(N) * STEP
                hdf[GROUP]["lat"][:] = 10 - np.arange(N) * STEP
            hdf[GROUP][RAD][i, j] = value
            hdf[GROUP][QA][i, j] = 0 if value >= 0 else 255
        paths.append(rel)
    run(raw, listing(raw, *paths))
    return raw / "batch"


def test_cross_tile_sources_and_gaps(mosaic):
    ds = read_window([mosaic], variable=RAD, verify=True, **SEAM)
    assert ds[RAD].dtype == np.dtype("float32")
    assert ds[RAD].shape == (2, 2, 2)
    np.testing.assert_allclose(ds.x, [-1 / 480, 1 / 480])
    np.testing.assert_allclose(ds.y, [1 / 480, -1 / 480])
    assert ds.time.dt.day.values.tolist() == [1, 3]
    assert ds.valid.values.tolist() == [
        [[True, True], [False, False]],
        [[False, True], [False, False]],
    ]
    assert ds[RAD][0, 0, 0].item() == 5
    assert ds[RAD][0, 0, 1].item() == 0
    assert ds[RAD][1, 0, 1].item() == 9
    assert (
        ds[RAD].values[~ds.valid.values] == ds[RAD].attrs["source_fill_value"]
    ).all()
    assert ds.tile[ds.tile_index[1, 1].item()].item() == "h18v09"
    assert ds.item_id.sel(tile="h18v09").values.tolist() == ["", ""]
    assert ds.item_id.sel(tile="h17v09").values[0] != ""
    assert ds.item_id.sel(tile="h17v09").values[1] == ""
    lon, lat = ds.x[1].item(), ds.y[0].item()
    records = point([mosaic], lon, lat)
    for t, record in enumerate(records):
        tile = record["tile_id"]
        assert ds[RAD][t, 0, 1] == record["ntl"]
        name = ds.item_id.sel(tile=tile).values[t]
        assert name == record["item_id"]
        day = name.split(".")[1][-3:]
        source = mosaic.parent / "VNP46A2" / "2024" / day / name
        assert ds.source_sha256.sel(tile=tile).values[t] == sha256(source)
        with h5py.File(source, "r") as hdf:
            assert hdf[GROUP][RAD][-1, 0] == ds[RAD][t, 0, 1]


def test_date_filter_and_native_qa(mosaic):
    ds = read_window(
        [mosaic], variable=QA, start=date(2024, 1, 2), end=date(2024, 1, 3), **SEAM
    )
    assert ds[QA].dtype == np.dtype("uint8")
    assert ds[QA].values.tolist() == [[[255, 0], [255, 255]]]
    assert ds.valid.values.tolist() == [[[False, True], [False, False]]]
    with open_tile(mosaic, "h18v08") as tile:
        assert ds[QA][0, 0, 1] == tile[QA][1, -1, 0]


def test_window_matches_published_tile_coordinates(mosaic):
    ds = read_window([mosaic], variable=QA, west=-10, east=0, south=0, north=10)
    with open_tile(mosaic, "h17v08") as tile:
        assert tile.attrs["source_registration"] == "upper_left"
        np.testing.assert_array_equal(ds.x, tile.x)
        np.testing.assert_array_equal(ds.y, tile.y)
    # These two centers round in opposite directions under global division.
    for west, east in [
        (ds.x[131].item(), ds.x[243].item()),
        ((131.5 - N) / 240, (243.5 - N) / 240),
    ]:
        subset = read_window(
            [mosaic], variable=QA, west=west, east=east, north=-west, south=-east
        )
        np.testing.assert_array_equal(subset.x, ds.x[131:243])
        np.testing.assert_array_equal(subset.y, ds.y[131:243])


def test_antimeridian_and_center_boundaries(mosaic):
    ds = read_window(
        [mosaic],
        variable=RAD,
        west=180 - 1 / 480,
        east=-180 + 3 / 480,
        south=0,
        north=1 / 480,
    )
    np.testing.assert_allclose(ds.x, [180 - 1 / 480, -180 + 1 / 480])
    assert ds[RAD].values.tolist() == [[[11, 12]]]
    assert ds.tile.values.tolist() == ["h35v08", "h00v08"]
    assert ds.tile_index.values.tolist() == [[0, 1]]


def test_empty_duplicate_and_oversized_windows(mosaic):
    with pytest.raises(ValueError, match="overlapping"):
        read_window([mosaic, mosaic], variable=RAD, **SEAM)
    with pytest.raises(ValueError, match="max_bytes"):
        read_window([mosaic], variable=RAD, **SEAM, max_bytes=1)
    with pytest.raises(ValueError, match="max_bytes"):
        read_window([mosaic], variable=RAD, **SEAM, max_bytes=256)
    with pytest.raises(ValueError, match="no published"):
        read_window([mosaic], variable=RAD, **SEAM, start=date(2025, 1, 1))
    with pytest.raises(ValueError, match="no pixel centers"):
        read_window([mosaic], variable=RAD, west=0, east=0.001, south=0, north=1)
    with pytest.raises(ValueError, match="invalid geographic"):
        read_window([mosaic], variable=RAD, west=0, east=1, south=0, north=91)
    with pytest.raises(ValueError, match="unknown scientific"):
        read_window([mosaic], variable="x", **SEAM)


def test_merge_batches_in_date_order(mosaic, tmp_path):
    rel = sample(tmp_path, day="002", tile="h18v08")
    run(tmp_path, listing(tmp_path, rel))
    ds = read_window([tmp_path / "batch", mosaic], variable=RAD, **SEAM)
    assert ds.time.dt.day.values.tolist() == [1, 2, 3]
    assert ds.source_sha256.sel(tile="h18v08").values[1] == sha256(tmp_path / rel)
    assert ds.item_id.sel(tile="h17v08").values[1] == ""


def test_reject_incompatible_encodings_and_grid(tmp_path):
    run(
        tmp_path,
        listing(
            tmp_path, sample(tmp_path, tile="h17v08"), sample(tmp_path, tile="h18v08")
        ),
    )
    root = tmp_path / "batch"
    tile = zarr.open_group(root / "h17v08" / "cube.zarr", mode="r+")
    units = tile[RAD].attrs["source_units"]
    tile[RAD].attrs["source_units"] = "different"
    with pytest.raises(ValueError, match="incompatible"):
        read_window([root], variable=RAD, **SEAM)
    tile[RAD].attrs["source_units"] = units
    tile["x"][-1] = 0.0
    with pytest.raises(ValueError, match="grid|coordinate"):
        read_window([root], variable=RAD, **SEAM)
