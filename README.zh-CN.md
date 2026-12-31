<p align="center"><img src="assets/logo.svg" width="164" alt="NTL-GRiTS · 月夜城市灯光与橙色卫星轨道"></p>
<p align="center">
  <strong>为全球夜光构建本地时空数据立方体。</strong><br>
  <em>追踪同一地点每晚、每月和每年的灯光。</em>
</p>
<p align="center"><a href="README.md">English</a> | <strong>简体中文</strong></p>
<p align="center">
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&amp;logoColor=white" width="103" alt="Python 3.12+"></a>
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-0.1.1-FE7402" width="86" alt="0.1.1"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GRiTS%20NC%201.0-226476" alt="GRiTS 非商业软件许可 1.0"></a>
</p>
<p align="center">
  <a href="DATA_ACCESS.md"><img src="https://img.shields.io/badge/NASA-Black%20Marble%20002-042566" width="120" alt="NASA Black Marble Collection 002"></a>
  <a href="docs/spatial.md"><img src="https://img.shields.io/badge/VIIRS-15%E2%80%B3-246AA4" width="60" alt="VIIRS 15″"></a>
  <a href="docs/data_contract.md"><img src="https://img.shields.io/badge/Zarr-v3-117971" width="47" alt="Zarr v3"></a>
  <a href="docs/coverage.md"><img src="https://img.shields.io/badge/Parquet-6B51A3" width="44" alt="Parquet index"></a>
</p>

<p align="center"><a href="#纽约五区的夜间灯光">纽约</a> · <a href="#四种产品怎么选">产品</a> · <a href="#数据立方体结构">立方体</a> · <a href="#数据质量与时间序列">质量与时序</a><br>
<a href="#快速开始">上手</a> · <a href="#脚本示例">脚本</a> · <a href="#ai-agent">AI Agent</a> · <a href="#文档与引用">文档</a></p>

---

