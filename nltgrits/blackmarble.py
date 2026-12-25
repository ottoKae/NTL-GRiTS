"""Collection 002 metadata and native pixel contracts for SNPP VIIRS."""

import hashlib
import json
import re
from datetime import UTC, date, datetime
from fractions import Fraction

import numpy as np

from .inventory import TILE, period_start

GROUP = "HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields"
N = 2400
STEP = 10 / N
RAD = "DNB_BRDF-Corrected_NTL"
GAP = "Gap_Filled_DNB_BRDF-Corrected_NTL"
QA = "Mandatory_Quality_Flag"

# Native dtype, missing code, scale, offset, unit (Black Marble C2 guide A–D).
_RADIANCE = ("f4", -999.9, 1, 0, "nW/(cm2 sr)")
_FLAG = ("u1", 255, 1, 0, "flag, no units")
_A1 = {
    "DNB_At_Sensor_Radiance": _RADIANCE,
    "UTC_Time": ("f4", -999.9, 1, 0, "decimal hours"),
    "Granule": ("u1", 255, 1, 0, "none"),
    "Moon_Illumination_Fraction": ("i2", -32768, 0.01, 0, "percentage"),
    "Radiance_M10": ("u2", 65535, 0.0013, -0.04, "W/(m2 micron sr)"),
    "Radiance_M11": ("u2", 65535, 0.00058, -0.02, "W/(m2 micron sr)"),
    **{
        name: ("i2", -32768, 0.01, 0, "degrees")
        for name in (
            "Glint_Angle",
            "Lunar_Azimuth",
            "Lunar_Zenith",
            "Moon_Phase_Angle",
            "Sensor_Azimuth",
            "Sensor_Zenith",
            "Solar_Azimuth",
            "Solar_Zenith",
        )
    },
    **{
        "QF_" + name: ("u2", 65535, 1, 0, "flag, no units")
        for name in (
            "Cloud_Mask",
            "DNB",
            "VIIRS_M10",
            "VIIRS_M11",
            "VIIRS_M12",
            "VIIRS_M13",
            "VIIRS_M15",
            "VIIRS_M16",
        )
    },
    **{
        f"BrightnessTemperature_M{band}": ("u2", 65535, scale, offset, "Kelvins")
        for band, scale, offset in (
            (12, 0.0025, 203),
            (13, 0.0025, 203),
            (15, 0.0041, 111),
            (16, 0.0043, 103),
        )
    },
}
_A2 = {
    RAD: _RADIANCE,
    GAP: _RADIANCE,
    "DNB_Lunar_Irradiance": ("u2", 65535, 0.1, 0, "nW/cm2"),
    QA: _FLAG,
    "Latest_High_Quality_Retrieval": ("u1", 255, 1, 0, "Number of Days"),
    "Snow_Flag": _FLAG,
    "QF_Cloud_Mask": _A1["QF_Cloud_Mask"],
}
_COMPOSITE = {
    f"{angle}_Composite_Snow_{snow}{suffix}": spec
    for angle in ("AllAngle", "NearNadir", "OffNadir")
    for snow in ("Free", "Covered")
    for suffix, spec in (
        ("", _RADIANCE),
        ("_Std", _RADIANCE),
        ("_Quality", _FLAG),
        ("_Num", ("u2", 65535, 1, 0, "number of observations")),
    )
}
_COMPOSITE["DNB_Platform"] = ("u1", 255, 1, 0, "platform, no units")
_COMPOSITE["Land_Water_Mask"] = ("u1", 255, 1, 0, "land water mask, no units")
_SPECS = {"VNP46A1": _A1, "VNP46A2": _A2, "VNP46A3": _COMPOSITE, "VNP46A4": _COMPOSITE}
A1_REQUIRED = {"DNB_At_Sensor_Radiance", "UTC_Time", "QF_DNB", "QF_Cloud_Mask"}
A1_FLAGS = frozenset(name for name in _A1 if name.startswith("QF_"))
A1_FLAG_UNITS = frozenset({"flag, no units", "class flags"})
A2 = {name: spec[:3] for name, spec in _A2.items()}
COMPOSITES = set(_COMPOSITE)
REQUIRED = {
    "VNP46A1": A1_REQUIRED,
    "VNP46A2": set(A2),
    "VNP46A3": COMPOSITES,
    "VNP46A4": COMPOSITES,
}


def _unit_key(unit):
    # C2 uses both "nWatts/(cm^2 sr)" and "nW/(cm2 sr)". SI prefixes are case-sensitive.
    if unit in {"class flags", "Flag, no units"}:
        unit = "flag, no units"
    return "".join(unit.replace("nWatts", "nW").replace("^", "").split())


