"""Native v3 metadata, provenance and physical values, with real-size synthetic stores."""

import json
import sys

import h5py
import numpy as np
import pytest
import zarr
from test_cube import listing, run, sample

from nltgrits.__main__ import main
from nltgrits.blackmarble import _SPECS, GROUP, QA, RAD
from nltgrits.cube import checksums, open_tile
from nltgrits.metadata import PROFILE, describe, inspect_tile, open_decoded_tile
from nltgrits.verify import verify_batch

TILE = "h10v04"


def make(root, product="VNP46A2"):
    rel = sample(root, product)
    with h5py.File(root / rel, "r+") as f:
        if product == "VNP46A2":
            f[GROUP]["DNB_Lunar_Irradiance"][0, :3] = [0, 34, 65535]
        if product == "VNP46A3":
            f.attrs["RangeBeginningDate"] = "2024-01-03"
            f.attrs["RangeEndingDate"] = "2024-01-19"
        if product == "VNP46A1":
            v = f[GROUP].create_dataset(
                "Radiance_M10",
                shape=(2400, 2400),
                chunks=(600, 600),
                dtype="u2",
                fillvalue=65535,
            )
            v.attrs.update(
                _FillValue=65535,
                scale_factor=0.0013,
                offset=-0.04,
                units="W/(m2 micron sr)",
            )
            v[0, :2] = [0, 100]
    run(root, listing(root, rel))
    return root / "batch"


def test_inspect_and_decoded_view(tmp_path, monkeypatch, capsys):
    batch = make(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["nltgrits", "inspect", str(batch), "--tile", TILE, "--verify"]
    )
    main()
    report = json.loads(capsys.readouterr().out)
    assert report["history"].startswith("NTL-GRiTS ")
    assert (
        report["metadata_profile"] == PROFILE and report["profile_origin"] == "stored"
    )
    assert report["labels"] == ["2024-01-01"]
    assert report["time_bounds_utc"] == [["2024-01-01", "2024-01-02"]]
    assert report["geospatial_lon_min"] == -80 and report["geospatial_lat_max"] == 50
    assert report["variables"][QA]["flag_values"] == list(range(6))
    assert report["variables"][RAD]["chunks"] == [1, 600, 600]
    assert report["variables"][RAD]["shards"] == [1, 2400, 2400]
    with open_decoded_tile(batch, TILE, verify=True) as ds:
        assert ds.spatial_ref.attrs["grid_mapping_name"] == "latitude_longitude"
        assert ds.time.attrs["bounds"] == "time_bounds"
        assert ds[RAD].attrs["grid_mapping"] == "spatial_ref"
        assert ds[RAD].attrs["units"] == "nW cm-2 sr-1"
        assert ds[QA].dtype == np.uint8
        assert ds[QA].attrs["source_fill_value"] == 255
        assert ds[QA][0, 0, :3].values.tolist() == [0, 1, 255]
        np.testing.assert_allclose(ds[RAD][0, 0, :3], [0, 20.5, np.nan])
        np.testing.assert_allclose(ds.DNB_Lunar_Irradiance[0, 0, :3], [0, 3.4, np.nan])
        assert ds.QF_Cloud_Mask.dtype == np.uint16
        flags = ds.QF_Cloud_Mask.attrs
        i = flags["flag_meanings"].split().index("snow_or_ice")
        assert flags["flag_masks"][i] == flags["flag_values"][i] == 1024
    with open_tile(batch, TILE, verify=True) as raw:
        assert raw.DNB_Lunar_Irradiance[0, 0, :3].values.tolist() == [0, 34, 65535]


def test_offset_and_flags(tmp_path):
    with open_decoded_tile(make(tmp_path, "VNP46A1"), TILE) as ds:
        np.testing.assert_allclose(ds.Radiance_M10[0, 0, :3], [-0.04, 0.09, np.nan])
        assert ds.QF_DNB.dtype == np.uint16
        assert ds.QF_DNB.attrs["flag_masks"].tolist() == [
            1,
            2,
            4,
            8,
            16,
            256,
            512,
            1024,
            2048,
        ]


def test_partial_month_and_missing_observation_count(tmp_path):
    with open_decoded_tile(make(tmp_path, "VNP46A3"), TILE) as ds:
        assert str(ds.time.values[0])[:10] == "2024-01-01"
        assert ds.time_bounds.dims == ("time", "bounds")
        assert ds.time_bounds.values.astype("datetime64[D]").astype(str).tolist() == [
            ["2024-01-03", "2024-01-20"]
        ]
        np.testing.assert_allclose(
            ds.AllAngle_Composite_Snow_Free_Num[0, 0, :3], [11, 0, np.nan]
        )
        assert ds.AllAngle_Composite_Snow_Free_Quality.dtype == np.uint8


def test_legacy_and_tampered_profile(tmp_path):
    batch = make(tmp_path)
    folder = batch / TILE
    store = zarr.open_group(folder / "cube.zarr", mode="r+")
    store.attrs["software_version"] = "0.1.0rc8"
    store.attrs["history"] = (
        "NLT-GRiTS 0.1.0rc8 native-grid extraction from Collection 002 HDF5"
    )
    (folder / "checksums.json").write_text(json.dumps(checksums(folder)))
    assert inspect_tile(batch, TILE, verify=True)["history"] == store.attrs["history"]
    store.attrs["time_bounds_utc"] = [["2024-01-01", "2024-02-01"]]
    (folder / "checksums.json").write_text(json.dumps(checksums(folder)))
    with pytest.raises(ValueError, match="time_bounds_utc"):
        inspect_tile(batch, TILE)
    with pytest.raises(ValueError, match="time_bounds_utc"):
        verify_batch(batch, tmp_path)
    for k in list(store.attrs):
        if k in {
            "metadata_profile",
            "time_bounds_utc",
            "variable_metadata",
            "software_version",
        }:
            del store.attrs[k]
    before = checksums(folder)
    (folder / "checksums.json").write_text(json.dumps(before))
    report = inspect_tile(batch, TILE, verify=True)
    assert report["profile_origin"] == "derived" and "software_version" not in report
    assert checksums(folder) == before
    store["DNB_Lunar_Irradiance"].attrs["source_scale_factor"] = 100.0
    with pytest.raises(ValueError, match="encoding mismatch"):
        open_decoded_tile(batch, TILE)


def test_dictionary_covers_all_known_layers():
    for product, specs in _SPECS.items():
        for name in specs:
            meta = describe(product, name)
            assert (
                meta["long_name"]
                and meta["units"]
                and meta["role"] in ("code", "measurement")
            )
            for key in ("flag_masks", "flag_values"):
                if key in meta:
                    assert len(meta[key]) == len(meta["flag_meanings"].split())
    assert describe("VNP46A1", "Extra")["role"] == "unclassified"
