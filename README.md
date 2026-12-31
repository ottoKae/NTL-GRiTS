<p align="center"><img src="assets/logo.svg" width="164" alt="NTL-GRiTS · City lights beneath a crescent moon and the GRiTS orbit"></p>
<p align="center">
  <strong>A local data cube for global nighttime lights.</strong><br>
  <em>Track one pixel across nights and years.</em>
</p>
<p align="center"><strong>English</strong> | <a href="README.zh-CN.md">简体中文</a></p>
<p align="center">
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&amp;logoColor=white" width="103" alt="Python 3.12+"></a>
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-0.1.1-FE7402" width="86" alt="0.1.1"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GRiTS%20NC%201.0-226476" alt="GRiTS Noncommercial Software License 1.0"></a>
</p>
<p align="center">
  <a href="DATA_ACCESS.md"><img src="https://img.shields.io/badge/NASA-Black%20Marble%20002-042566" width="120" alt="NASA Black Marble Collection 002"></a>
  <a href="docs/spatial.md"><img src="https://img.shields.io/badge/VIIRS-15%E2%80%B3-246AA4" width="60" alt="VIIRS 15″"></a>
  <a href="docs/data_contract.md"><img src="https://img.shields.io/badge/Zarr-v3-117971" width="47" alt="Zarr v3"></a>
  <a href="docs/coverage.md"><img src="https://img.shields.io/badge/Parquet-6B51A3" width="44" alt="Parquet index"></a>
</p>

<p align="center"><a href="#new-york-city-at-night">NYC</a> · <a href="#choose-a-product">Products</a> · <a href="#data-cube-structure">Cube</a> · <a href="#data-quality-and-time-series">Quality</a><br>
<a href="#quick-start">Start</a> · <a href="#script-example">Script</a> · <a href="#ai-agent">AI Agent</a> · <a href="#documentation-and-citation">Docs</a></p>

---

