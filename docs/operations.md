# 分批建库、验证与恢复

本流程使用本地文件系统。所有数据命令都可用 `python -m nltgrits` 运行。建议每个试点使用一个独立根目录，分开保留发现记录、原件、批次、索引与报告。根目录下的文件名和层级示例如下。

```text
manifests/a2-july/     scope.json, directories.csv, inventory.csv, failures.csv
raw/VNP46A2/2024/183/  原始 HDF5
batches/a2-01/         冻结清单、selection.json、瓦片和根 catalog.parquet
release-01/            release.json, index.parquet
reports/a2-01/         summary.json, periods.csv, gaps.csv
```

## 运行一个小批次

先从 [README](../README.md) 完成离线样例。若已持有旧版 CSV 与 HDF5，可直接从 `plan` 开始。需要联网生成目录时，按[发现和下载说明](download.md)显式限定产品、日期、瓦片与预算。`discover` 发布完整发现清单前先保留 `.part`，`auth check --online` 仅请求样本文件头。下载缺失影像需显式执行 `fetch --execute`。脚本不推送数据。

在上述独立数据根执行以下 PowerShell 命令，假定清单由 `discover` 为该三日单瓦片生成。CLI 已安装到激活的环境。缺少 HDF5 时先完成实际授权下载。

```powershell
$scope = @("--product","VNP46A2","--start","2024-07-01","--end","2024-07-03","--tile","h10v04")
$manifest = "manifests/a2-july"
$csv = "$manifest/inventory.csv"
$batch = "batches/a2-01"
nltgrits plan $csv @scope
nltgrits build $csv @scope --raw-root raw --output $batch
nltgrits verify $batch --raw-root raw
nltgrits audit $manifest --raw-root raw --batch $batch --output reports/a2-01
nltgrits index $batch --verify --output release-01
nltgrits search release-01 --product VNP46A2 --tile h10v04
nltgrits point --index release-01 --lon -74.006 --lat 40.7128 --verify
```

每一步先检查退出状态与结果再执行下一步。`verify` 对照原件逐层复算，`--verify` 读取时检查选中瓦片的本地结果。源文件与建库内容的比较见[核验说明](verification.md)。仅有旧版 CSV 时可执行建库与核验，缺少日期目录状态时不能从 CSV 推断全球覆盖。

## 扩大范围与索引切换

- 同一批次内限制一种产品和同一自然年。可按区域或更短时间分批，用 `--all-tiles` 选定当前范围中清单实际列出的瓦片。不要用 648 乘日历天数估算下载文件总数。
- 新增日期与重处理各建新批次。例如 `nltgrits index batches/a2-01 batches/a2-02 --verify --output release-02`。批次必须处于索引父目录之下。索引仅存相对位置和摘要，迁移时保留相对目录树与校验文件。
- `search` 每行打印一条 JSON，保留重叠候选。比较源文件、生产时刻、网格与编码后明确选取输入批次。A1、A3、A4 按原变量查询，例如 `nltgrits point --index release-02 --product VNP46A3 --variable AllAngle_Composite_Snow_Free --lon -74.006 --lat 40.7128`，前提是该索引含对应来源。
- 使用 [audit](coverage.md) 核对每期的目录、原件、入库文件和 A2 有效像元。`committed_fraction` 分母为该次冻结发现清单选中的文件数。多个批次用多次 `--batch` 指定。重复来源需要先裁定，目录失败需要保留未知状态。
- 用[试点脚本](pilot.md)在独立输出目录测量存储、发布前暂存量、进程峰值、吞吐和点查。容量计划需考虑原件、下载断点、完整结果、旧版回退空间和余量。同卷发布通过改名完成，无需为已经计入批次的文件重复计费。先通过四产品单样本、A2 连续日期及接缝，再评估整月。每次扩大须有独立预算与质量报告。
- 恢复中断批次时使用 `selection.json` 中的 `software_version` 和原起止日期，将该批的 `inventory.csv` 作为输入。版本升级后仍可读取兼容的已发布数据。用新版重建时请另选输出目录。

## 遇到故障时

| 现象 | 处理方法 |
|---|---|
| 目录失败、未列出、认证被拒 | 分开检查 `directories.csv`、`failures.csv` 和登录授权。保留原发现快照，用新路径重新发现。未列出不推断为零观测 |
| 下载中断 | 保留本工具的断点、校验标签和日志。核对剩余预算后可重跑。原件发布需要支持硬链接。同名异内容不覆盖 |
| 建库中断或已有写进程 | 先确认没有活动写者。按原参数重跑，或以批次内 `inventory.csv` 重放。输出旁的锁文件可以保留。写入使用同文件系统暂存及改名，未生成根目录前读取器与索引不接纳该批 |
| 已发布文件损坏、来源或签名变化 | 保留原件、旧索引、旧批次与诊断。使用新路径核对并重建。禁止手改清单摘要或原位替换时间层。读取端切回先前通过验证的索引 |
| 空间不够或长路径报错 | 缩短目录层级，缩小选取范围，核对可用容量后在新目标重试。源与结果应保持完整。窗口超过限制时按空间或时间拆分 |

对本地进程中断的恢复检查不覆盖断电、网络文件系统的一致性或灾难恢复。索引无法替代数据备份。切换前保留当前软件版本、索引摘要、原始目录快照、处理签名与验收报告。
