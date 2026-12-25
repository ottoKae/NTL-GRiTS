# 目录、原件和批次的覆盖审计

[返回 README](../README.md) · [审计代码](../nltgrits/coverage.py) · [离线测试](../tests/test_coverage.py)

`audit` 在本地核对一轮 `discover` 的记录。下面的路径为示例。第一条命令只读发现目录，第二条另核对原始 HDF5 与两个已发布批次。

```console
nltgrits audit manifests/a2-july
nltgrits audit manifests/a2-july --raw-root raw --batch outputs/a2-first --batch outputs/a2-second --output reports/a2-july
```

每次在标准输出打印一份 JSON。指定 `--output` 时，在新目录写出同一份 `summary.json`、逐期汇总 `periods.csv` 和缺口明细 `gaps.csv`。已有目标目录会被拒绝。未指定 `--raw-root` 或 `--batch` 时，对应统计量在 JSON 中为 `null`，在 CSV 中留空。命令不会联网、下载或修复缺失数据。

## 先看目录访问是否完整

- 输入目录需保留 `scope.json`、`directories.csv`、`failures.csv` 和唯一一份 `inventory.csv` 或 `inventory.csv.part`。程序检查产品、标签日范围、选定瓦片、目录状态、选定数量及清单成员。保留 `discover` 原始的日期顺序。同瓦片同日历期存在多个源、记录冲突或文件格式损坏时停止审计。
- `discovery_complete` 为真需要正式清单、没有目录失败、没有缺失的预期目录记录。`.part` 可用于排错。**报告生成成功仍可能有未知日期**，应一并检查 `unknown_periods` 和 `discovery_failures`。目录记录缺失或访问失败的期次标记 `known=False`，未能查明的瓦片计入 `unknown_slots`。
- 起止日期包含端点，按产品标签日筛选。A1/A2 每日一期。A3/A4 按月首或年首检查目录，也保留实际发现的其他标签日，归入相应日历月或年。若日期范围未包含某期首日，只有在范围内发现相关标签或失败记录时才计入该期。`period` 给出日历期首日，合成数据的实际覆盖区间查批次目录。
- `directories_ok` 是成功列出的日期目录数。`directories_not_listed` 表示成功访问年份目录时未列出相应日期，`directories_failed` 和 `directories_missing` 分别表示访问失败与缺少预期记录。具体失败原因见输入的 `failures.csv`。

## 计数口径

| 字段 | 范围与单位 |
|---|---|
| `geometric_slots` | 期数乘以请求的不同瓦片数。全网格每期 36 × 18 = 648 个位置，含可能从未发布的瓦片 |
| `published` | 成功列出的目录中所有瓦片的 HDF5 文件数，含筛选范围外的瓦片。未知期没有成功列出的目录时，逐期表中留空。发现不完整时总计只含已知数 |
| `selected` | 清单内符合范围的文件数。每个瓦片每期最多一个。`geometric_slots = selected + not_listed + unknown_slots` |
| `receipt_sources` | 指定 `--raw-root` 时，选中清单内有历史下载回执的来源数。同一来源多次复用只计一次，当前原件可能已经缺失或损坏 |
| `downloaded`、`missing`、`corrupt` | 当前原件通过检查、缺失和未通过检查的文件数。核对路径、字节数、HDF5 与 `LocalGranuleID`。若有匹配的下载回执或批次，原件 SHA-256 须与每份记录一致。仅靠发现清单不能核实逐字节一致性 |
| `committed`、`uncommitted` | 逐个验证传入批次的根目录、瓦片目录及文件校验和，按源相对路径、标签日、瓦片和字节数与选定清单匹配。已提交原件即使从本地移除，仍保留提交记录 |
| `batch_unmatched` | 传入批次中没有匹配清单的行数，不参与提交数或像元统计。产品不符、源重复、批次未发布或未通过校验会报错 |
| `committed_fraction` | `committed / selected`。仅在发现完整、选定数大于零并传入批次时计算 |

**A2 像元统计只覆盖已匹配批次。** `finite_nonnegative_pixels` 汇总原始 `DNB_BRDF-Corrected_NTL` 有限且非负的像元次数，包含零。`hq_pixels` 另要求 `Mandatory_Quality_Flag == 0`。`no_retrieval_pixels` 为 `committed × 2400 × 2400 − finite_nonnegative_pixels`，不使用填补辐亮度。相同地理位置在不同日期分别计数，这些总数不能推断某像元的有效天数。其他产品保留空值。

`gaps.csv` 按 `period`、`date`、`tile`、`relative_path` 定位缺口。`reason` 记录目录失败或缺失、未列出瓦片、原件缺失或损坏、未提交、无反演像元。目录问题按日期记录，未列出瓦片按期记录，缺少来源的字段留空。`count` 在 `no_retrieval_pixels` 行表示像元次数，其余各行计一次。一个文件可有多个原因，不能直接相加。

指定原件根目录后，审计会读取该目录下的 `_download_logs/fetch-*/files.csv`，按完整相对路径匹配来源。相互冲突的历史哈希会使审计停止。回执用法见[下载与恢复](download.md)。全量校验会读取传入批次的全部瓦片文件和指定原件。审计在内存中保留批次源记录和选中来源的回执索引，建议按产品、年份分批运行。
