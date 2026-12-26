"""Release selection and immutable batch recovery on local arrays."""

import csv
import json
import sys
from datetime import date
from pathlib import Path

import h5py
import pyarrow.parquet as pq
import pytest
from test_cube import END, START, listing, location, run, sample

from nltgrits import __version__
from nltgrits.__main__ import main
from nltgrits.catalog import batch_table, create_index, indexed_batches, query_index
from nltgrits.cube import build_batch, checksums, point
from nltgrits.inventory import PRODUCTS, select
from nltgrits.locking import writer_lock
from nltgrits.verify import verify_batch


def test_release_products_and_point(tmp_path, capsys, monkeypatch):
    def cli(*args):
        monkeypatch.setattr(sys, "argv", ["nltgrits", *map(str, args)])
        main()
        return capsys.readouterr().out

    batches = [tmp_path / "batches" / p for p in PRODUCTS]
    for product, output in zip(PRODUCTS, batches, strict=True):
        path = listing(tmp_path, sample(tmp_path, product))
        build_batch(select(path), tmp_path, output, START, END)
    dest = tmp_path / "index"
    info = json.loads(cli("index", *batches, "--output", dest, "--verify"))
    assert info["rows"] == 4 and info["verified_tiles"]
    assert info["unique_sources"] == 4
    assert info["duplicate_rows"] == info["conflicting_periods"] == 0
    assert info["software_version"] == __version__
    snapshot = json.loads((batches[0] / "selection.json").read_text("utf-8"))
    assert snapshot["software_version"] == __version__
    for p, batch, variable in zip(
        PRODUCTS,
        batches,
        [
            "UTC_Time",
            "DNB_BRDF-Corrected_NTL",
            "AllAngle_Composite_Snow_Free_Num",
            "NearNadir_Composite_Snow_Covered_Std",
        ],
        strict=True,
    ):
        row = json.loads(cli("search", dest, "--product", p, "--tile", "h10v04"))
        assert row["batch_path"] == f"batches/{p}"
        assert row["period"] == row["date"] == row["range_start"] == "2024-01-01"
        args = ["--lon", -80, "--lat", 50, "--variable", variable]
        direct = cli("point", batch, *args)
        assert direct == cli("point", "--index", dest, "--product", p, *args)
        (entry,) = csv.DictReader(direct.splitlines())
        with h5py.File(tmp_path / row["source_path"]) as source:
            assert (
                float(entry["raw"])
                == source["HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields"][variable][0, 0]
            )
        assert entry["source_sha256"] == row["source_sha256"]
    assert query_index(dest, PRODUCTS[1], tiles=["h00v00"]).num_rows == 0
    with pytest.raises(ValueError, match="invalid native tile"):
        query_index(dest, PRODUCTS[1], tiles=["h36v01"])
    with pytest.raises(FileExistsError):
        create_index(dest, batches)
    with (batches[0] / "catalog.parquet").open("ab") as stream:
        stream.write(b"x")
    with pytest.raises(ValueError, match="stale release"):
        query_index(dest, PRODUCTS[0])
    with (dest / "index.parquet").open("ab") as stream:
        stream.write(b"x")
    with pytest.raises(ValueError, match="altered index"):
        query_index(dest, PRODUCTS[1])


def test_release_overlap_and_dates(tmp_path):
    one, two = sample(tmp_path), sample(tmp_path, day="002")
    batches = [tmp_path / str(i) for i in range(3)]
    for name, rel in zip(batches, [one, two, one], strict=True):
        build_batch(select(listing(tmp_path, rel)), tmp_path, name, START, END)
    previous = START.replace(year=2023)
    batches.append(tmp_path / "previous")
    build_batch(
        select(listing(tmp_path, sample(tmp_path, year=2023))),
        tmp_path,
        batches[-1],
        previous,
        previous,
    )
    dest = tmp_path / "index"
    create_index(dest, batches)
    meta = json.loads((dest / "release.json").read_text("utf-8"))
    assert meta["rows"] == 4
    assert meta.pop("unique_sources") == 3
    assert meta.pop("duplicate_rows") == 1
    assert meta.pop("conflicting_periods") == 0
    # Earlier v1 releases omitted the supplementary counts.
    (dest / "release.json").write_text(json.dumps(meta), encoding="utf-8")
    d = date(2024, 1, 2)
    assert query_index(dest, "VNP46A2", start=START, end=START).num_rows == 2
    found = indexed_batches(dest, "VNP46A2", start=d)
    assert found == [batches[1]]
    assert point(batches, -80, 50, start=d, end=d) == point(found, -80, 50)
    with pytest.raises(ValueError, match="overlapping"):
        point(indexed_batches(dest, "VNP46A2"), -80, 50)
    with pytest.raises(ValueError, match="no matching"):
        point(batches, -80, 50, start=END)
    with pytest.raises(ValueError, match="distinct"):
        create_index(tmp_path / "dup", [batches[0]] * 2)
    assert not (tmp_path / "dup").exists()


