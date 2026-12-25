# 纽约夜光实例 · 从单个像元到区域时间序列

2024 年 7 月 3 日，纽约样点的 A2 官方填补层显示 185.145 nW·cm⁻²·sr⁻¹。当天这个像元缺少校正反演，因而不能把这个值当成当天亮度上升的证据。同一时间，周围 9,216 个像元中仍有 2,833 个高质量反演。下面用三个例子复查这两个结果。

[项目首页](../README.md) · [数据提取](../nltgrits/small_area.py) · [绘图与导出](../examples/small_area.py) · [实样基线](plans/202612250200_small_area_examples.md)

## 准备已有的本地索引

在仓库或解压后的源码包根目录运行。以下命令使用 PowerShell 和 Python 3.12。将 `$index` 指向已有的索引目录，其中应有 `release.json` 和 `index.parquet`，并保留索引与各批次之间的相对位置。软件包不附带卫星影像。本页的读取和绘图命令只访问本地文件。

```powershell
$py = ".\.venv\Scripts\python.exe"
$index = "outputs/release-02"
$env:NLT_INDEX = $index
```

如果尚未建环境，在项目根执行 `uv venv --python 3.12 .venv`。用 `uv pip install --python $py -e ".[plot]"` 安装项目及可选的 Matplotlib。只运行前两个例子时可省去绘图依赖，改用 `uv pip install --python $py -e .`。

## 示例一　查一个点的每日反演

```powershell
& $py -m nltgrits point --index $index --product VNP46A2 --lon -74.006 --lat 40.7128 --start 2024-07-01 --end 2024-08-01 --verify
```

纽约试点返回 5 行，覆盖 7 月 1、2、3、31 日和 8 月 1 日。`ntl` 为当日反演，`ntl_gap_filled` 为官方填补层。空字段表示缺测，数值 0 可以是有效观测。7 月 3 日与 31 日的 `ntl` 为空。其他 27 天在这个样本中没有文件，输出不插入这些日期。此处不能推断 NASA 是否发布了对应文件。

样点位于 `h10v04` 的第 2228 行、第 1438 列，从零计数。像元中心约为 `(-74.006250, 40.714583)`。图上的圆圈标注这个中心。

## 示例二　用 Python 核对同一点的三层数据

在上述 PowerShell 会话中运行 `& $py` 进入 Python，执行下段代码。若在别处运行，请先设置 `NLT_INDEX` 或直接传入索引路径。`read_window` 每次读取一个变量。三个数组只有在时间、坐标与来源都一致时才能逐像元组合。

```python
import os
from datetime import date

import numpy as np

from nltgrits.blackmarble import RAD, GAP, QA
from nltgrits.catalog import indexed_batches
from nltgrits.cube import point
from nltgrits.small_area import classify
from nltgrits.spatial import read_window

dates = dict(start=date(2024, 7, 1), end=date(2024, 8, 1))
batches = indexed_batches(os.environ["NLT_INDEX"], "VNP46A2", tiles=["h10v04"], **dates)
box = dict(west=-74.2, south=40.5, east=-73.8, north=40.9)
layers = [read_window(batches, variable=v, **box, **dates) for v in (RAD, GAP, QA)]
for other in layers[1:]:
    for key in ("time", "x", "y", "tile", "item_id", "source_sha256"):
        np.testing.assert_array_equal(layers[0][key].values, other[key].values)

rad, gap, qa = [
    ds[v].where(ds.valid).values for ds, v in zip(layers, (RAD, GAP, QA), strict=True)
]
status = classify(rad, gap, qa)
rows = point(batches, -74.006, 40.7128, **dates)
print(rad.shape, (status == 0).sum(axis=(1, 2)))
sample = next(r for r in rows if r["date"] == "2024-07-03")
t = layers[0].get_index("time").get_loc(sample["date"])
assert sample["ntl"] is None and np.isnan(rad[t, 44, 46])
assert gap[t, 44, 46] == sample["ntl_gap_filled"]
assert status[t, 44, 46] == 2
```

该试点返回 `(5, 96, 96)`。五个标签日的高质量像元数依次为 7,509、7,503、2,833、4,074、8,839。`valid` 只屏蔽填充值和非有限值。`classify` 区分以下四种状态，先判断是否有当日反演，再判断是否仅有填补。

