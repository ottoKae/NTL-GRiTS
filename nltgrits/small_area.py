"""Extract one native window from an indexed set of four Black Marble products."""

from calendar import monthrange
from datetime import date
from pathlib import Path

import numpy as np

from .blackmarble import _SPECS, GAP, QA, RAD, STEP, _unit_key, high_quality, locate
from .catalog import query_index
from .cube import open_tile, point, query_signature
from .inventory import period_start
from .spatial import _axis, read_window

_COMPOSITE = "AllAngle_Composite_Snow_Free"
_COMPOSITE_FIELDS = dict(
    raw=_COMPOSITE,
    num=_COMPOSITE + "_Num",
    quality=_COMPOSITE + "_Quality",
    std=_COMPOSITE + "_Std",
)
_FIELDS = {
    "VNP46A1": dict(
        raw="DNB_At_Sensor_Radiance",
        utc_time="UTC_Time",
        qf_dnb="QF_DNB",
        cloud_mask="QF_Cloud_Mask",
    ),
    "VNP46A2": dict(raw=RAD, gap_filled=GAP, quality=QA),
    "VNP46A3": _COMPOSITE_FIELDS,
    "VNP46A4": _COMPOSITE_FIELDS,
}
_A2_KEYS = {"raw": "ntl", "gap_filled": "ntl_gap_filled", "quality": "mandatory_qa"}
_SOURCE = ("date", "tile_id", "item_id", "source_sha256")


def classify(rad, gap, qa):
    """Classify fill-masked A2 arrays as high quality, other, gap only or missing."""
    if rad.shape != gap.shape or rad.shape != qa.shape:
        raise ValueError("A2 layers must have the same shape")
    classes = np.full(rad.shape, 3, dtype="u1")
    classes[np.isfinite(gap) & (gap >= 0)] = 2
    classes[np.isfinite(rad) & (rad >= 0)] = 1
    classes[high_quality(rad, qa)] = 0
    return classes


def _select(index, tile, product, first, last):
    rows = query_index(index, product, tiles=[tile], start=first, end=last)
    rows = rows.sort_by("date").to_pylist()
    if not rows or rows[0]["date"] != first:
        raise ValueError(f"missing {product} {tile} for {first}")
    periods = set()
    for row in rows:
        day = row["date"]
        key = period_start(product, day)
        if key in periods:
            raise ValueError(f"duplicate {product} source for {tile} {key}")
        periods.add(key)
        end = last if product in ("VNP46A3", "VNP46A4") else day
        if row["period"] != key or (row["range_start"], row["range_end"]) != (
            str(day),
            str(end),
        ):
            raise ValueError(f"incomplete {product} coverage for {tile} {day} to {end}")
        row.update(date=str(day), period=str(key))
    return rows


def _window(batches, rows, bounds, variable, x, y, verify, signature):
    product = rows[0]["product"]
    ds = read_window(batches, variable=variable, **bounds, verify=verify)
    if (
        ds.attrs["processing_signature"] != signature
        or any(ds.attrs[k] != rows[0][k] for k in ("product", "platform", "collection"))
        or ds.tile.values.tolist() != [rows[0]["tile_id"]]
        or not np.array_equal(ds.x.values, x)
        or not np.array_equal(ds.y.values, y)
        or ds.time.values.astype("datetime64[D]").astype(str).tolist()
        != [r["date"] for r in rows]
        or any(
            ds[k].values[:, 0].tolist() != [r[k] for r in rows]
            for k in ("item_id", "source_sha256")
        )
    ):
        raise ValueError(
            f"{product} {variable}: window coordinates, time or source mismatch"
        )
    layer = ds[variable]
    dtype, fill, scale, offset, units = _SPECS[product][variable]
    attrs = layer.attrs
    if (
        layer.dtype != np.dtype(dtype)
        or attrs["source_fill_value"] != np.dtype(dtype).type(fill)
        or attrs["source_scale_factor"] != scale
        or attrs["source_offset"] != offset
        or _unit_key(attrs["source_units"]) != _unit_key(units)
    ):
        raise ValueError(f"{product} {variable}: unexpected encoding or units")
    return layer.values, ds.valid.values, attrs["source_units"]


def _a2_points(batches, point_xy, rows, first, last, position):
    points = point(batches, *point_xy, start=first, end=last)
    for sample, source in zip(points, rows, strict=True):
        if any(sample[k] != source[k] for k in _SOURCE):
            raise ValueError("A2 point and window sources disagree")
        if (sample["row"], sample["col"]) != position:
            raise ValueError("A2 point and window positions disagree")
    return points


def _regions(daily, classes, rows, units):
    regions = []
    for data, mask, row in zip(daily, classes, rows, strict=True):
        hq, other, gap_only, missing = np.bincount(mask.ravel(), minlength=4).tolist()
        regions.append(
            dict(
                date=row["date"],
                pixels=data.size,
                retrieved=hq + other,
                hq=hq,
                other=other,
                gap_only=gap_only,
                missing=missing,
                hq_fraction=hq / data.size,
                hq_median=float(np.median(data[mask == 0])) if hq else None,
                item_id=row["item_id"],
                source_sha256=row["source_sha256"],
                tile_id=row["tile_id"],
                units=units,
            )
        )
    return regions