def test_release_distinct_sources_in_one_calendar_period(tmp_path):
    batches = []
    for i, day in enumerate(["001", "001", "019"]):
        root = tmp_path / str(i)
        rel = sample(root, "VNP46A3", day=day)
        if i == 1:
            with h5py.File(root / rel, "r+") as hdf:
                hdf.attrs["variant"] = "different bytes under the same source path"
        run(root, listing(root, rel))
        batches.append(root / "batch")
    dest = tmp_path / "index"
    info = create_index(dest, batches)
    assert info["rows"] == info["unique_sources"] == 3
    assert info["duplicate_rows"] == 0 and info["conflicting_periods"] == 1
    rows = query_index(dest, "VNP46A3")
    assert rows.num_rows == 3 and len(rows["source_path"].unique()) == 2
    assert rows["period"].unique().to_pylist() == [START]
    for i in (1, 2):
        pair = create_index(tmp_path / f"pair-{i}", [batches[0], batches[i]])
        assert pair["unique_sources"] == 2 and pair["conflicting_periods"] == 1
    with pytest.raises(ValueError, match="overlapping"):
        point(
            indexed_batches(dest, "VNP46A3"),
            -80,
            50,
            variable="AllAngle_Composite_Snow_Free_Num",
        )


def test_recover_publication_and_replay(tmp_path, monkeypatch):
    path = listing(tmp_path, sample(tmp_path, day="004"), sample(tmp_path))
    batch = tmp_path / "batch"
    original = Path.rename

    def crash(path, target):
        if target == batch / "catalog.parquet":
            raise OSError("interrupted publication")
        return original(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", crash)
        with pytest.raises(OSError, match="interrupted publication"):
            run(tmp_path, path)
    with pytest.raises(FileNotFoundError):
        create_index(tmp_path / "failed", [batch])
    assert not (tmp_path / "failed").exists()
    committed = batch / "h10v04"
    stamps = {f: f.stat().st_mtime_ns for f in committed.rglob("*") if f.is_file()}
    frozen = batch / "inventory.csv"
    assert run(tmp_path, frozen)["reused_tiles"] == 1
    assert stamps and all(f.stat().st_mtime_ns == stamp for f, stamp in stamps.items())
    replay = tmp_path / "replayed"
    build_batch(select(frozen), tmp_path, replay, START, END)
    assert batch_table(batch).equals(batch_table(replay))
    assert checksums(committed) == checksums(replay / "h10v04")
    with frozen.open("ab") as stream:
        stream.write(b"\n")
    with pytest.raises(ValueError, match="frozen inventory"):
        create_index(tmp_path / "invalid", [batch])


def test_missing_file_and_writer_lock(tmp_path):
    path = listing(tmp_path, location())
    with pytest.raises(FileNotFoundError):
        run(tmp_path, path)
    assert not (tmp_path / "batch").exists()
    with (
        writer_lock(tmp_path / ".batch.lock"),
        pytest.raises(ValueError, match="writer already active"),
    ):
        run(tmp_path, path)


def test_frozen_catalog_identity(tmp_path):
    run(tmp_path, listing(tmp_path, sample(tmp_path)))
    catalog = tmp_path / "batch" / "catalog.parquet"
    table = pq.ParquetFile(catalog).read()
    pq.write_table(
        table.set_column(table.schema.get_field_index("date"), "date", [[END]]), catalog
    )
    with pytest.raises(ValueError, match="differs from frozen inventory"):
        batch_table(catalog.parent, verify=False)


def test_release_and_verify_require_the_same_frozen_selection(tmp_path):
    run(tmp_path, listing(tmp_path, sample(tmp_path)))
    batch = tmp_path / "batch"
    selection = batch / "selection.json"
    saved = json.loads(selection.read_text(encoding="utf-8"))
    listed = saved["listed"]["VNP46A2"]
    for change, reason in [
        ({"start": "2024-01-02"}, "outside requested dates"),
        ({"end": "2025-01-01"}, "selection mismatch"),
        ({"listed": {"VNP46A2": dict(listed, labels=2)}}, "selection mismatch"),
        ({"selected_sha256": "0" * 64}, "selected path or size mismatch"),
    ]:
        selection.write_text(json.dumps(saved | change), encoding="utf-8")
        with pytest.raises(ValueError, match=reason):
            verify_batch(batch, tmp_path)
        with pytest.raises(ValueError, match=reason):
            create_index(tmp_path / "index", [batch], verify=True)
        assert not (tmp_path / "index").exists()
