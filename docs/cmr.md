# 从下载清单生成分析用的来源表

[年度 A2](annual.md) 和[多年分析](multiyear.md)在读取 HDF5 时会核对 NASA 归档的文件大小和 MD5。[下载清单](download.md)只有相对路径、字节数和 URL。用 [cmr_manifest.py](../examples/cmr_manifest.py) 将它与 NASA Common Metadata Repository（CMR）的原始 JSON 导出按完整文件名匹配，生成 `sources.csv`。

## 1. 获取同一范围的 CMR 元数据

下面的 PowerShell 示例在仓库根目录运行。先按[下载步骤](download.md)准备 `h10v04` 瓦片 2024 年的 VNP46A2 清单。示例将该清单路径记为 `$inventory`，可以替换为已有的 CSV。用三天清单也可以试跑，输出只包含选中的三天。

```powershell
$py = ".\.venv\Scripts\python.exe"
$inventory = "outputs/discovery/a2-2024/inventory.csv"
$work = "outputs/cmr-a2-2024"
New-Item -ItemType Directory -Path $work -ErrorAction Stop | Out-Null
$url = "https://cmr.earthdata.nasa.gov/search/granules.umm_json" +
       "?collection_concept_id=C3365931269-LAADS&page_size=500" +
       "&producer_granule_id=VNP46A2.A2024*.h10v04.002.*.h5" +
       "&options%5Bproducer_granule_id%5D%5Bpattern%5D=true"
Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile "$work/a2.json" -ErrorAction Stop
$page = Get-Content -Raw -Encoding UTF8 "$work/a2.json" | ConvertFrom-Json
if ($page.items.Count -ne $page.hits) { throw "CMR export requires more pages" }
```

这里只联网查询公开元数据，无需下载影像或发送凭据。查询使用 `options[producer_granule_id][pattern]=true` 启用通配符。结果超过单页容量时，按年份、瓦片缩小查询，或按 [NASA CMR Search API 的分页说明](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html) 使用 `CMR-Search-After` 保存后续页。各页保存为独立原始 JSON，勿只导出 `items` 数组。

| 产品 | Collection 002 的 `collection_concept_id` | 标签 |
|---|---|---|
| VNP46A1 | `C2980666614-LAADS` | 日 |
| VNP46A2 | `C3365931269-LAADS` | 日 |
| VNP46A3 | `C3860061042-LAADS` | 月 |
| VNP46A4 | `C3860065683-LAADS` | 年 |

更换产品时同步修改集合编号和文件名模式。A3、A4 的日期采用文件标签日。请保留完整生产时间戳，以区分同一天的不同处理版本。

## 2. 离线生成来源表

```powershell
& $py examples/cmr_manifest.py `
  --inventory "new=$inventory" --cmr "$work/a2.json" `
  --output "$work/sources.csv"
```

`new` 是本地原件目录的别名。之后运行 `examples/annual.py` 时指定 `--manifest "$work/sources.csv" --root "new=data/blackmarble"`，将路径替换为实际包含 `VNP46A2/` 的目录。其余参数见[年度示例](annual.md)。

若原件分散在多个归档目录，按来源分别提供三列清单。以下示例使用另一份输出文件，假定已有两个不重叠的输入清单，CMR 文件覆盖二者的并集。

```powershell
& $py examples/cmr_manifest.py `
  --inventory "pilot=outputs/pilot/inventory.csv" `
  --inventory "new=outputs/new/inventory.csv" `
  --cmr "$work/a2.json" --output "$work/combined.csv"
```

- 每份输入清单使用一个 `--inventory 别名=路径`。同一别名可用于多份清单，后续分析时为每个别名提供对应的 `--root`。
- 每个 CMR 导出文件使用一次 `--cmr`。可一次加入多个产品或多页结果。生成[多年分析](multiyear.md)用表时，单独收集所需的 A1、A3、A4 清单及对应 CMR 导出。A2 沿用其已建好的年度窗口。
- 匹配范围由输入清单决定。未选中的 CMR 记录不会扩展输出。清单中相同瓦片、产品和期次出现重复来源，或选中文件在 CMR 中缺失、重复时，命令报错。请核对下载清单、产品版本和分页范围，避免把遗漏的日期当成卫星没有观测。

## 3. 核对结果

输出表头为 `product,date,relative_path,size_bytes,url,origin,md5,concept_id`。`concept_id` 指向单个 CMR 文件记录。脚本核对 `ProducerGranuleId`、集合编号、产品名、版本、整数 `SizeInBytes` 和 MD5 算法及格式。LAADS 导出的唯一归档文件名有时为 `Not provided`，此时按该记录唯一的生产者文件名匹配。

脚本只读清单和 JSON，校验通过后才创建新 CSV，拒绝覆盖已存在的文件。原件内容的 MD5 核验由年度与多年分析读取器执行。来源表行数不代表实际已下载文件数或像元高质量观测天数。
