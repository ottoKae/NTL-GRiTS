"""Exercise coverage audits with local synthetic files, never a live directory."""

import argparse
import csv
import hashlib
import json

import h5py
import pytest
from test_cube import listing, location, run, sample

from nltgrits.blackmarble import GROUP, RAD, N
from nltgrits.coverage import register


def audit(capsys, root, *options):
    parser = argparse.ArgumentParser()
    register(parser.add_subparsers())
    args = parser.parse_args(["audit", str(root), *map(str, options)])
    args.handler(args)
    return json.loads(capsys.readouterr().out)


def discovery(root, *days, product="VNP46A2", end="2024-01-02", tiles=None, failed=""):
    scope = dict(product=product, start="2024-01-01", end=end, tiles=tiles)
    (root / "scope.json").write_text(json.dumps(scope), encoding="utf-8")
    (root / "directories.csv").write_text(
        "product,date,status,listed,selected\n"
        + "".join(f"{product},{d}\n" for d in days),
        encoding="utf-8",
    )
    (root / "failures.csv").write_text(
        "type,relative_path,reason\n" + failed, encoding="utf-8"
    )


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_reconcile_files_and_committed_pixels(tmp_path, capsys):
    good = sample(tmp_path)
    run(tmp_path, listing(tmp_path, good))
    missing, bad = location(tile="h11v04"), location(tile="h12v04")
    (tmp_path / bad).write_bytes(b"not an HDF5 file")
    listing(tmp_path, good, missing, bad)
    discovery(
        tmp_path,
        "2024-01-01,ok,20,3",
        "2024-01-02,not_listed,0,0",
        tiles=["h10v04", "h11v04", "h12v04"],
    )
    out = tmp_path / "report"
    options = ("--raw-root", tmp_path, "--batch", tmp_path / "batch")
    report = audit(capsys, tmp_path, *options, "--output", out)
    assert json.loads((out / "summary.json").read_text(encoding="utf-8")) == report
    assert report["discovery_complete"]
    assert report["geometric_slots"] == 6 and report["not_listed"] == 3
    assert report["published"] == 20 and report["selected"] == 3
    assert report["downloaded"] == report["missing"] == report["corrupt"] == 1
    assert report["receipt_sources"] == 0
    assert report["committed"] == 1 and report["uncommitted"] == 2
    assert report["committed_fraction"] == 1 / 3
    assert report["finite_nonnegative_pixels"] == 4 and report["hq_pixels"] == 3
    assert report["no_retrieval_pixels"] == N * N - 4
    assert [r["selected"] for r in rows(out / "periods.csv")] == ["3", "0"]
    gaps = rows(out / "gaps.csv")
    assert {r["relative_path"] for r in gaps if r["reason"] == "uncommitted"} == {
        bad,
        missing,
    }
    assert sum(r["reason"] == "not_listed" for r in gaps) == 3
    with pytest.raises(FileExistsError):
        audit(capsys, tmp_path, "--output", out)

    # A valid HDF5 with the same name and size can still differ from the batch.
    with h5py.File(tmp_path / good, "r+") as hdf:
        hdf[GROUP][RAD][0, 0] = 1.0
    report = audit(capsys, tmp_path, *options)
    assert report["corrupt"] == 2 and report["committed"] == 1
    with pytest.raises(ValueError, match="duplicate batch"):
        audit(capsys, tmp_path, *options, "--batch", tmp_path / "batch")

    (tmp_path / "inventory.csv").rename(tmp_path / "inventory.csv.part")
    report = audit(capsys, tmp_path, *options)
    assert not report["discovery_complete"] and report["committed_fraction"] is None


def test_failed_and_missing_directory_stay_unknown(tmp_path, capsys):
    listing(tmp_path, location()).rename(tmp_path / "inventory.csv.part")
    discovery(
        tmp_path,
        "2024-01-01,ok,1,1",
        "2024-01-02,failed,,",
        end="2024-01-03",
        failed="directory,VNP46A2/2024/002,error\n",
    )
    out = tmp_path / "report"
    report = audit(capsys, tmp_path, "--output", out)
    assert not report["discovery_complete"]
    assert report["unknown_periods"] == 2 and report["unknown_slots"] == 2 * 648
    assert report["not_listed"] == 647
    assert report["selected"] == 1
    assert (
        report["committed_fraction"]
        is report["committed"]
        is report["downloaded"]
        is None
    )
    assert [r["known"] for r in rows(out / "periods.csv")] == ["True", "False", "False"]
    assert {r["reason"] for r in rows(out / "gaps.csv")} == {
        "directory_failed",
        "directory_missing",
        "not_listed",
    }


