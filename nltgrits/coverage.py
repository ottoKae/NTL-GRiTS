"""Offline reconciliation of discovery, local files and published batch catalogs."""

import csv
import json
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from .download import _receipt_hashes, _target, _verify
from .inventory import PRODUCTS, doy, inventory, period_start

WORLD = {f"h{h:02}v{v:02}" for h in range(36) for v in range(18)}


def register(commands):
    cmd = commands.add_parser(
        "audit", help="audit discovery, files and published batches offline"
    )
    cmd.add_argument("discovery", type=Path)
    cmd.add_argument("--raw-root", type=Path)
    cmd.add_argument("--batch", type=Path, action="append", default=[])
    cmd.add_argument(
        "--output", type=Path, help="new directory for summary and CSV reports"
    )
    cmd.set_defaults(handler=audit)


def _rows(path, header):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != header.split():
            raise ValueError(f"invalid header: {path}")
        yield from rows


def _directories(root, product, start, end):
    """Include absent calendar labels and extra labels for partial composites."""
    days = {}
    for p, label, state, listed, selected in _rows(
        root / "directories.csv", "product date status listed selected"
    ):
        day = date.fromisoformat(label)
        if p != product or not start <= day <= end or day in days:
            raise ValueError(f"unexpected directory: {p} {day}")
        if state == "failed" and not listed and not selected:
            days[day] = state, 0, 0
        elif state in ("ok", "not_listed") and 0 <= int(selected) <= int(listed):
            if state == "not_listed" and int(listed):
                raise ValueError(f"nonempty absent directory: {day}")
            days[day] = state, int(listed), int(selected)
        else:
            raise ValueError(f"invalid directory status: {day}")

    failures = 0
    failed_years = set()
    for kind, path, _ in _rows(root / "failures.csv", "type relative_path reason"):
        match = re.fullmatch(rf"{product}/([0-9]{{4}})(?:/([0-9]{{3}}))?", path)
        if kind != "directory" or not match:
            raise ValueError(f"invalid discovery or inventory failure: {path}")
        year = int(match[1])
        if not start.year <= year <= end.year:
            raise ValueError(f"failure outside discovery: {path}")
        if match[2]:
            day = doy(year, match[2])
            if not start <= day <= end or days.get(day, ("failed",))[0] != "failed":
                raise ValueError(f"inconsistent failure: {path}")
            days[day] = "failed", 0, 0
        else:
            if any(
                day.year == year and s != "failed" for day, (s, _, _) in days.items()
            ):
                raise ValueError(f"inconsistent year failure: {path}")
            failed_years.add(year)
            days[max(start, date(year, 1, 1))] = "failed", 0, 0
        failures += 1

    periods = defaultdict(dict)
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        key = period_start(product, day)
        if day == key or day in days:
            missing = "failed" if day.year in failed_years else "missing"
            periods[key][day] = days.get(day, (missing, 0, 0))
    return periods, failures


def _batches(paths, product):
    from .catalog import batch_table

    result = {}
    columns = ["source_path", "date", "tile_id", "source_bytes", "source_sha256"]
    if product == "VNP46A2":
        columns += ["finite_nonnegative_pixels", "hq_pixels"]
    for path in paths:
        table = batch_table(path, verify=True)
        if table["product"][0].as_py() != product:
            raise ValueError(f"wrong product: {path}")
        for part in table.select(columns).to_batches(max_chunksize=1024):
            for row in part.to_pylist():
                source = row.pop("source_path")
                if source in result:
                    raise ValueError(f"duplicate batch source: {source}")
                result[source] = row
    return result


def _raw_state(root, source, entry, expected_sha):
    try:
        sha = _verify(_target(root, source), source, expected_sha)
    except FileNotFoundError:
        return "missing"
    except PermissionError:
        raise
    except (OSError, ValueError):
        return "corrupt"
    if entry and sha != entry["source_sha256"]:
        return "corrupt"
    return "downloaded"


