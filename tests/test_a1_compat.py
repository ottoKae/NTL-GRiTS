"""Whole-tile A1 compatibility across the two observed quality-unit labels."""

import json
from datetime import date

import h5py
import pytest
import zarr
from test_cube import END, START, listing, sample

from nltgrits.blackmarble import GROUP, comparable_layers, digest, schema
from nltgrits.cube import VERSION, build_batch, checksums, open_tile, point
from nltgrits.inventory import select
from nltgrits.spatial import read_window
from nltgrits.verify import verify_batch

PRODUCT = "VNP46A1"
FLAG = "QF_DNB"
RAD = "DNB_At_Sensor_Radiance"
FIRST = "class flags"
SECOND = "flag, no units"
BOX = dict(west=-80, south=49.996, east=-79.996, north=50)


def source(root, day, unit, scale=1.0):
    rel = sample(root, PRODUCT, f"{day:03d}")
    with h5py.File(root / rel, "r+") as hdf:
        qf = hdf[GROUP][FLAG]
        qf.attrs.update(units=unit, scale_factor=scale)
        qf[0, 0] = day
    return rel


def build(root, folder, *sources):
    output = root / folder
    build_batch(select(listing(root, *sources)), root, output, START, END)
    return output


def test_a1_label_history_and_legacy_signature(tmp_path):
    files = [source(tmp_path, d, u) for d, u in enumerate([FIRST, SECOND, FIRST], 1)]
    old = build(tmp_path, "single", files[0])
    mixed = build(tmp_path, "mixed", files[2], files[1])
    with h5py.File(tmp_path / files[0], "r") as hdf:
        old_meta = schema(hdf[GROUP], PRODUCT)
    with open_tile(old, "h10v04", verify=True) as ds:
        assert ds.attrs["processing_signature"] == digest(
            [VERSION, PRODUCT, "002", old_meta]
        )
        assert ds[FLAG].attrs == old_meta[FLAG]
    with open_tile(mixed, "h10v04", verify=True) as ds:
        assert ds[FLAG].attrs["source_units_by_time"] == [SECOND, FIRST]
        assert ds[FLAG].attrs["source_units"] == SECOND
        assert "source_units_by_time" not in ds["QF_Cloud_Mask"].attrs
    assert verify_batch(old, tmp_path)["granules"] == 1
    assert verify_batch(mixed, tmp_path)["granules"] == 2
    batches = [mixed, old]
    rows = point(batches, -80, 50, variable=FLAG, verify=True)
    assert [(r["raw"], r["source_units"]) for r in rows] == [
        (1, FIRST),
        (2, SECOND),
        (3, FIRST),
    ]
    assert all("source_units_by_time" not in r for r in rows)
    last = date(2024, 1, 3)
    assert point([mixed], -80, 50, variable=FLAG, start=last) == [rows[-1]]
    ds = read_window(batches, variable=FLAG, verify=True, **BOX)
    assert ds[FLAG].values[:, 0, 0].tolist() == [1, 2, 3]
    assert ds.source_units.sel(tile="h10v04").values.tolist() == [FIRST, SECOND, FIRST]
    assert "source_units_by_time" not in ds[FLAG].attrs
    assert (
        read_window([mixed], variable=FLAG, start=last, **BOX).source_units.item()
        == FIRST
    )
    assert len(point(batches, -80, 50, variable=RAD)) == 3
    assert read_window(batches, variable=RAD, **BOX).sizes["time"] == 3

    # Re-sign the file list only. A relabelled history still conflicts with
    # the raw source metadata and the processing signature.
    folder = mixed / "h10v04"
    group = zarr.open_group(folder / "cube.zarr", mode="r+")
    group[FLAG].attrs["source_units_by_time"] = [SECOND, SECOND]
    (folder / "checksums.json").write_text(json.dumps(checksums(folder)))
    with pytest.raises(ValueError, match="source_units_by_time"):
        verify_batch(mixed, tmp_path)
    with pytest.raises(ValueError, match="encoding"):
        point([mixed], -80, 50, variable=RAD, verify=True)


def test_a1_never_merge_different_numeric_encoding(tmp_path):
    left = source(tmp_path, 1, FIRST)
    # Within the product's rounding tolerance but not identical across dates.
    right = source(tmp_path, 2, SECOND, 1.0000004)
    with pytest.raises(ValueError, match="schema changed"):
        build(tmp_path, "mixed", left, right)
    batches = [build(tmp_path, "a", left), build(tmp_path, "b", right)]
    with pytest.raises(ValueError, match="incompatible"):
        point(batches, -80, 50, variable=RAD)
    with pytest.raises(ValueError, match="incompatible"):
        read_window(batches, variable=RAD, **BOX)


@pytest.mark.parametrize("name", ["QF_Unknown", RAD, "UTC_Time"])
def test_only_known_a1_flags_have_aliases(name):
    def encoded(label):
        return comparable_layers(PRODUCT, {name: dict(source_units=label)})

    assert encoded(FIRST) != encoded(SECOND)
