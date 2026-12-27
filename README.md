<p align="center"><img src="assets/logo.svg" width="224" height="189" alt="NTL-GRiTS · City lights beneath a crescent moon and the GRiTS orbit"></p>
<p align="center">
  <strong>Build a local spatiotemporal data cube for global nighttime lights.</strong><br>
  <em>Build once. Explore the data your way.</em>
</p>
<p align="center"><strong>English</strong> | <a href="README.zh-CN.md">简体中文</a></p>
<p align="center">
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.12+"></a>
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-0.1.0-FE7402" alt="0.1.0"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-27864B" alt="MIT"></a>
</p>
<p align="center">
  <a href="DATA_ACCESS.md"><img src="https://img.shields.io/badge/NASA-Black%20Marble%20002-042566" alt="NASA Black Marble Collection 002"></a>
  <a href="docs/spatial.md"><img src="https://img.shields.io/badge/VIIRS-15%E2%80%B3-246AA4" alt="VIIRS 15″"></a>
  <a href="docs/data_contract.md"><img src="https://img.shields.io/badge/Zarr-v3-117971" alt="Zarr v3"></a>
  <a href="docs/coverage.md"><img src="https://img.shields.io/badge/Parquet-6B51A3" alt="Parquet index"></a>
</p>
<p align="center"><a href="#new-york-city-at-night">New York</a> · <a href="#choose-a-product">Products</a> · <a href="#quick-start">Quick start</a> · <a href="#download-from-nasa">Download</a> · <a href="#build-from-local-files">Build</a> · <a href="#query-a-time-series">Query</a></p>

---

