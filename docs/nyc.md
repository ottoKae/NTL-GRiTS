# 纽约五区夜光时序分析

[仓库首页](../README.md) · [年度窗口](annual.md) · [驱动程序](../examples/nyc.py) · [样点表](../examples/nyc_sites.csv) · [统计内核](../nltgrits/region_stats.py)

本例研究 2024 年内纽约市夜光的空间差异、观测覆盖和月际变化。使用 NASA Black Marble VNP46A2 Collection 002，Suomi-NPP 平台。所有日期为产品标签日，所有辐亮度和差值的单位为 nW·cm⁻²·sr⁻¹。月度结果由每日 A2 统计得到，官方 A3 的算法和分层另见[产品说明](../README.md)。

## 先看什么

1. 打开结果目录的 `viewer.html`。页面内嵌数据，支持浏览器离线使用。默认展示 12 月无雪结果，点击下方区名，或勾选“按行政区选取”后点区内地图。
2. 比较绿色月中位数和蓝色全年固定范围的月中位数。选择“月际配对差”，切换两种质量规则，查看同一批位置的变化。1 月缺少上年 12 月对照。
3. 切换“逐日”，点击任意像元或选取地标，点按曲线定位标签日。键盘方向键可移动自由像元。样点还可选择 3 × 3 或 5 × 5 完整邻域。导出按钮保存当前尺度、位置和质量规则的全年 CSV。
4. 单点日图用不同颜色区分有效反演、其他当日反演和仅有填补。查看完整填补层请用日 CSV。区域日图按当日可用像元统计，和下方覆盖图一起读。

## 输入与复现

按[开发说明](../CONTRIBUTING.md)安装含 `plot` 的环境。复用[年度实验的来源清单](annual.md)以及其中的两个原件根。根目录别名 `new` 和 `pilot` 都直接指向含有 `VNP46A2` 子目录的本地 raw 目录。建库读取一个瓦片的固定切片，2024 年纽约市窗口的原生行列为 `[2172:2292,1368:1524]`。经纬网保持不变。

