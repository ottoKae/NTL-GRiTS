"""Join local LAADS inventories with NASA CMR granules.umm_json exports."""

import argparse
import csv
import json
import re
from pathlib import Path

from nltgrits.inventory import BASE, plan, select

COLLECTIONS = {
    "VNP46A1": "C2980666614-LAADS",
    "VNP46A2": "C3365931269-LAADS",
    "VNP46A3": "C3860061042-LAADS",
    "VNP46A4": "C3860065683-LAADS",
}


def _metadata(item, selected):
    meta, umm = item["meta"], item["umm"]
    data = umm["DataGranule"]
    names = [
        i["Identifier"]
        for i in data["Identifiers"]
        if i["IdentifierType"] == "ProducerGranuleId"
    ]
    if len(names) != 1 or not isinstance(names[0], str) or not names[0]:
        raise ValueError("expected one ProducerGranuleId")
    name = names[0]
    if name not in selected:
        return None
    origin, g = selected[name]
    collection = umm["CollectionReference"]
    concept = meta["concept-id"]
    if (
        meta["collection-concept-id"] != COLLECTIONS[g.product]
        or collection["ShortName"] != g.product
        or collection["Version"] not in ("2", "002")
        or not re.fullmatch(r"G[0-9]+-LAADS", concept)
    ):
        raise ValueError(f"wrong CMR identity or collection: {name}")
    files = data["ArchiveAndDistributionInformation"]
    # LAADS often uses "Not provided" for the sole file in a granule.
    matches = [
        f
        for f in files
        if f["Name"] == name or (len(files) == 1 and f["Name"] == "Not provided")
    ]
    if len(matches) != 1:
        raise ValueError(f"expected one matching CMR file: {name}")
    file = matches[0]
    size, checksum = file["SizeInBytes"], file["Checksum"]
    if type(size) is not int or size != g.size:
        raise ValueError(f"CMR byte count mismatch: {name}")
    if checksum["Algorithm"] != "MD5" or not re.fullmatch(
        r"[a-fA-F0-9]{32}", checksum["Value"]
    ):
        raise ValueError(f"invalid CMR MD5: {name}")
    return name, dict(
        product=g.product,
        date=str(g.day),
        relative_path=g.path,
        size_bytes=g.size,
        url=BASE + g.path,
        origin=origin,
        md5=checksum["Value"].lower(),
        concept_id=concept,
    )


def build_manifest(inventories, pages, output):
    entries = []
    for spec in inventories:
        origin, _, path = spec.partition("=")
        if not path or not re.fullmatch(r"[a-zA-Z0-9_.-]+", origin):
            raise ValueError("expected --inventory ALIAS=PATH")
        entries.extend((origin, g) for g in select(Path(path)))
    plan(g for _, g in entries)
    selected = {g.name: (origin, g) for origin, g in entries}
    rows, concepts = {}, set()
    for page in pages:
        try:
            items = json.loads(page.read_text(encoding="utf-8-sig"))["items"]
            if not isinstance(items, list):
                raise ValueError(f"expected CMR items array in {page}")
            for item in items:
                result = _metadata(item, selected)
                if result is None:
                    continue
                name, row = result
                if name in rows or row["concept_id"] in concepts:
                    raise ValueError(f"duplicate CMR source: {name}")
                rows[name] = row
                concepts.add(row["concept_id"])
        except (KeyError, TypeError) as exc:
            raise ValueError(f"invalid CMR record in {page}: {exc}") from exc
    missing = selected.keys() - rows.keys()
    if missing:
        raise ValueError(f"missing CMR records ({len(missing)}): {min(missing)}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(next(iter(rows.values()))))
        writer.writeheader()
        writer.writerows(rows[name] for name in sorted(rows))
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inventory", action="append", required=True, metavar="ALIAS=PATH"
    )
    parser.add_argument("--cmr", action="append", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        count = build_manifest(args.inventory, args.cmr, args.output)
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))
    print(f"Wrote {count} sources to {args.output}")


if __name__ == "__main__":
    main()