| 编号 | 区域表字段 | 判据 |
|---:|---|---|
| 0 | `hq` | 有限非负的当日反演，强制质量为 0 |
| 1 | `other` | 有限非负的当日反演，强制质量为其他值或缺测 |
| 2 | `gap_only` | 无有效当日反演，官方填补层有限且非负 |
| 3 | `missing` | 两层均无可用值 |

窗口使用 EPSG:4326，以 15″ 像元中心取值，西、北界包含，东、南界排除。瓦片内切片为 `[2184:2280, 1392:1488]`，因此样点在窗内的行列为 `(44, 46)`。换窗口时不要沿用这组下标。可通过 `extract` 返回值的 `meta["point"]` 查找 `window_row` 和 `window_col`，详见[提取代码](../nltgrits/small_area.py)。

## 示例三　一次导出四产品地图与时序

回到 PowerShell。输出目录必须是新路径，已有目录会被拒绝。

```powershell
$out = Join-Path "outputs" ("nyc-" + [guid]::NewGuid().ToString("N").Substring(0,8))
& $py examples/small_area.py --index $index --output $out --name "New York" `
  --point -74.006 40.7128 --bbox -74.2 40.5 -73.8 40.9 `
  --start 2024-07-01 --end 2024-08-01 --month 2024-07 --year 2024
```

`--point` 按经度、纬度传入，`--bbox` 按西、南、东、北传入。`--start` 同时指定 A1 和 A2 总览图日期。`--end` 为 A2 日历终点，含当天。`--month` 与 `--year` 独立选取完整的 A3 月合成和 A4 年合成，二者使用全角度、无雪组。`--name` 是可选的简短图面地名，换区域时一并修改或省略。

| 输出 | 使用方法 |
|---|---|
| `products.png` | 阅读四产品空间格局。先看各自的覆盖期。A1 是传感器处的辐亮度，A2 为校正反演，A3 和 A4 为官方合成，不可将四图当成相邻四天 |
| `a2_slices.png` | 上排是当日反演，下排是上述四类状态。列按实际标签排列，列间距不代表经过的天数 |
| `a2_series.png` | 横轴按真实日历排布。实心圆为高质量反演，空心圆为其他反演，叉号表示仅有填补。灰带是本地缺文件的日期。高质量像元数为零时，区域中位数留空，占比标为零 |
| `a2_point.csv` | 与示例一点查字段一致。查看 `mandatory_qa`、`cloud_mask`、`snow_flag` 和 `latest_hq_days` 可追查观测条件 |
| `a2_region.csv` | `retrieved = hq + other`。`hq_fraction = hq / pixels`。`hq_median` 为当天高质量像元的等权中位数。窗口包括水域，覆盖范围按天变化 |
| `products_at_point.csv` | 四个产品各一行。`raw` 与 `units` 保留原值和源单位。A1 另列 UTC 小时、DNB 与云标志。A2 的 `quality` 为强制质量，A3/A4 的 `quality` 与 `num`、`std` 分别为合成质量、观测数和标准差 |
| `run.json` | 包含软件版本、索引摘要、所选来源、中心位置、实际像元边界、行列切片、时间、质量规则、色阶及其余六个文件的 SHA-256 |

地图北向上，保留原生网格。四产品总览和 A2 切片各自使用共享色阶，通常截到本组有效值的第 99 百分位。色阶只影响显示。表格保留未截顶数值，CSV 中的辐亮度统一按 nW·cm⁻²·sr⁻¹ 解读。本例所选辐亮度层的比例为 1，偏移为 0。

### 调整范围与解释限制

示例三要求样点及其像元中心位于窗口内，四产品共享一块原生瓦片，起日存在 A1、A2，且指定月、年有完整合成。遇到来源冲突会报错。需要跨瓦片或不完整时段时可用[通用窗口读取接口](spatial.md)。主数组预估超过 512 MiB 时应缩小日期或窗口。绘图画布和解压缓冲另占内存，切片图建议选少量日期。

本例用于检查时间序列取值与质量信息。仅有 5 个文件日期和 3 次样点高质量反演，无法据此判断纽约整月趋势，也不能用窗口统计代表纽约行政区。
