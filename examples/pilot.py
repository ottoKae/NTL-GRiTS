"""Measure a bounded, fresh Black Marble build from an existing local inventory."""

import argparse
import csv
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from time import perf_counter

from nltgrits import __version__
from nltgrits.blackmarble import locate
from nltgrits.cube import build_batch, point
from nltgrits.inventory import inventory, plan
from nltgrits.verify import verify_batch

if sys.platform == "win32":
    import ctypes as ct
    import msvcrt

    class Counters(ct.Structure):
        # PROCESS_MEMORY_COUNTERS has two DWORDs followed by eight SIZE_Ts.
        _fields_ = [
            ("cb", ct.c_uint32),
            ("faults", ct.c_uint32),
            ("peak_working_set", ct.c_size_t),
            ("remaining", ct.c_size_t * 7),
        ]

    def peak_rss():
        kernel = ct.windll.kernel32
        data = Counters()
        if not kernel.K32GetProcessMemoryInfo(
            ct.c_void_p(kernel.GetCurrentProcess()), ct.byref(data), ct.sizeof(data)
        ):
            raise ct.WinError()
        return data.peak_working_set

    def file_sizes(path):
        # FILE_STANDARD_INFO starts with AllocationSize and EndOfFile.
        info = (ct.c_int64 * 3)()
        with path.open("rb") as stream:
            handle = ct.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
            if not ct.windll.kernel32.GetFileInformationByHandleEx(
                handle, 1, info, ct.sizeof(info)
            ):
                raise ct.WinError()
        return info[1], info[0]
else:
    import resource

    def peak_rss():
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak if sys.platform == "darwin" else peak * 1024

    def file_sizes(path):
        stat = path.stat()
        return stat.st_size, stat.st_blocks * 512


def storage(batch):
    totals = {
        name: dict(files=0, logical_bytes=0, allocated_bytes=0)
        for name in ("batch", "zarr")
    }
    for path in batch.rglob("*"):
        if path.is_file():
            logical, allocated = file_sizes(path)
            for name, values in totals.items():
                if name == "batch" or "cube.zarr" in path.relative_to(batch).parts:
                    values["files"] += 1
                    values["logical_bytes"] += logical
                    values["allocated_bytes"] += allocated
    return totals


def measure(args):
    started = datetime.now(UTC)
    t0 = perf_counter()
    entries = list(inventory(args.inventory))
    products = plan(entries)
    if len(products) != 1 or args.start.year != args.end.year:
        raise ValueError("expected one product and one calendar year")
    if any(not args.start <= g.day <= args.end for g in entries):
        raise ValueError("inventory includes dates outside the requested interval")
    product, scope = next(iter(products.items()))
    size = scope["listed_bytes"]
    if size > args.max_bytes:
        raise ValueError(f"input needs {size} bytes, exceeding --max-bytes")

    lon, lat = args.lon, args.lat
    if lon is None and lat is None:
        tile = entries[0].tile
        lon, lat = int(tile[1:3]) * 10 - 175, 85 - int(tile[4:]) * 10
    if lon is None or lat is None:
        raise ValueError("provide both --lon and --lat")
    tile, _, _ = locate(lon, lat)
    if not any(g.tile == tile for g in entries):
        raise ValueError(f"query tile {tile} absent from inventory")
    variable = {
        "VNP46A1": "DNB_At_Sensor_Radiance",
        "VNP46A2": None,
        "VNP46A3": "AllAngle_Composite_Snow_Free",
        "VNP46A4": "AllAngle_Composite_Snow_Free",
    }[product]

    args.output.mkdir(parents=True)
    batch = args.output / "batch"
    staged = {}

    def record_stage(path):
        if path.is_file():
            staged[path.name] = file_sizes(path)[1]
        else:
            staged[path.name] = storage(path)["batch"]["allocated_bytes"]

    t1 = perf_counter()
    build_batch(
        entries, args.raw_root, batch, args.start, args.end, on_stage=record_stage
    )
    t2 = perf_counter()
    verified = verify_batch(batch, args.raw_root)
    t3 = perf_counter()
    rows = point([batch], lon, lat, variable=variable)
    t4 = perf_counter()
    usage = storage(batch)
    return {
        "started_utc": started.isoformat(),
        "nltgrits_version": __version__,
        "platform": sys.platform,
        "input_kind": args.kind,
        "start": str(args.start),
        "end": str(args.end),
        "max_bytes": args.max_bytes,
        "input_bytes": size,
        "inventory": scope,
        "verification": verified,
        "point": dict(lon=lon, lat=lat, tile=tile, variable=variable, rows=len(rows)),
        "seconds": dict(
            build=t2 - t1, verify=t3 - t2, point=t4 - t3, total=perf_counter() - t0
        ),
        "storage": usage,
        "throughput_mib_per_s": {
            "input": size / (t2 - t1) / 2**20,
            "batch_output": usage["batch"]["logical_bytes"] / (t2 - t1) / 2**20,
        },
        "process_peak_rss_bytes": peak_rss(),
        "staging_at_publish_bytes": staged,
        "staging_peak_bytes": max(staged.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new directory")
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--max-bytes", type=int, required=True, help="HDF5 input budget"
    )
    parser.add_argument("--kind", choices=("synthetic", "real"), required=True)
    parser.add_argument("--lon", type=float)
    parser.add_argument("--lat", type=float)
    args = parser.parse_args()
    try:
        report = json.dumps(measure(args), indent=2, allow_nan=False)
        with (args.output / "pilot.json").open("x", encoding="utf-8") as stream:
            print(report, file=stream)
        print(report)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