🌃 **[NTL-GRiTS](https://github.com/ottoKae/NTL-GRiTS)** brings NASA Black Marble nighttime lights to the [GRiTS Data Cubes](https://github.com/ottoKae#-grits-data-cubes) series.<br>
VNP46A1–A4 provide daily at-sensor radiance, corrected daily radiance, monthly composites and annual composites.

Use [Earthdata Login](DATA_ACCESS.md) for batch downloads, then filter by quality and extract time series locally. [Resume a download](docs/download.md) if the file validator matches and the server supports range requests.

🌍 Keep the native 15-arcsecond VIIRS grid without reprojection or resampling.<br>
📦 Store rasters in Zarr. Add data in batches and rebuild the Parquet index to query them together.<br>
📊 Query daily, monthly and annual values with quality flags and sources. Read A2 retrievals and gap fills separately.<br>
🤖 Give an [AI agent with terminal access](#using-a-coding-agent) plain-language instructions to check download sizes, build cubes or run queries.

Start with the [English](#quick-start) or [Chinese](README.zh-CN.md#快速开始) guide. Feedback and examples from other cities are welcome.

## New York City at night

In **February 2021**, the median radiance across New York City reached **86.6 nW·cm⁻²·sr⁻¹**. All five boroughs peaked that same month in the 2020–2024 record.

<p align="center">
  <a href="assets/nyc-monthly-2020-2024.gif">
    <picture>
      <source media="(max-width: 600px)" srcset="assets/nyc-2020-2024-mobile.png">
      <img src="assets/nyc-2020-2024.png" alt="New York City at night, 2020–2024. The map shows median radiance at each pixel. The citywide curve and five borough rows highlight the shared February 2021 peak.">
    </picture>
  </a>
</p>

<p align="center">
  <strong><a href="assets/nyc-monthly-2020-2024.gif">Play all 60 months</a></strong> · <a href="assets/nyc-2020-2024.png">Full size</a> · <a href="docs/multiyear.md">Methods</a>
</p>

The map shows each pixel’s median over its valid months. The curve and borough strips use the same **4,356 pixels** in every month. Each column marks one month. Brighter colors mean higher radiance. Gray on the animated map marks missing or rejected observations.

<details>
<summary>Map coverage, quality filters and color scale</summary>

The [NYC Department of City Planning’s 24D boundaries](docs/nyc.md) contain 4,795 native pixel centers in tile `h10v04`. Across the five years, each pixel has 27–60 valid months. The monthly maps show all valid pixels for that month. The [time series](docs/trends.md) use only pixels valid in all 60 months, grouped by borough or pooled across the city.

The source is NASA Black Marble VNP46A3 Collection 002, `AllAngle_Composite_Snow_Free`. We keep finite, nonnegative radiance with quality code 0 and an observation count of 1–65,534. The maps and borough strips share a linear scale in nW·cm⁻²·sr⁻¹. Values at or above 160 share the brightest color. All medians use the original values.

[Daily records for 2024](docs/annual.md) · [More NYC examples](#new-york-examples-and-guides)

</details>

## Choose a product

Choose **A1** for viewing conditions, **A2** for a specific night, **A3** for a month or **A4** for a year. The table compares the same VIIRS pixel at 74.0060° W, 40.7128° N. Radiance is in nW·cm⁻²·sr⁻¹.

| Product | Period | Radiance | What to check |
|---|---|---:|---|
| [VNP46A1](https://doi.org/10.5067/VIIRS/VNP46A1.002) | 1 Jul 2024 | 152.804 | At-sensor radiance, UTC time and viewing geometry |
| [VNP46A2](https://doi.org/10.5067/VIIRS/VNP46A2.002) | 1 Jul 2024 | 160.392 | Daily corrected radiance and retrieval quality |
| [VNP46A3](https://doi.org/10.5067/VIIRS/VNP46A3.002) | Jul 2024 | 181.660 | Monthly composites by viewing angle and snow class |
| [VNP46A4](https://doi.org/10.5067/VIIRS/VNP46A4.002) | 2024 | 167.871 | Annual composites for the same classes |

<details>
<summary>Compare the four maps, the marked pixel and the source layers</summary>

[![Four views of New York on the same 15-arcsecond grid. A1 and A2 show 1 July 2024. A3 covers July and A4 covers the year. Gray marks missing data.](assets/new-york-black-marble.png)](docs/small_area.md)

**One New York pixel, four measurements.** The ring marks the pixel containing 74.0060° W, 40.7128° N. The panels share a linear radiance scale in nW·cm⁻²·sr⁻¹. Gray means missing. The upper limit of 196.85 is the pooled 99th percentile and applies only to the display.

All four panels use the same north-up 96 × 96 window in `h10v04`, from 74.2° W to 73.8° W and 40.5° N to 40.9° N. The source is [NASA Black Marble Collection 2](https://ladsweb.modaps.eosdis.nasa.gov/api/v2/content/archives/Document%20Archive/Science%20Data%20Product%20Documentation/Black-Marble_v2.0_UG_2024.pdf), LAADS archive set `5200`, file collection `002`. Build each product separately.

- A1 shows `DNB_At_Sensor_Radiance`. Use `UTC_Time` for the pixel observation time.
- A2 shows `DNB_BRDF-Corrected_NTL`, including retrievals of varying quality. The official gap-filled layer `Gap_Filled_DNB_BRDF-Corrected_NTL` is stored separately.
- A3 and A4 show `AllAngle_Composite_Snow_Free`. Each combines three view-angle groups (all, near nadir, off nadir) with two snow classes. Each group has radiance, observation count (`_Num`), quality (`_Quality`) and standard deviation (`_Std`). The all-angle observations overlap the other groups. Keep custom A2 averages separate from the official composites.

</details>

<details>
<summary>Reproduce the four readings and the color scale from a local index</summary>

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

</details>

## Quick start

**NTL-GRiTS** can discover files, resume downloads, verify Zarr tiles against HDF5 originals and query multiple batches through a Parquet index. The Python package and command are both spelled **`nltgrits`**.

Run these commands from the repository root. The [offline example](examples/offline.py) creates three synthetic A2 files, builds one full-size tile and verifies the point series against the source. After installation it needs no network or NASA account. Use a **new directory** for each run.

**PowerShell with uv**

```powershell
uv venv --python 3.12 .venv
$py = ".\.venv\Scripts\python.exe"
uv pip install --python $py -e ".[download]"
& $py -m nltgrits --version
& $py -c "from nltgrits.blackmarble import locate; print(locate(-74.0060, 40.7128))"
& $py examples/offline.py .test-tmp/a2-demo
```

<details>
<summary>Linux or macOS with Python and pip</summary>

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[download]"
python -m nltgrits --version
python examples/offline.py .test-tmp/a2-demo
```

The remaining shell examples use PowerShell. In an activated environment, `python -m nltgrits` and `nltgrits` run the same CLI. For local work alone, install with `python -m pip install -e .`.

</details>

The lookup returns `('h10v04', 2228, 1438)`. Look for `Synthetic A2 window and provenance verified.` in the output. Of the three synthetic days, the first has a valid zero, the second has only a filled value and the third has a lower-quality retrieval. **One day passes the quality filter.** [Read this example in Python](#query-a-time-series).

### Using a coding agent

With the package installed, you can give a terminal-enabled agent this request from the repository root.

> Find the VNP46A2 files for tile `h10v04` from 1 to 3 July 2024. Save the inventory in a new directory. Check existing files under `data/blackmarble` and run a 100 MiB preflight. Report the file count, pending bytes and free space. Stop before downloading any imagery.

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

To transfer files, register for [Earthdata Login](https://urs.earthdata.nasa.gov/) and follow the [local credential setup](DATA_ACCESS.md). Keep credentials out of commands, chat, logs and Git.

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

Repeat the same command after an interruption. The downloader reuses verified files and resumes partial transfers when the server supports ranges and the source validator matches. See [download and recovery](docs/download.md) and [credential safety](SECURITY.md).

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

Did the sample pixel get brighter on 3 July? The [New York observations](docs/small_area.md) show why it helps to read both A2 layers. Radiance is in nW·cm⁻²·sr⁻¹.

| Date | Daily retrieval | Official gap-filled layer | Mandatory QA | High quality |
|---|---:|---:|---:|---|
| 2024-07-01 | 160.392 | 160.392 | 0 | Yes |
| 2024-07-02 | 174.722 | 174.722 | 0 | Yes |
| 2024-07-03 | Missing | 185.145 | Missing | No |

**Only two days have high-quality retrievals.** The filled value on 3 July cannot establish a brightness increase that day. The surrounding window still had 2,833 high-quality pixels out of 9,216.

Run the following against the offline example. Switch the path to `outputs/a2-july-pilot` to use the NASA files from the previous section.

```python
from nltgrits.blackmarble import QA, RAD, high_quality
from nltgrits.metadata import open_decoded_tile

with open_decoded_tile(".test-tmp/a2-demo/batch", "h10v04", verify=True) as ds:
    window = ds[[RAD, QA]].isel(y=slice(2212, 2244), x=slice(1422, 1454)).load()
    keep = high_quality(window[RAD], window[QA])
    observed = window[RAD].where(keep)
    print(observed.isel(y=16, x=16).values)
    print(int(keep.sum("time").isel(y=16, x=16)))
```

This reads a 32 × 32 window and prints the filtered series and valid-day count at the sample pixel. `high_quality` requires finite, nonnegative daily radiance and `Mandatory_Quality_Flag == 0`. It keeps valid zeros. Apply any additional cloud and snow filters explicitly.

[`open_decoded_tile`](docs/metadata.md) masks fill values before converting physical quantities and keeps quality codes and bit fields as integers. For raw encodings use `nltgrits.cube.open_tile` and inspect `source_fill_value`, `source_scale_factor`, `source_offset` and `source_units`. For a bounding box, see [windows across tiles and the antimeridian](docs/spatial.md).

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

The sample falls in `h10v04` at row 2228, column 1438. Its center is approximately (−74.006250°, 40.714583°). See the [grid implementation](nltgrits/blackmarble.py) and [storage contract](docs/data_contract.md).

</details>

## New York examples and guides

The examples run on separately prepared data. The cropped analysis windows have their own formats. Install `.[plot]` for figures or `.[analysis,notebooks]` for the extended analyses and [five notebooks](notebooks/). The detailed guides are in Chinese.

| Task | Start here |
|---|---|
| Check one pixel against its neighborhood | [Four products over New York](docs/small_area.md) · [A2 daily series and offline viewer](docs/annual.md) |
| Compare boroughs and years | [Five boroughs](docs/nyc.md) · [Monthly and annual composites, 2020–2024](docs/multiyear.md) · [Events](docs/events.md) · [Trends](docs/trends.md) |
| Check completeness and integrity | [Coverage audit](docs/coverage.md) · [HDF5 verification](docs/verification.md) · [Recovery](docs/operations.md) |
| Review previous tests | [12 real files across 7 batches](docs/plans/202612250010_real_pilot.md) · [Interrupted transfers and overlapping indexes](docs/plans/202612250021_recovery.md) |

**Reproduce the analysis.** [Join the download inventory to NASA CMR records](docs/cmr.md) to obtain source aliases and archive checksums for the annual and multiyear examples. The [four-product example](docs/small_area.md) reads A1 quality labels from both earlier and current batches. The four windows above were checked against the original HDF5 files.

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

## License and citation

[MIT](LICENSE) covers the code. Use [CITATION.cff](CITATION.cff) for the software and cite each NASA product and any external boundaries separately. See [data access and DOIs](DATA_ACCESS.md), [contributing](CONTRIBUTING.md) and the [changelog](CHANGELOG.md).