def window_geometry(point_xy, bbox):
    """Resolve one point and a center-selected native window within one tile."""
    lon, lat = point_xy
    west, south, east, north = bbox
    tile, row, col = locate(lon, lat)
    left, top = int(tile[1:3]) * 10 - 180, 90 - int(tile[4:]) * 10
    if not (left <= west < east <= left + 10 and top - 10 <= south < north <= top):
        raise ValueError(f"bbox must fit in a single tile containing the point: {tile}")
    if not (west <= lon < east and south < lat <= north):
        raise ValueError("point outside requested bbox")
    x, cols = _axis(180, west, east)
    neg_y, rows = _axis(90, -north, -south)
    y = -neg_y
    r0, c0 = int(rows[0][1].start), int(cols[0][1].start)
    r1, c1 = r0 + len(y), c0 + len(x)
    i, j = row - r0, col - c0
    if not (0 <= i < len(y) and 0 <= j < len(x)):
        raise ValueError("point pixel center outside selected window")
    meta = dict(
        tile_id=tile,
        point=dict(
            lon=lon,
            lat=lat,
            lon_center=float(x[j]),
            lat_center=float(y[i]),
            row=row,
            col=col,
            window_row=i,
            window_col=j,
        ),
        bbox=list(bbox),
        row_slice=[r0, r1],
        col_slice=[c0, c1],
    )
    extent = (left + c0 * STEP, left + c1 * STEP, top - r1 * STEP, top - r0 * STEP)
    return meta, x, y, extent


def extract(index, point_xy, bbox, start, end, month, year):
    """Read one tile, retaining sparse A2 dates and each product's own time span."""
    index = Path(index).resolve()
    meta, x, y, extent = window_geometry(point_xy, bbox)
    west, south, east, north = bbox
    tile, pos = meta["tile_id"], meta["point"]
    i, j = pos["window_row"], pos["window_col"]
    if month.day != 1:
        raise ValueError("expected first day of selected month")
    periods = {
        "VNP46A1": (start, start),
        "VNP46A2": (start, end),
        "VNP46A3": (month, month.replace(day=monthrange(month.year, month.month)[1])),
        "VNP46A4": (date(year, 1, 1), date(year, 12, 31)),
    }
    selected = {p: _select(index, tile, p, *span) for p, span in periods.items()}
    sources = [r for group in selected.values() for r in group]
    if len({r["grid_id"] for r in sources}) != 1:
        raise ValueError(f"incompatible source grids for {tile}")
    # Keep the four overview frames and A2 layers within a small-window budget.
    if len(x) * len(y) * (16 + 16 * len(selected["VNP46A2"])) > 512 * 1024**2:
        raise ValueError("window too large; reduce bbox or date range")

    products = []
    overview = np.empty((4, len(y), len(x)), dtype="f4")
    fields = dict.fromkeys(
        [k for group in _FIELDS.values() for k in group]
        + ["latest_hq_days", "snow_flag"]
    )
    for n, (product, rows) in enumerate(selected.items()):
        first, last = periods[product]
        bounds = dict(
            west=west, south=south, east=east, north=north, start=first, end=last
        )
        # query_index has already checked the selected paths and catalog digests.
        batches = list(dict.fromkeys(index.parent / r["batch_path"] for r in rows))
        signature = rows[0]["processing_signature"]
        if product == "VNP46A1":
            # Check the indexed label history before comparing normalized windows.
            with open_tile(batches[0], tile) as native:
                if native.attrs["processing_signature"] != signature:
                    raise ValueError("A1 source signature differs from the index")
                signature = query_signature(native)
        record = {
            k: rows[0][k] for k in ("product", "range_start", "range_end", *_SOURCE)
        }
        record.update(fields)
        if product == "VNP46A2":
            points = _a2_points(
                batches, point_xy, rows, start, end, (pos["row"], pos["col"])
            )
            pos.update({k: points[0][k] for k in ("lon_center", "lat_center")})
            for key in ("latest_hq_days", "snow_flag", "cloud_mask"):
                record[key] = points[0][key]
            layers = {}
        for field, variable in _FIELDS[product].items():
            raw, valid, units = _window(
                batches, rows, bounds, variable, x, y, field == "raw", signature
            )
            values = [
                v.item() if ok else None
                for v, ok in zip(raw[:, i, j], valid[:, i, j], strict=True)
            ]
            record[field] = values[0]
            if field == "raw":
                record.update(variable=variable, units=units)
                if product != "VNP46A2":
                    overview[n] = np.where(valid[0], raw[0], np.nan)
            if product == "VNP46A2":
                if values != [p[_A2_KEYS[field]] for p in points]:
                    raise ValueError(f"A2 point and window differ for {variable}")
                # read_window owns these in-memory buffers. Reuse the radiance
                # arrays, promoting the integer QA only after masking raw fills.
                values = raw.astype("f4", copy=False)
                values[~valid] = np.nan
                layers[field] = values
                del raw, valid, values
        if product == "VNP46A2":
            daily = layers["raw"]
            classes = classify(daily, layers["gap_filled"], layers["quality"])
            daily[classes >= 2] = np.nan
            overview[n] = daily[0]
            regions = _regions(daily, classes, rows, record["units"])
            del layers
        products.append(record)
    meta.update(
        start=str(start),
        end=str(end),
        month=month.strftime("%Y-%m"),
        year=year,
        sources=sources,
    )
    return dict(
        points=points,
        regions=regions,
        products=products,
        overview=overview,
        daily=daily,
        classes=classes,
        meta=meta,
        extent=extent,
    )
