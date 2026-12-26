"""Descriptive metadata for native v3 stores and their physical-value view."""

from datetime import date, timedelta
from pathlib import Path

from . import __version__
from .blackmarble import _SPECS, GAP, QA, RAD, digest

PROFILE = "nltgrits-metadata-v1"
GUIDE = "https://landweb.modaps.eosdis.nasa.gov/data/userguide/BlackMarbleUserGuide_Collection2.0_20241203.pdf"
FREQUENCIES = {
    "VNP46A1": "day",
    "VNP46A2": "day",
    "VNP46A3": "month",
    "VNP46A4": "year",
}
_RADIANCE = "nW cm-2 sr-1"
_TITLES = {
    RAD: "BRDF-corrected nighttime radiance for the observation day",
    GAP: "Gap-filled BRDF-corrected nighttime radiance",
    QA: "Mandatory retrieval quality",
    "QF_Cloud_Mask": "Cloud mask and observation conditions",
    "QF_DNB": "Day/night band quality",
    "Snow_Flag": "Snow or ice on the surface",
    "Latest_High_Quality_Retrieval": "Days since the latest high-quality retrieval",
    "UTC_Time": "UTC observation time in decimal hours",
    "Granule": "Selected input granule",
}
_LAND = {
    0: "land_desert",
    1: "land_non_desert",
    2: "inland_water",
    3: "sea_water",
    5: "coastal",
}
_CODES = {
    QA: {
        0: "high_quality",
        1: "poor_quality",
        2: "high_solar_zenith",
        3: "lunar_eclipse",
        4: "aurora",
        5: "glint",
    },
    "Snow_Flag": {0: "no_snow_or_ice", 1: "snow_or_ice"},
    "DNB_Platform": {0: "suomi_npp", 1: "noaa_20", 2: "noaa_21", 3: "noaa_20_and_21"},
    "Land_Water_Mask": _LAND,
}
# Bit positions and categorical meanings follow the Collection 2 guide, tables 6–13.
_CLOUD = [
    (0, 1, {0: "night", 1: "day"}),
    (1, 3, _LAND),
    (4, 2, dict(enumerate(["mask_poor", "mask_low", "mask_medium", "mask_high"]))),
    (
        6,
        2,
        dict(
            enumerate(
                [
                    "confident_clear",
                    "probably_clear",
                    "probably_cloudy",
                    "confident_cloudy",
                ]
            )
        ),
    ),
    (8, 1, {1: "shadow"}),
    (9, 1, {1: "cirrus"}),
    (10, 1, {1: "snow_or_ice"}),
    (11, 1, {1: "vi_used"}),
    (12, 1, {1: "aurora"}),
    (13, 1, {1: "lunar_eclipse"}),
]


def _flags(name):
    if name == "QF_Cloud_Mask":
        masks, values, labels = [], [], []
        for bit, width, codes in _CLOUD:
            for value, label in codes.items():
                masks.append(((1 << width) - 1) << bit)
                values.append(value << bit)
                labels.append(label)
        return dict(
            flag_masks=masks, flag_values=values, flag_meanings=" ".join(labels)
        )
    if name.startswith("QF_"):
        bits = {
            1: "substitute_calibration",
            2: "out_of_range",
            4: "saturation",
            8: "temperature_not_nominal",
        }
        if name == "QF_DNB":
            bits[16] = "stray_light"
        bits.update(
            {
                256: "bowtie_deleted_or_range"
                if name == "QF_DNB"
                else "bowtie_deleted",
                512: "missing_ev",
                1024: "calibration_failed",
                2048: "dead_detector",
            }
        )
        return dict(flag_masks=list(bits), flag_meanings=" ".join(bits.values()))
    codes = _CODES.get(name)
    if name.endswith("_Quality"):
        codes = {0: "good_quality", 1: "poor_quality", 2: "historical_gap_fill"}
    if codes:
        return dict(flag_values=list(codes), flag_meanings=" ".join(codes.values()))
    return {}


def describe(product, name):
    """Return a fresh description for one known Collection 002 variable."""
    title = _TITLES.get(name, name.replace("_", " "))
    if name not in _SPECS[product]:
        return dict(long_name=title, role="unclassified")
    flags = _flags(name)
    if "_Composite_Snow_" in name:
        group, rest = name.split("_Composite_Snow_")
        snow, _, stat = rest.partition("_")
        view = {
            "AllAngle": "all angles",
            "NearNadir": "near nadir",
            "OffNadir": "off nadir",
        }[group]
        condition = {"Free": "snow free", "Covered": "snow covered"}[snow]
        label = {
            "": "Radiance",
            "Std": "Radiance standard deviation",
            "Num": "Observation count",
            "Quality": "Composite quality",
        }[stat]
        title = f"{label}, {view}, {condition}"
    if flags or name == "Granule":
        return dict(long_name=title, role="code", units="1", **flags)
    unit = _SPECS[product][name][-1]
    units = {
        "nW/(cm2 sr)": _RADIANCE,
        "decimal hours": "h",
        "percentage": "%",
        "W/(m2 micron sr)": "W m-2 um-1 sr-1",
        "degrees": "degree",
        "Kelvins": "K",
        "nW/cm2": "nW cm-2",
        "Number of Days": "d",
        "number of observations": "1",
    }[unit]
    return dict(long_name=title, role="measurement", units=units)


