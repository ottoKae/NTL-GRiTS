"""C2 examples independent of writer constants. Synthetic values, no online inputs."""

from datetime import date

import h5py
import numpy as np
import pytest

from nltgrits.blackmarble import (
    grid_metadata,
    high_quality,
    locate,
    read_grid,
    schema,
    temporal_metadata,
)
from nltgrits.inventory import Granule, plan


def granule(product, day="2024-02-01", tile="h17v08"):
    stamp = date.fromisoformat(day)
    rel = f"{product}/{stamp:%Y/%j}/{product}.A{stamp:%Y%j}.{tile}.002.2025001020304.h5"
    return Granule(rel, 123, product, stamp, tile)


def test_global_axes_and_seams():
    assert locate(-180, 90) == ("h00v00", 0, 0)
    assert locate(179.99999, -89.99999) == ("h35v17", 2399, 2399)
    assert locate(-74.0060, 40.7128) == ("h10v04", 2228, 1438)
    assert locate(-1e-30, 1e-30) == ("h17v08", 2399, 2399)
    assert locate(0, 0) == ("h18v09", 0, 0)
    assert locate(-170.000001, 79.999999) == ("h00v01", 0, 2399)
    assert locate(-170, 80) == ("h01v01", 0, 0)
    for lon, lat in [(180, 1), (1, -90), (1, 91), (-181, 1), (np.nan, 1)]:
        with pytest.raises(ValueError):
            locate(lon, lat)
    step = 15 / 3600
    centers = np.arange(0.5, 2400) * step
    grid = grid_metadata("h17v08", centers - 10, 10 - centers)
    assert grid["transform"] == [step, 0, -10, 0, -step, 10]
    grid_metadata("h18v08", centers, 10 - centers)
    grid_metadata("h35v08", centers + 170, 10 - centers)
    grid_metadata("h00v08", centers - 180, 10 - centers)
    for bad in (centers - step / 2, centers[::-1], centers[:-1]):
        with pytest.raises(ValueError, match="grid"):
            grid_metadata("h18v08", bad, 10 - centers)


@pytest.mark.parametrize(
    "product,other", [("VNP46A3", "2024-02-29"), ("VNP46A4", "2024-12-31")]
)
def test_plan_rejects_same_period_not_just_identical_labels(product, other):
    first = granule(product)
    with pytest.raises(ValueError, match="duplicate"):
        plan([first, granule(product, other)])
    assert plan([first, granule(product, other, "h18v08")])[product]["granules"] == 2
    assert plan([first, granule(product, "2025-01-01")])[product]["labels"] == 2


def test_temporal_evidence(tmp_path):
    source = granule("VNP46A3", "2012-01-01")
    with h5py.File(tmp_path / "interval.h5", "x") as hdf:
        hdf.attrs.update(
            {
                "PlatformShortName": np.bytes_("SUOMI-NPP"),
                "RangeBeginningDate": "2012-01-19",
                "RangeEndingDate": "2012-01-31",
                "EndTime": "2012-02-01 00:00:00",
                "ProductionTime": "2025-01-01 02:03:04.000",
                "AlgorithmVersion": "synthetic",
            }
        )
        assert temporal_metadata(hdf, source) == {
            "platform": "SUOMI-NPP",
            "range_start": "2012-01-19",
            "range_end": "2012-01-31",
            "produced_at": "2025-01-01T02:03:04Z",
            "algorithm": "synthetic",
        }
        for field, bad in [
            ("RangeEndingDate", "2012-02-01"),
            ("RangeEndingDate", "2012-01-18"),
            ("RangeBeginningDate", "2011-12-31"),
            ("PlatformShortName", "NOAA-20"),
            ("ProductionTime", "2025-01-01T02:03:05Z"),
        ]:
            previous = hdf.attrs[field]
            hdf.attrs[field] = bad
            with pytest.raises(ValueError, match="conflicting"):
                temporal_metadata(hdf, source)
            hdf.attrs[field] = previous
        with pytest.raises(ValueError, match="period"):
            temporal_metadata(hdf, granule("VNP46A2", "2012-01-19"))


