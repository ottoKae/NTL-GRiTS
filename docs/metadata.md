# 整瓦片元数据与变量字典

[首页](../README.md) · [存储契约](data_contract.md) · [原件核验](verification.md) · [质量标志的机器可读定义](../nltgrits/metadata.py)

## 先选读取方式

| 任务 | 入口 | 返回值 |
|---|---|---|
| 查产品、单位、标签、时间跨度、块大小 | `nltgrits inspect BATCH --tile h10v04` | JSON，默认只读目录、坐标和元数据 |
| 核对源文件、位运算、复现生产结果 | `nltgrits.cube.open_tile` | xarray Dataset，数据类型和填充值与 HDF5 相同 |
| 读取按物理单位表达的变量 | `nltgrits.metadata.open_decoded_tile` | 惰性解码的 xarray Dataset，质量标志保留原始整数 |
| 检查已写入文件 | 上述命令的 `--verify` 或 Python 的 `verify=True` | 读取校验表，重新计算瓦片所有文件的 SHA-256，并比较瓦片与批次目录 |
| 逐值对照 HDF5 | `nltgrits verify BATCH --raw-root RAW` | 核对原始数据、时间、坐标、质量与来源，逐条带比较 |

示例直接使用 [离线示例](../examples/offline.py) 生成目录下的 `batch`。将 `batch` 换成任意已提交的完整 A2 批次即可重用。

```python
from nltgrits.blackmarble import QA, RAD, high_quality
from nltgrits.metadata import inspect_tile, open_decoded_tile

batch = "demo/batch"
info = inspect_tile(batch, "h10v04")
print(info["profile_origin"], info["time_bounds_utc"])
print(info["variables"][QA]["flag_meanings"])
with open_decoded_tile(batch, "h10v04", verify=True) as ds:
    pixel = ds.isel(y=2228, x=1438)
    rad = pixel[RAD].values
    qa = pixel[QA].values
    print(rad, qa, high_quality(rad, qa))
```

合成示例的辐亮度为 `[0, NaN, 8]`，强制质量码为 `[0, 255, 1]`。第一个值为有效零，第二天的官方填补不会替代当日反演，第三天仍保留低质量反演。解码只处理单位与缺失值，是否排除雪、云和低质量由调用者决定。

## 写入与兼容

新建的 `nltgrits-native-v3` 完整瓦片将 `nltgrits-metadata-v1` 保存在 `cube.zarr/zarr.json` 的组属性中。读取以前生成的 v3 数据时，`inspect_tile` 和 `open_decoded_tile` 用已有目录推导描述，`profile_origin` 分别以 `stored`、`derived` 区分实际写入和读取时推导。已有批次保持只读，重放复用不会回填这些属性。v1、v2 仍用 `open_tile` 读取原值。裁剪的纽约实例有[单独的窗口格式](multiyear.md)。

| 位置 | 内容 |
|---|---|
| 根组 | `product`、`platform`、`collection`、`tile_id`、`grid_id`、`crs`、`transform`、像元数、`source_registration`、`schema_version` 和 `processing_signature` |
| 根组扩展 | `metadata_profile`、`title`、`software_version`、`history`、`references`、四个 `geospatial_*` 外边界、`time_role`、`time_bounds_utc`、`time_bounds_convention` 和 `variable_metadata` |
| 变量属性 | `dtype`、`source_fill_value`、`source_scale_factor`、`source_offset`、`source_units`。A1 混合质量标签另存 `source_units_by_time` |
| 变量字典 | `long_name`、`role`、`units`，分类码和位域按需附 `flag_values`、`flag_masks`、`flag_meanings`。`inspect` 将变量描述和存储编码合并，并给出维度、形状、块和分片 |
| 时间及来源 | 每个时间层通过 `time_index` 关联旁边的 `catalog.parquet`，记录原始文件、标签、实际覆盖、算法、生产时间和 SHA-256 |
| 解码视图 | `spatial_ref` 表示 EPSG:4326，变量通过 `grid_mapping` 引用。`x`、`y` 为中心，`source_lon`、`source_lat` 为源轴。`time_bounds(time,bounds)` 是 UTC 日期半开区间 |