def comparable_layers(product, layers):
    """Compare all encodings exactly except two observed A1 quality labels."""
    if product != "VNP46A1":
        return layers
    result = layers.copy()
    for name in A1_FLAGS.intersection(layers):
        if layers[name]["source_units"] in A1_FLAG_UNITS:
            result[name] = dict(layers[name], source_units="flag, no units")
    return result


def frame_encoding(product, name, attrs, index, count):
    """Resolve a stored variable's exact source metadata at one time index."""
    if "source_units_by_time" not in attrs:
        return attrs
    spec = dict(attrs)
    labels = spec.pop("source_units_by_time")
    if (
        product != "VNP46A1"
        or name not in A1_FLAGS
        or not isinstance(labels, list)
        or len(labels) != count
        or any(not isinstance(v, str) for v in labels)
        or set(labels) != A1_FLAG_UNITS
        or labels[0] != spec["source_units"]
    ):
        raise ValueError(f"{name}: invalid source_units_by_time")
    spec["source_units"] = labels[index]
    return spec


def locate(lon, lat):
    """Pick the containing cell. West and north boundaries belong to the cell."""
    if not (-180 <= lon < 180 and -90 < lat <= 90):
        raise ValueError("expected -180 <= lon < 180 and -90 < lat <= 90")
    h, col = divmod(int((Fraction(str(lon)) + 180) * 240), N)
    v, row = divmod(int((90 - Fraction(str(lat))) * 240), N)
    return f"h{h:02d}v{v:02d}", row, col


def scalar(value):
    value = np.asarray(value).item()
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    return value.strip(" \0\r\n\t") if isinstance(value, str) else value


