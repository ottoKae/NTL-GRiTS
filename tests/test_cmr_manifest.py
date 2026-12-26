"""Exercise local CMR joins without contacting NASA."""

import csv
import hashlib
import json

import pytest
from test_cube import listing, location, sample

from examples.cmr_manifest import build_manifest
from nltgrits.annual import _selection


def record(name, concept="G123-LAADS", size=10, md5="f" * 32):
    return {
        "meta": {
            "collection-concept-id": "C3365931269-LAADS",
            "concept-id": concept,
        },
        "umm": {
            "CollectionReference": {"ShortName": "VNP46A2", "Version": "2"},
            "DataGranule": {
                "Identifiers": [
                    {"IdentifierType": "ProducerGranuleId", "Identifier": name}
                ],
                "ArchiveAndDistributionInformation": [
                    {
                        "Name": "Not provided",
                        "SizeInBytes": size,
                        "Checksum": {"Algorithm": "MD5", "Value": md5},
                    }
                ],
            },
        },
    }


def page(path, *items):
    path.write_text(json.dumps({"items": items}), encoding="utf-8")
    return path


def test_join_inventories_for_annual_analysis(tmp_path):
    roots = {alias: tmp_path / alias for alias in ("pilot", "new")}
    inputs, pages = [], []
    for i, (alias, root) in enumerate(roots.items(), 1):
        rel = sample(root, day=f"{i:03d}")
        inputs.append(f"{alias}={listing(root, rel)}")
        path = root / rel
        md5 = hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()
        item = record(path.name, f"G{i}-LAADS", path.stat().st_size, md5.upper())
        if i == 2:
            item["umm"]["DataGranule"]["ArchiveAndDistributionInformation"][0][
                "Name"
            ] = path.name
        pages.append(page(root / "cmr.json", item))
    pages.append(page(tmp_path / "other.json", record("not-selected.h5")))
    out = tmp_path / "outputs/sources.csv"
    assert build_manifest(inputs[::-1], pages, out) == 2
    with out.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert [r["concept_id"] for r in rows] == ["G1-LAADS", "G2-LAADS"]
    assert [r["origin"] for r in rows] == ["pilot", "new"]
    assert rows[1]["md5"] == md5
    assert len(_selection(out, roots, 2024, "h10v04")) == 2
    with pytest.raises(FileExistsError):
        build_manifest(inputs, pages, out)


def test_invalid_or_ambiguous_cmr_never_creates_output(tmp_path):
    rel = location()
    name = rel.rsplit("/", 1)[1]
    inputs = [f"raw={listing(tmp_path, rel)}"]
    out = tmp_path / "sources.csv"

    def reject(reason, *items):
        with pytest.raises(ValueError, match=reason):
            build_manifest(inputs, [page(tmp_path / "cmr.json", *items)], out)
        assert not out.exists()

    reject("missing CMR", record(name.replace("h10v04", "h11v04")))
    reject("duplicate CMR", record(name), record(name, md5="1" * 32))
    reject("byte count", record(name, size=11))
    reject("invalid CMR MD5", record(name, md5="0" * 31))
    wrong = record(name)
    wrong["meta"]["collection-concept-id"] = "C2980666614-LAADS"
    reject("collection", wrong)
    wrong = record(name)
    wrong["umm"]["CollectionReference"]["Version"] = "1"
    reject("collection", wrong)
    wrong = record(name)
    data = wrong["umm"]["DataGranule"]
    file = data["ArchiveAndDistributionInformation"][0]
    file["Checksum"]["Algorithm"] = "SHA-256"
    reject("invalid CMR MD5", wrong)
    file["Name"] = "different.h5"
    reject("matching CMR file", wrong)
    data["Identifiers"] *= 2
    reject("ProducerGranuleId", wrong)
    with pytest.raises(ValueError, match="duplicate or reprocessed"):
        build_manifest(inputs * 2, [page(tmp_path / "cmr.json", record(name))], out)
    assert not out.exists()
