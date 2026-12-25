"""Check measured staging units against their published files."""

import json
import sys

import pytest
from test_cube import END, START, listing, sample

from examples.pilot import file_sizes, main


def test_pilot_budget_and_staging(tmp_path, monkeypatch, capsys):
    names = [sample(tmp_path, tile=t) for t in ("h10v04", "h11v04")]
    manifest = listing(tmp_path, *names)
    size = sum((tmp_path / name).stat().st_size for name in names)
    output = tmp_path / "pilot"

    def run(limit):
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "pilot",
                str(manifest),
                "--raw-root",
                str(tmp_path),
                "--start",
                str(START),
                "--end",
                str(END),
                "--kind",
                "synthetic",
                "--output",
                str(output),
                "--max-bytes",
                str(limit),
            ],
        )
        main()

    with pytest.raises(SystemExit):
        run(size - 1)
    assert "exceeding --max-bytes" in capsys.readouterr().err
    assert not output.exists()
    run(size)
    report = json.loads((output / "pilot.json").read_text(encoding="utf-8"))
    assert report == json.loads(capsys.readouterr().out)
    assert report["verification"]["tiles"] == 2 and report["input_bytes"] == size
    expected = dict.fromkeys(["batch", "h10v04", "h11v04", "catalog.parquet"], 0)
    batch = output / "batch"
    for path in batch.rglob("*"):
        if path.is_file():
            name = path.relative_to(batch).parts[0]
            key = "batch" if name in ("selection.json", "inventory.csv") else name
            expected[key] += file_sizes(path)[1]
    assert report["staging_at_publish_bytes"] == expected
    assert report["staging_peak_bytes"] == max(expected.values()) > 0
    assert report["storage"]["batch"]["allocated_bytes"] == sum(expected.values())
    with pytest.raises(SystemExit):
        run(size)
    assert json.loads((output / "pilot.json").read_text(encoding="utf-8")) == report
