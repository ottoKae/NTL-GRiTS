# NTL-GRiTS from download to cross-batch queries

[Project home](../README.md) · [简体中文](usage.zh-CN.md)

[Access](#download-from-nasa) · [Build](#build-from-local-files) · [Query](#query-a-time-series) · [Recovery](#storage-and-recovery) · [Maps](#check-all-four-maps) · [Examples](#new-york-examples-and-guides)

Follow the [quick start](../README.md#quick-start) first. Run PowerShell from the repository root with `$py` set to the environment’s Python executable. The live example uses July 1–3, 2024 on tile `h10v04`.

## Download from NASA

Start with a three-day A2 inventory for New York. `discover` reads public directory listings into a new directory. `plan` and the first `fetch` run locally. No imagery is transferred during these checks.

```powershell
$window = @("--product","VNP46A2","--start","2024-07-01","--end","2024-07-03","--tile","h10v04")
$discovery = "outputs/discovery/a2-july"
$inventory = "$discovery/inventory.csv"
$raw = "data/blackmarble"
$budget = 104857600

& $py -m nltgrits discover @window --output $discovery
& $py -m nltgrits plan $inventory @window
& $py -m nltgrits fetch $inventory @window --raw-root $raw --max-bytes $budget
```

Check `granules`, `pending_bytes`, `free_bytes` and `endpoint`. The example allows 100 MiB of file response data per run, including retries. Budget separately for Zarr output and network overhead. Partial files count at full size during preflight. If discovery fails, inspect `failures.csv` and retry in a new directory. An `inventory.csv.part` is for diagnosis only.

To transfer files, register for [Earthdata Login](https://urs.earthdata.nasa.gov/) and follow the [local credential setup](../DATA_ACCESS.md). Keep credentials out of commands, chat, logs and Git.

- **LAADS** uses `EARTHDATA_TOKEN` when set. Without a token, a login redirect can use your local `.netrc`.
- **Earthdata Cloud** uses `.netrc` and ignores the token. Add `--earthdata-cloud` to **both** the preflight and transfer commands. On Windows, `_netrc` is a fallback.

Each user who downloads missing files needs their own Earthdata credentials on the machine running the CLI. Local processing, directory discovery and budget checks do not require an account. Check the selected endpoint before a large transfer.

```powershell
& $py -m nltgrits auth check
& $py -m nltgrits auth check --earthdata-cloud
```

Run the line for your endpoint. A successful offline check reports `online=not_tested`. Add `--online` to request the first eight bytes of a fixed A2 sample and check its HDF5 signature. This tests access to that file only. No file is saved.

Once the scope and budget look right, start the transfer explicitly.

```powershell
& $py -m nltgrits fetch $inventory @window --raw-root $raw --max-bytes $budget --execute
```

Repeat the same command after an interruption. The downloader reuses verified files and resumes partial transfers when the server supports ranges and the source validator matches. See [download and recovery](download.md) and [credential safety](../SECURITY.md).

## Build from local files

Continue with `$inventory` and `$raw` above. If you already have HDF5 files, set `$inventory` to your CSV and `$raw` to the directory containing `VNP46A2/`. The CSV header is `relative_path,size_bytes,url` and the path pattern is `product/year/DDD/filename.h5`. Check older inventories against their original failure logs.

```powershell
$window = @("--product","VNP46A2","--start","2024-07-01","--end","2024-07-03","--tile","h10v04")
$batch = "outputs/a2-july-pilot"
& $py -m nltgrits plan $inventory @window
& $py -m nltgrits build $inventory @window --raw-root $raw --output $batch
& $py -m nltgrits verify $batch --raw-root $raw
& $py -m nltgrits inspect $batch --tile h10v04 --verify
& $py -m nltgrits point $batch --lon -74.0060 --lat 40.7128 --verify
```

When a previous download receipt exists under the raw root, `build` checks the HDF5 hash against it before writing or reusing a tile. Local files without a receipt remain supported.

A batch covers **one product within one calendar year**. Both dates are inclusive and refer to file labels. A3 usually uses the first of the month and A4 the first of the year. Check `range_start` and `range_end` for actual coverage. Repeat `--tile` for specific tiles or use `--all-tiles` for all listed tiles in scope.

- `verify` compares the stored values, coordinates, dates, encodings and quality counts against the HDF5 files. `inspect --verify` checks tile integrity and reports the metadata as JSON.
- `point` returns CSV with pixel coordinates, source file and SHA-256. Its A2 report separates retrievals, filled values and flags. Use `--variable` to request one raw field from any product.
- With a complete discovery directory, run `& $py -m nltgrits audit $discovery --raw-root $raw --batch $batch` to distinguish directory gaps, downloads, committed data and pixel quality.

## Query a time series

Did the sample pixel get brighter on 3 July? The [New York observations](small_area.md) show why it helps to read both A2 layers. Radiance is in nW·cm⁻²·sr⁻¹.

| July 2024 | Retrieved | Gap-filled |
| --- | ---: | ---: |
| 1 | 160.392 | 160.392 |
| 2 | 174.722 | 174.722 |
| 3 | Missing | 185.145 |

The mandatory quality code was 0 on July 1 and 2. July 3 has no daily retrieval and retains the source fill code for quality.

**Only two days have high-quality retrievals.** The filled value on 3 July cannot establish a brightness increase that day. The surrounding window still had 2,833 high-quality pixels out of 9,216.

Check the observation batch from the preceding step. QA code `255` denotes fill. Use the [README script](../README.md#script-example) for high-quality retrievals only.

```python
from nltgrits.blackmarble import GAP, QA, RAD
from nltgrits.metadata import open_decoded_tile

with open_decoded_tile("outputs/a2-july-pilot", "h10v04", verify=True) as ds:
    point = ds[[RAD, GAP, QA]].isel(y=2228, x=1438).load()
    print(point.to_dataframe()[[RAD, GAP, QA]])
```

[`open_decoded_tile`](metadata.md) masks fill values before converting physical quantities and keeps quality codes and bit fields as integers. For raw encodings use `nltgrits.cube.open_tile` and inspect `source_fill_value`, `source_scale_factor`, `source_offset` and `source_units`. For a bounding box, see [windows across tiles and the antimeridian](spatial.md).

### Search multiple batches

```powershell
$index = "outputs/release-01"
& $py -m nltgrits index $batch --output $index --verify
& $py -m nltgrits search $index --product VNP46A2 --tile h10v04 --start 2024-07-02
& $py -m nltgrits point --index $index --product VNP46A2 --lon -74.0060 --lat 40.7128
```

Pass additional batch directories to `index` before `--output`. Keep the batches under the index directory’s parent and preserve their relative paths. `search` lists all candidates. Resolve overlapping sources for the same tile and period before querying a series.

## Storage and recovery

```text
outputs/
├── a2-july-pilot/
│   ├── inventory.csv        Selected HDF5 files, sizes and URLs
│   ├── selection.json       Frozen selection and digest
│   ├── catalog.parquet      One row per source, written when all tiles finish
│   └── h10v04/
│       ├── cube.zarr/       Native variables and coordinates
│       ├── catalog.parquet  Time positions, source paths and hashes
│       └── checksums.json   Tile file checksums
└── release-01/
    ├── index.parquet        Cross-batch lookup
    └── release.json         Index and batch digests
```

Keep the original files and inventory. Use one writer per batch. Rerun an interrupted build with the same selection to recheck completed tiles and rebuild unfinished ones. For new dates or reprocessed data, create a new batch and a new index. A completed batch covers the selected inventory. Report source availability and high-quality pixel days separately.

<details>
<summary>Native grid, coordinates and time bounds</summary>

| Property | Convention |
|---|---|
| Grid | EPSG:4326, north up. 36 × 18 possible tile positions, with availability varying by date and product. |
| Tile | 10° × 10°, 2,400 × 2,400 pixels at 15″ (1/240°). East–west pixel width varies with latitude. |
| Coordinates | Zero-based rows run south, columns east. Include north and west edges. Longitude is in [−180°, 180°) and latitude in (−90°, 90°]. |
| Registration | `source_lon` and `source_lat` preserve the source axes. `x` and `y` are pixel centers. No reprojection or resampling. |
| Time | Source label dates in ascending order. Absent files leave gaps. Missing pixels retain the source fill value. UTC bounds include the start and exclude the end. |
| Zarr v3 | Per variable `(time, y, x)`, chunks of `(1, 600, 600)` and one spatial shard per frame. |

```text
h, col = divmod(floor((lon + 180) × 240), 2400)
v, row = divmod(floor((90 − lat) × 240), 2400)
x = −180 + 10h + (col + 0.5) / 240
y =   90 − 10v − (row + 0.5) / 240
```

The sample falls in `h10v04` at row 2228, column 1438. Its center is approximately (−74.006250°, 40.714583°). See the [grid implementation](../nltgrits/blackmarble.py) and [storage contract](data_contract.md).

</details>

## Check all four maps

See the [four-product comparison](../assets/new-york-black-marble.png).

Use an index containing one source per product and label for this tile. Change the index path below to your [multi-batch index](#search-multiple-batches). The three-day A2 example alone covers only the second panel. Row 44 and column 46 are relative to the cropped window.

```python
from datetime import date
from pathlib import Path

import numpy as np

from nltgrits.catalog import query_index
from nltgrits.spatial import read_window

index = Path("outputs/release-02")
layers = [
    ("VNP46A1", "DNB_At_Sensor_Radiance", "2024-07-01"),
    ("VNP46A2", "DNB_BRDF-Corrected_NTL", "2024-07-01"),
    ("VNP46A3", "AllAngle_Composite_Snow_Free", "2024-07-01"),
    ("VNP46A4", "AllAngle_Composite_Snow_Free", "2024-01-01"),
]
maps = {}
for product, variable, label in layers:
    day = date.fromisoformat(label)
    rows = query_index(index, product, tiles=["h10v04"], start=day, end=day)
    (source,) = rows.to_pylist()
    ds = read_window(
        [index.parent / source["batch_path"]], variable=variable,
        west=-74.2, south=40.5, east=-73.8, north=40.9,
        start=day, end=day, verify=True,
    )
    assert ds.source_sha256.item() == source["source_sha256"]
    image = ds[variable].where(ds.valid).isel(time=0).values
    if product == "VNP46A2":
        image = np.where(image >= 0, image, np.nan)
    maps[product] = image
    print(product, image.shape, f"{image[44, 46]:.3f}")
print(f"P99 = {np.nanpercentile(np.stack(list(maps.values())), 99):.2f}")
```

## New York examples and guides

The examples run on separately prepared data. The cropped analysis windows have their own formats. Install `.[plot]` for figures or `.[analysis,notebooks]` for the extended analyses and [five notebooks](../notebooks/). The detailed guides are in Chinese.

| Task | Start here |
|---|---|
| Check one pixel against its neighborhood | [Four products over New York](small_area.md) · [A2 daily series and offline viewer](annual.md) |
| Compare boroughs and years | [Five boroughs](nyc.md) · [Monthly and annual composites, 2020–2024](multiyear.md) · [Events](events.md) · [Trends](trends.md) |
| Check completeness and integrity | [Coverage audit](coverage.md) · [HDF5 verification](verification.md) · [Recovery](operations.md) |
| Review previous tests | [12 real files across 7 batches](plans/202612250010_real_pilot.md) · [Interrupted transfers and overlapping indexes](plans/202612250021_recovery.md) |

**Reproduce the analysis.** [Join the download inventory to NASA CMR records](cmr.md) to obtain source aliases and archive checksums for the annual and multiyear examples. The [four-product example](small_area.md) reads A1 quality labels from both earlier and current batches. The four map windows were checked against the original HDF5 files.

<details>
<summary>Run offline checks in a fresh test directory</summary>

```powershell
uv pip install --python $py -e ".[dev,download,analysis]"
$run = Join-Path ".test-tmp" ([guid]::NewGuid().ToString("N").Substring(0,8))
New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
& $py -m pytest tests -p no:cacheprovider --basetemp "$run/tests" -q
& $py -m ruff check nltgrits tests examples notebooks --no-cache
& $py -m ruff format --check nltgrits tests examples notebooks --no-cache
```

</details>