# Dtype, fill, scale, offset, unit, independent of production dictionaries.
RADIANCE = ("f4", -999.9, 1, 0, "nWatts/(cm^2 sr)")
FLAG = ("u1", 255, 1, 0, "flag, no units")
CLOUD = ("u2", 65535, 1, 0, " flag, no units \n")
# Observed C2 metadata for VNP46A1.A2024183.h10v04.002.
ANGLE = ("i2", -32768, 0.01, 0, "degrees")
QF = ("u2", 65535, 1, 0, "class flags")
A1 = {
    "BrightnessTemperature_M12": ("u2", 65535, 0.0025, 203, "Kelvins"),
    "BrightnessTemperature_M13": ("u2", 65535, 0.0025, 203, "Kelvins"),
    "BrightnessTemperature_M15": ("u2", 65535, 0.0041, 111, "Kelvins"),
    "BrightnessTemperature_M16": ("u2", 65535, 0.0043, 103, "Kelvins"),
    "DNB_At_Sensor_Radiance": ("f4", -999.9, 1, 0, "nW/(cm2 sr)"),
    "Glint_Angle": ANGLE,
    "Granule": ("u1", 255, 1, 0, "none"),
    "Lunar_Azimuth": ANGLE,
    "Lunar_Zenith": ANGLE,
    "Moon_Illumination_Fraction": ("i2", -32768, 0.01, 0, "percentage"),
    "Moon_Phase_Angle": ANGLE,
    "QF_Cloud_Mask": QF,
    "QF_DNB": QF,
    **{f"QF_VIIRS_M{band}": QF for band in (10, 11, 12, 13, 15, 16)},
    "Radiance_M10": ("u2", 65535, 0.0013, -0.04, "W/(m2 micron sr)"),
    "Radiance_M11": ("u2", 65535, 0.00058, -0.02, "W/(m2 micron sr)"),
    "Sensor_Azimuth": ANGLE,
    "Sensor_Zenith": ANGLE,
    "Solar_Azimuth": ANGLE,
    "Solar_Zenith": ANGLE,
    "UTC_Time": ("f4", -999.9, 1, 0, "decimal hours"),
}
A2 = {
    "DNB_BRDF-Corrected_NTL": RADIANCE,
    "Gap_Filled_DNB_BRDF-Corrected_NTL": RADIANCE,
    "Mandatory_Quality_Flag": FLAG,
    "Latest_High_Quality_Retrieval": ("u1", 255, 1, 0, "Number of Days"),
    "DNB_Lunar_Irradiance": ("u2", 65535, 0.1, 0, "nWatts/cm^2 \n"),
    "Snow_Flag": FLAG,
    "QF_Cloud_Mask": CLOUD,
}
COMPOSITE = {
    "Land_Water_Mask": ("u1", 255, 1, 0, "land water mask, no units"),
    "DNB_Platform": ("u1", 255, 1, 0, "platform, no units"),
}
for prefix in (
    "AllAngle_Composite_Snow_Free",
    "AllAngle_Composite_Snow_Covered",
    "NearNadir_Composite_Snow_Free",
    "NearNadir_Composite_Snow_Covered",
    "OffNadir_Composite_Snow_Free",
    "OffNadir_Composite_Snow_Covered",
):
    COMPOSITE[prefix] = COMPOSITE[prefix + "_Std"] = RADIANCE
    COMPOSITE[prefix + "_Num"] = ("u2", 65535, 1, 0, "number of observations")
    COMPOSITE[prefix + "_Quality"] = FLAG


