# 从单年 A2 到五年月序列

[项目首页](../README.md) · [2024 年五区窗口](nyc.md) · [三次候选观测](events.md) · [趋势估计的假设](trends.md) · [统一入口](../examples/nyc_multiyear.py)

## 最短使用路径

直接打开结果中的 `viewer.html`。页面离线运行，支持选择像元、行政区、A3 月合成或 A4 年合成。用曲线、滑块切换期次，查看辐亮度、同比差值、五年斜率和有效月数。地图上方向键移动一个原生像元。区域表使用各自的完整支持集，像元斜率图只显示同时满足 A3 和 A4 对照条件的位置。选择“导出序列 CSV”获取所在分组的全部 60 个月或 5 个年度。像元 CSV 在没有合格辐亮度时仍保留可用的质量码与观测数。

同一批数据还可以从 Notebook 进入。建议按 [质量](../notebooks/01_quality.ipynb)、[点序列](../notebooks/02_point_series.ipynb)、[行政区与自选范围](../notebooks/03_region_series.ipynb)、[产品比较](../notebooks/04_product_comparison.ipynb)、[五年分析](../notebooks/05_trends.ipynb) 的顺序阅读。安装 `.[analysis,notebooks]`，设置 `NLT_ROOT` 为共同的本地数据根目录。示例读取根目录下 `20261225-nyc-boroughs` 和 `20261225-nyc-multiyear`，可修改首个代码单元中的路径。提交的 Notebook 为空白输出模板，真实运行结果与数据包分开验收。

## 1　来源与时段

