"""Exercise the example on a sparse synthetic NYC tile, without live data."""

import csv
import json
from pathlib import Path

import numpy as np
import pytest
from test_annual import archives, manifest  # noqa: F401

from examples.nyc import BBOX, POINT, export, load_window, masks_for_sites
from nltgrits.annual import build_window
from nltgrits.boroughs import NAMES
from nltgrits.cube import checksums
from nltgrits.small_area import window_geometry


def test_site_footprint_includes_neighbor_and_water():
    meta, x, y, _ = window_geometry(POINT, BBOX)
    codes = np.zeros((len(y), len(x)), dtype="u1")
    codes[56, 70] = 1
    codes[57, 70] = 2
    sites = [dict(id="test", lon=POINT[0], lat=POINT[1])]
    masks = masks_for_sites(sites, codes, meta, x, y)
    assert masks["test"][56, 70] and masks["test_5x5"].sum() == 25
    assert sites[0]["same_code_3x3"] == 1 and sites[0]["outside_3x3"] == 7
    with pytest.raises(ValueError, match="neighborhood"):
        masks_for_sites([dict(id="edge", lon=x[0], lat=y[1])], codes, meta, x, y)


def rows(path):
    with Path(path).open(encoding="utf8") as stream:
        return list(csv.DictReader(stream))


def test_two_day_export_and_changed_file(archives, tmp_path):  # noqa: F811
    pytest.importorskip("matplotlib")
    roots, records = archives
    window = tmp_path / "window"
    build_window(manifest(tmp_path, records), roots, window, 2024, POINT, BBOX)
    (window / "checksums.json").write_text(json.dumps(checksums(window)))
    boundary = tmp_path / "synthetic.geojson"
    features = []
    for i, name in NAMES.items():
        x = -74.25 + i * 0.1
        ring = [
            [x, 40.51],
            [x + 0.06, 40.51],
            [x + 0.06, 40.85],
            [x, 40.85],
            [x, 40.51],
        ]
        features.append(
            dict(
                type="Feature",
                properties=dict(BoroCode=i, BoroName=name),
                geometry=dict(type="Polygon", coordinates=[ring]),
            )
        )
    boundary.write_text(json.dumps(dict(type="FeatureCollection", features=features)))
    out = tmp_path / "results"
    out.mkdir()
    export(out, window, boundary)
    assert len(rows(out / "daily.csv")) == 42 * 2 * 366
    assert all(not r["median"] for r in rows(out / "monthly.csv"))
    site = rows(out / "site_daily.csv")
    assert len(site) == 366 * 12 and site[59]["date"] == "2024-02-29"
    assert site[0]["hq"] == "" and site[59]["source"] == "True"
    assert "@@CITY@@" not in (out / "viewer.html").read_text("utf8")
    assert (out / "grids.npz").is_file()
    (window / "sources.csv").write_text("truncated")
    with pytest.raises(ValueError, match="checksums"):
        load_window(window)
