"""Read the LAADS 5200 downloader's inventory without importing the downloader."""

import csv
import re
from calendar import isleap
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

PRODUCTS = ("VNP46A1", "VNP46A2", "VNP46A3", "VNP46A4")
BASE = "https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/"
TILE = r"h(?:[0-2][0-9]|3[0-5])v(?:0[0-9]|1[0-7])"
PATH = re.compile(
    rf"(?P<p>VNP46A[1-4])/(?P<y>\d{{4}})/(?P<d>\d{{3}})/"
    rf"(?P=p)\.A(?P=y)(?P=d)\.(?P<t>{TILE})\.002\."
    r"(?P<py>\d{4})(?P<pd>\d{3})(?:[01]\d|2[0-3])[0-5]\d[0-5]\d\.h5",
    re.ASCII,
)


def doy(year, day):
    if not 1 <= int(day) <= 365 + isleap(int(year)):
        raise ValueError(f"invalid day of year {year}/{day}")
    return date(int(year), 1, 1) + timedelta(days=int(day) - 1)


def period_start(product: str, day: date) -> date:
    """Calendar key for conflict checks, distinct from the source label date."""
    if product == "VNP46A3":
        return day.replace(day=1)
    if product == "VNP46A4":
        return day.replace(month=1, day=1)
    return day


@dataclass(frozen=True, slots=True)
class Granule:
    path: str
    size: int
    product: str
    day: date
    tile: str

    @property
    def name(self):
        return self.path.rsplit("/", 1)[1]


def parse_granule(rel, size, url):
    """Check one canonical 5200 reference, including collection and both dates."""
    m = PATH.fullmatch(rel)
    if not m or url != BASE + rel or not size.isdecimal() or int(size) <= 0:
        raise ValueError("invalid 5200 path, collection, URL or byte count")
    day = doy(m["y"], m["d"])
    doy(m["py"], m["pd"])
    return Granule(rel, int(size), m["p"], day, m["t"])


def inventory(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != ["relative_path", "size_bytes", "url"]:
            raise ValueError("expected downloader inventory CSV header")
        for line, row in enumerate(rows, 2):
            try:
                rel, size, url = row
                if not rel.lower().endswith(".h5"):
                    continue  # Directory listings can also contain sidecars.
                yield parse_granule(rel, size, url)
            except ValueError as exc:
                raise ValueError(f"inventory line {line}: {exc}") from exc


def select(path, product=None, start=None, end=None, tiles=None):
    if path.name.casefold() == "inventory.csv.part":
        raise ValueError("unpublished discovery inventory; use audit to inspect it")
    if start and end and start > end:
        raise ValueError("start must be <= end")
    for g in inventory(path):
        if product and g.product != product:
            continue
        if (start and g.day < start) or (end and g.day > end):
            continue
        if not tiles or g.tile in tiles:
            yield g


def plan(granules):
    """Keep tile bitsets per label and reject multiple sources for one period."""
    masks = defaultdict(lambda: defaultdict(int))
    composites = defaultdict(int)
    sizes = defaultdict(int)
    for g in granules:
        h, v = int(g.tile[1:3]), int(g.tile[4:])
        bit = 1 << (36 * v + h)
        days = masks[g.product]
        key = g.product, period_start(g.product, g.day)
        if days[g.day] & bit or composites.get(key, 0) & bit:
            raise ValueError(
                f"duplicate or reprocessed source: {g.product} {key[1]} {g.tile}"
            )
        if g.product in ("VNP46A3", "VNP46A4"):
            composites[key] |= bit
        days[g.day] |= bit
        sizes[g.product] += g.size
    if not masks:
        raise ValueError("no matching HDF5 entries")
    stats = {}
    for product, days in masks.items():
        union = 0
        counts = []
        for mask in days.values():
            union |= mask
            counts.append(mask.bit_count())
        stats[product] = {
            "first_label": min(days).isoformat(),
            "last_label": max(days).isoformat(),
            "labels": len(days),
            "distinct_tiles": union.bit_count(),
            "granules": sum(counts),
            "tiles_per_label_min": min(counts),
            "tiles_per_label_max": max(counts),
            "listed_bytes": sizes[product],
        }
    return stats
