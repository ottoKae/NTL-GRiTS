import csv
import json
from pathlib import Path

import pytest
from test_annual import BBOX, POINT, archives, manifest  # noqa: F401

from nltgrits.annual import build_window
from nltgrits.cube import checksums
from nltgrits.window_series import open_a2, query, select_centers


def read(path):
    with Path(path).open(encoding="utf8") as f:
        return list(csv.DictReader(f))


def test_exact_cell_edge_calendar_and_tampering(tmp_path, archives):  # noqa: F811
    roots, records = archives
    folder = tmp_path / "window"
    build_window(manifest(tmp_path, records), roots, folder, 2024, POINT, BBOX)
    (folder / "checksums.json").write_text(json.dumps(checksums(folder)))
    c, days = open_a2(folder)
    assert len(days) == 2
    x, y = c["x"][:], c["y"][:]
    r, s = select_centers(c, bbox=(x[0], y[1], x[2], y[0]))
    assert (r, s) == (slice(0, 1), slice(0, 2))
    with pytest.raises(ValueError, match="outside"):
        query(folder, tmp_path / "no", point=(x[0] - 1, y[0]))
    with pytest.raises(ValueError, match="outside"):
        query(folder, folder / "no", point=POINT)
    out = tmp_path / "one"
    info = query(folder, out, point=POINT)
    assert info["pixels"] == 1 and info["rows"] == [1, 2]
    assert (info["lon_center"], info["lat_center"]) == (x[0], y[1])
    values = read(out / "observations.csv")
    assert len(values) == 366 and values[0]["source"] == "False"
    base = read(folder / "daily.csv")
    for u, v in zip(values, base, strict=True):
        assert u["ntl"] == v["ntl"] and u["ntl_gap_filled"] == v["ntl_gap_filled"]
        assert u["hq"] == v["high_quality"]
    with pytest.raises(FileExistsError):
        query(folder, out, point=POINT)
    box = tmp_path / "box"
    assert query(folder, box, bbox=BBOX)["pixels"] == 8
    assert len(read(box / "monthly.csv")) == 24
    assert len(read(box / "daily.csv")) == 732
    assert len(read(box / "pairs.csv")) == 66
    (folder / "sources.csv").write_text("changed")
    with pytest.raises(ValueError, match="checksum"):
        query(folder, tmp_path / "untrusted", bbox=BBOX)


def test_eastern_pixel_in_a_wide_window(tmp_path, archives):  # noqa: F811
    roots, records = archives
    folder = tmp_path / "window"
    build_window(manifest(tmp_path, records), roots, folder, 2024, POINT, BBOX)
    (folder / "checksums.json").write_text(json.dumps(checksums(folder)))
    cube, _ = open_a2(folder)
    x, y = cube["x"][:], cube["y"][:]
    assert len(x) == 4 and len(y) == 2
    output = tmp_path / "east"
    query(folder, output, point=(float(x[-1]), float(y[0])))
    report = json.loads((output / "run.json").read_bytes())
    assert report["cols"] == [3, 4] and report["rows"] == [0, 1]
    assert (report["lon_center"], report["lat_center"]) == (x[3], y[0])
