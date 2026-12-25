"""Full-size offline audit, including corrupt stores with refreshed checksums."""

import json
import sys

import h5py
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import zarr
from test_cube import listing, run, sample

from nltgrits.__main__ import main
from nltgrits.cube import checksums, sha256
from nltgrits.verify import verify_batch


@pytest.mark.parametrize(
    "product,layers,nonfill",
    [("VNP46A1", 4, 4), ("VNP46A2", 7, 20), ("VNP46A3", 26, 32), ("VNP46A4", 26, 32)],
    ids=["A1", "A2", "A3", "A4"],
)
def test_layers(tmp_path, product, layers, nonfill):
    run(tmp_path, listing(tmp_path, sample(tmp_path, product)))
    batch = tmp_path / "batch"
    report = verify_batch(batch, tmp_path)
    assert report["product"] == product
    assert report["catalog_sha256"] == sha256(batch / "catalog.parquet")
    assert report["layer_frames"] == layers
    assert report["pixel_values"] == layers * 2400**2
    assert report["fill_values"] == layers * 2400**2 - nonfill
    assert ("hq_pixels" in report) == (product == "VNP46A2")


def test_multitile_cli(tmp_path, monkeypatch, capsys):
    files = [
        sample(tmp_path, day="061"),
        sample(tmp_path, tile="h11v04"),
        sample(tmp_path, day="059"),
    ]
    run(tmp_path, listing(tmp_path, *files))
    monkeypatch.setattr(
        sys,
        "argv",
        ["nltgrits", "verify", str(tmp_path / "batch"), "--raw-root", str(tmp_path)],
    )
    main()
    report = json.loads(capsys.readouterr().out)
    assert report["tiles"] == 2 and report["granules"] == 3
    assert report["layer_frames"] == 21
    assert report["finite_nonnegative_pixels"] == 12
    assert report["hq_pixels"] == 9


@pytest.fixture
def batch(tmp_path):
    run(tmp_path, listing(tmp_path, sample(tmp_path)))
    return tmp_path / "batch"


def refresh(batch):
    folder = batch / "h10v04"
    (folder / "checksums.json").write_text(
        json.dumps(checksums(folder)), encoding="utf-8"
    )


def test_upper_left_axes(tmp_path):
    source = sample(tmp_path)
    # Simulate the small rounding drift near the end of observed source axes.
    lon = -80.0 + np.arange(2400) / 240
    lat = 50.0 - np.arange(2400) / 240
    lon[-1] -= 9e-12
    lat[-1] -= 8e-12
    with h5py.File(tmp_path / source, "r+") as hdf:
        group = hdf["HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields"]
        group["lon"][:] = lon
        group["lat"][:] = lat
        hdf.attrs.update(
            WestBoundingCoord=-80,
            EastBoundingCoord=-70,
            NorthBoundingCoord=50,
            SouthBoundingCoord=40,
        )
    run(tmp_path, listing(tmp_path, source))
    batch = tmp_path / "batch"
    store = zarr.open_group(batch / "h10v04/cube.zarr", mode="r+")
    assert store.attrs["source_registration"] == "upper_left"
    assert verify_batch(batch, tmp_path)["layer_frames"] == 7
    np.testing.assert_array_equal(store["source_lon"][:], lon)
    np.testing.assert_array_equal(store["source_lat"][:], lat)
    np.testing.assert_array_equal(
        store["x"][:], -80 + (np.arange(2400) + 0.5) * (10 / 2400)
    )
    np.testing.assert_array_equal(
        store["y"][:], 50 - (np.arange(2400) + 0.5) * (10 / 2400)
    )
    for name in ("source_lon", "source_lat", "x", "y"):
        axis = store[name]
        original = axis[-1]
        axis[-1] = np.nextafter(original, 0)
        refresh(batch)
        with pytest.raises(ValueError, match=rf": {name} coordinate mismatch"):
            verify_batch(batch, tmp_path)
        axis[-1] = original
    refresh(batch)


@pytest.mark.parametrize(
    "field,reason",
    [
        ("x", "coordinate"),
        ("source_lat", "coordinate"),
        ("registration", "source_registration"),
        ("time", "time"),
        ("names", "layer names"),
        ("units", "encoding"),
        ("quality", "values"),
        ("gap", "fill positions"),
    ],
)
def test_damaged_zarr(batch, field, reason):
    store = zarr.open_group(batch / "h10v04/cube.zarr", mode="r+")
    if field in ("x", "time", "source_lat"):
        store[field][0] += 1
    elif field == "registration":
        store.attrs["source_registration"] = "upper_left"
    elif field == "names":
        del store["Snow_Flag"]
    elif field == "units":
        store["DNB_Lunar_Irradiance"].attrs["source_units"] = "wrong"
    elif field == "quality":
        store["Mandatory_Quality_Flag"][0, -1, -1] = 1
    elif field == "gap":
        # Preserve the number of missing pixels, moving one to the wrong column.
        store["Gap_Filled_DNB_BRDF-Corrected_NTL"][0, 0, 3:5] = [-999.9, 7890.25]
    refresh(batch)
    with pytest.raises(ValueError, match=reason):
        verify_batch(batch, batch.parent)


@pytest.mark.parametrize(
    "key,bad", [("hq_pixels", 4), ("item_id", "wrong.h5"), ("produced_at", "wrong")]
)
def test_catalog_evidence(batch, key, bad):
    path = batch / "catalog.parquet"
    (row,) = pq.ParquetFile(path).read().to_pylist()
    row[key] = bad
    table = pa.Table.from_pylist([row])
    pq.write_table(table, path)
    with pytest.raises(ValueError, match="catalogs differ"):
        verify_batch(batch, batch.parent)
    pq.write_table(table, batch / "h10v04/catalog.parquet")
    refresh(batch)
    with pytest.raises(ValueError, match=key):
        verify_batch(batch, batch.parent)


def test_changed_source(batch):
    (raw,) = batch.parent.glob("VNP46A2/*/*/*.h5")
    with h5py.File(raw, "r+") as hdf:
        hdf["HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields/Snow_Flag"][0, 0] = 1
    with pytest.raises(ValueError, match="source_sha256"):
        verify_batch(batch, batch.parent)
