# LAADS 清单、下载和断点恢复

[账户注册、认证配置与数据引用](../DATA_ACCESS.md) · [凭据与隐私保护](../SECURITY.md) · [从本地文件建库](usage.zh-CN.md#从本地文件建库)

下载前可按[认证检查](../DATA_ACCESS.md#先检查配置再验证访问)核对配置。只有添加 `--online` 才会请求固定样本的文件头。

`discover` 只联网读取目录。`plan` 完全离线。`fetch` 默认离线预检，附加 `--execute` 才访问文件服务。各步骤均可使用 `python -m nltgrits` 或已安装的 `nltgrits`。在仓库根用 `python -m pip install -e ".[download]"` 安装网络依赖。

## 1. 选择产品、标签日期与瓦片

以下 PowerShell 示例的范围是单瓦片的三个日标签。清单路径必须是新目录。已有原下载器生成的 CSV 时，可以跳过 `discover`，将 `$inventory` 指向本地文件。

```powershell
$window = @("--product","VNP46A2","--start","2024-07-01","--end","2024-07-03","--tile","h10v04")
$run = "outputs/discovery/a2-july-pilot"
python -m nltgrits discover @window --output $run
$inventory = Join-Path $run "inventory.csv"
python -m nltgrits plan $inventory @window
```

- 一次发现一个 `VNP46A1–A4` 产品。可重复指定 `--tile`，或用 `--all-tiles` 选择所列全部瓦片。`--start`、`--end` 包含首尾，按文件标签日选取。A3 通常以月初为标签，A4 通常以元旦为标签。举例见 NASA [A3 年目录](https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/VNP46A3/2012/)和 [A4 年目录](https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/VNP46A4/2012/)。
- 依据 [LAADS 批量下载说明](https://ladsweb.modaps.eosdis.nasa.gov/tools-and-services/data-download-scripts/)先读年度 CSV，再按实际列出的日期请求目录 CSV。`scope.json` 记录请求范围。`directories.csv` 每个标签记录 `product,date,status,listed,selected`，其中 `listed` 为当天全部 HDF5 的文件数，`selected` 为筛选后的数量。
- `ok` 表示成功读取该日期目录。`not_listed` 表示成功读取年度目录却未列出该日期，不能据此推断卫星没有观测。`failed` 表示联网或解析失败，数量未知。详见 `failures.csv`。失败或出现重复来源时不发布 `inventory.csv`，保留 `inventory.csv.part` 供排查。`plan`、`fetch` 和 `build` 会拒绝这份临时清单。可先用 [audit](coverage.md) 检查目录缺口，再用新输出目录重新发现，避免覆盖旧记录。
- 成功清单格式为 `relative_path,size_bytes,url`，URL 限定在 LAADS `5200` 目录。空清单可能来自没有相应瓦片的时段。`plan` 和 `fetch` 拒绝空选择。历史脚本的清单可能因中断而不完整，另核对它的失败日志与退出状态。

## 2. 先核对预算，再下载

```powershell
$raw = "data/blackmarble"
$budget = 104857600
python -m nltgrits fetch $inventory @window --raw-root $raw --max-bytes $budget
```

命令只在本地检查目标和空间。核对输出的 `granules`、`listed_bytes`、`pending_bytes`、`free_bytes` 及 `max_bytes`。此处 100 MiB 仅为例子，实际值按任务预算设定。若省略过滤参数，`fetch` 处理清单中全部文件。建议按产品、年份或更短周期拆分，减少每批清单内存与恢复成本。

`pending_bytes` 按缺失文件的**完整长度**保守预留，已有断点也照此计算。现有同名文件若大小冲突，先排查来源。命令拒绝覆盖。`--max-bytes` 限制单次执行读取的文件响应正文，包括重试时重复读取的部分。每次重试前检查剩余额度。若服务器忽略断点返回完整文件，读取前再按完整长度检查。已有断点不能降低启动时的预算要求。

每次文件响应统计程序读到的正文块，和底层响应流报告的已读字节取较大值，避免漏记分块传输或重复计数。协议开销、目录、认证、重定向、HTTP 错误页、底层未报告的残缺块及后续 Zarr 空间均不计入。若无长度声明且响应超长，程序读到超出预期的数据块才会拒绝，已读量可能超过预算。需要限制网卡总流量时另用网络侧配额。

默认入口是 LAADS `5200`，优先使用进程中的 `EARTHDATA_TOKEN`。若没有令牌且服务重定向到 HTTPS 的 `urs.earthdata.nasa.gov`，客户端只向该主机提交本机 `.netrc` 对应登录项。Windows 未找到 `.netrc` 时也检查 `_netrc`。重定向使用内存 Cookie，客户端不自动继承代理和任意站点的 netrc 登录项。首次使用可能需要在 Earthdata 预授权应用，参见 [Earthdata Login 文件访问说明](https://urs.earthdata.nasa.gov/documentation/for_users/data_access/curl_and_wget)。请勿在命令、清单或仓库内填写账号密码或令牌。

确认预算及真实下载范围后，才执行下行命令。

```powershell
python -m nltgrits fetch $inventory @window --raw-root $raw --max-bytes $budget --execute
```

### 可选的 Earthdata Cloud 入口

若选择 NASA Earthdata Cloud，预检和实际下载均加 `--earthdata-cloud`。两个入口不会自动切换，按同一范围选用其中一个。仍使用上面的 LAADS 清单，云入口只取校验通过的产品名和文件名，组成固定地址 `https://data.laadsdaac.earthdatacloud.nasa.gov/prod-lads/{product}/{filename}`。云模式完全忽略 `EARTHDATA_TOKEN`，使用上述 Earthdata Login 的 netrc 配置。只允许 HTTPS 重定向，无需保存登录回调或临时签名链接。

```powershell
python -m nltgrits fetch $inventory @window --raw-root $raw --max-bytes $budget --earthdata-cloud
# 核对 endpoint、范围、预算和可用空间后再执行
python -m nltgrits fetch $inventory @window --raw-root $raw --max-bytes $budget --earthdata-cloud --execute
```

## 3. 核验与恢复

- 同一归档根使用单写锁。每次执行在 `_download_logs/fetch-<UTC>/` 中保存选中的 `inventory.csv`、`budget.json`、`files.csv` 和 `failures.csv`。遇到文件错误会停止，保留先前完成的文件和诊断。
- 清单保留原始 LAADS 地址，供后续建库使用。预检和 `budget.json` 的 `endpoint` 为 `laads` 或 `earthdata-cloud`。`files.csv` 记录状态、字节数、本地 SHA-256 和所选入口的固定无签名 `url`。`existing` 表示复用本地已核验文件，无法由本次入口判定其早先的下载来源。
- 下载回执的 `files.csv` 和 `failures.csv` 都有 `transferred_bytes`，每行累计本次执行中该文件各次尝试读取的正文。复用已有文件计 0，续传计本次读取量，失败前已读数据也计入。合计两个文件的此列可核对本次执行的用量。重跑从 0 开始计数，跨次预算需汇总各次回执。强制结束进程或存储故障可能导致最后一条回执缺失，缺失时不能按 0 计算。
- 串行请求，起始间隔至少 0.4 秒。传输中断、限流和临时服务错误最多尝试四次，遵循 `Retry-After` 和退避。默认入口断点为 `.nlt.part` 与 `.nlt.validator`，云入口独立使用 `.nlt.cloud.part` 与 `.nlt.cloud.validator`。有合适的 ETag 或 Last-Modified 时，发送 `Range` 与 `If-Range`，并核对部分响应范围。服务返回完整响应时重新写入专用断点，避免追加重复字节。
- 完成时检查清单大小、HDF5 可读性和 `LocalGranuleID`。用同目录硬链接无覆盖发布，底层文件系统须支持硬链接。校验失败时保留诊断，不自动移除损坏文件或替换源文件。原下载器的 `.part` 与本工具的断点相互独立。
- `fetch --execute` 和 `build` 执行前扫描同一归档根下的 `_download_logs/fetch-*/files.csv`，按完整相对路径查找本次选中文件的历史 SHA-256。已有原件在复用前、重新下载的文件在发布前都要与匹配回执一致。缺失原件可按原命令重新下载。生产时刻改变的文件具有新路径，单独核验。建库会将原件与已有回执比对，无回执时仍支持本地原件。仅预检时不读取 HDF5 内容或历史回执。
- 若同一路径的回执相互冲突或原件与回执不符，保留现有文件、断点和日志，核对原始清单与提供方的校验值。需要重新取件时可在另一归档根独立核验，避免覆盖旧证据。没有匹配回执时仍按大小、HDF5 和文件标识检查并记录本地哈希。历史一致性不能证明首次下载与远端权威哈希完全一致。科学字段、时间、网格和逐像元回读需再通过 [建库流程](usage.zh-CN.md#从本地文件建库)检查。
