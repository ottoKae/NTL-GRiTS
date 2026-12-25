# 按原生网格读取跨瓦片窗口

[返回 README](../README.md) · [读取器](../nltgrits/spatial.py) · [跨界与缺测测试](../tests/test_spatial.py)

`read_window` 从已提交的批次读取 **一个二维科学变量**，按时间拼接原生像元，返回已载入内存的 xarray Dataset。支持 A1、A2、A3、A4，每次只选一种产品。以下示例需要在给定批次里有覆盖查询窗口的产品标签。

```python
from datetime import date
from nltgrits.blackmarble import RAD
from nltgrits.spatial import read_window

ds = read_window(
    ["outputs/a2-july-pilot"],
    variable=RAD,
    west=-74.01,
    south=40.71,
    east=-74.00,
    north=40.72,
    start=date(2024, 7, 1),
    end=date(2024, 7, 3),
    verify=True,
)

print(ds[RAD].where(ds.valid))
tile_index = ds.tile_index.isel(y=0, x=0).item()
print(ds.tile.values[tile_index], ds.item_id.isel(tile=tile_index).values)
```

## 空间与时间范围

- 输入经纬度边界，单位为度。按**理论像元中心**取值，西、北边界包含，东、南边界排除。窗口没有中心时会报错。只提取源数组的整行整列区间，不重采样。输出 `x` 和 `y` 标注原生 15″ 网格的理论中心；单瓦片的实际坐标向量可用 `open_tile` 检查。
- 经度西界可取 `[-180,180)`、东界可取 `[-180,180]`，两界不能相等。`west > east` 表示从西界向东跨越换日线。例如 `west=179.99, east=-179.99` 会先取 h35，再取 h00，`x` 从正经度跳到负经度。不要直接按经度数值排序。纬度应满足 `-90 ≤ south < north ≤ 90`，`y` 由北向南。
- `start`、`end` 使用 `datetime.date`，可省略，均含端点。按产品标签日筛选，A3、A4 的合成覆盖区间需从目录另查。时间维取窗口内实际出现的标签日并集，整日没有源文件时不增加该日。筛选后完全没有记录时会报错。
- 同瓦片跨批次要求网格标识一致，不同瓦片要求产品、平台、版本、处理签名和变量编码兼容。同瓦片出现同一日、月或年产品的多个候选时会报错，需先明确采用的批次。

## 值与来源

| 字段 | 维度 | 含义 |
|---|---|---|
| 输入变量原名 | `(time,y,x)` | 保留原始类型、编码和缺测值。某瓦片某期无源时在对应位置写该变量的填充值 |
| `valid` | `(time,y,x)` | 有来源、数值有限且不等于填充值。0 仍可有效。该掩膜不检查强制质量、云、雪或其他业务阈值 |
| `tile_index` | `(y,x)` | 索引 `tile` 坐标。坐标包含窗口内所有几何瓦片，包括无源瓦片 |
| `item_id`、`source_sha256` | `(time,tile)` | 源文件名和摘要。空字符串表示该瓦片此标签日无源。源存在且像元缺测时仍可查询真实来源 |

`verify=True` 会复核相关瓦片的全部文件，适合交接和抽样验收。默认按目录选择、核对网格和时间并只读取所需影像窗口。`max_bytes` 默认 512 MiB，限制返回数据、掩膜、瓦片索引、来源表和坐标数组的合计字节数。目录、解压缓冲区和 Python 对象仍会占用额外内存。超限时优先按时段或空间切小窗口。