🌃 **[NTL-GRiTS](https://github.com/ottoKae/NTL-GRiTS)** 属于 [GRiTS Data Cubes](https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/blob/main/README.zh-CN.md)，支持 NASA Black Marble VNP46A1–A4。<br>
🛰️ 按瓦片和日期查找文件，预估下载量，在服务器支持时[断点续传](docs/download.md)。<br>
📦 保留 15 角秒原生格网，用 Zarr v3 存储，用 Parquet 跨批次查询。<br>
📈 逐夜区分当日反演和官方填补，按月或按年比较同一组像元。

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

**图例**　静态地图显示每个像元在有效月份内的辐亮度中位数（nW·cm⁻²·sr⁻¹）。全市曲线和五区色带只用 60 个月都通过质控的 **4,356 个像元**。色带每列代表一个月，颜色越亮，辐亮度越高。动画中的灰色表示当月缺测或未通过质控。

<details>
<summary>查看地图范围、质控条件与色标</summary>

按[纽约市规划局 24D 版行政边界](docs/nyc.md)划分，瓦片 `h10v04` 中有 4,795 个原生像元的中心落在五区内，每个像元有 27–60 个有效月。动画逐月显示当月所有有效像元。[时间序列](docs/trends.md)只用 60 个月都有效的像元，分别在全市和各区内计算中位数。

数据来自 NASA Black Marble VNP46A3 Collection 002 的全角度无雪层 `AllAngle_Composite_Snow_Free`。保留辐亮度有限且非负、质量码为 0、观测数为 1–65,534 的像元。地图和五区色带共用线性色标，单位为 nW·cm⁻²·sr⁻¹。辐亮度达到或超过 160 时显示为最亮色，计算中位数时仍使用原值。

[2024 年逐日时序](docs/annual.md) · [更多纽约案例](docs/usage.zh-CN.md#纽约案例与文档)

</details>

## 四种产品怎么选

查观测条件用 **A1**，看某一晚用 **A2**，比较月份用 **A3**，比较年份用 **A4**。下表对比纽约西经 74.0060°、北纬 40.7128° 所在的同一个 VIIRS 像元，辐亮度单位为 nW·cm⁻²·sr⁻¹。

| 产品与样点读数 | 时间范围与适用场景 |
| --- | --- |
| [VNP46A1](https://doi.org/10.5067/VIIRS/VNP46A1.002)<br>152.804 | 2024 年 7 月 1 日。查传感器处辐亮度、UTC 过境时刻与观测几何。 |
| [VNP46A2](https://doi.org/10.5067/VIIRS/VNP46A2.002)<br>160.392 | 2024 年 7 月 1 日。查当日校正辐亮度和反演质量。 |
| [VNP46A3](https://doi.org/10.5067/VIIRS/VNP46A3.002)<br>181.660 | 2024 年 7 月。按观测角度和雪况比较官方月合成。 |
| [VNP46A4](https://doi.org/10.5067/VIIRS/VNP46A4.002)<br>167.871 | 2024 年全年。按同样的条件比较官方年合成。 |

| 变量 | 含义与质量层 |
| --- | --- |
| A1 | `DNB_At_Sensor_Radiance` 为日夜波段辐亮度。`UTC_Time` 以十进制小时计，`QF_DNB` 保留质量位。 |
| A2 | `DNB_BRDF-Corrected_NTL` 为当日校正反演。质量码见 `Mandatory_Quality_Flag`，云和雪分别看 `QF_Cloud_Mask`、`Snow_Flag`。 |
| A3、A4 | 每组变量的 `_Num`、`_Quality`、`_Std` 分别为观测数、质量码和辐亮度标准差。 |

A2 的官方填补层 `Gap_Filled_DNB_BRDF-Corrected_NTL` 单独保存。

A3 和 A4 示例选全角度无雪层 `AllAngle_Composite_Snow_Free`。月、年合成各有全角度、近天底、离天底与有雪、无雪交叉形成的六组变量。全角度与另两组重叠，不能相加。自算的 A2 均值应另存为派生产品。

<details>
<summary>展开四幅地图，核对同一像元的位置和色标</summary>

[![同一片纽约城区的四种夜光产品。A1 和 A2 对应 2024 年 7 月 1 日，A3 覆盖 7 月，A4 覆盖全年。灰色表示缺测。](assets/new-york-black-marble.png)](docs/small_area.md)

**同一个像元，四种读数。** 白圈标出纽约西经 74.0060°、北纬 40.7128° 所在的像元。四幅图共用线性色标，辐亮度单位为 nW·cm⁻²·sr⁻¹，灰色表示缺测。色标上限 196.85 取自四幅图有效值合并后的第 99 百分位，仅影响显示。

四图取自 `h10v04` 同一块 96 × 96 的原生像元窗口，北向上，范围为西经 74.2° 至 73.8°、北纬 40.5° 至 40.9°。数据源为 [NASA Black Marble Collection 2](https://ladsweb.modaps.eosdis.nasa.gov/api/v2/content/archives/Document%20Archive/Science%20Data%20Product%20Documentation/Black-Marble_v2.0_UG_2024.pdf)，LAADS 归档集编号为 `5200`，文件集合号为 `002`。四个产品分别建库。

[用 Python 复核四个读数和色标上限](docs/usage.zh-CN.md#复核四幅地图)

</details>

## 数据立方体结构

**初始目标格网参考**　直接采用 Black Marble 的 EPSG:4326 原生格网。全球 36 列 × 18 行瓦片，每块 10° × 10°，含 2,400 × 2,400 个 15″ 像元。无需重投影或重采样。648 个几何位置中，实际有数据的瓦片随产品和日期变化。

<p align="center">
  <a href="assets/native-series.zh-CN.svg">
    <picture>
      <source media="(max-width: 600px)" srcset="assets/native-series-mobile.zh-CN.svg">
      <img src="assets/native-series.zh-CN.svg" width="100%" alt="纽约实测。h10v04 第 2228 行、第 1438 列，2024 年 7 月 1 日至 3 日仅前两晚有高质量反演。">
    </picture>
  </a>
</p>

- **定位**　从西北角起，行向南、列向东，从 0 编号。纽约样点落在 `h10v04` 第 2228 行、第 1438 列。`x`、`y` 为像元中心，`source_lon`、`source_lat` 保留原始轴。
- **堆叠**　一个批次限定同一产品、同一自然年。瓦片内数组为 `(time, y, x)`，分块 `(1, 600, 600)`。按文件标签日升序排列，缺文件时不补时间层。
- **更新**　每个时间下标通过 `catalog.parquet` 关联原件和 SHA-256。增加日期时写新批次，再建新索引。[行列换算与恢复](docs/usage.zh-CN.md#存储与恢复)

## 数据质量与时间序列

**7 月 3 日，纽约样点变亮了吗？** 当日反演缺测，185.145 来自官方填补层。仅凭这个数不能判断当晚是否变亮。同一晚的 96 × 96 窗口内仍有 2,833 个高质量反演。[三晚实测对照](docs/usage.zh-CN.md#查询时间序列)

- **逐夜 A2**　`high_quality` 保留有限、非负且强制质量码为 0 的当日反演。有效零值要保留。云、雪等附加条件需显式指定。
- **逐月 A3**　首图每个点是固定 4,356 个像元当月无雪合成辐亮度的中位数。地图使用各像元自己的有效月份。固定样本可以减少样本范围变化的影响，但无法代表所有位置。
- **时间标签**　按标签日筛选时含首尾两天。A3、A4 的标签通常是月初或年初，覆盖期以 `range_start` 和 `range_end` 为准。

## 快速开始

Python 包名和命令名均为 **`nltgrits`**，要求 Python 3.12 或更高版本。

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

定位结果为 `('h10v04', 2228, 1438)`。看到 `Synthetic A2 window and provenance verified.` 即表示示例核验通过。三天合成数据中，第一天的零值有效，第二天只有填补值，第三天反演质量较低。**只有第一天通过质量筛选。** 接下来可以[用 Python 读取这个示例](#脚本示例)。

**下载实测影像**　可免费注册 [NASA Earthdata Login](https://urs.earthdata.nasa.gov/)。LAADS 优先使用 `EARTHDATA_TOKEN`，跳转到登录页时也可使用本机 `.netrc`。Earthdata Cloud 使用本机 [`.netrc`](https://urs.earthdata.nasa.gov/documentation/for_users/data_access/curl_and_wget)。公开目录检索、预算预检和本地分析无需登录。

[认证与下载预检](docs/usage.zh-CN.md#注册与下载) · [HDF5 建库与核验](docs/usage.zh-CN.md#从本地文件建库) · [跨批次检索](docs/usage.zh-CN.md#跨批次检索)

## 脚本示例

从快速开始的**模拟批次**读取 32 × 32 窗口。窗口内的 `(16, 16)` 对应原瓦片行列 `(2228, 1438)`。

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

输出 `[0. nan nan]` 和 `1`。第二天只有填补值，第三天质量码为 1。模拟结果与上方纽约实测分开解读。[解码和原始值](docs/metadata.md) · [跨瓦片读取](docs/spatial.md)

## AI Agent

安装后，有终端权限的 Agent 可以调用 `nltgrits`。下面的[预检](docs/usage.zh-CN.md#注册与下载)仅联网查目录、写新清单并检查本地文件。不要提供密码或令牌，下载需另行确认。

> 查询 `h10v04` 瓦片 2024 年 7 月 1 日至 3 日的 VNP46A2 文件，把清单保存到新目录。核对 `data/blackmarble` 中已有的文件，按 100 MiB 预算预检，报告文件数、待下载字节数和可用空间。先不下载影像。

## 文档与引用

**[GRiTS 非商业软件许可 1.0](LICENSE)**　自有代码从本版（`0.1.1`）起免费用于非商业科研、教学和个人项目。**禁止商用及有偿交付**，包括高校承接的有偿委托项目、企业内部商业运营和收费 API。旧版及第三方材料保留原有条款。

[纽约案例与 Notebook](docs/usage.zh-CN.md#纽约案例与文档) · [数据模型](docs/data_contract.md) · [覆盖审计](docs/coverage.md) · [凭据保护](SECURITY.md) · [问题反馈](https://github.com/ottoKae/NTL-GRiTS/issues)

软件引用见 [CITATION.cff](CITATION.cff)，NASA 产品和外部边界数据分别按提供方要求引用。参见[数据来源与 DOI](DATA_ACCESS.md)、[开发指南](CONTRIBUTING.md)和[更新记录](CHANGELOG.md)。