def _report(args, gaps=None):
    root = args.discovery
    scope = json.loads((root / "scope.json").read_text(encoding="utf-8"))
    if (
        not isinstance(scope, dict)
        or not isinstance(scope.get("start"), str)
        or not isinstance(scope.get("end"), str)
    ):
        raise ValueError("invalid discovery scope")
    product = scope["product"]
    start, end = map(date.fromisoformat, (scope["start"], scope["end"]))
    if product not in PRODUCTS or start > end:
        raise ValueError("invalid discovery scope")
    selected_tiles = scope["tiles"]
    if selected_tiles is not None and (
        not isinstance(selected_tiles, list)
        or not selected_tiles
        or any(not isinstance(t, str) or t not in WORLD for t in selected_tiles)
    ):
        raise ValueError("invalid discovery tiles")
    tiles = WORLD if selected_tiles is None else set(selected_tiles)
    periods, failures = _directories(root, product, start, end)
    manifest = root / "inventory.csv"
    partial = root / "inventory.csv.part"
    frozen = manifest.is_file()
    if frozen == partial.is_file():
        raise ValueError("expected exactly one discovery inventory")
    manifest = manifest if frozen else partial
    sources = inventory(manifest)
    committed = _batches(args.batch, product) if args.batch else {}
    raw = args.raw_root.resolve(strict=True) if args.raw_root else None
    if raw and not raw.is_dir():
        raise ValueError("raw root must be a directory")
    previous = _receipt_hashes(raw, inventory(manifest)) if raw else {}
    pixels = args.batch and product == "VNP46A2"
    if pixels:
        from .blackmarble import N

    fields = dict(
        geometric_slots=len(tiles),
        directories_ok=0,
        directories_not_listed=0,
        directories_failed=0,
        directories_missing=0,
        published=0,
        selected=0,
        not_listed=0,
        unknown_slots=0,
    )
    for enabled, names in (
        (raw, "downloaded missing corrupt receipt_sources"),
        (args.batch, "committed uncommitted"),
        (pixels, "finite_nonnegative_pixels hq_pixels no_retrieval_pixels"),
    ):
        fields.update(dict.fromkeys(names.split(), 0 if enabled else None))

    rows = []
    source = next(sources, None)
    for period, labels in periods.items():
        row = fields.copy()
        seen = set()
        counts = Counter()
        for day, (status, listed, selected) in labels.items():
            row[f"directories_{status}"] += 1
            row["published"] += listed
            if tiles == WORLD and listed != selected:
                raise ValueError(f"inconsistent global selection: {day}")
            if gaps and status in ("failed", "missing"):
                gaps.writerow((period, day, "", "", f"directory_{status}", 1))

        # discover writes chronologically. Bound inventory state to one period.
        while source and period_start(product, source.day) == period:
            g = source
            if (
                g.product != product
                or g.day not in labels
                or g.tile not in tiles
                or g.tile in seen
            ):
                raise ValueError(f"duplicate or out-of-scope inventory entry: {g.path}")
            seen.add(g.tile)
            counts[g.day] += 1
            entry = committed.pop(g.path, None)
            ident = (period, g.day, g.tile, g.path)
            if raw:
                row["receipt_sources"] += int(g.path in previous)
                state = _raw_state(raw, g, entry, previous.get(g.path))
                row[state] += 1
                if gaps and state != "downloaded":
                    gaps.writerow((*ident, state, 1))
            if args.batch and entry is None:
                row["uncommitted"] += 1
                if gaps:
                    gaps.writerow((*ident, "uncommitted", 1))
            if entry:
                if (entry["date"], entry["tile_id"], entry["source_bytes"]) != (
                    g.day,
                    g.tile,
                    g.size,
                ):
                    raise ValueError(f"inconsistent batch source: {g.path}")
                row["committed"] += 1
                if pixels:
                    valid, hq = entry["finite_nonnegative_pixels"], entry["hq_pixels"]
                    if not 0 <= hq <= valid <= N * N:
                        raise ValueError(f"invalid pixel counts: {g.path}")
                    row["finite_nonnegative_pixels"] += valid
                    row["hq_pixels"] += hq
                    row["no_retrieval_pixels"] += N * N - valid
                    if gaps and valid < N * N:
                        gaps.writerow((*ident, "no_retrieval_pixels", N * N - valid))
            source = next(sources, None)
        if any(counts[d] != n for d, (_, _, n) in labels.items()):
            raise ValueError(f"inventory disagrees with directory selection: {period}")
        known = not (row["directories_failed"] or row["directories_missing"])
        if not known and not row["directories_ok"]:
            row["published"] = None
        row["selected"] = len(seen)
        row["not_listed" if known else "unknown_slots"] = len(tiles) - len(seen)
        if gaps and known:
            for tile in sorted(tiles - seen):
                gaps.writerow((period, "", tile, "", "not_listed", 1))
        rows.append(dict(period=period, known=known, **row))
    if source:
        raise ValueError(f"unexpected inventory order or label: {source.path}")

    totals = {
        key: None if value is None else sum(r[key] or 0 for r in rows)
        for key, value in fields.items()
    }
    unknown = sum(not r["known"] for r in rows)
    complete = frozen and not failures and not unknown
    summary = dict(
        product=product,
        start=str(start),
        end=str(end),
        tiles=selected_tiles,
        inventory=str(manifest),
        raw_root=str(args.raw_root) if raw else None,
        batches=list(map(str, args.batch)),
        tiles_per_period=len(tiles),
        periods=len(rows),
        known_periods=len(rows) - unknown,
        unknown_periods=unknown,
        discovery_failures=failures,
        discovery_complete=complete,
        **totals,
    )
    summary["batch_unmatched"] = len(committed) if args.batch else None
    summary["committed_fraction"] = (
        totals["committed"] / totals["selected"]
        if complete and args.batch and totals["selected"]
        else None
    )
    return summary, rows, ["period", "known", *fields]


def audit(args):
    if args.output:
        if args.output.exists():
            raise FileExistsError(f"report already exists: {args.output}")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.output.parent) as tmp:
            stage = Path(tmp)
            with (stage / "gaps.csv").open("x", encoding="utf-8", newline="") as stream:
                gaps = csv.writer(stream)
                gaps.writerow("period date tile relative_path reason count".split())
                summary, rows, columns = _report(args, gaps)
            with (stage / "periods.csv").open(
                "x", encoding="utf-8", newline=""
            ) as stream:
                writer = csv.DictWriter(stream, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)
            (stage / "summary.json").write_text(
                json.dumps(summary, indent=2), encoding="utf-8"
            )
            stage.rename(args.output)
    else:
        summary, _, _ = _report(args)
    print(json.dumps(summary))