🌃 **[NTL-GRiTS](https://github.com/ottoKae/NTL-GRiTS)** brings NASA Black Marble VNP46A1–A4 to [GRiTS Data Cubes](https://github.com/ottoKae/GRiTS_Data_Cubes_Agent).<br>
🛰️ Find files by tile, check sizes and [resume downloads](docs/download.md) when supported.<br>
📦 Keep the 15″ VIIRS grid in Zarr v3 and index batches with Parquet.<br>
📈 Separate daily retrievals from gap fills and follow a fixed set of pixels.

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

**Legend**　The map shows each pixel’s median radiance (nW·cm⁻²·sr⁻¹) over its valid months. The curve and borough strips use the same **4,356 pixels** in every month. Each column marks one month. Brighter colors mean higher radiance. Gray on the animated map marks missing or rejected observations.

<details>
<summary>Map coverage, quality filters and color scale</summary>

The [NYC Department of City Planning’s 24D boundaries](docs/nyc.md) contain 4,795 native pixel centers in tile `h10v04`. Across the five years, each pixel has 27–60 valid months. The monthly maps show all valid pixels for that month. The [time series](docs/trends.md) use only pixels valid in all 60 months, grouped by borough or pooled across the city.

The source is NASA Black Marble VNP46A3 Collection 002, `AllAngle_Composite_Snow_Free`. We keep finite, nonnegative radiance with quality code 0 and an observation count of 1–65,534. The maps and borough strips share a linear scale in nW·cm⁻²·sr⁻¹. Values at or above 160 share the brightest color. All medians use the original values.

[Daily records for 2024](docs/annual.md) · [More NYC examples](docs/usage.md#new-york-examples-and-guides)

</details>

## Choose a product

Choose **A1** for viewing conditions, **A2** for a specific night, **A3** for a month or **A4** for a year. The table compares the same VIIRS pixel at 74.0060° W, 40.7128° N. Radiance is in nW·cm⁻²·sr⁻¹.

| Product and reading | Period and use |
| --- | --- |
| [VNP46A1](https://doi.org/10.5067/VIIRS/VNP46A1.002)<br>152.804 | 1 July 2024. Check at-sensor radiance, UTC acquisition time and geometry. |
| [VNP46A2](https://doi.org/10.5067/VIIRS/VNP46A2.002)<br>160.392 | 1 July 2024. Inspect the corrected daily retrieval and its quality. |
| [VNP46A3](https://doi.org/10.5067/VIIRS/VNP46A3.002)<br>181.660 | July 2024. Compare monthly composites by viewing angle and snow class. |
| [VNP46A4](https://doi.org/10.5067/VIIRS/VNP46A4.002)<br>167.871 | Full year 2024. Compare annual composites for the same classes. |

| ID | Field and quality information |
| --- | --- |
| A1 | `DNB_At_Sensor_Radiance` gives Day/Night Band radiance. `UTC_Time` is in decimal hours. `QF_DNB` keeps quality bits. |
| A2 | `DNB_BRDF-Corrected_NTL` is the daily retrieval. Check `Mandatory_Quality_Flag`, `QF_Cloud_Mask` and `Snow_Flag`. |
| A3, A4 | Suffixes `_Num`, `_Quality` and `_Std` denote count, quality code and radiance standard deviation. |

The A2 gap-filled layer `Gap_Filled_DNB_BRDF-Corrected_NTL` stays separate.

The A3 and A4 examples use `AllAngle_Composite_Snow_Free`. Each composite has six groups combining three views (all, near nadir, off nadir) and two snow classes. All-angle observations overlap the other views. Do not add the counts. Keep custom A2 averages separate from the official products.

<details>
<summary>Compare the four maps, marked pixel and color scale</summary>

[![Four views of New York on the same 15-arcsecond grid. A1 and A2 show 1 July 2024. A3 covers July and A4 covers the year. Gray marks missing data.](assets/new-york-black-marble.png)](docs/small_area.md)

**One New York pixel, four measurements.** The ring marks the pixel containing 74.0060° W, 40.7128° N. The panels share a linear radiance scale in nW·cm⁻²·sr⁻¹. Gray means missing. The upper limit of 196.85 is the pooled 99th percentile and applies only to the display.

All four panels use the same north-up 96 × 96 window in `h10v04`, from 74.2° W to 73.8° W and 40.5° N to 40.9° N. The source is [NASA Black Marble Collection 2](https://ladsweb.modaps.eosdis.nasa.gov/api/v2/content/archives/Document%20Archive/Science%20Data%20Product%20Documentation/Black-Marble_v2.0_UG_2024.pdf), LAADS archive set `5200`, file collection `002`. Build each product separately.

[Reproduce the four readings and color scale](docs/usage.md#check-all-four-maps)

</details>

## Data cube structure

**Target grid reference**　Use the native Black Marble grid in EPSG:4326 directly, without reprojection or resampling. A 36 × 18 layout holds 648 possible 10° tiles. Actual coverage varies by date and product. Each tile contains 2,400 × 2,400 pixels at 15″ spacing.

<p align="center">
  <a href="assets/native-series.svg">
    <picture>
      <source media="(max-width: 600px)" srcset="assets/native-series-mobile.svg">
      <img src="assets/native-series.svg" width="100%" alt="NYC, h10v04, row 2228 and column 1438. Only the first two nights of July 1–3, 2024 have high-quality retrievals.">
    </picture>
  </a>
</p>

- **Locate.** Zero-based rows increase south and columns east from the northwest corner. The NYC pixel is in `h10v04` at row 2228, column 1438. `x` and `y` mark pixel centers. `source_lon` and `source_lat` preserve the source axes.
- **Stack.** Each batch covers one product and one calendar year. Arrays use `(time, y, x)` and chunks of `(1, 600, 600)`. Sort by file label date and skip missing files without inserting empty frames.
- **Update.** `catalog.parquet` links each time index to its original file and SHA-256. Write new dates to new batches and rebuild the index. [Grid math and recovery](docs/usage.md#storage-and-recovery)

## Data quality and time series

**Did the NYC pixel brighten on July 3?** The daily retrieval was missing. The value 185.145 comes from the gap-filled layer and cannot establish a change that night. The surrounding 96 × 96 window still had 2,833 high-quality retrievals. [Three-night comparison](docs/usage.md#query-a-time-series)

- **Daily A2.** `high_quality` retains finite, nonnegative daily retrievals with mandatory quality code 0. Keep valid zeros. Apply any additional cloud and snow filters explicitly.
- **Monthly A3.** Each point in the opening chart is the median snow-free composite radiance across the same 4,356 pixels. The map uses each pixel’s own valid months. A fixed sample limits changes in spatial support but excludes some locations.
- **Dates.** A label-date filter includes both endpoints. A3 and A4 labels usually mark the start of a month or year. Check `range_start` and `range_end` for the actual interval.

## Quick start

The Python package and CLI are both named **`nltgrits`**. Use Python 3.12 or later.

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

The lookup returns `('h10v04', 2228, 1438)`. Look for `Synthetic A2 window and provenance verified.` in the output. Of the three synthetic days, the first has a valid zero, the second has only a filled value and the third has a lower-quality retrieval. **One day passes the quality filter.** [Read this example in Python](#script-example).

**Download observations.** Register for a free [NASA Earthdata Login](https://urs.earthdata.nasa.gov/). LAADS prefers `EARTHDATA_TOKEN` and can use a local `.netrc` on login redirects. Earthdata Cloud uses the local [`.netrc`](https://urs.earthdata.nasa.gov/documentation/for_users/data_access/curl_and_wget). Public discovery, budget checks and local analysis require no login.

[Authentication and preflight](docs/usage.md#download-from-nasa) · [Build and verify](docs/usage.md#build-from-local-files) · [Search multiple batches](docs/usage.md#search-multiple-batches)

## Script example

Read a 32 × 32 window from the **synthetic batch** above. Local indices `(16, 16)` correspond to tile row 2228 and column 1438.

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

Expected output is `[0. nan nan]` and `1`. Day two has only a filled value. Day three has quality code 1. These synthetic results are independent of the NYC observations above. [Raw and decoded values](docs/metadata.md) · [Cross-tile reads](docs/spatial.md)

## AI Agent

An agent with terminal access can use the installed `nltgrits` CLI. This [preflight](docs/usage.md#download-from-nasa) queries the public catalog, writes a new inventory and checks local files. Keep credentials out of prompts and confirm downloads separately.

> Find the VNP46A2 files for tile `h10v04` from 1 to 3 July 2024. Save the inventory in a new directory. Check existing files under `data/blackmarble` and run a 100 MiB preflight. Report the file count, pending bytes and free space. Stop before downloading any imagery.

## Documentation and citation

**[GRiTS Noncommercial Software License 1.0](LICENSE)**　Starting with `0.1.1`, project-owned code is free for noncommercial research, teaching and personal projects. **Commercial use and paid delivery are prohibited**, including paid client work by universities, internal business use and paid APIs. Earlier versions and third-party materials retain their original terms.

[NYC examples and notebooks](docs/usage.md#new-york-examples-and-guides) · [Data model](docs/data_contract.md) · [Coverage](docs/coverage.md) · [Security](SECURITY.md) · [Issues](https://github.com/ottoKae/NTL-GRiTS/issues)

Use [CITATION.cff](CITATION.cff) for the software and cite each NASA product and any external boundaries separately. See [data access and DOIs](DATA_ACCESS.md), [contributing](CONTRIBUTING.md) and the [changelog](CHANGELOG.md).
