"""Exercise the annual example offline, including the browser's embedded arrays."""

import base64
import csv
import gzip
import hashlib
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import h5py
import numpy as np
import pytest
import zarr
from test_cube import sample

from nltgrits.window_series import query


def _rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _observations(tmp_path):
    # Both months qualify. Jan 31 has exactly ten other HQ days within ±28 days.
    days = [date(2024, 1, d) for d in (15, 16, 20, 24, 27, 31)]
    days += [date(2024, 2, d) for d in (1, 5, 10, 13, 16)]
    labels = list(map(str, days))
    signal = [0, 1, 2, 3, 4, 50, 5, 6, 7, 8, 9]
    names = {
        "rad": "DNB_BRDF-Corrected_NTL",
        "gap": "Gap_Filled_DNB_BRDF-Corrected_NTL",
        "qa": "Mandatory_Quality_Flag",
    }
    expected = {key: [] for key in names}
    records = []
    for t, day in enumerate(days):
        origin = "jan" if day.month == 1 else "feb"
        root = tmp_path / origin
        rel = sample(root, day=day.strftime("%j"))
        with h5py.File(root / rel, "r+") as hdf:
            group = hdf["HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields"]
            group[names["rad"]][0, 0] = signal[t]
            group[names["gap"]][0, 2] = t / 4
            group[names["qa"]][0, 1] = 1 + t % 2
            for key, name in names.items():
                expected[key].append(group[name][:2, :4])
        data = (root / rel).read_bytes()
        records.append(
            [
                rel,
                len(data),
                "https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/" + rel,
                origin,
                hashlib.md5(data, usedforsecurity=False).hexdigest(),
            ]
        )
    manifest = tmp_path / "manifest.csv"
    with manifest.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["relative_path", "size_bytes", "url", "origin", "md5"])
        writer.writerows(reversed(records))
    return manifest, labels, signal, names, expected, [r[-1] for r in records]


def test_annual_cli(tmp_path, monkeypatch):
    pytest.importorskip("matplotlib")
    repo = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("PYTHONPATH", str(repo))
    monkeypatch.setenv("MPLBACKEND", "Agg")
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path / "mpl"))
    manifest, labels, signal, names, expected, digests = _observations(tmp_path)
    output = tmp_path / "report"
    cmd = [
        sys.executable,
        str(repo / "examples/annual.py"),
        "--manifest",
        str(manifest),
        "--root",
        f"jan={tmp_path / 'jan'}",
        "--root",
        f"feb={tmp_path / 'feb'}",
        "--year",
        "2024",
        "--point",
        "-79.998",
        "49.998",
        "--bbox",
        "-80",
        "49.992",
        "-79.983",
        "50",
        "--name",
        "New York",
        "--output",
        str(output),
    ]
    subprocess.run(cmd, cwd=tmp_path, check=True)
    run = json.loads((output / "run.json").read_text(encoding="utf-8"))
    assert run["outputs"] == {
        path.relative_to(output).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in output.rglob("*")
        if path.is_file() and path.name not in {"run.json", "checksums.json"}
    }
    checksum_file = output / "checksums.json"
    assert json.loads(checksum_file.read_bytes()) == {
        **run["outputs"],
        "run.json": hashlib.sha256((output / "run.json").read_bytes()).hexdigest(),
    }
    point = (-79.998, 49.998)
    query(output, tmp_path / "query", point=point)
    rows = _rows(tmp_path / "query" / "observations.csv")
    assert [float(r["ntl"]) for r in rows if r["source"] == "True"] == signal
    for name in ("series.png", "months.png", "comparison.png"):
        assert (output / name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    meta = json.loads((output / "window.json").read_text(encoding="utf-8"))
    assert meta["row_slice"] == [0, 2] and meta["col_slice"] == [0, 4]
    assert meta["manifest_sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    sources = _rows(output / "sources.csv")
    assert [r["date"] for r in sources] == labels
    assert [r["md5"] for r in sources] == digests
    daily = _rows(output / "daily.csv")
    assert len(daily) == 366 and daily[0]["ntl"] == ""
    assert [float(r["ntl"]) for r in daily if r["source"] == "True"] == signal
    assert len(_rows(output / "daily_pairs.csv")) == 365
    monthly = _rows(output / "monthly.csv")
    assert len(monthly) == 12 and monthly[2]["point_median"] == ""
    assert [float(r["point_median"]) for r in monthly[:2]] == [2.5, 7]
    pairs = _rows(output / "pairs.csv")
    assert len(pairs) == 33
    jan_feb = {int(r["threshold"]): r for r in pairs if r["month_from"] == "2024-01"}
    assert (
        float(jan_feb[5]["median_change"]) == 2.25 and jan_feb[8]["median_change"] == ""
    )
    anomalies = _rows(output / "anomalies.csv")
    assert len(anomalies) == 366 and anomalies[0]["status"] == "no_source"
    assert (
        anomalies[30]["date"] == "2024-01-31" and anomalies[30]["candidate"] == "True"
    )
    assert float(anomalies[30]["mad"]) == 2.5

    cube = zarr.open_group(output / "cube.zarr", mode="r")
    html = (output / "viewer.html").read_text(encoding="utf-8")
    assert html.count('id="study"') == 1
    (payload,) = re.findall(
        r'<script id="study" type="application/json">(.*?)</script>', html, re.S
    )
    study = json.loads(payload)
    assert study["dates"] == labels
    maps = np.full((12, 2, 4), np.nan, dtype="<f4")
    maps[:2, 0, 0] = [2.5, 7]
    maps[:2, 0, 3] = 7890.25
    for key in ("rad", "gap", "qa", "maps"):
        target = maps if key == "maps" else np.stack(expected[key])
        if key != "maps":
            np.testing.assert_array_equal(cube[names[key]][:], target)
        content = gzip.decompress(base64.b64decode(study["arrays"][key], validate=True))
        decoded = np.frombuffer(content, dtype="u1" if key == "qa" else "<f4").reshape(
            target.shape
        )
        np.testing.assert_array_equal(decoded, target)

    checksum_file.rename(tmp_path / "detached.json")
    with pytest.raises(ValueError, match="missing A2 window checksum"):
        query(output, tmp_path / "untrusted", point=point)