def tile_metadata(product, rows, grid, layers, *, writer=__version__):
    """Describe actual granule coverage, including partial months and years."""
    bounds = [
        [
            r["range_start"],
            (date.fromisoformat(r["range_end"]) + timedelta(days=1)).isoformat(),
        ]
        for r in rows
    ]
    dx, _, west, _, dy, north = grid["transform"]
    # Existing rc8 stores include the original spelling in their checked history.
    name = "NLT-GRiTS" if writer == "0.1.0rc8" else "NTL-GRiTS"
    return dict(
        metadata_profile=PROFILE,
        title=f"NASA Black Marble {product}.002 {grid['tile_id']}",
        software_version=writer,
        history=f"{name} {writer} native-grid extraction from Collection 002 HDF5",
        references=GUIDE,
        time_role=FREQUENCIES[product],
        time_bounds_utc=bounds,
        time_bounds_convention="[start, end) at 00:00 UTC",
        geospatial_lon_min=west,
        geospatial_lon_max=west + grid["width"] * dx,
        geospatial_lat_min=north + grid["height"] * dy,
        geospatial_lat_max=north,
        variable_metadata={name: describe(product, name) for name in sorted(layers)},
    )


def check_profile(attrs, rows, layers):
    """Check stored descriptions against the catalog, allowing pre-profile stores."""
    if not any(
        k in attrs for k in ("metadata_profile", "variable_metadata", "time_bounds_utc")
    ):
        return
    writer = attrs.get("software_version")
    if not isinstance(writer, str) or not writer:
        raise ValueError("missing metadata writer")
    expected = tile_metadata(rows[0]["product"], rows, rows[0], layers, writer=writer)
    for key, value in expected.items():
        if attrs.get(key) != value:
            raise ValueError(f"metadata mismatch: {key}")


def _native(output, tile, verify):
    from .cube import VERSION, _open, _tile_catalog

    root = Path(output)
    rows = _tile_catalog(root, tile)
    if rows["schema_version"][0].as_py() != VERSION:
        raise ValueError(
            "metadata view requires native v3; use open_tile for legacy data"
        )
    ds = _open(root, tile, rows, verify)
    layers = {name: var.attrs for name, var in ds.data_vars.items()}
    if digest([VERSION, ds.attrs["product"], "002", layers]) != ds.attrs[
        "processing_signature"
    ] or any(
        v.dims != ("time", "y", "x") or v.dtype.name != v.attrs["dtype"]
        for v in ds.data_vars.values()
    ):
        ds.close()
        raise ValueError("native variable dimensions or encoding mismatch")
    if "metadata_profile" not in ds.attrs:
        # Do not attribute an older store to this software version.
        profile = tile_metadata(
            ds.attrs["product"], rows.to_pylist(), ds.attrs, ds.data_vars
        )
        profile.pop("software_version")
        profile["history"] = (
            f"NTL-GRiTS {__version__} metadata derived from native v3 catalog"
        )
        ds.attrs.update(profile)
        ds.attrs["profile_origin"] = "derived"
    else:
        ds.attrs["profile_origin"] = "stored"
    return ds


def inspect_tile(output, tile, *, verify=False):
    """Describe a committed native v3 store without loading its image layers."""
    import zarr

    with _native(output, tile, verify) as ds:
        z = zarr.open_group(
            Path(output) / tile / "cube.zarr", mode="r", use_consolidated=False
        )
        report = dict(ds.attrs)
        variables = report.pop("variable_metadata")
        report["variables"] = {
            name: dict(
                **variables[name],
                **v.attrs,
                dimensions=list(v.dims),
                shape=list(v.shape),
                chunks=list(z[name].chunks),
                shards=list(z[name].shards) if z[name].shards else None,
            )
            for name, v in sorted(ds.data_vars.items())
        }
        report["labels"] = ds.time.values.astype("datetime64[D]").astype(str).tolist()
        return report


def open_decoded_tile(output, tile, *, verify=False):
    """Read masked physical measurements lazily. Codes keep their integer fill sentinel."""
    import numpy as np
    import xarray as xr

    raw = _native(output, tile, verify)
    try:
        if {"time_bounds", "spatial_ref", "bounds"}.intersection(raw.variables):
            raise ValueError("reserved names in decoded view; use open_tile")
        for name, layer in raw.data_vars.items():
            attrs = layer.attrs
            attrs.update(
                raw.attrs["variable_metadata"][name], grid_mapping="spatial_ref"
            )
            if attrs["role"] == "measurement":
                attrs["_FillValue"] = layer.dtype.type(attrs["source_fill_value"])
                attrs["scale_factor"] = attrs["source_scale_factor"]
                attrs["add_offset"] = attrs["source_offset"]
            for key in ("flag_masks", "flag_values"):
                if key in attrs:
                    attrs[key] = np.asarray(attrs[key], dtype=layer.dtype)
        # xarray wraps the backend array, so slicing a point does not decode an entire year.
        ds = xr.decode_cf(
            raw, decode_coords=False, decode_times=False, decode_timedelta=False
        )
        ds.coords["time_bounds"] = (
            ("time", "bounds"),
            np.asarray(raw.attrs["time_bounds_utc"], dtype="datetime64[s]"),
        )
        ds.time.attrs.update(standard_name="time", axis="T", bounds="time_bounds")
        ds.x.attrs.update(standard_name="longitude", axis="X")
        ds.y.attrs.update(standard_name="latitude", axis="Y")
        ds.coords["spatial_ref"] = xr.DataArray(
            np.int32(0),
            attrs=dict(
                grid_mapping_name="latitude_longitude",
                longitude_of_prime_meridian=0.0,
                semi_major_axis=6378137.0,
                inverse_flattening=298.257223563,
                epsg_code="EPSG:4326",
            ),
        )
        ds.attrs["value_encoding"] = "physical_measurements_integer_codes"
        ds.set_close(raw.close)
        return ds
    except Exception:
        raw.close()
        raise
