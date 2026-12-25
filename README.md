# NTL-GRiTS · 夜光时序数据立方体构建管线

**A native-grid pipeline for NASA Black Marble night lights.** Build source-verifiable Zarr v3 tiles from Suomi-NPP VIIRS Collection 002 HDF5, index immutable batches and read raw or decoded time series.

**0.1.0rc8 · Python 3.12+ · MIT**　[注册与下载](#注册与下载) · [从原件建库](#从本地文件建库) · [元数据与变量字典](docs/metadata.md) · [恢复](docs/operations.md) · [验收](docs/verification.md) · [版本变更](CHANGELOG.md)

把同一原生像元在不同日期的辐亮度、观测条件和质量标志组织成 Gridded Time Series（GRiTS）。适用范围为 NASA Black Marble 的 VNP46A1、A2、A3、A4 历史产品。支持全球网格寻址，实际覆盖以清单、审计和入库记录为准。此仓库发布构建软件，不附全球影像。GitHub 项目名为 `NTL-GRiTS`，沿用历史包名、CLI 和数据标识 `nltgrits`。

```mermaid
flowchart LR
    A["目录发现 discover"] --> B["清单 plan"]
    B --> C["限额下载 fetch"]
    C --> D["HDF5 原件"]
    D --> E["按产品、年份和瓦片 build"]
    E --> F["Zarr v3 + Parquet"]
    F --> G["原件逐值核对 verify"]
    G --> H["跨批次 index / search"]
    H --> I["点和区域时间序列"]
    B --> J["覆盖审计 audit"]
    F --> J
    F --> K["元数据 inspect"]
```

| 入口 | 适用场景 |
|---|---|
| [离线最小示例](examples/offline.py) | 无需账号，生成三天合成数据，实际写入原生尺寸立方体并核对坐标、反演、填补与质量 |
| [清单与下载](docs/download.md) | 发现文件、估算容量、限额下载和续传、审查历史回执 |
| [存储契约](docs/data_contract.md) · [元数据](docs/metadata.md) | 查阅网格、时间、编码与位标志，区分原值和物理量 |
| [覆盖审计](docs/coverage.md) · [质量核验](docs/verification.md) | 分别检查目录、下载、已提交批次与逐像元质量，和 HDF5 逐元素比对 |
| [跨瓦片与换日线](docs/spatial.md) | 按经纬度选择像元中心，保留每个时间层的来源与校验值 |
| [真实试点](docs/plans/202612250010_real_pilot.md) · [恢复实测](docs/plans/202612250021_recovery.md) | 复核试点的接缝、缺测、空间占用与中断恢复结果 |

## 四类夜光产品怎么选

当前只接受 LAADS 归档集 `5200` 中、文件名集合号为 `002` 的 `VNP46A1–A4`。四个产品分别建库。它们共享空间网格，物理含义和时间跨度各不相同。产品定义见 [NASA Black Marble Collection 2 用户指南，第 3、5 节及附录](https://ladsweb.modaps.eosdis.nasa.gov/api/v2/content/archives/Document%20Archive/Science%20Data%20Product%20Documentation/Black-Marble_v2.0_UG_2024.pdf)。

| 产品 | 一层时间代表什么 | 保留哪些信息 | 适合回答的问题 |
|---|---|---|---|
| **VNP46A1** | 日产品，传感器处的大气顶辐亮度 | 昼夜波段（DNB）辐亮度、像元 UTC 观测时刻、质量信息和源文件中的观测几何等 | 当时卫星观测到了什么？观测条件如何？ |
| **VNP46A2** | 日产品，经过月光、大气等校正的夜光 | 当天校正反演、官方填补结果、月球辐照度、强制质量标志、距最近高质量反演的天数、积雪标志和云掩码 | 某天灯光有无异常？有没有可靠的当日观测？ |
| **VNP46A3** | 官方月度合成 | 各观测角度与雪况组合的辐亮度、观测数、质量和标准差 | 同一城市不同月份在相似观测条件下如何变化？ |
| **VNP46A4** | 官方年度合成 | 与 A3 对应的年度分层和统计量 | 在相同角度和雪况下，多年灯光强度如何变化？ |

A3、A4 将**全角度、近天底、离天底**分别与**有雪、无雪**组合。六组各有四个变量，另有平台和水陆信息。以全角度无雪组为例，`AllAngle_Composite_Snow_Free` 存放辐亮度，同名加 `_Num`、`_Quality`、`_Std` 分别给出观测数、质量和标准差。全角度组和另外两组的观测有重叠，不能直接累加。自行计算的 A2 月均或年均应另作派生产品。

### 读懂 A2 的零值、缺测和填补

A2 的 `DNB_BRDF-Corrected_NTL` 是当天校正反演，`Gap_Filled_DNB_BRDF-Corrected_NTL` 是官方填补结果，单位均为 nW·cm⁻²·sr⁻¹。两层分开存放，`high_quality` 只选取当天反演值有限、非负且 `Mandatory_Quality_Flag == 0` 的像元。下表用三天的合成输入说明判读方法。

| 当天反演 `ntl` | 官方填补层 `ntl_gap_filled` | 强制质量 | 当天高质量观测数 |
|---:|---:|---:|---:|
| 0 | 0 | 0 | 1，保留有效零值 |
| 缺测 | 20 | 缺测 | 0，当天亮度未知 |
| 8 | 12 | 1 | 0，保留低质量源值供复核 |

云掩码按位保存，雪况不自动剔除。A2 日标签代表产品日期，精确的像元过境时间要结合 A1 的 `UTC_Time`。各层的编码、单位和缺测值见[七层说明](docs/DESIGN_ZH.md)。

## GRiTS 如何组织全球网格

Black Marble 已提供规则经纬网。建库时直接读取文件中的 `lon` 和 `lat`，保留原生位置、数值类型和质量标志，不重投影、不重采样。每个科学变量独立存储为 `(time, y, x)`，同一瓦片内的所有时间层都必须落在相同坐标上。

| 规则 | 约定 |
|---|---|
| 全球寻址 | 36 列 × 18 行，共 648 个**几何位置**。`h00…h35` 从西向东，`v00…v17` 从北向南。实际发布瓦片随产品和日期变化 |
| 瓦片 | 每块 10° × 10°，2400 行 × 2400 列。全球完整网格为 43,200 行 × 86,400 列，按瓦片存储 |
| 像元 | 步长 15 角秒，即 1/240°，通常称为约 500 m 级产品。经度方向实际宽度随纬度变化，面积统计要考虑纬度和有效覆盖 |
| 行列与边界 | 从 0 编号，行向南增加，列向东增加。包含西、北边界，排除东、南边界。输入经度 `[-180, 180)`、纬度 `(-90, 90]`，180° 用 −180° 表示 |
| 坐标校验 | EPSG:4326，北向上。实样的原始经纬度轴指向像元左上角，`source_lon`、`source_lat` 原样保存。`x`、`y` 指向中心。两轴须共同符合左上角或中心约定，容差 10⁻⁶ 度。左上角模式还要求四界齐全且匹配。同一瓦片跨期要求原始坐标完全一致 |
| 时间 | 按源标签日排序，缺文件的日期不自动插入。文件内缺测保留该层的填充值。月、年合成的标签日不代表单日观测 |
| 存储 | 一个批次限定一个产品、同一自然年内的一段时间。每个瓦片一个 Zarr v3，每个变量按 `(1,600,600)` 分块，同一帧 16 个块组成一个分片 |

**从经纬度找到像元。** 以 `(lon, lat)` 为输入，`divmod` 返回整数商和余数。先定位全球行列，再拆成瓦片编号和瓦片内行列。

```text
h, col = divmod(floor((lon + 180) × 240), 2400)
v, row = divmod(floor((90 − lat) × 240), 2400)

像元中心经度 = −180 + 10h + (col + 0.5) / 240
像元中心纬度 =   90 − 10v − (row + 0.5) / 240
```

例如纽约附近 `(-74.0060, 40.7128)` 落在 `h10v04` 的第 `2228` 行、第 `1438` 列，中心约为 `(-74.006250, 40.714583)`。[网格定位与字段检查](nltgrits/blackmarble.py) 可单独调用。

## 从本地文件建库

### 1. 准备环境并核对位置

以下 PowerShell 示例在项目根运行，使用 Python 3.12 和 uv。已有环境可直接指定相应解释器。安装后可以用 `nltgrits` 或 `python -m nltgrits`。除 `discover` 和 `fetch --execute` 外，数据命令都在本地执行。

```powershell
uv venv --python 3.12 .venv
$py = ".\.venv\Scripts\python.exe"
uv pip install --python $py -e .
& $py -m nltgrits --help
& $py -c "from nltgrits.blackmarble import locate; print(locate(-74.0060, 40.7128))"
```

预期定位结果为 `('h10v04', 2228, 1438)`。没有卫星文件时，可以用下行命令在独立目录生成三天的合成 A2，实际运行 `plan → build → inspect → point` 并核对窗口和来源。

```powershell
& $py examples/offline.py (Join-Path ".test-tmp" ([guid]::NewGuid().ToString("N").Substring(0,8)))
```

#### 注册与下载

用户可以免费注册 [NASA Earthdata Login](https://urs.earthdata.nasa.gov/)。通过邮件激活账户并登录后，选择以下一种方式下载真实影像。运行离线示例或使用已有文件建库无需登录。

- **LAADS 下载**优先读取环境变量 `EARTHDATA_TOKEN`。未设置令牌时，若服务跳转到 Earthdata Login，也可使用本机 `.netrc` 认证。
- **Earthdata Cloud 下载**使用本机 `.netrc` 认证，遵循 [NASA 官方认证方式](https://urs.earthdata.nasa.gov/documentation/for_users/data_access/curl_and_wget)。预检和下载均加 `--earthdata-cloud`，此模式忽略令牌。

运行 `uv pip install --python $py -e ".[download]"` 安装下载依赖。先用 `discover` 生成清单，再用 `fetch --max-bytes` 预检。确认范围和容量后，给同一条 `fetch` 命令加上 `--execute` 开始下载。详见[账户与认证配置](DATA_ACCESS.md)、[完整下载命令](docs/download.md)和[隐私保护](SECURITY.md)。

### 2. 检查清单，再写入一个瓦片

将 `$raw` 改为直接包含 `VNP46A2` 等产品目录的本地归档根，`$inventory` 指向已有 CSV。下例选择 2024 年 7 月 1–3 日的纽约瓦片，首次运行使用尚不存在的输出目录。

```powershell
$raw = ".\data\blackmarble"
$inventory = Join-Path $raw "_download_logs\inventory_example.csv"
$batch = ".\outputs\a2-july-pilot"
$window = @("--product","VNP46A2","--start","2024-07-01","--end","2024-07-03","--tile","h10v04")

& $py -m nltgrits plan $inventory @window
& $py -m nltgrits build $inventory @window --raw-root $raw --output $batch
& $py -m nltgrits verify $batch --raw-root $raw
& $py -m nltgrits inspect $batch --tile h10v04 --verify
& $py -m nltgrits point $batch --lon -74.0060 --lat 40.7128 --verify
```

| 命令 | 输入、结果与限制 |
|---|---|
| `plan` | 只需 Python 标准库。清单表头为 `relative_path,size_bytes,url`。按产品统计源文件数、日期标签数、不同瓦片数和清单字节数。省略过滤条件可盘点整个清单 |
| `build` | 只读已有 HDF5。首尾日期均包含，可重复指定 `--tile`，或用 `--all-tiles` 处理当前筛选范围内全部已列出的瓦片。对同瓦片同产品的重复期次报错 |
| `inspect` | 输出 JSON，包含实际时间界限、坐标范围、质量含义、原始编码、分块和分片 |
| `verify` | 用原始 HDF5 与 Zarr 逐层核对坐标、时间、编码、原值、缺测和质量计数。[核验说明](docs/verification.md) |
| `point` | 默认输出 A2 的反演、填补与质量信息。四产品均可用 `--variable` 指定单个原始变量。CSV 包含日期、行列、中心坐标、文件名和 SHA-256，缺测留空。可附加日期筛选及 `--verify` 瓦片校验 |

清单相对路径采用 `产品/年份/三位年积日/文件名.h5`。兼容旧版 `BlackMarble_5200_Batch_Download(1).py` 生成的 CSV。旧脚本独立保留，未随包分发。读取历史清单前请核对相应失败日志和退出状态。

### 3. 读取窗口和有效天数

```python
from nltgrits.blackmarble import QA, RAD, high_quality
from nltgrits.cube import open_tile

with open_tile("outputs/a2-july-pilot", "h10v04", verify=True) as ds:
    window = ds[[RAD, QA]].isel(y=slice(2212, 2244), x=slice(1422, 1454)).load()
    keep = high_quality(window[RAD], window[QA])
    observed = window[RAD].where(keep)
    n_valid_days = keep.sum("time")
    print(window.sizes, int(n_valid_days.isel(y=16, x=16)))
```

`open_tile` 支持四类产品，返回保留源编码的 xarray Dataset。先识别 `source_fill_value`，再按产品定义解释 `source_scale_factor`、`source_offset` 和 `source_units`。A2 的两个辐亮度层已经是浮点物理量。

上例读取 32 × 32 的窗口。合成示例在该点有 1 个高质量观测日。2024 年 7 月 1–3 日的真实纽约示例点有 2 个高质量观测日。第 3 日当日反演缺测，官方填补值为 185.145 nW·cm⁻²·sr⁻¹。详见[实测记录与查询范围](docs/plans/202612250010_real_pilot.md)。

### 4. 按物理单位读取

```python
from nltgrits.metadata import open_decoded_tile

with open_decoded_tile("outputs/a2-july-pilot", "h10v04", verify=True) as ds:
    pixel = ds.isel(y=2228, x=1438)
    print(pixel["DNB_BRDF-Corrected_NTL"].values)
    print(pixel["Mandatory_Quality_Flag"].values)
    print(ds.time_bounds.values)
```

`open_decoded_tile` 对已知物理量先掩膜再缩放，质量码和位域保留整数。直接使用 `xarray.open_zarr` 会看到源编码。读取旧 v3 时，描述信息由目录推导，原文件保持不变。[解码与质量筛选](docs/metadata.md)

### 5. 在多个批次中查找数据

```powershell
$index = ".\outputs\release-01"
& $py -m nltgrits index $batch --output $index --verify
& $py -m nltgrits search $index --product VNP46A2 --tile h10v04 --start 2024-07-02
& $py -m nltgrits point --index $index --lon -74.0060 --lat 40.7128 --end 2024-07-02
```

`index` 可接收多个已发布批次，目录路径相对于索引所在的父目录。`search` 列出全部候选。若多份源覆盖同一瓦片同一日、月或年，先选择明确的批次再查询。区域读取见[跨瓦片及换日线示例](docs/spatial.md)。用 `audit` 分开汇总目录状态、下载、入库和像元质量，详见[覆盖审计](docs/coverage.md)。

## 如何核对来源和恢复进度

```text
outputs/a2-july-pilot/
  inventory.csv           本批实际选择的源文件、字节和 URL，可重新输入
  selection.json          选择范围与选中文件路径、大小的摘要
  catalog.parquet         全部选中瓦片完成后发布，每个源文件一行
  h10v04/
    catalog.parquet       本瓦片的日期、时间下标、网格、源路径和哈希
    checksums.json        瓦片结果文件的 SHA-256
    cube.zarr/            原生坐标、时间轴和科学变量
```

保留输入 CSV 和源文件，每个批次使用单个写入进程。原命令重跑会核验已完成瓦片和本地源文件，复用通过检查的瓦片。未完成的瓦片重新写入。新增日期或重处理数据使用新批次。根目录发布只说明选中清单已经入库，**全球几何位置数、实际发布文件数、已入库时间层数和像元有效天数应分别统计**。

## 离线测试

在上面的环境中执行。每次使用新的短路径，避免 pytest 清空已有结果。下载测试只访问本地临时 HTTP 服务。

```powershell
uv pip install --python $py -e ".[dev,download,analysis]"
$run = Join-Path ".test-tmp" ([guid]::NewGuid().ToString("N").Substring(0,8))
New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
& $py -m pytest tests -p no:cacheprovider --basetemp "$run/tests" -q
& $py -m ruff check nltgrits tests examples notebooks --no-cache
& $py -m ruff format --check nltgrits tests examples notebooks --no-cache
```

合成测试实际写入并回读 2400 × 2400 的 HDF5、Zarr 和 Parquet。实样另核验 A1 的 26 层、A2 的 7 层和 A3/A4 各 26 层。整月资源需求和历史回填须依据对应批次另行验收。

## 纽约应用与验收案例

以下示例与建库命令分开运行，使用本地准备的数据。纽约窗口保存裁剪后的原生像元，和主流程的完整瓦片有各自的格式标识。

纽约 2024 年 A2 实验的下载回执确认，335 个新增文件通过 Earthdata Cloud 下载。该入口使用本机配置的 Earthdata 认证。回执不记录用户名和密码，无法据此确定具体登录账户。

- [四产品小区域对照](docs/small_area.md)与[年度 A2](docs/annual.md)展示点查、按区汇总、质量诊断和缺测处理。
- [五区案例](docs/nyc.md)与[五年月度、年度对照](docs/multiyear.md)包括本地查看器、[事件复核](docs/events.md)、[趋势方法](docs/trends.md)及[五个 Notebook](notebooks/)。运行这些扩展示例可安装 `.[analysis,notebooks]`。
- [设计依据](docs/DESIGN_ZH.md) · [初始计划](docs/plans/202612242325_repository_plan.md) · [开发指南](CONTRIBUTING.md)

## 许可与引用

代码遵循 [MIT License](LICENSE)。[CITATION.cff](CITATION.cff) 记录软件引用信息。NASA 影像和外部边界数据各自适用提供方的使用与引用条件，详见[数据来源及产品 DOI](DATA_ACCESS.md)。