单瓦片 `h10v04`，Suomi-NPP，Black Marble Collection 002。2024 年 24D 边界全年固定并用于五年对照。不同平台、不同集合号、正射重投影数据和外推值不混入该实验。物理量定义见 [NASA Black Marble Collection 2 用户指南](https://landweb.modaps.eosdis.nasa.gov/data/userguide/BlackMarbleUserGuide_Collection2.0_20241203.pdf)。

| 输入 | 选取范围 | 用途 |
|---|---|---|
| VNP46A2 | 2024 年供本次使用的 340 个有源日，沿用完整五区窗口 | 日序列、无雪统计、事件候选和产品对照 |
| VNP46A1 | 2024 年 9 月 15 日、10 月 6 日和 11 月 13 日 | 原始观测时刻、传感器处辐亮度、质量与观测几何 |
| VNP46A3 | 2020 年 1 月至 2024 年 12 月，60 个标签 | 月度对照、季节分解、同月跨年变化 |
| VNP46A4 | 2020 至 2024 年，5 个年度标签 | 年度对照和同位置五年变化 |

先按 [2024 年窗口实验](nyc.md) 准备 A2 的 `window` 和 `boundary/boroughs.geojson`。另外三类产品用 [CMR 检索接口](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html) 查询 LAADS 的版本 2 数据。按生产者文件名和空间时间条件交叉核对。实验清单 `inputs/sources.csv` 保留产品名称、CMR 记录、标准 LAADS 路径、标签日、大小、原件 MD5 和根目录别名，下载方法见[目录和下载](download.md)。[清单转换示例](cmr.md)可按原件文件名合并这些字段。下载器使用三列投影 `relative_path,size_bytes,url`。全表用于离线运行，文件名中必须有正确的产品、年积日、瓦片、集合号和生产时刻。

- `product`、`date` 分别为产品名和 ISO 日期，月和年使用期首标签。每个产品、标签组合恰好一份。清单含 68 个位置，不是 68 个新的下载任务。
- `origin` 为 `pilot` 或 `new`，两个原件根下均按 `产品/年/年积日/文件名.h5` 组织。复用 2024 年 7 月 A3 和 2024 年 A4。
- `size_bytes` 是归档字节数，`md5` 是原件校验值。程序核对文件身份、原生坐标、时期、变量编码、MD5 与读前读后 SHA-256。清单缺期或同一时期重复会终止。单个像元缺测保留。
- 窗口的 `time` 以 1970-01-01 以来的整数天存储，标签时间与原件 `range_start`、`range_end` 分列。用 `VNP46A1`、`VNP46A3`、`VNP46A4` 分目录保留各自的 `sources.csv` 和 `cube.zarr`。窗口格式为 `nltgrits-period-window-v1`，不应传给完整瓦片的读取函数。A2 仍使用已有的 `nltgrits-a2-window-v1`。
- 每个产品的科学变量单独存为 `(time,y,x)`，保留源数据类型、比例因子、填充值、原始经纬度轴和中心轴。覆盖范围为原生行列 `[2172:2292,1368:1524]`，保持 120 行 × 156 列。A3/A4 保留六类角度与雪况组合，分析只选 `AllAngle_Composite_Snow_Free`，要求辐亮度有限且非负、`_Quality == 0`、`1 <= _Num <= 65534`。不要把不同角度组的观测数直接相加。

## 2　一条命令运行全部分析

三个 A1 原件的质量图层存在两种无量纲标记写法。只对已通过 Collection 002 编码检验的 A1 `QF_*` 图层允许 `class flags` 和 `flag, no units` 两种等价写法。出现差异的图层在 `source_units_by_time` 逐期保存原文，`source_units` 取首期。任何数值编码变化或其他单位差异均拒绝合并。

在源码树或解压的源码包根目录安装 `.[analysis]`。以下命令只读本地输入，结果目录必须使用新路径。先将 `NLT_ROOT` 指向本地实验数据的共同根目录。

```powershell
$py = ".\.venv\Scripts\python.exe"
$root = $env:NLT_ROOT
$city = Join-Path $root "20261225-nyc-boroughs"
$long = Join-Path $root "20261225-nyc-multiyear"
$inputs = Join-Path $long "inputs"
$pilot = Join-Path $root "20261224-native-pilot/raw"
$run = Join-Path $long ("replay-" + [guid]::NewGuid().ToString("N").Substring(0,8))
& $py examples/nyc_multiyear.py --manifest "$inputs/sources.csv" `
  --new "$inputs/raw" --pilot $pilot --window "$city/window" `
  --boundary "$city/boundary/boroughs.geojson" --output $run
```

运行记录 `run.json` 保存产品、时期、源文件大小、算法版本、图层数量、软件与输入摘要、输出 SHA-256。复算前检查来源表和时间轴，最终通过新目录发布。窗口数据不写回 HDF5。命令默认严格复现本实验，缺少其他年份时仍可独立运行单年分析。

## 3　从已有结果复用某一步

点和区域工具只需带校验表的 A2 窗口。两条复算命令使用本地发布结果的 `run.json` 及全部附属文件，先检查完整性。可把下方 `$long/results` 换成上一步的 `$run`。字符串路径均按实际数据根展开。

```powershell
$dst = Join-Path $long ("queries-" + [guid]::NewGuid().ToString("N").Substring(0,8))
& $py examples/point_timeseries.py --window "$city/window" --point -73.9851 40.7580 --output "$dst/point"
& $py examples/region_timeseries.py --window "$city/window" --bbox -74.05 40.68 -73.90 40.80 --output "$dst/region"
& $py examples/product_comparison.py --report "$long/results" --window "$city/window" --output "$dst/products"
& $py examples/trend_analysis.py --report "$long/results" --output "$dst/trends"
```

点按经度、纬度选取包含该坐标的像元。矩形按西、南、东、北输入，按中心落入规则选取，包含西、北边界，保留水域。任意布尔掩膜的示例见第三本 Notebook。日表、月表、相邻月配对、单像元观测原值和质量标志可追溯到窗口来源表。

## 4　怎样解读跨产品差异

所有辐亮度及其差值的单位为 nW·cm⁻²·sr⁻¹。官方合成和自行统计来自相关观测，不能当作独立地面真值。表中样本量以位置计，像元等权。

1. **A2 与 A3。** 每个月先按高质量日和双标无雪高质量日分别计算平均数、中位数。各像元每月至少 5 个有效日，1–15 日及 16 日至月底均有观测。两套规则用共同合格且 A3 有效的像元。高质量全部日期允许包含雪况，作为敏感性对照。
2. **A2 与 A4。** 只纳入两种规则 12 个月均合格且 A4 有效的位置。逐像元汇集全年有效日再计算年平均数与年中位数，观测密集的月份可贡献更多日值。
3. **A3 与 A4。** 只纳入 12 个月 A3 与全年 A4 均合格的位置。分别用等月权和 A3 官方观测数加权合成年平均值。两种 A3 方法使用相同位置，但与 A2 方法的空间分母可能不同。
4. **评价。** `consistency/agreement.csv` 逐月逐区域给出有效位置数 n、平均有符号差 Bias、平均绝对误差 MAE、均方根误差 RMSE、Pearson 相关和两侧区域中位数。差值按派生结果减官方合成。空集不计算误差，常量或不足两个样本时相关留空。`consistency/derived.npz` 的 A2 数组第 0–11 层为各月，第 12 层为全年。`consistency/consistency.png` 用统一符号绘制对照图。
5. **独立问题。** [事件复核](events.md)使用当日质量与观测条件。[趋势分析](trends.md)使用同月跨年比较和固定位置敏感性，并区分描述性变点与确定事件。单年异常、跨产品误差和五年斜率回答不同问题。