def digest(metadata):
    return hashlib.sha256(
        json.dumps(metadata, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def period(g):
    return period_start(g.product, g.day)


def temporal_metadata(hdf, g):
    """Keep the label day, inclusive source range and production instant distinct."""
    attrs = hdf.attrs
    platform = scalar(attrs["PlatformShortName"])
    if platform != "SUOMI-NPP":
        raise ValueError(f"{g.name}: conflicting PlatformShortName")
    start = date.fromisoformat(scalar(attrs["RangeBeginningDate"]))
    end = date.fromisoformat(scalar(attrs["RangeEndingDate"]))
    key = period(g)
    # Labels may be the first day of a partial month/year. Never widen the range.
    if (
        g.day not in (start, key)
        or start > end
        or period_start(g.product, start) != key
        or period_start(g.product, end) != key
    ):
        raise ValueError(f"{g.name}: conflicting observation period {start} to {end}")
    produced = datetime.strptime(g.name.split(".")[-2], "%Y%j%H%M%S").replace(
        tzinfo=UTC
    )
    if produced.date() < end:
        raise ValueError(f"{g.name}: production before coverage end")
    if "ProductionTime" in attrs:
        stamp = datetime.fromisoformat(scalar(attrs["ProductionTime"]))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        if stamp.replace(microsecond=0) != produced:
            raise ValueError(f"{g.name}: conflicting ProductionTime")
    return {
        "platform": platform,
        "range_start": start.isoformat(),
        "range_end": end.isoformat(),
        "produced_at": produced.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "algorithm": str(scalar(attrs.get("AlgorithmVersion", ""))),
    }


def grid_metadata(tile, x, y):
    """Check native coordinates and fingerprint the actual axes, not only their bounds."""
    if not re.fullmatch(TILE, tile):
        raise ValueError(f"invalid native grid tile: {tile}")
    x = np.asarray(x, dtype="<f8")
    y = np.asarray(y, dtype="<f8")
    h, v = int(tile[1:3]), int(tile[4:])
    west, north = h * 10 - 180, 90 - v * 10
    if x.shape != (N,) or y.shape != (N,):
        raise ValueError(f"{tile} grid: expected two native axes of length {N}")
    # The observed C2 axes start at the north-west corner. A single shifted
    # axis, or a drift elsewhere along either vector, is still an error.
    corner = abs(x[0] - west) <= 1e-6 and abs(y[0] - north) <= 1e-6
    delta = (np.arange(N) + (0.0 if corner else 0.5)) * STEP
    for axis, values, expected in (("lon", x, west + delta), ("lat", y, north - delta)):
        if not np.allclose(values, expected, rtol=0, atol=1e-6):
            raise ValueError(
                f"{tile} grid: {axis} differs from expected native positions"
            )
    transform = [STEP, 0, west, 0, -STEP, north]
    grid_id = hashlib.sha256(
        b"lon-lat-15arcsec-v1" + x.tobytes() + y.tobytes()
    ).hexdigest()
    return {
        "grid_id": grid_id,
        "source_registration": "upper_left" if corner else "center",
        "tile_id": tile,
        "crs": "EPSG:4326",
        "width": N,
        "height": N,
        "transform": transform,
    }


def pixel_centers(grid, x, y):
    """Derive cell centers from the tile extent, without moving any samples."""
    if grid["source_registration"] == "center":
        return x, y
    _, _, west, _, _, north = grid["transform"]
    delta = (np.arange(N) + 0.5) * STEP
    return west + delta, north - delta


def read_grid(hdf, g):
    """Validate source coordinates; never silently shift a half-pixel."""
    attrs = hdf.attrs
    for key, value in {
        "ShortName": g.product,
        "VersionID": "002",
        "LocalGranuleID": g.name,
    }.items():
        if str(scalar(attrs[key])) != value:
            raise ValueError(f"{g.name}: conflicting {key}")
    group = hdf[GROUP]
    for axis, unit in (("lon", "degrees_east"), ("lat", "degrees_north")):
        if "units" in group[axis].attrs and scalar(group[axis].attrs["units"]) != unit:
            raise ValueError(f"{g.name}: conflicting {axis} units")
    x = np.asarray(group["lon"], dtype="<f8")
    y = np.asarray(group["lat"], dtype="<f8")
    grid = grid_metadata(g.tile, x, y)
    _, _, west, _, _, north = grid["transform"]
    for key, value in {
        "HorizontalTileNumber": int(g.tile[1:3]),
        "VerticalTileNumber": int(g.tile[4:]),
        "WestBoundingCoord": west,
        "NorthBoundingCoord": north,
        "EastBoundingCoord": west + 10,
        "SouthBoundingCoord": north - 10,
    }.items():
        if (
            grid["source_registration"] == "upper_left"
            and key.endswith("BoundingCoord")
            and key not in attrs
        ):
            raise ValueError(f"{g.name}: upper-left axes require {key}")
        if key in attrs and float(scalar(attrs[key])) != value:
            raise ValueError(f"{g.name}: conflicting {key}")
    return x, y, grid


def schema(group, product):
    """Preserve packed samples and describe the source encoding separately."""
    missing = REQUIRED[product] - set(group)
    if missing:
        raise ValueError(f"{product}: missing layers {sorted(missing)}")
    result = {}
    for name in sorted(set(group) - {"lat", "lon"}):
        layer = group[name]
        if (
            layer.shape != (N, N)
            or layer.dtype.kind not in "iuf"
            or name
            in {
                "time",
                "x",
                "y",
                "source_lon",
                "source_lat",
                "time_bounds",
                "spatial_ref",
                "bounds",
            }
        ):
            raise ValueError(f"unexpected layer {name}")
        attrs = layer.attrs
        raw_fill = scalar(attrs["_FillValue"])
        try:
            fill = layer.dtype.type(raw_fill).item()
        except (ValueError, OverflowError, TypeError) as exc:
            raise ValueError(f"invalid fill value for {name}") from exc
        scale = float(scalar(attrs.get("scale_factor", 1.0)))
        offset = float(scalar(attrs.get("add_offset", attrs.get("offset", 0.0))))
        units = str(scalar(attrs.get("units", "")))
        if not np.isfinite([fill, scale, offset]).all() or scale == 0:
            raise ValueError(f"invalid encoding for {name}")
        if layer.dtype.kind in "iu" and fill != raw_fill:
            raise ValueError(f"invalid fill value for {name}")
        if "offset" in attrs and float(scalar(attrs["offset"])) != offset:
            raise ValueError(f"conflicting offsets for {name}")
        if name in _SPECS[product]:
            dtype, nodata, factor, bias, unit = _SPECS[product][name]
            if (
                layer.dtype.newbyteorder("=") != np.dtype(dtype)
                or fill != np.dtype(dtype).type(nodata).item()
                or not np.isclose(scale, factor, rtol=1e-6, atol=0)
                or not np.isclose(offset, bias, rtol=1e-6, atol=0)
                or _unit_key(units) != _unit_key(unit)
            ):
                raise ValueError(
                    f"{name}: incompatible Collection 002 encoding "
                    f"{layer.dtype}, fill={fill}, scale={scale}, offset={offset}, units={units!r}"
                )
        result[name] = {
            "dtype": layer.dtype.name,
            "source_fill_value": fill,
            "source_scale_factor": scale,
            "source_offset": offset,
            "source_units": units,
        }
    return result


def high_quality(radiance, mandatory):
    """A2 retrieval-only mask; no inferred cloud, snow or temporal substitution."""
    return np.isfinite(radiance) & (radiance >= 0) & (mandatory == 0)
