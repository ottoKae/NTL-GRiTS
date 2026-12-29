# NTL-GRiTS 从下载到跨批次查询

[中文首页](../README.zh-CN.md) · [English](usage.md)

[预检](#注册与下载) · [建库](#从本地文件建库) · [查询](#查询时间序列) · [恢复](#存储与恢复) · [四产品](#复核四幅地图) · [案例](#纽约案例与文档)

先按[快速开始](../README.zh-CN.md#快速开始)安装。在仓库根目录用 PowerShell 运行，`$py` 指向虚拟环境中的 Python。在线示例使用纽约瓦片 `h10v04` 的 2024 年 7 月 1 日至 3 日三个标签日。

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

下载影像前请注册 [Earthdata Login](https://urs.earthdata.nasa.gov/)，按[认证说明](../DATA_ACCESS.md)在运行机器上配置凭据。请勿将令牌或密码写入命令、对话、日志或 Git。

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

中断后重跑同一命令。下载器复用核验通过的文件。服务器支持分段请求且源文件标识匹配时，可以从断点继续。详见[下载与恢复](download.md)和[凭据保护](../SECURITY.md)。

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

纽约样点在 7 月 3 日变亮了吗？把[纽约实测记录](small_area.md)中的两个 A2 图层并排读，就能看出判断依据。辐亮度单位为 nW·cm⁻²·sr⁻¹。

| 2024 年 7 月 | 当日反演 | 官方填补层 |
| --- | ---: | ---: |
| 1 日 | 160.392 | 160.392 |
| 2 日 | 174.722 | 174.722 |
| 3 日 | 缺测 | 185.145 |

前两天的强制质量码均为 0。第三天没有当日反演，质量字段保留源填充值。

**三天中只有两天有高质量反演。** 7 月 3 日的填补值无法证明当天变亮。与此同时，周围 9,216 个像元中仍有 2,833 个高质量反演。

用上一步建好的实测批次复核。质量码 `255` 是填充值。要只读高质量反演，参照[首页脚本](../README.zh-CN.md#脚本示例)。

```python
from nltgrits.blackmarble import GAP, QA, RAD
from nltgrits.metadata import open_decoded_tile

with open_decoded_tile("outputs/a2-july-pilot", "h10v04", verify=True) as ds:
    point = ds[[RAD, GAP, QA]].isel(y=2228, x=1438).load()
    print(point.to_dataframe()[[RAD, GAP, QA]])
```

[`open_decoded_tile`](metadata.md) 对物理量先掩膜再缩放，质量码和位域保留整数。核查源编码时使用 `nltgrits.cube.open_tile`，查看 `source_fill_value`、`source_scale_factor`、`source_offset` 和 `source_units`。按经纬度范围提取数据见[跨瓦片和换日线读取](spatial.md)。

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

纽约样点位于 `h10v04` 第 2228 行、第 1438 列，中心约为 (−74.006250°, 40.714583°)。详见[定位实现](../nltgrits/blackmarble.py)和[存储约定](data_contract.md)。

</details>

## 复核四幅地图

先查看[四产品对照图](../assets/new-york-black-marble.png)。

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

## 纽约案例与文档

这些案例需要另行准备本地数据。裁剪后的分析窗口有各自的格式标识。绘图可安装 `.[plot]`，扩展分析和[五个 Notebook](../notebooks/) 可安装 `.[analysis,notebooks]`。

| 目标 | 从这里开始 |
|---|---|
| 核对单点及周边观测 | [纽约四产品对照](small_area.md) · [A2 全年日序列与离线查看器](annual.md) |
| 比较行政区与年份 | [纽约五区](nyc.md) · [2020–2024 年月度和年度合成](multiyear.md) · [事件复核](events.md) · [趋势方法](trends.md) |
| 检查完整性 | [覆盖审计](coverage.md) · [原件核验](verification.md) · [恢复与扩展](operations.md) |
| 查阅历史验收 | [12 份原件与 7 个批次](plans/202612250010_real_pilot.md) · [断点续传与重叠索引](plans/202612250021_recovery.md) |

**复现实验**　年度与多年分析需先将[下载清单与 NASA CMR 记录匹配](cmr.md)，补齐原件根目录别名和归档校验值。[四产品联合示例](small_area.md)兼容新旧 A1 质量单位写法，对照图的四个窗口已与 HDF5 原件逐像元核验。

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
