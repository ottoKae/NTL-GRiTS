# 对照原始 HDF5 验收已发布批次

`verify` 在本地只读核对整个批次。需要完整的根 `catalog.parquet`、瓦片目录、批次选择记录，以及按清单相对路径保存的原始 HDF5。执行前停止对这些文件的写入，保留原件和已有校验文件。

## 复现合成验收

在已安装开发环境的仓库根执行。每次为示例指定一个新目录。Windows 下建议使用较短的批次根路径，尤其是 A3 和 A4。图层名加上 Zarr 写入时的临时文件名可能超过系统路径长度限制。

```bash
python examples/offline.py .test-tmp/verify-example-01
python -m nltgrits verify .test-tmp/verify-example-01/batch --raw-root .test-tmp/verify-example-01
```

已有批次可直接调用 `nltgrits verify BATCH --raw-root RAW_ROOT`。把 `RAW_ROOT` 指向包含 `VNP46A2/` 等产品目录的归档根。Python 接口是 `nltgrits.verify.verify_batch(batch, raw_root)`。

命令成功后输出一份 JSON。合成示例的预期值如下。

| 字段 | 计数含义 | 示例 |
| --- | --- | ---: |
| `tiles`、`granules` | 原生瓦片数、源文件数 | 1、3 |
| `layer_frames` | 各源文件科学数据层数之和，包含 QA | 21 |
| `pixel_values` | 逐层比对的全部元素，含填充值，排除坐标 | 120960000 |
| `fill_values` | 原始编码中等于该层 `_FillValue` 的元素数 | 120959993 |
| `finite_nonnegative_pixels` | 仅 A2，未填补辐亮度中的有限非负值 | 2 |
| `hq_pixels` | 仅 A2，上述像元中 `Mandatory_Quality_Flag == 0` 的个数 | 1 |

`product`、`schema_version` 和 `catalog_sha256` 标识被核对的产品、批次格式和根目录文件摘要。多期计数允许同一位置贡献多次。填补值独立比对，不进入 A2 反演统计。

## 核验范围和边界

- 按选择记录检查清单、路径与字节数摘要、日期范围及重复期。逐瓦片核对 `checksums.json`、两级目录行、原始文件大小及读取前后的 SHA-256。
- 核对瓦片、时间轴、文件标识、生产时间、覆盖区间及处理签名。原生网格和时间元数据检查复用建库规则。
- `nltgrits-native-v3` 分别验证两套坐标。逐文件将 HDF5 原始 `lon`、`lat` 与 Zarr 的 `source_lon(x)`、`source_lat(y)` 精确比对，包括源文件中的微小舍入差异。核对 `source_registration` 与两级目录、Zarr 属性的一致性。所有坐标均检查维度、双精度类型和单位。
- 当源坐标指向像元左上角（`upper_left`）时，核对四个边界属性，再按瓦片编号和 15″ 步长独立计算中心。第 0 列中心在西界以东 7.5″，第 0 行中心在北界以南 7.5″。当源坐标为中心（`center`）时，直接以原始向量为准。两种情况下均逐元素精确核对 `x`、`y`，数据行列保持不变。
- 直接用 h5py 和 Zarr 读取同一层、同一期，每次至多 600 行。逐项比对层名、维序、类型、单位、填充值、比例、偏移、缺测位置和未经缩放的原值。浮点比较不设容差，两个 NaN 位于相同位置时视为相等。QA 位域按原始整数核对。A2 计数独立重算。
- v1 和 v2 只接受中心坐标，直接比对 `x`、`y` 与原件。v2 仍校验冻结的 CSV 与完整时间字段。v1 从根目录恢复源路径和大小，校验原有选择摘要及已保存字段，缺少冻结的 CSV、覆盖起日列和生产时间列。验证不会写回或升级旧批次。

失败时命令以非零状态退出。保留报错的文件名、层名和行段信息。先核对原始清单、文件版本与校验和，修复时使用独立批次路径。验收成功表示选中源文件与本地批次一致。实际卫星数据、目录覆盖缺口、运行成本和空间接缝仍需在试点中单独记录。
