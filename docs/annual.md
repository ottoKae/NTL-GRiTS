# 单瓦片年度实验 · 从 HDF5 到任意像元的日序列

[项目首页](../README.md) · [四产品示例](small_area.md) · [建库](../nltgrits/annual.py) · [统计](../nltgrits/annual_stats.py) · [导出](../examples/annual.py)

给定一年内的 VNP46A2 原件，本例在每一天读取同一个原生像元窗口。通过浏览器选择像元，观察哪些日期有当日反演，哪些日期只有官方填补值。再用共同满足质量要求的像元比较相邻月份。

## 1　准备单瓦片来源表

可用[本地 CMR 清单转换示例](cmr.md)从普通下载清单生成下表。

使用本地已有的 Suomi-NPP / VNP46A2 / Collection 002 文件。可按[下载步骤](download.md)取得 HDF5。纽约实例使用 [NASA CMR](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html) 中 `C3365931269-LAADS` 的 `granules.umm_json` 记录，以生产者文件名 `VNP46A2.A2024*.h10v04.002.*.h5` 选取 2024 年。另按样点和年内时间范围核对。归档记录数、下载成功数和逐像元高质量天数分开检查。

每条 CSV 记录对应一个文件，至少需要以下五列。纽约示例的输入文件位于实验根目录 `sources.csv`。发布目录中的同名文件是带时间下标的追溯表。

| 输入列 | 含义 |
|---|---|
| `relative_path` | `VNP46A2/2024/001/文件名.h5` 形式的完整相对路径 |
| `size_bytes` | CMR `DataGranule.ArchiveAndDistributionInformation` 对应文件的 `SizeInBytes` 整数 |
| `url` | 规范清单前缀 `https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/` 加相对路径。实际传输入口另查下载回执 |
| `md5` | CMR 归档记录中的 MD5。文件长度和该值必须匹配。另算 SHA-256 供本地复核 |
| `origin` | 本地原件根目录别名。同一批实验可以同时读取既有试点和新增目录 |

如果提供 `date`，还会检查它是否与文件名中的标签日相符。每个日期只能有一份来源，产品、年份、瓦片和网格必须一致。程序在读取前检查文件存在和大小。缺少清单中指定的文件会终止运行，不能被解释为目录缺口。

## 2　导出完整结果

在源码树或解压后的源码包根目录，按[开发说明](../CONTRIBUTING.md)安装含 `plot` 的环境。以下 PowerShell 变量分别指向本地实验根和旧原件根。按实际路径设置 `NLT_YEAR` 和 `NLT_PILOT_RAW` 两个环境变量。

```powershell
$py = ".\.venv\Scripts\python.exe"
$root = $env:NLT_YEAR
$prior = $env:NLT_PILOT_RAW
$out = Join-Path $root ("annual-" + [guid]::NewGuid().ToString("N").Substring(0,8))
& $py examples/annual.py --manifest "$root/sources.csv" `
  --root "new=$root/raw" --root "pilot=$prior" `
  --year 2024 --point -74.006 40.7128 --bbox -74.2 40.5 -73.8 40.9 `
  --name "New York" --output $out
```

`--point` 的顺序为经度、纬度，`--bbox` 依次为西、南、东、北。纽约例选中 `h10v04` 瓦片内零起算的 `[2184:2280,1392:1488]`。所选像元中心约为 `(-74.006250,40.714583)`。窗口含水域，统计量仅描述这一矩形范围。

按原始行列读取七个变量，不重投影、不重采样。输出使用全新目录，构建完成后整体改名。输入较大时应缩小窗口，内存估算仅覆盖主要数组，绘图、解压与浏览器载入还需额外空间。该实验仅适合小窗口，跨瓦片数据请用[标准批次读取接口](spatial.md)。

## 3　直接用浏览器换点

用支持 `DecompressionStream` 的浏览器打开 `viewer.html`。影像和绘图脚本已内嵌，可离线查看。

1. 选择月份，点击地图上的任意像元，也可聚焦地图后用方向键逐像元移动。右侧全年统计和曲线同步更新。
2. 切到“当日反演”或“当日质量”，用滑块选日。点按曲线也能调到相应日期。选择“放大所选月”查看相近日期。取消勾选“仅填补”可隐藏填补点。
3. 导出当前像元的全年 CSV。即使放大单月，导出仍保留全部日历日。图表中的空白、有效零和官方填补各有不同含义。

月图根据逐日 A2 自行汇总。NASA 发布的 A3 和 A4 使用各自的科学算法，读取方式见[四产品示例](small_area.md)。地图色阶统一截到全年度合格月值的第 99 百分位，截顶不改变 CSV 或 Zarr。全部月值为空或零时，交互地图回退到日反演色阶。

## 4　用 Python 读取指定像元

`cube.zarr` 的三个维度为 `time, y, x`。时间维只保存有原件的日期。`daily.csv` 使用完整日历。设置 `$env:NLT_RESULT = $out` 后运行下面的 Python 代码。

```python
import json
import os
from pathlib import Path

