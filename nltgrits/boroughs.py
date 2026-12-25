"""Assign native pixel centers to NYC DCP boroughs clipped to the shoreline."""

import json
from pathlib import Path

import numpy as np

NAMES = {
    1: "Manhattan",
    2: "Bronx",
    3: "Brooklyn",
    4: "Queens",
    5: "Staten Island",
}


def _ring(vertices, x, y):
    xy = np.asarray(vertices, dtype=float)
    if (
        xy.ndim != 2
        or xy.shape[1] != 2
        or len(xy) < 4
        or not np.array_equal(xy[0], xy[-1])
        or not np.isfinite(xy).all()
        or (np.abs(xy) > (180, 90)).any()
    ):
        raise ValueError("expected a closed WGS84 longitude/latitude ring")

    # Sort each edge north to south so shared edges yield identical crossings
    # regardless of vertex order. Horizontal edges never enter the division.
    a, b = xy[:-1], xy[1:]
    north_first = a[:, 1:2] > b[:, 1:2]
    x_north, north = np.where(north_first, a, b).T
    x_south, south = np.where(north_first, b, a).T
    inside = np.zeros((y.size, x.size), dtype=bool)
    for i in np.flatnonzero((south.min() < y) & (y <= north.max())):
        use = (south < y[i]) & (y[i] <= north)
        fraction = (north[use] - y[i]) / (north[use] - south[use])
        cross = x_north[use] + fraction * (x_south[use] - x_north[use])
        inside[i] = np.searchsorted(np.sort(cross), x, side="right") % 2
    return inside


def rasterize(path, x, y):
    """Return uint8 borough codes on ascending x and descending y center axes.

    A center outside all five polygons is 0. Scanlines include north and west
    edges and exclude south and east edges. Geometry uses WGS84 lon/lat.
    """
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    for axis, limit, sign in ((x, 180, 1), (y, 90, -1)):
        if (
            axis.ndim != 1
            or not axis.size
            or not np.isfinite(axis).all()
            or (np.abs(axis) > limit).any()
            or (np.diff(axis) * sign <= 0).any()
        ):
            raise ValueError("expected ascending longitude and descending latitude")

    obj = json.loads(Path(path).read_bytes())
    if obj.get("type") != "FeatureCollection" or len(obj.get("features", [])) != 5:
        raise ValueError("expected a GeoJSON FeatureCollection of five boroughs")
    labels = np.zeros((y.size, x.size), dtype=np.uint8)
    seen = set()
    for feature in obj["features"]:
        props = {k.lower(): v for k, v in feature["properties"].items()}
        code = int(props["borocode"])
        if code not in NAMES or code in seen or props["boroname"] != NAMES[code]:
            raise ValueError("unexpected or duplicate borough code/name")
        seen.add(code)
        geom = feature["geometry"]
        parts = geom["coordinates"]
        if geom["type"] == "Polygon":
            parts = [parts]
        elif geom["type"] != "MultiPolygon":
            raise ValueError("expected Polygon or MultiPolygon")
        mask = np.zeros_like(labels, dtype=bool)
        for exterior, *holes in parts:
            part = _ring(exterior, x, y)
            for hole in holes:
                part &= ~_ring(hole, x, y)
            mask |= part
        if not mask.any():
            raise ValueError(f"no pixel centers in {NAMES[code]}")
        if labels[mask].any():
            raise ValueError(f"overlapping boroughs at pixel centers in {NAMES[code]}")
        labels[mask] = code
    return labels