def test_legacy_receipt_detects_drift_without_a_batch(tmp_path, capsys):
    rel = sample(tmp_path)
    listing(tmp_path, rel)
    discovery(tmp_path, "2024-01-01,ok,1,1", end="2024-01-01", tiles=["h10v04"])
    path = tmp_path / rel
    size = path.stat().st_size
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    logs = tmp_path / "_download_logs" / "fetch-20241231T000000000000Z"
    logs.mkdir(parents=True)
    (logs / "files.csv").write_text(
        "relative_path,status,size_bytes,sha256,url\n"
        f"{rel},downloaded,{size},{digest},https://example.invalid/source\n",
        encoding="utf-8",
    )
    options = ("--raw-root", tmp_path)
    report = audit(capsys, tmp_path, *options)
    assert report["downloaded"] == report["receipt_sources"] == 1
    with h5py.File(path, "r+") as hdf:
        hdf[GROUP][RAD][0, 0] = 1.0
    assert path.stat().st_size == size
    reported = audit(capsys, tmp_path, *options)
    assert reported["corrupt"] == 1 and reported["downloaded"] == 0
    other = logs.with_name("fetch-20250101T000000000000Z")
    other.mkdir()
    (other / "files.csv").write_text(
        "relative_path,status,size_bytes,sha256,url,transferred_bytes\n"
        f"{rel},existing,{size},{'0' * 64},https://example.invalid/source,0\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="conflicting receipt SHA-256"):
        audit(capsys, tmp_path, *options)


def test_composite_period_counts_and_incomplete_marker(tmp_path, capsys):
    path = listing(tmp_path, location("VNP46A3", "019"))
    discovery(
        tmp_path,
        "2024-01-01,not_listed,0,0",
        "2024-01-19,ok,1,1",
        "2024-02-01,ok,0,0",
        product="VNP46A3",
        end="2024-02-29",
    )
    report = audit(capsys, tmp_path)
    assert report["periods"] == 2 and report["geometric_slots"] == 1296
    assert report["published"] == 1 and report["not_listed"] == 1295
    assert report["hq_pixels"] is None
    path.rename(tmp_path / "inventory.csv.part")
    assert not audit(capsys, tmp_path)["discovery_complete"]


@pytest.mark.parametrize(
    "entries, expected",
    [
        ([], "selection"),
        ([location(tile="h11v04")], "out-of-scope"),
        ([location(day="003")], "inventory"),
        ([location(), location()], "duplicate"),
    ],
)
def test_reject_inconsistent_inventory(tmp_path, capsys, entries, expected):
    listing(tmp_path, *entries)
    discovery(tmp_path, "2024-01-01,ok,3,1", "2024-01-02,ok,1,0", tiles=["h10v04"])
    out = tmp_path / "report"
    with pytest.raises(ValueError, match=expected):
        audit(capsys, tmp_path, "--output", out)
    assert not out.exists()


def test_failed_year_and_unpublished_batch(tmp_path, capsys):
    listing(tmp_path)
    discovery(
        tmp_path,
        "2024-01-01,failed,,",
        "2024-01-02,failed,,",
        failed="directory,VNP46A2/2024,connection error\n",
    )
    report = audit(capsys, tmp_path)
    assert not report["discovery_complete"]
    assert report["unknown_periods"] == 2 and report["not_listed"] == 0
    with pytest.raises(FileNotFoundError):
        audit(capsys, tmp_path, "--batch", tmp_path / "unpublished")


def test_unselected_batch_rows_and_other_products(tmp_path, capsys):
    product = "VNP46A4"
    source = sample(tmp_path, product)
    run(tmp_path, listing(tmp_path, source))
    listing(tmp_path)
    discovery(tmp_path, "2024-01-01,ok,1,0", product=product, tiles=["h11v04"])
    report = audit(capsys, tmp_path, "--batch", tmp_path / "batch")
    assert report["periods"] == 1 and report["batch_unmatched"] == 1
    assert report["committed"] == 0 and report["selected"] == 0
    assert report["committed_fraction"] is report["hq_pixels"] is None