import numpy as np
import xarray as xr
from nltgrits.blackmarble import RAD, QA, high_quality

root = Path(os.environ["NLT_RESULT"])
pos = json.loads((root / "window.json").read_text(encoding="utf-8"))["point"]
with xr.open_zarr(root / "cube.zarr", consolidated=False, mask_and_scale=False) as ds:
    p = ds[[RAD, QA]].isel(y=pos["window_row"], x=pos["window_col"]).load()
    high = high_quality(p[RAD].values, p[QA].values)
    print(ds.sizes, int(high.sum()))
    print(
        np.column_stack(
            (
                p.time.values[high].astype("datetime64[D]").astype(str),
                p[RAD].values[high].astype(str),
            )
        )[:5]
    )
```

`x,y` 表示中心坐标，`source_lon,source_lat` 保存原件轴。原始编码、填充值、比例因子及单位均保留在变量属性中。`nltgrits-a2-window-v1` 是窗口衍生格式，宽高和仿射变换描述窗口，`source_grid_id` 追溯完整瓦片。勿作为完整瓦片传给 `open_tile`。

## 5　如何复核结果

| 文件 | 判读与复核 |
|---|---|
| `window.json`、`sources.csv` | 核对网格、切片、清单摘要、标签日、来源名、生产时刻、归档校验值、SHA-256 和 `time_index` |
| `daily.csv`、`series.png` | 查看样点及全窗日统计。`source=False` 表示输入清单中没有该日，原始字段留空。`source=True` 且 `ntl` 为空时，查 `ntl_gap_filled` 与质量字段 |
| `daily_pairs.csv` | 按相邻日历日比较。`unpaired_change` 是各自高质量集合中位数之差。`median_change` 是两日都高质量的每个像元先作差再取中位数。两种口径可异号 |
| `monthly.csv`、`months.png` | 先求每个合格像元的月中位数，再对这些像元等权取中位数。`hq_fraction_calendar` 按像元数乘日历天数计算分母，`hq_fraction_source` 使用像元数乘有文件天数。`eligible_fraction` 按全窗像元数计算 |
| `pairs.csv`、`comparison.png` | `median_change` 为共同合格像元各自后月减前月的差值中位数。另列共有像元数、占比、两个月在共同范围内各自的中位数。比较 3、5、8 天三种阈值 |
| `anomalies.csv` | 逐日记录样点可否评分、基线样本数、中位数、MAD、标准化偏离及候选标记。`candidate` 为空表示无法评估 |
| `run.json` | 记录软件版本、统计与显示参数，`outputs` 为生成该报告前的文件摘要 |
| `checksums.json` | 完整窗口及报告的校验表，可用 `examples/point_timeseries.py` 和 `examples/region_timeseries.py` 直接读取。早期报告可按 `run.json.outputs` 只读复核 |

本例辐亮度以 nW·cm⁻²·sr⁻¹ 表示。高质量指有限、非负的当日反演，且 `Mandatory_Quality_Flag == 0`。其他反演、仅填补和两层均缺测单列。该规则没有追加独立的雪、云或水体筛选。CSV 原值列保留所有有限的非填充值，负数不计入有效反演。年度日、月中位数和配对差使用双精度计算。

**月度筛选**采用探索性门槛。像元当月至少 5 个高质量日，且 1–15 日与 16 日到月底都有高质量反演。阈值敏感性检查仍使用相同的上下半月约束。共同像元集合随月份对而变。若没有交集，配对变化留空。单年结果只能描述年内差异，无法建立多年季节规律。

**异常筛查**仅对高质量样点执行。基线取本年度内前后各 28 个日历日，排除当天。要求至少 10 个高质量参考日，且前后均有样本。用参考值的中位数 `m` 与绝对偏差中位数 `MAD`，计算 `z = (x − m) / (1.4826 × MAD)`。当 `MAD > 0` 且 `|z| > 3.5` 时列为候选。未达参考日数、单侧基线及零 MAD 分别记录原因。该筛查使用后续观测，适合回顾性复核。候选值应结合邻近像元、质量标志和外部证据核实，不能直接归因于停电或其他事件。
