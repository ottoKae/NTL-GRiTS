"""Exercise the center rule, including islands, holes and exact edge ties."""

import json

import numpy as np
import pytest

from nltgrits.boroughs import NAMES, rasterize


def box(w, s, e, n):
    return [[w, s], [e, s], [e, n], [w, n], [w, s]]


@pytest.fixture
def features():
    boroughs = [
        dict(
            type="Feature",
            properties=dict(BoroCode=i, BoroName=name),
            geometry=dict(type="Polygon", coordinates=[box(i + 1, 0, i + 2, 3)]),
        )
        for i, name in NAMES.items()
    ]
    boroughs[0]["geometry"] = dict(
        type="MultiPolygon",
        coordinates=[
            [box(0, 0, 3, 3), box(1, 1, 2, 2)],
            [box(8, 2, 9, 3)[::-1]],
        ],
    )
    return boroughs


def write(tmp_path, features):
    path = tmp_path / "nybb.geojson"
    obj = dict(type="FeatureCollection", features=features[::-1])
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def test_assign_once(tmp_path, features):
    labels = rasterize(write(tmp_path, features), range(10), [3, 2, 1, 0])
    assert labels.dtype == np.uint8
    np.testing.assert_array_equal(
        labels,
        [
            [1, 1, 1, 2, 3, 4, 5, 0, 1, 0],
            [1, 0, 1, 2, 3, 4, 5, 0, 0, 0],
            [1, 1, 1, 2, 3, 4, 5, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        ],
    )


def test_non_rectangular_island(tmp_path, features):
    features[0]["geometry"]["coordinates"][1] = [[[7, 0], [11, 0], [9, 4], [7, 0]]]
    labels = rasterize(write(tmp_path, features), range(12), [4, 3, 2, 1, 0])
    np.testing.assert_array_equal(
        labels[:, 7:],
        [[0] * 5, [0, 0, 1, 0, 0], [0, 1, 1, 0, 0], [0, 1, 1, 1, 0], [0] * 5],
    )


def test_disallow_ambiguous_labels(tmp_path, features):
    features[1]["geometry"]["coordinates"] = [box(2, 0, 4, 3)]
    with pytest.raises(ValueError, match="overlapping"):
        rasterize(write(tmp_path, features), range(10), [2])
    features[1]["properties"] = features[0]["properties"]
    with pytest.raises(ValueError, match="duplicate"):
        rasterize(write(tmp_path, features), range(10), [2])


def test_incomplete_or_invalid_selection(tmp_path, features):
    path = write(tmp_path, features)
    with pytest.raises(ValueError, match="no pixel centers"):
        rasterize(path, range(5), [2])
    with pytest.raises(ValueError, match="descending"):
        rasterize(path, range(10), [1, 2])
    with pytest.raises(ValueError, match="ascending"):
        rasterize(path, [0, np.nan], [2])
    with pytest.raises(ValueError, match="five boroughs"):
        rasterize(write(tmp_path, features[1:]), range(10), [2])
    features[-1]["geometry"]["coordinates"] = [box(915000, 120000, 918000, 135000)]
    with pytest.raises(ValueError, match="WGS84"):
        rasterize(write(tmp_path, features), range(10), [2])