行政边界来自纽约市规划局 [Borough Boundaries](https://www.nyc.gov/content/planning/pages/resources/datasets/borough-boundaries) 的 [24D 去水域版本](https://s-media.nyc.gov/agencies/dcp/assets/files/zip/data-tools/bytes/borough-boundaries/nybb_24d.zip)，2024 年 11 月发布。归档 SHA-256 为 `4af894b63d444a05932d55f382a4a06fac2d4481247c7759a8162f44a292d077`。选用此版作为全年固定边界。已有转换文件可直接传给分析命令。若自行转换，请在原件目录用 GDAL 处理矢量坐标。

```powershell
ogr2ogr -f GeoJSON -t_srs EPSG:4326 -lco RFC7946=YES -lco COORDINATE_PRECISION=12 boroughs.geojson /vsizip/nybb_24d.zip/nybb_24d/nybb.shp
```

在源码树或解压后的源码包根执行以下命令。将环境变量指向实际输入。输出目录须为新目录。已有本例的 window 及 checksums.json 时可以直接执行 analyze。

```powershell
$py = ".\.venv\Scripts\python.exe"
$year = $env:NLT_YEAR
$pilot = $env:NLT_PILOT_RAW
$boundary = $env:NLT_BOROUGH_GEOJSON
$dest = Join-Path $env:NLT_OUTPUT_ROOT ("nyc-" + [guid]::NewGuid().ToString("N").Substring(0,8))
& $py examples/nyc.py build --manifest "$year/sources.csv" --new "$year/raw" --pilot $pilot --output "$dest/window"
& $py examples/nyc.py analyze --window "$dest/window" --boundary $boundary --output "$dest/results"
```

窗口遵循 `nltgrits-a2-window-v1`，按有源日存七层原值。窗口下的 daily.csv 追溯传统样点与整个矩形的日统计。**行政区数据使用 results 下的表格**。建库逐文件核对 MD5、文件身份与坐标。分析前后核对窗口文件校验表，输出记录窗口、GeoJSON、选点清单与结果的 SHA-256。更换边界时应记录发布版和转换过程，跨次比较前先核对区域分母。

## 口径与限制

- **空间范围**　按经纬网中心点落入的去水域多边形赋码，保留岛屿和洞。边界平局时含西、北，排除东、南。1–5 依次为 Manhattan、Bronx、Brooklyn、Queens、Staten Island，0 为五区之外，包括其他陆地。像元等权，统计量描述典型像元辐亮度，不能解释为总光通量或用电量。
- **样点**　按地标位置预选商业、住宅、机场、港区、公园和海湾各两个示例。样点 ID 仅标识位置，A1、A2 在样点表中指机场两个示例。邻域以中心为原点，保留区界外的邻居。选点位置可与 [24D 邻区数据](https://s-media.nyc.gov/agencies/dcp/assets/files/zip/data-tools/bytes/neighborhood-tabulation-areas/nynta2020_24d.zip)对照。地标名称只用于定位，邻域会混合地物，多个邻域也可能相交。
- **质量**　`hq` 要求校正当日反演有限、非负且强制质量码为 0。有效零保留，填补不参与。另设 `snow_free`，要求 Snow_Flag 为 0，QF_Cloud_Mask 非 65535 且第 10 位为 0。位号从 0 起。两种规则均保留独立的云和水陆诊断，不再按产品水陆码剔除市辖像元。详情见 [NASA Collection 2 指南](https://landweb.modaps.eosdis.nasa.gov/data/userguide/BlackMarbleUserGuide_Collection2.0_20241203.pdf)及 HDF5 变量描述。
- **质量计数**　仅填补指无有效当日反演且官方填补层有效。最长连续无高质量反演计入年首、年尾和无源日。云计数取 QF 第 6–7 位值 2 或 3，水域取第 1–3 位值 2 或 3，沿岸取 5，陆地取 0 或 1，均排除 QF 填充值。雪天数为高质量日内任一雪标为 1 的天数。两标均已知才计算冲突。区域汇总为像元日数，覆盖分母分别为像元数乘日历天数或有源天数。
- **月度与配对**　先求逐像元月中位数，至少 5 个有效日且 1–15 日、16 日至月末均有观测，再对合格位置求中位数。固定集合需 12 个月全部合格。配对差在共同合格位置先逐像元后月减前月，再取中位数，另给 3 和 8 天门槛。两规则比较使用 matched 字段，允许同一位置在两种规则下参加统计的日期不同。缺观测、无共同像元时留空。门槛用于本次探索，单年变化不足以识别多年趋势或因果效应。

## 结果字典

| 文件 | 内容 |
|---|---|
| `grids.npz` | 轴 x、y，区码 codes 和二维质量计数。monthly 为合格月中位数，counts 为门槛前有效天数。二者维度为规则、月、行、列，先 hq 后 snow_free。月下标 0 为 1 月，NaN 表示无估计 |
| `sites.csv`、`site_daily.csv` | 输入坐标、像元中心、窗口零起始行列、邻域区外数及同区码数。逐日原值、官方填补、QA、距最近高质量反演的天数、雪和云标志。无源日原值留空 |
| `quality.csv` | 全市、五区、12 个点及各自两级邻域的计数与覆盖分母。最长缺口给出区域内中位数及最大值 |
| `daily.csv` | region、mode、date 构成行键。无源日 source=False，分位数、有效数留空。有源却无有效像元时 valid=0 |
| `monthly.csv` | median 为当月合格像元的中位数，q25/q75 反映空间差异。daily_q25/daily_q75 反映当月各非空区域日中位数的时间离散。fixed_median 用本规则全年固定集合，matched_fixed_median 用两规则全年共同固定集合 |
| `pairs.csv` | threshold 为门槛。median_change 用本规则相邻月共同像元，fixed_change 用本规则全年集合，matched_change 和 matched_fixed_change 再要求两规则共同合格。配套像元数量见相应 pixels 列 |
| `quality.png`、`districts.png`、`sites.png`、`change.png` | 质量地图、五区日月对比、样点三种尺度对照、11 月至 12 月共同像元差值。样点纵轴用 asinh 变换，刻度保留原单位 |
| `viewer.html`、`run.json` | 离线页面和参数回执。页面统一亮度上限为两规则全窗合格月值 P99 向上取整，差值用相邻月绝对差 P99 对称截色。独立变化 PNG 按所示两个月的市内共同位置定色阶，数值表不截断 |

## 在 Python 中查询

```python
import csv
from pathlib import Path
import numpy as np

root = Path("results")
with (root / "monthly.csv").open(encoding="utf-8") as stream:
    for row in csv.DictReader(stream):
        if row["region"] == "Queens" and row["mode"] == "snow_free":
            print(
                row["month"], row["matched_fixed_pixels"], row["matched_fixed_median"]
            )

with np.load(root / "grids.npz") as g:
    values = g["monthly"][:, 10:12]
    common = (g["codes"] > 0) & np.isfinite(values).all(axis=(0, 1))
    if common.any():
        print(common.sum(), np.median((values[:, 1] - values[:, 0])[:, common], axis=1))
```