时间界限由原件起始日与结束日加一天组成，按 UTC 零时解释。例如实际覆盖 1 月 3 日至 19 日的月合成，时间界限是 1 月 3 日至 20 日（不含 20 日）。标签日可以仍是 1 月 1 日。缺文件的日期不补零，缺测像元不会使时间层消失。`search` 的选取条件基于标签日期。

原值存储不在数组上重复声明一套自动缩放属性。解码器将已知测量层的源编码映射到 `_FillValue`、`scale_factor` 和 `add_offset`，由 xarray 在读取时先掩膜、再执行 `raw × scale + offset`。返回值不需要第二次缩放。`role=code` 的整数码及 `role=unclassified` 的额外层保留原值，先排除 `source_fill_value` 再解释标志。单独使用 `xarray.open_zarr` 时需显式处理源属性，详见 [xarray 读取规则](https://docs.xarray.dev/en/stable/generated/xarray.open_zarr.html)。描述字段参照 [CF 对标志的约定](https://cfconventions.org/Data/cf-conventions/cf-conventions-1.11/cf-conventions.html)，本库未声明通过完整 CF 合规认证。

## Collection 002 变量

以下是已识别字段。类型、缺失码和比例取自实际 HDF5，经[编码表](../nltgrits/blackmarble.py)核对。产品及标志定义见 [NASA Black Marble C2 用户指南，第 5 节和附录](https://landweb.modaps.eosdis.nasa.gov/data/userguide/BlackMarbleUserGuide_Collection2.0_20241203.pdf)。A1 可选层可能缺少，请以实际 `inspect` 输出为准。

| 产品 | 名称或展开规则 | 解码含义 |
|---|---|---|
| A1 | `DNB_At_Sensor_Radiance` | 传感器处辐亮度，nW cm⁻² sr⁻¹ |
| A1 | `UTC_Time`、`Granule` | UTC 小时与所选输入颗粒编号 |
| A1 | `Moon_Illumination_Fraction`、`Moon_Phase_Angle`、`Glint_Angle` | 月面照亮百分比、月相角和耀斑角，角度为度 |
| A1 | `Lunar`、`Sensor`、`Solar` 分别加 `_Azimuth` 或 `_Zenith` | 方位角、天顶角，单位为度 |
| A1 | `Radiance_M10`、`Radiance_M11` | 光谱辐亮度，W m⁻² μm⁻¹ sr⁻¹ |
| A1 | `BrightnessTemperature_M` 加 12、13、15、16 | 亮温，K |
| A1 | `QF_DNB` 和 `QF_VIIRS_M` 加 10、11、12、13、15、16 | 波段质量位域 |
| A1、A2 | `QF_Cloud_Mask` | 昼夜、水陆、云、雪冰及观测条件位域 |
| A2 | `DNB_BRDF-Corrected_NTL`、`Gap_Filled_DNB_BRDF-Corrected_NTL` | 当日反演和官方填补，nW cm⁻² sr⁻¹ |
| A2 | `DNB_Lunar_Irradiance`、`Latest_High_Quality_Retrieval` | 月球辐照度，nW cm⁻²，另一个字段表示距最近高质量反演的天数 |
| A2 | `Mandatory_Quality_Flag`、`Snow_Flag` | 当日质量与雪冰状态 |
| A3、A4 | `{AllAngle,NearNadir,OffNadir}_Composite_Snow_{Free,Covered}` | 六类辐亮度，nW cm⁻² sr⁻¹ |
| A3、A4 | 六个名称分别加 `_Std`、`_Num`、`_Quality` | 18 层，标准差与辐亮度同单位，观测数区分 0 和填充，质量码单独保留 |
| A3、A4 | `DNB_Platform`、`Land_Water_Mask` | 平台和水陆分类 |

分类字段按 `flag_values` 与 `flag_meanings` 的顺序对应。A2 强制质量码 0 表示高质量，1 至 5 为不同低质量情形，255 是无反演。A3/A4 合成质量码 0、1、2 分别表示良好、较差、历史填补。只有 `flag_masks` 的变量按位测试非零，同时提供 `flag_values` 时判断 `(raw & mask) == value`。例如云掩码雪冰位掩码为 1024，不能将填充值 65535 解释为雪冰。原始计数、质量和填充值均独立核验。