@pytest.mark.parametrize(
    "product,label,last,specs,field,attr,invalid",
    [
        (
            "VNP46A1",
            "2024-02-29",
            "2024-02-29",
            A1,
            "Sensor_Zenith",
            "scale_factor",
            1.0,
        ),
        (
            "VNP46A2",
            "2024-02-29",
            "2024-02-29",
            A2,
            "DNB_BRDF-Corrected_NTL",
            "units",
            "W/(cm2 sr)",
        ),
        (
            "VNP46A3",
            "2024-02-01",
            "2024-02-29",
            COMPOSITE,
            "OffNadir_Composite_Snow_Free_Num",
            "_FillValue",
            0,
        ),
        (
            "VNP46A4",
            "2024-01-01",
            "2024-12-31",
            COMPOSITE,
            "NearNadir_Composite_Snow_Covered_Quality",
            "offset",
            1,
        ),
    ],
)
def test_native_contract(tmp_path, product, label, last, specs, field, attr, invalid):
    source = granule(product, label)
    with h5py.File(tmp_path / source.name, "x") as hdf:
        hdf.attrs.update(
            {
                "PlatformShortName": "SUOMI-NPP",
                "ShortName": product,
                "LocalGranuleID": source.name,
                "RangeBeginningDate": label,
                "RangeEndingDate": last,
                "VersionID": "002",
                "HorizontalTileNumber": "17",
                "VerticalTileNumber": "08",
            }
        )
        group = hdf.create_group("HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields")
        axis = np.arange(1, 4800, 2) / 480
        group["lat"] = 10 - axis
        group["lon"] = axis - 10
        offset_key = "add_offset" if product == "VNP46A1" else "offset"
        for name, (dtype, fill, scale, offset, units) in specs.items():
            layer = group.create_dataset(name, shape=(2400, 2400), dtype=dtype)
            layer.attrs.update(
                {
                    "_FillValue": np.array([fill], dtype=dtype),
                    "scale_factor": np.float32(scale),
                    "units": units,
                    offset_key: np.float32(offset),
                }
            )
        assert temporal_metadata(hdf, source)["range_end"] == last
        x, y, grid = read_grid(hdf, source)
        assert (x[0], y[-1]) == pytest.approx(
            (-9.997916666666667, 0.0020833333333333333)
        )
        assert grid["tile_id"] == "h17v08"
        result = schema(group, product)
        assert set(result) == set(specs)
        for name, (dtype, fill, scale, offset, units) in specs.items():
            assert result[name]["dtype"] == np.dtype(dtype).name
            assert result[name]["source_fill_value"] == pytest.approx(fill)
            assert result[name]["source_units"] == units.strip()
            assert result[name]["source_scale_factor"] == pytest.approx(scale)
            assert result[name]["source_offset"] == pytest.approx(offset)
        group[field].attrs[attr] = invalid
        with pytest.raises(ValueError, match=field):
            schema(group, product)


def test_quality_uses_retrieval_and_preserves_zero():
    observed = np.array([0, np.nan, np.inf, -999.9, 7000, 3, 4, 5, 6, 7, 8], dtype="f4")
    qa = np.array([0, 0, 0, 0, 0, 1, 2, 3, 4, 5, 255], dtype="u1")
    assert np.flatnonzero(high_quality(observed, qa)).tolist() == [0, 4]


def test_upper_left_requires_confirmed_tile_bounds(tmp_path):
    source = granule("VNP46A1")
    with h5py.File(tmp_path / source.name, "x") as f:
        f.attrs.update(
            ShortName=source.product, VersionID="002", LocalGranuleID=source.name
        )
        group = f.create_group("HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields")
        group["lon"] = -10 + np.arange(2400) / 240
        group["lat"] = 10 - np.arange(2400) / 240
        with pytest.raises(ValueError, match="WestBoundingCoord"):
            read_grid(f, source)
        f.attrs.update(
            WestBoundingCoord=-10,
            EastBoundingCoord=0,
            NorthBoundingCoord=10,
            SouthBoundingCoord=-1,
        )
        with pytest.raises(ValueError, match="SouthBoundingCoord"):
            read_grid(f, source)
        f.attrs["SouthBoundingCoord"] = 0
        assert read_grid(f, source)[2]["source_registration"] == "upper_left"


@pytest.mark.parametrize(
    "field,attr,wrong",
    [
        ("Radiance_M11", "scale_factor", 0.0013),
        ("BrightnessTemperature_M16", "offset", 111),
        ("Radiance_M10", "add_offset", 0),
        ("DNB_At_Sensor_Radiance", "units", "class flags"),
    ],
)
def test_a1_encoding_conflicts_and_extra_layer(tmp_path, field, attr, wrong):
    with h5py.File(tmp_path / "a1.h5", "x") as group:
        for key, (dtype, fill, scale, offset, unit) in A1.items():
            layer = group.create_dataset(key, shape=(2400, 2400), dtype=dtype)
            layer.attrs.update(_FillValue=fill, units=unit)
            if not key.startswith("QF_") and key != "DNB_At_Sensor_Radiance":
                layer.attrs.update(scale_factor=scale, offset=offset)
        assert len(schema(group, "VNP46A1")) == 26
        extra = group.create_dataset("Synthetic_Extra", shape=(2400, 2400), dtype="i2")
        extra.attrs.update(_FillValue=-1, scale_factor=0.2, offset=-5, units="test")
        assert schema(group, "VNP46A1")["Synthetic_Extra"] == {
            "dtype": "int16",
            "source_fill_value": -1,
            "source_scale_factor": 0.2,
            "source_offset": -5,
            "source_units": "test",
        }
        group[field].attrs[attr] = wrong
        with pytest.raises(ValueError, match=field):
            schema(group, "VNP46A1")
