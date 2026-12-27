<p align="center"><img src="assets/logo.svg" width="224" height="189" alt="NTL-GRiTS · 月夜城市灯光与橙色卫星轨道"></p>
<p align="center">
  <strong>为全球夜间灯光数据构建本地时空数据立方体。</strong><br>
  <em>一次建库，任意分析。</em>
</p>
<p align="center"><a href="README.md">English</a> | <strong>简体中文</strong></p>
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
<p align="center"><a href="#纽约五区的夜间灯光">纽约夜光</a> · <a href="#四种产品怎么选">产品对照</a> · <a href="#快速开始">快速开始</a> · <a href="#注册与下载">下载</a> · <a href="#从本地文件建库">建库</a> · <a href="#查询时间序列">时序查询</a></p>

---

🌃 **[NTL-GRiTS](https://github.com/ottoKae/NTL-GRiTS)** 是 [GRiTS Data Cubes](https://github.com/ottoKae#-grits-data-cubes) 系列的夜间灯光工具。<br>
支持 NASA Black Marble VNP46A1–A4 四类产品，覆盖日观测、日校正、月合成和年合成。

通过 [Earthdata Login](DATA_ACCESS.md) 批量下载，在本地完成质量控制和时序提取。源文件标识匹配且服务器支持分段请求时，可[断点续传](docs/download.md)。

🌍 保留 VIIRS 原生 15 角秒网格，建库无需重投影或重采样。<br>
📦 用 Zarr 分批存储栅格。新数据入库后，重建 Parquet 索引即可跨批次查询。<br>
📊 按日、月、年提取时间序列，保留质量标志和数据来源。A2 当日反演与官方填补值分开读取。<br>
🤖 用自然语言让有终端权限的 [AI Agent](#用自然语言预检下载量) 调用命令行，预检下载量、建库和查询。

仓库提供[中文](#快速开始)和[英文](README.md#quick-start)使用说明，欢迎使用和交流。

## 纽约五区的夜间灯光

2020–2024 年间，纽约五区的月度辐亮度中位数均在 **2021 年 2 月** 达到峰值。全市当月中位数为 **86.6 nW·cm⁻²·sr⁻¹**。

<p align="center">
  <a href="assets/nyc-monthly-2020-2024.gif">
    <picture>
      <source media="(max-width: 600px)" srcset="assets/nyc-2020-2024-mobile.zh-CN.png">
      <img src="assets/nyc-2020-2024.zh-CN.png" alt="2020–2024 年纽约五区夜光地图、全市曲线和五区月度色带。五区均在 2021 年 2 月达到峰值。">
    </picture>
  </a>
</p>

<p align="center">
  <strong><a href="assets/nyc-monthly-2020-2024.gif">播放 60 个月动画</a></strong> · <a href="assets/nyc-2020-2024.zh-CN.png">高清图</a> · <a href="docs/multiyear.md">复现五区分析</a>
</p>

静态地图显示每个像元在有效月份内的辐亮度中位数。全市曲线和五区色带只用 60 个月都通过质控的 **4,356 个像元**。色带每列代表一个月，颜色越亮，辐亮度越高。动画中的灰色表示当月缺测或未通过质控。

<details>
<summary>查看地图范围、质控条件与色标</summary>

按[纽约市规划局 24D 版行政边界](docs/nyc.md)划分，瓦片 `h10v04` 中有 4,795 个原生像元的中心落在五区内，每个像元有 27–60 个有效月。动画逐月显示当月所有有效像元。[时间序列](docs/trends.md)只用 60 个月都有效的像元，分别在全市和各区内计算中位数。

数据来自 NASA Black Marble VNP46A3 Collection 002 的全角度无雪层 `AllAngle_Composite_Snow_Free`。保留辐亮度有限且非负、质量码为 0、观测数为 1–65,534 的像元。地图和五区色带共用线性色标，单位为 nW·cm⁻²·sr⁻¹。辐亮度达到或超过 160 时显示为最亮色，计算中位数时仍使用原值。

[2024 年逐日时序](docs/annual.md) · [更多纽约案例](#纽约案例与文档)

</details>

## 四种产品怎么选

查观测条件用 **A1**，看某一晚用 **A2**，比较月份用 **A3**，比较年份用 **A4**。下表对比纽约西经 74.0060°、北纬 40.7128° 所在的同一个 VIIRS 像元，辐亮度单位为 nW·cm⁻²·sr⁻¹。

| NASA 产品 | 时段 | 辐亮度 | 适用场景 |
|---|---|---:|---|
| [VNP46A1](https://doi.org/10.5067/VIIRS/VNP46A1.002) | 2024 年 7 月 1 日 | 152.804 | 核查传感器处辐亮度、过境时刻和观测几何 |
| [VNP46A2](https://doi.org/10.5067/VIIRS/VNP46A2.002) | 2024 年 7 月 1 日 | 160.392 | 逐日分析校正辐亮度，核实反演质量 |
| [VNP46A3](https://doi.org/10.5067/VIIRS/VNP46A3.002) | 2024 年 7 月 | 181.660 | 按观测角度和雪况比较官方月度合成 |
| [VNP46A4](https://doi.org/10.5067/VIIRS/VNP46A4.002) | 2024 年全年 | 167.871 | 在相同条件下比较官方年度合成 |

<details>
<summary>展开四幅产品对照图，查看同一像元的位置、色标和原始变量</summary>

[![同一片纽约城区的四种夜光产品。A1 和 A2 对应 2024 年 7 月 1 日，A3 覆盖 7 月，A4 覆盖全年。灰色表示缺测。](assets/new-york-black-marble.png)](docs/small_area.md)

**同一个像元，四种读数。** 白圈标出纽约西经 74.0060°、北纬 40.7128° 所在的像元。四幅图共用线性色标，辐亮度单位为 nW·cm⁻²·sr⁻¹，灰色表示缺测。色标上限 196.85 取自四幅图有效值合并后的第 99 百分位，仅影响显示。

四图取自 `h10v04` 同一块 96 × 96 的原生像元窗口，北向上，范围为西经 74.2° 至 73.8°、北纬 40.5° 至 40.9°。数据源为 [NASA Black Marble Collection 2](https://ladsweb.modaps.eosdis.nasa.gov/api/v2/content/archives/Document%20Archive/Science%20Data%20Product%20Documentation/Black-Marble_v2.0_UG_2024.pdf)，LAADS 归档集编号为 `5200`，文件集合号为 `002`。四个产品分别建库。

- A1 显示 `DNB_At_Sensor_Radiance`。查询像元过境时刻时使用 `UTC_Time`。
- A2 显示 `DNB_BRDF-Corrected_NTL`，包含不同质量等级的当日反演。官方填补层 `Gap_Filled_DNB_BRDF-Corrected_NTL` 单独保存。
- A3、A4 显示全角度无雪层 `AllAngle_Composite_Snow_Free`。两个产品都将全角度、近天底、离天底与有雪、无雪组合成六组。每组均有辐亮度、观测数（`_Num`）、质量（`_Quality`）和标准差（`_Std`）。全角度组与另外两组有重叠，不能直接相加。自行计算的 A2 月均和年均应另存为派生产品。

</details>

<details>
<summary>从本地索引复核图中的四个读数和色标上限</summary>

请将下方路径改为包含四种产品的[跨批次索引](#跨批次检索)。每种产品在所选瓦片和标签日需要有唯一来源。下文的三日 A2 示例只涵盖第二幅图。第 44 行、第 46 列是样点在裁剪窗口内的相对位置。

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

## 快速开始

**NTL-GRiTS** 支持按瓦片和日期查找文件、断点续传、将 HDF5 原件写入 Zarr 并逐值核验，再通过 Parquet 索引跨批次查询。Python 包名和命令名均为 **`nltgrits`**。

在仓库根目录运行。[离线示例](examples/offline.py) 生成三天合成 A2 文件，写入一块原生尺寸的瓦片，再对照源文件核验点序列。装好依赖后，无需联网或登录 NASA。每次运行请指定一个**尚不存在的目录**。

**Windows PowerShell 和 uv**

```powershell
uv venv --python 3.12 .venv
$py = ".\.venv\Scripts\python.exe"
uv pip install --python $py -e ".[download]"
& $py -m nltgrits --version
& $py -c "from nltgrits.blackmarble import locate; print(locate(-74.0060, 40.7128))"
& $py examples/offline.py .test-tmp/a2-demo
```

<details>
<summary>Linux 或 macOS 使用 Python 和 pip</summary>

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[download]"
python -m nltgrits --version
python examples/offline.py .test-tmp/a2-demo
```

下文命令使用 PowerShell。激活环境后，`python -m nltgrits` 和 `nltgrits` 可调用同一个命令行入口。只处理本地文件时可以用 `python -m pip install -e .` 安装核心依赖。

</details>

定位结果为 `('h10v04', 2228, 1438)`。看到 `Synthetic A2 window and provenance verified.` 即表示示例核验通过。三天合成数据中，第一天的零值有效，第二天只有填补值，第三天反演质量较低。**只有第一天通过质量筛选。** 接下来可以[用 Python 读取这个示例](#查询时间序列)。

### 用自然语言预检下载量

完成安装后，可以在仓库根目录把下面这段话交给能执行终端命令的智能体。

> 查询 `h10v04` 瓦片 2024 年 7 月 1 日至 3 日的 VNP46A2 文件，把清单保存到新目录。核对 `data/blackmarble` 中已有的文件，按 100 MiB 预算预检，报告文件数、待下载字节数和可用空间。先不下载影像。

## 注册与下载

先查纽约瓦片连续三天的 A2 文件。`discover` 联网读取公开目录，输出到一个新目录。`plan` 和第一次 `fetch` 都在本地执行。到这一步尚未下载影像。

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

检查源文件数 `granules`、待下载字节数 `pending_bytes`、可用空间 `free_bytes` 和下载入口 `endpoint`。示例把单次运行的文件响应正文预算设为 100 MiB，包含重试读取量。部分下载的文件按完整大小预留，Zarr 存储和网络协议开销另计。发现失败时查看 `failures.csv`，换新目录重试。`inventory.csv.part` 仅供排查。

下载影像前请注册 [Earthdata Login](https://urs.earthdata.nasa.gov/)，按[认证说明](DATA_ACCESS.md)在运行机器上配置凭据。请勿将令牌或密码写入命令、对话、日志或 Git。

- **LAADS** 默认优先读取 `EARTHDATA_TOKEN`。未设置令牌时，若服务跳转到登录页，可读取本机 `.netrc`。
- **Earthdata Cloud** 使用 `.netrc`，忽略令牌。预检和实际下载两条命令都要加 `--earthdata-cloud`。Windows 在找不到 `.netrc` 时会查找 `_netrc`。

下载缺失文件的用户，需要在实际运行命令的机器上配置自己的 Earthdata 凭据。查询公开目录、预算预检和本地分析无需登录。大批量下载前，按所选入口运行下面一条命令。

```powershell
& $py -m nltgrits auth check
& $py -m nltgrits auth check --earthdata-cloud
```

默认只检查本机配置，成功时返回 `online=not_tested`。添加 `--online` 后，程序会向所选入口请求一个固定 A2 样本的前 8 字节，核对 HDF5 文件头。这只验证该文件是否可读，不保存影像。

核对范围和预算后，显式加上 `--execute` 开始下载。

```powershell
& $py -m nltgrits fetch $inventory @window --raw-root $raw --max-bytes $budget --execute
```

中断后重跑同一命令。下载器复用核验通过的文件。服务器支持分段请求且源文件标识匹配时，可以从断点继续。详见[下载与恢复](docs/download.md)和[凭据保护](SECURITY.md)。

## 从本地文件建库

下载完成后沿用上面的 `$inventory` 和 `$raw`。已有 HDF5 原件时，将 `$inventory` 指向现有 CSV，将 `$raw` 指向直接包含 `VNP46A2/` 的归档根。CSV 表头为 `relative_path,size_bytes,url`，路径格式为 `产品/年份/三位年积日/文件名.h5`。使用历史清单前请核对原下载任务的失败日志。

```powershell
$window = @("--product","VNP46A2","--start","2024-07-01","--end","2024-07-03","--tile","h10v04")
$batch = "outputs/a2-july-pilot"
& $py -m nltgrits plan $inventory @window
& $py -m nltgrits build $inventory @window --raw-root $raw --output $batch
& $py -m nltgrits verify $batch --raw-root $raw
& $py -m nltgrits inspect $batch --tile h10v04 --verify
& $py -m nltgrits point $batch --lon -74.0060 --lat 40.7128 --verify
```

原件根目录中如有历史下载回执，`build` 在首次写入或复用瓦片时核对 HDF5 的 SHA-256。自行取得且没有回执的原件仍可建库。

一个批次限定**一个产品、同一自然年**。时间筛选包含首尾两天，依据文件标签日。A3 通常以月初为标签，A4 通常以元旦为标签，实际覆盖期请查 `range_start` 和 `range_end`。可重复传入 `--tile` 或通过 `--all-tiles` 选择当前范围内清单列出的全部瓦片。

- `verify` 将数值、坐标、时间、编码和质量计数与原件逐层核对。`inspect --verify` 检查瓦片完整性并输出 JSON 元数据。
- `point` 返回 CSV，包含像元坐标、来源文件名和 SHA-256。A2 默认分别列出反演、填补和质量信息。四个产品都可用 `--variable` 指定单个原始变量。
- 如果保留了完整的发现目录，运行 `& $py -m nltgrits audit $discovery --raw-root $raw --batch $batch`，分开检查目录缺口、下载、入库和像元质量。

## 查询时间序列

纽约样点在 7 月 3 日变亮了吗？把[纽约实测记录](docs/small_area.md)中的两个 A2 图层并排读，就能看出判断依据。辐亮度单位为 nW·cm⁻²·sr⁻¹。

| 日期 | 当日校正反演 | 官方填补层 | 强制质量标志 | 高质量观测 |
|---|---:|---:|---:|---|
| 2024-07-01 | 160.392 | 160.392 | 0 | 是 |
| 2024-07-02 | 174.722 | 174.722 | 0 | 是 |
| 2024-07-03 | 缺测 | 185.145 | 缺测 | 否 |

**三天中只有两天有高质量反演。** 7 月 3 日的填补值无法证明当天变亮。与此同时，周围 9,216 个像元中仍有 2,833 个高质量反演。

下面先读取快速开始生成的合成数据。要复核上表中的实测记录，请将路径换成上一步的 `outputs/a2-july-pilot`。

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

代码读取 32 × 32 窗口，打印样点通过筛选的反演序列和有效天数。`high_quality` 要求当日反演有限、非负且 `Mandatory_Quality_Flag == 0`，因此会保留有效零值。需要进一步筛云、排雪时，请显式应用相应标志。

[`open_decoded_tile`](docs/metadata.md) 对物理量先掩膜再缩放，质量码和位域保留整数。核查源编码时使用 `nltgrits.cube.open_tile`，查看 `source_fill_value`、`source_scale_factor`、`source_offset` 和 `source_units`。按经纬度范围提取数据见[跨瓦片和换日线读取](docs/spatial.md)。

### 跨批次检索

```powershell
$index = "outputs/release-01"
& $py -m nltgrits index $batch --output $index --verify
& $py -m nltgrits search $index --product VNP46A2 --tile h10v04 --start 2024-07-02
& $py -m nltgrits point --index $index --product VNP46A2 --lon -74.0060 --lat 40.7128
```

将多个批次目录依次放在 `index` 和 `--output` 之间。所有批次都应位于索引父目录之下，迁移时保持相对路径。`search` 列出全部候选。同一瓦片和期次有多个来源时，先确定使用哪个批次再查序列。

## 存储与恢复

```text
outputs/
├── a2-july-pilot/
│   ├── inventory.csv        本批选中的原件、字节数和来源网址
│   ├── selection.json       固定的选择范围与摘要
│   ├── catalog.parquet      全部瓦片完成后生成，每份原件一行
│   └── h10v04/
│       ├── cube.zarr/       原生变量与坐标
│       ├── catalog.parquet  时间下标、原件路径与哈希
│       └── checksums.json   瓦片文件校验值
└── release-01/
    ├── index.parquet        跨批次索引
    └── release.json         索引与批次摘要
```

保留原件和输入清单，每个批次使用一个写入进程。建库中断后用相同选择范围重跑原命令，复用核验通过的瓦片，重建未完成的瓦片。新增日期或重处理数据时创建新批次，再建新索引。批次完成只覆盖本次选定的清单，实际可用文件数与像元高质量观测天数需另行统计。

<details>
<summary>原生网格、行列换算与时间边界</summary>

| 属性 | 约定 |
|---|---|
| 全球网格 | EPSG:4326，北向上。36 列 × 18 行共 648 个几何位置，实际发布范围随日期和产品变化 |
| 瓦片 | 每块 10° × 10°，2,400 × 2,400 像元，步长 15 角秒（1/240°）。东西方向像元宽度随纬度变化 |
| 编号和边界 | 从零编号，行向南增加、列向东增加。包含西、北边界。经度范围 [−180°, 180°)，纬度范围 (−90°, 90°] |
| 坐标 | `source_lon` 和 `source_lat` 保存原始轴，`x` 和 `y` 指向像元中心。建库不重投影、不重采样 |
| 时间 | 按标签日升序排列。缺文件时不补时间层，文件内缺测保留源填充值。UTC 时间边界含起点、不含终点 |
| Zarr v3 | 变量维度为 `(time, y, x)`，按 `(1, 600, 600)` 分块，一帧的 16 个块组成一个分片 |

```text
h, col = divmod(floor((lon + 180) × 240), 2400)
v, row = divmod(floor((90 − lat) × 240), 2400)
x = −180 + 10h + (col + 0.5) / 240
y =   90 − 10v − (row + 0.5) / 240
```

纽约样点位于 `h10v04` 第 2228 行、第 1438 列，中心约为 (−74.006250°, 40.714583°)。详见[定位实现](nltgrits/blackmarble.py)和[存储约定](docs/data_contract.md)。

</details>

## 纽约案例与文档

这些案例需要另行准备本地数据。裁剪后的分析窗口有各自的格式标识。绘图可安装 `.[plot]`，扩展分析和[五个 Notebook](notebooks/) 可安装 `.[analysis,notebooks]`。

| 目标 | 从这里开始 |
|---|---|
| 核对单点及周边观测 | [纽约四产品对照](docs/small_area.md) · [A2 全年日序列与离线查看器](docs/annual.md) |
| 比较行政区与年份 | [纽约五区](docs/nyc.md) · [2020–2024 年月度和年度合成](docs/multiyear.md) · [事件复核](docs/events.md) · [趋势方法](docs/trends.md) |
| 检查完整性 | [覆盖审计](docs/coverage.md) · [原件核验](docs/verification.md) · [恢复与扩展](docs/operations.md) |
| 查阅历史验收 | [12 份原件与 7 个批次](docs/plans/202612250010_real_pilot.md) · [断点续传与重叠索引](docs/plans/202612250021_recovery.md) |

**复现实验**　年度与多年分析需先将[下载清单与 NASA CMR 记录匹配](docs/cmr.md)，补齐原件根目录别名和归档校验值。[四产品联合示例](docs/small_area.md)兼容新旧 A1 质量单位写法，页首四个窗口已与 HDF5 原件逐像元核验。

<details>
<summary>在新建的测试目录中运行离线检查</summary>

```powershell
uv pip install --python $py -e ".[dev,download,analysis]"
$run = Join-Path ".test-tmp" ([guid]::NewGuid().ToString("N").Substring(0,8))
New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
& $py -m pytest tests -p no:cacheprovider --basetemp "$run/tests" -q
& $py -m ruff check nltgrits tests examples notebooks --no-cache
& $py -m ruff format --check nltgrits tests examples notebooks --no-cache
```

</details>

## 许可与引用

代码采用 [MIT 许可](LICENSE)。软件引用见 [CITATION.cff](CITATION.cff)，NASA 产品和外部边界数据分别按提供方要求引用。参见[数据来源与 DOI](DATA_ACCESS.md)、[开发指南](CONTRIBUTING.md)和[更新记录](CHANGELOG.md)。
