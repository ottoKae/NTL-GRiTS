# 原生网格、时间与数据目录约定

本文对应 `nltgrits-native-v3` 批次与 `nltgrits-index-v1` 索引。网格示例和四类产品含义见 [README](../README.md)，字段依据见 [NASA Black Marble Collection 2 用户指南](https://ladsweb.modaps.eosdis.nasa.gov/api/v2/content/archives/Document%20Archive/Science%20Data%20Product%20Documentation/Black-Marble_v2.0_UG_2024.pdf) 第 5 节及附录 A–D。另见[实测记录](plans/202612250010_real_pilot.md)。

## 源文件与时间

1. 入口是 UTF-8 CSV，允许 BOM，表头固定为 `relative_path,size_bytes,url`。路径形如 `VNP46A2/2024/183/VNP46A2.A2024183.h10v04.002.YYYYDDDHHMMSS.h5`。最后的占位符表示实际生产时间。URL 前缀限定为 `https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/`。归档集为 5200，产品集合为 002。
2. 平台为 `SUOMI-NPP`。校验 `ShortName`、`VersionID`、`PlatformShortName` 与 `LocalGranuleID`。起止日期来自 `RangeBeginningDate` 与 `RangeEndingDate`，均含端点。生产时刻来自文件名的 UTC 秒。若存在 `ProductionTime`，则按秒核对。生产日期不可早于覆盖末日。
3. A1/A2 按日，A3 按自然月，A4 按自然年检查冲突。标签必须落在对应日历期内，为覆盖首日或期首日。实际覆盖可短于整月或整年。CLI 的起止日期始终筛选**文件标签日**。如需判断一段时间是否与合成期相交，先搜索覆盖相关月份或年份的全部标签，再按 `range_start`、`range_end` 判断。
4. 单批限定一个产品、同一自然年。每块瓦片按标签日升序写入。某天没有文件时不插入时间层。若多个来源指向同一瓦片的同一期，先拆分批次。索引列出全部候选，查询像元或窗口时检测重复，禁止自动择新。

## 空间与值

- 原生网格为北向上的 15″ 经纬网。零起算的全球行列形状为 `(43200,86400)`，瓦片形状为 `(2400,2400)`。EPSG:4326 的 x 轴使用经度，y 轴使用纬度。`transform` 按 `[1/240,0,west,0,-1/240,north]` 存储，指向西北角。
- `source_registration` 标识原始坐标位置。v3 保存原文件的 `source_lon(x)`、`source_lat(y)` 和用于查询的中心坐标 `x`、`y`，均为 float64。`upper_left` 要求四个边界属性完整正确，两条轴均从西北角起算。中心坐标由瓦片边界与行列号推得。`center` 要求两条轴均指向中心，直接沿用源轴。整条向量按绝对容差 10⁻⁶ 度核对。仅一轴偏移、边界冲突或间距错误会中止写入。原始像元保持同行同列。
- 原始质量层可使用 `Flag, no units`、`flag, no units` 或 `class flags`，按质量字段语义核对并保留实际单位字符串。辐亮度等物理单位的 SI 前缀仍区分大小写。
- 在同一完整瓦片或跨批次查询中，仅对 A1 的 8 个已知 `QF_*` 字段允许已实测的 `flag, no units` 和 `class flags` 两种标记互换。混合时保留首期 `source_units` 与按时间排列的 `source_units_by_time`，后者也参与存储签名。逐期核验以原始字符串为准。点查询给出当期标记，窗口额外提供 `source_units(time,tile)`。新旧 A1 只在验证完整签名后比较规范化的字段，其他参数仍需精确匹配。
- `grid_id` 由格式标识与两条实际坐标轴的小端 float64 字节计算。跨期同瓦片须完全匹配。同网格的跨瓦片切片按整数行列组合，换日线窗口按自西向东顺序返回。详见[窗口约定](spatial.md)。
- 输入组为 `HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields`。`lat`、`lon` 分别对应 y、x。时间为距 1970-01-01 的整数日数。每个科学变量是原始类型的三维 `(time,y,x)` 数组，Zarr v3 采用 `(1,600,600)` 块和 `(1,2400,2400)` 分片，使用无损 Zstd 压缩。
- `open_tile` 返回未经缩放的原值。先按源类型识别 `source_fill_value`，再根据 `source_scale_factor`、`source_offset` 和 `source_units` 解释数值。位标志保留整数位。原始填充值、有效零和有效性判断分开处理。字段级类型和编码校验详见 [blackmarble.py](../nltgrits/blackmarble.py) 及[独立预期值](../tests/test_science.py)。
- 从 0.1.0rc8 起新瓦片在根组写入 [nltgrits-metadata-v1](metadata.md)。原生存储仍为 v3。使用 `inspect` 查字段和时间界限，使用 `open_decoded_tile` 惰性读取物理量。两者兼容此前没有描述信息的 v3 瓦片。

| 产品 | 核验范围 |
|---|---|
| A1 | 至少包含 `DNB_At_Sensor_Radiance`、`UTC_Time`、`QF_DNB`、`QF_Cloud_Mask`。检查已识别的角度、月光、热红外等编码。保留满足维度和编码要求的其他数值层。四个必需字段通过不代表所有可选字段都出现 |
| A2 | 必需 7 层。两层辐亮度 float32，填充值按 float32 的 −999.9 解释。月球辐照度 uint16，填充 65535，比例 0.1。强制质量、距上次高质量反演天数、雪况均为 uint8，填充 255。云掩码 uint16，填充 65535 |
| A3、A4 | 必需 26 层。六种角度与雪况组合均保留 float32 辐亮度和标准差、uint16 观测数、uint8 质量，另存 uint8 平台和水陆标志。观测数 0 与填充值 65535 分开 |

A2 的高质量统计只用有限且非负的当日反演和强制质量 0。云、雪、最近反演和官方填补值均可单独读取。额外筛选或自行计算的合成结果需记录为单独的派生产品。

## 文件关系与兼容性

| 位置 | 内容及不变量 |
|---|---|
| 批次 `selection.json`、`inventory.csv` | 选择范围、格式、软件版本、选中清单统计、排序路径与大小摘要、重放 CSV 的 SHA-256。排序键是瓦片和标签日 |
| 瓦片 `catalog.parquet` | 每个源一行。`item_id` 为原文件名。`source_path`、`source_url`、`source_bytes`、`source_sha256` 标识来源。`date` 为标签日，`range_start`、`range_end`、`produced_at` 另存。`algorithm` 保留源算法标记 |
| `cube.zarr`、`checksums.json` | `zarr_path` 相对批次根，`time_index` 在本瓦片内从 0 连续编号。`processing_signature` 由格式版本、产品、集合和各层类型与编码计算。校验表列出瓦片内除校验表自身外的全部文件 |
| 批次根 `catalog.parquet` | 发布标记，内容等于按瓦片拼接的子目录。A2 逐行记录有限非负反演数和高质量数。完整性检查见 [verify](verification.md) |
| 索引 `release.json`、`index.parquet` | 保存构建软件版本、行数、校验模式、批次目录哈希和索引哈希。索引每行指向一个来源，`batch_path` 相对于索引的父目录，`period` 为日历期首日。查询检查索引和命中批次的根目录摘要 |

新建索引在 `release.json` 中汇总以下四项。统计按年读取已写入的索引，保留全部候选及其批次路径。

| 字段 | 统计口径 |
|---|---|
| `rows` | 所有批次的候选行总数 |
| `unique_sources` | 按 `(source_path, source_sha256)` 去重后的来源数。相同路径下内容不同的文件分别计数 |
| `duplicate_rows` | 同一来源多次收录产生的额外行数，等于 `rows - unique_sources` |
| `conflicting_periods` | 含两个或以上不同来源的 `(product, tile_id, period)` 组合数。每个组合只计一次 |

例如同一 A3 瓦片同月有两个来源，其中一个来源在两个批次中重复出现，则共 3 行、2 个来源、1 条重复行、1 个冲突期。即使只有重复行且冲突期数为零，点查和窗口读取仍会拒绝重叠的候选。早期 `nltgrits-index-v1` 缺少后三项时可照常查询，缺失的统计量视为未知。

v1 和 v2 批次只读，按其原始约定将 `x`、`y` 直接作为中心。v2 有完整时间字段和冻结的 CSV。v1 缺少覆盖首日和生产时间列，入索引时以空值表示，核验使用旧版路径与大小摘要。版本参与处理签名。同一条查询序列要求编码一致，A1 原生 v3 仅允许上述已核验的质量标记别名差异。需要统一格式时，用原件在新路径重建 v3，再核对两版的坐标、值、质量和来源。保留旧批次与旧索引以便回退。
