"""Build and read Black Marble cubes. Network commands are discover, fetch --execute and auth check --online."""

import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

from . import __version__, coverage, download
from .inventory import PRODUCTS, TILE, plan, select


def main():
    parser = argparse.ArgumentParser(prog="nltgrits", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    download.register(commands)
    coverage.register(commands)
    inspect = commands.add_parser(
        "inspect", help="show tile metadata and original encodings as JSON"
    )
    inspect.add_argument("batch", type=Path)
    inspect.add_argument("--tile", required=True)
    inspect.add_argument("--verify", action="store_true")
    check = commands.add_parser("verify", help="compare a batch with local HDF5 data")
    check.add_argument("batch", type=Path)
    check.add_argument("--raw-root", type=Path, required=True)
    for name in ("plan", "build"):
        build = name == "build"
        cmd = commands.add_parser(
            name,
            help="build one local batch"
            if build
            else "summarize an existing inventory",
        )
        cmd.add_argument("inventory", type=Path)
        cmd.add_argument("--product", choices=PRODUCTS, required=build)
        cmd.add_argument("--start", type=date.fromisoformat, required=build)
        cmd.add_argument("--end", type=date.fromisoformat, required=build)
        scope = cmd.add_mutually_exclusive_group(required=build)
        scope.add_argument("--tile", action="append", help="repeatable, e.g. h10v04")
        scope.add_argument("--all-tiles", action="store_true", help="all listed tiles")
        if build:
            cmd.add_argument("--raw-root", type=Path, required=True)
            cmd.add_argument("--output", type=Path, required=True)
    index = commands.add_parser("index", help="create an immutable batch index")
    index.add_argument("batches", nargs="+", type=Path)
    index.add_argument("--output", type=Path, required=True)
    index.add_argument("--verify", action="store_true")
    search = commands.add_parser(
        "search", help="print all matching candidate rows as JSON lines"
    )
    search.add_argument("index", type=Path)
    search.add_argument("--tile", action="append")
    query = commands.add_parser("point", help="read a point series as CSV")
    query.add_argument("batches", nargs="*", type=Path)
    query.add_argument("--index", type=Path)
    query.add_argument("--variable", help="raw scientific variable; default A2 report")
    for p in (search, query):
        p.add_argument("--product", choices=PRODUCTS, required=p is search)
        p.add_argument("--start", type=date.fromisoformat)
        p.add_argument("--end", type=date.fromisoformat)
    query.add_argument("--lon", required=True, type=float)
    query.add_argument("--lat", required=True, type=float)
    query.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, OSError, csv.Error, KeyError) as exc:
        parser.error(str(exc))


def run(args):
    if args.command == "inspect":
        from .metadata import inspect_tile

        print(
            json.dumps(
                inspect_tile(args.batch, args.tile, verify=args.verify),
                indent=2,
                allow_nan=False,
            )
        )
        return
    if hasattr(args, "handler"):
        args.handler(args)
        return
    if args.command == "verify":
        from .verify import verify_batch

        print(json.dumps(verify_batch(args.batch, args.raw_root), indent=2))
        return
    if args.command == "index":
        from .catalog import create_index

        print(json.dumps(create_index(args.output, args.batches, verify=args.verify)))
        return
    if args.command == "search":
        from .catalog import query_index

        table = query_index(
            args.index, args.product, tiles=args.tile, start=args.start, end=args.end
        )
        for part in table.to_batches(max_chunksize=1024):
            for row in part.to_pylist():
                print(json.dumps(row, default=str))
        return
    if args.command == "point":
        from .blackmarble import locate
        from .catalog import indexed_batches
        from .cube import point

        if bool(args.index) == bool(args.batches):
            raise ValueError("choose either batch directories or --index")
        if args.product and not args.index:
            raise ValueError("--product is only used with --index")
        batches = args.batches
        if args.index:
            tile = locate(args.lon, args.lat)[0]
            batches = indexed_batches(
                args.index,
                args.product or "VNP46A2",
                tiles=[tile],
                start=args.start,
                end=args.end,
            )
        records = point(
            batches,
            args.lon,
            args.lat,
            verify=args.verify,
            start=args.start,
            end=args.end,
            variable=args.variable,
        )
        writer = csv.DictWriter(
            sys.stdout, fieldnames=list(records[0]), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(records)
        return
    if any(not re.fullmatch(TILE, tile) for tile in args.tile or []):
        raise ValueError("tile must be h00v00 through h35v17")
    selected = select(args.inventory, args.product, args.start, args.end, args.tile)
    if args.command == "plan":
        result = plan(selected)
    else:
        from .cube import build_batch

        if args.start.year != args.end.year:
            raise ValueError("build one calendar year or part of it per batch")
        result = build_batch(
            selected, args.raw_root, args.output, args.start, args.end, args.tile
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
