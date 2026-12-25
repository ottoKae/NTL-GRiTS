"""Contracts for the follow-up ledger and cross-year native sample extraction."""

import csv
import hashlib

import h5py
import numpy as np
import pytest
import zarr
from test_annual import entry, manifest
from test_cube import location, sample

from nltgrits.annual import build_window, write_table
from nltgrits.blackmarble import GROUP
from nltgrits.inventory import BASE, parse_granule
from nltgrits.multiyear import CALENDAR, FREE, _compatible, extract, read_free, sources


def test_flag_aliases_are_limited_to_a1_and_exact_numeric_encoding():
    spec = dict(source_units="flag, no units", source_scale_factor=1.0)
    other = dict(spec, source_units="class flags")
    assert _compatible("VNP46A1", {"QF_DNB": spec}, {"QF_DNB": other})
    assert not _compatible("VNP46A2", {"QF_Cloud_Mask": spec}, {"QF_Cloud_Mask": other})
    assert not _compatible("VNP46A1", {"UTC_Time": spec}, {"UTC_Time": other})
    assert not _compatible(
        "VNP46A1", {"QF_DNB": spec}, {"QF_DNB": dict(other, source_scale_factor=0.1)}
    )
    assert not _compatible("VNP46A1", {"QF_DNB": spec}, {})


def record(p, product, d):
    return dict(
        date=str(d),
        relative_path=p,
        size_bytes=1,
        url=BASE + p,
        origin="new",
        md5="0" * 32,
        product=product,
    )


def test_complete_ledger_or_error(tmp_path):
    inventory = tmp_path / "inputs.csv"
    records = []
    for product, days in CALENDAR.items():
        for d in days:
            p = location(product, d.strftime("%j"), year=d.year)
            target = tmp_path / p
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"x")
            records.append(record(p, product, d))
    write_table(inventory, records[::-1])
    entries = sources(inventory, {"new": tmp_path}, "h10v04")
    assert [len(v) for v in entries.values()] == [3, 60, 5]
    for key, bad, reason in [
        ("duplicate", records + records[-1:], "duplicate"),
        ("incomplete", records[:-1], "incomplete"),
        ("mismatch", [dict(records[0], product="VNP46A2")], "identity"),
        ("origin", [dict(records[0], origin="invalid")], "identity"),
    ]:
        path = tmp_path / (key + ".csv")
        write_table(path, bad)
        with pytest.raises(ValueError, match=reason):
            sources(path, {"new": tmp_path}, "h10v04")


def test_actual_five_year_cube_and_drift(tmp_path):
    root = tmp_path / "raw"
    p = sample(root)
    build_window(
        manifest(tmp_path, [entry(root, "new", p)]),
        {"new": root},
        tmp_path / "ref",
        2024,
        (-74.006, 40.7128),
        (-74.01, 40.706, -74, 40.72),
    )
    ref = zarr.open_group(tmp_path / "ref/cube.zarr", mode="r")
    files = {}
    for k, d in enumerate(CALENDAR["VNP46A4"]):
        p = sample(root, product="VNP46A4", year=d.year)
        path = root / p
        with h5py.File(path, "r+") as f:
            g = f[GROUP]
            g[FREE][2228, 1438] = k
            g[FREE + "_Quality"][2228, 1438] = 0 if k < 4 else 2
            g[FREE + "_Num"][2228, 1438] = 10
        g = parse_granule(p, str(path.stat().st_size), BASE + p)
        files[d] = (
            g,
            path,
            "new",
            hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest(),
        )
    dest = tmp_path / "periods"
    actual = extract(dest, ref, "VNP46A4", files)
    assert actual["fields"] == 26 and actual["periods"] == 5
    with (dest / "sources.csv").open() as f:
        assert [r["date"] for r in csv.DictReader(f)] == [str(d) for d in files]
    v, num = read_free(dest)
    point = ref.attrs["point"]
    ij = (slice(None), point["window_row"], point["window_col"])
    np.testing.assert_equal(v[ij], [0, 1, 2, 3, np.nan])
    np.testing.assert_equal(num[ij], np.full(5, 10))
    first = next(iter(files))
    g, path, origin, _ = files[first]
    files[first] = (g, path, origin, "0" * 32)
    with pytest.raises(ValueError, match="MD5"):
        extract(tmp_path / "bad", ref, "VNP46A4", files)
    with h5py.File(path, "r+") as f:
        f[GROUP]["lon"][0] += 1e-7
    files[first] = (
        g,
        path,
        origin,
        hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest(),
    )
    with pytest.raises(ValueError, match="grid drift"):
        extract(tmp_path / "grid", ref, "VNP46A4", files)
    assert not (tmp_path / "grid").exists()
