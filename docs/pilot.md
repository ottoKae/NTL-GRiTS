# 本地批次性能试点

[返回 README](../README.md) · [脚本](../examples/pilot.py) · [逐源验证](verification.md)

在已安装项目和运行依赖的仓库中执行。脚本只读取本地清单和 HDF5，依次调用 `build_batch`、`verify_batch` 和 `point`。每次使用新的输出目录，以免误把复用旧瓦片的耗时计入写入试点。

## 合成样例

以下命令使用同一瓦片的三天合成 A2 数据。首条命令生成输入并运行离线示例。第二条命令重新建批并独立测量。若已运行过，请更换示例路径。

```sh
python -m examples.offline .test-tmp/demo-01/raw
python -m examples.pilot .test-tmp/demo-01/raw/inventory.csv --raw-root .test-tmp/demo-01/raw --output .test-tmp/demo-01/run --start 2024-07-01 --end 2024-07-03 --max-bytes 10485760 --kind synthetic --lon -74.006 --lat 40.7128
```

成功时，`run/batch/` 保存已校验批次，`run/pilot.json` 与标准输出提供同一份 JSON。失败时保留现场，重测请指定新目录。

## 使用已有实样

- 替换清单、原始数据根、输出目录、日期和预算，显式指定 `--kind real`。数据类型由调用者声明。脚本不会联网、下载或补齐缺期。
- 清单先限定在单一产品、同一自然年、含起止日的标签日期范围内。整份清单中的 HDF5 都参与构建。A3、A4 以源文件标签日期选取，时间覆盖以源属性为准。
- `--max-bytes` 限制 HDF5 输入字节总和。先检查清单总量，构建时对照本地文件长度。还需另行预留输出和临时空间。超预算直接停止。
- 省略经纬度时，点查取首个 HDF5 所在瓦片的几何中心。经纬度须成对给出，且落在清单所含瓦片内。A2 读取默认多字段报告，`point.variable` 为 `null`。A1 读取 `DNB_At_Sensor_Radiance`，A3 和 A4 读取 `AllAngle_Composite_Snow_Free`。行数包含填充值所在的时间步。

## 指标与限制

| JSON 字段 | 口径 |
|---|---|
| `input_bytes`、`inventory` | 通过本地大小核验的输入字节和清单统计。实际下载流量、重复读取量均未测量。 |
| `verification` | 逐源校验返回的产品、目录摘要、瓦片、文件、图层帧与像元统计。 |
| `seconds` | 实测墙钟时间。构建含校验与发布，随后单独全量核验，最后点查一次。总时间包含清单处理和存储统计，排除解释器启动、导入和报告写出。点查可能命中缓存。 |
| `storage.batch`、`storage.zarr` | 批次内文件数、逻辑字节、文件系统分配字节。Zarr 是批次的子集，不能相加。Windows 使用 `FILE_STANDARD_INFO.AllocationSize`，Linux 和 macOS 使用 `st_blocks × 512`。目录、卷级开销和批次外报告未计入。 |
| `throughput_mib_per_s` | 用输入字节、最终批次逻辑字节分别除以构建秒数和 1,048,576，得到处理与输出吞吐。编码、压缩和校验都计入构建时间。物理设备写速未测量。 |
| `process_peak_rss_bytes` | 截至采集时本次 Python 进程的峰值驻留内存，含解释器、库和全部阶段。Windows 取峰值工作集，Linux 和 macOS 取 `ru_maxrss` 并统一为字节。 |
| `staging_at_publish_bytes` | 每次改名前读取已关闭的暂存文件分配量。`batch` 表示清单与选取条件，瓦片编号表示该瓦片的完整目录，`catalog.parquet` 表示总目录。 |
| `staging_peak_bytes` | 本轮上述分配量的最大值。单写者逐个暂存并在同一文件系统改名，文件随即成为最终批次的一部分。这个值不应再叠加到整批占用量上。 |

构建时间包含发布前读取文件大小的开销。采集点限定在各发布单元完成时，无法看到压缩器写入中的瞬时文件、进程强制终止后的残留目录、下载断点或卷级开销。rc1 与 rc2 的 `staging_peak_bytes` 为空，保留原始记录。容量规划需另留余量。

合成数据大部分为填充值，使用它测得的压缩比和吞吐仅用于检查流程。脚本不估算整月或全球资源需求。扩大试点时需保留各次实样报告，并另外核对逐日覆盖和下载回执。
