# 数据来源、账户与下载

[项目首页](README.md) · [下载命令与断点恢复](docs/download.md) · [凭据与隐私保护](SECURITY.md)

NTL-GRiTS 使用 NASA Black Marble 的 Suomi-NPP VIIRS 历史产品。软件从 [LAADS DAAC 归档目录](https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/) 发现文件。目录中的 `5200` 是归档集编号，HDF5 文件名中的 `002` 是产品集合号。两个下载入口共用同一份清单。

| 产品 | 数据内容 | NASA 产品 DOI |
|---|---|---|
| VNP46A1 | 每日大气顶夜光观测和观测条件 | [10.5067/VIIRS/VNP46A1.002](https://doi.org/10.5067/VIIRS/VNP46A1.002) |
| VNP46A2 | 每日校正夜光、官方填补层和质量标志 | [10.5067/VIIRS/VNP46A2.002](https://doi.org/10.5067/VIIRS/VNP46A2.002) |
| VNP46A3 | 月度夜光合成 | [10.5067/VIIRS/VNP46A3.002](https://doi.org/10.5067/VIIRS/VNP46A3.002) |
| VNP46A4 | 年度夜光合成 | [10.5067/VIIRS/VNP46A4.002](https://doi.org/10.5067/VIIRS/VNP46A4.002) |

## 什么时候需要登录

| 操作 | 联网 | NASA 账户 |
|---|---|---|
| 运行[合成示例](examples/offline.py)、从本地 HDF5 建库、读取 Zarr | 否 | 无需 |
| 用 `discover` 查询公开目录 | 是 | 无需 |
| 用 `plan` 或不带 `--execute` 的 `fetch` 预检 | 否 | 无需 |
| `auth check` 检查本机配置 | 否 | 仅检查所选入口的配置 |
| `auth check --online` 验证样本访问 | 是 | 需要 |
| 用 `fetch --execute` 获取缺失影像 | 是 | 需要 |

在 [NASA Earthdata Login](https://urs.earthdata.nasa.gov/) 免费注册，通过邮件激活账户并登录。首次访问若出现应用授权提示，请核对应用和权限后按 NASA 提示完成授权。参见 [NASA 注册步骤](https://urs.earthdata.nasa.gov/documentation/for_users/how_to_register)。

## 选择认证方式

**LAADS 默认入口。** 登录后按 [NASA 用户令牌说明](https://urs.earthdata.nasa.gov/documentation/for_users/user_token) 生成令牌，将它传给运行下载命令的进程。PowerShell 7.1 及以上版本可在当前窗口隐藏输入，避免把令牌写进命令历史。

```powershell
$env:EARTHDATA_TOKEN = Read-Host "Earthdata token" -MaskInput
```

在同一窗口运行下载命令。结束后执行 `Remove-Item Env:EARTHDATA_TOKEN` 清除本次设置。若未提供令牌且服务跳转到 `https://urs.earthdata.nasa.gov`，程序可使用下面的本机登录项。无效令牌不会自动切换到密码认证。

**Earthdata Cloud 入口。** 在预检和下载命令中都加上 `--earthdata-cloud`。此模式忽略 `EARTHDATA_TOKEN`，按 [NASA 文件访问说明](https://urs.earthdata.nasa.gov/documentation/for_users/data_access/curl_and_wget) 使用本机登录项。

将以下占位符替换为自己的 Earthdata 用户名和密码，保存到用户主目录的 `.netrc`。已有文件时只添加或更新该主机的条目。Windows 仅在找不到 `.netrc` 时检查 `_netrc`。

```text
machine urs.earthdata.nasa.gov login YOUR_USERNAME password YOUR_PASSWORD
```

该文件明文保存密码。请限制为仅本人可读写，在 Linux 或 macOS 上运行 `chmod 600 ~/.netrc`，在 Windows 上检查文件的安全权限。不要把它放在项目或共享目录中。

## 先检查配置，再验证访问

在实际运行下载的系统用户下，选择与 `fetch` 相同的入口。下例使用 Earthdata Cloud，默认 LAADS 入口省略 `--earthdata-cloud`。

```powershell
python -m nltgrits auth check --earthdata-cloud
python -m nltgrits auth check --earthdata-cloud --online
```

第一条只检查本机配置。第二条使用 `.[download]`，发送 `Range: bytes=0-7`，读取 2024 年 7 月 1 日 `h10v04` 的固定 VNP46A2 样本文件头，随即关闭响应。若服务器不支持分段，网络传输量可能大于八字节。两种检查都不落盘、不输出账号和口令。成功时返回 JSON，`credential` 为 `token` 或 `netrc`，`online` 为 `not_tested` 或 `verified`。

退出码 2 表示检查失败。先确认使用的端点、配置和文件权限。在线检查失败还可能是网络、服务或指定样本变更。通过检查只说明这个样本可访问。浏览器已登录不会自动授权另一台计算机上的命令行任务。

## 从清单到影像

在已安装 `.[download]` 的环境中，按[单瓦片示例](docs/download.md)生成清单、选择日期和瓦片并设置下载上限。先检查 `endpoint`、`pending_bytes` 和 `free_bytes`。确认后在相同参数上追加 `--execute`。两个入口不会自动切换。

若遇到 HTTP 401 或 403，请先核对入口、令牌有效性或登录文件位置，以及 NASA 应用授权。预检只检查本地条件，无法验证账户是否可用。排查时只分享[脱敏后的信息](SECURITY.md)。

## 软件许可与数据引用

- **软件**采用 [GRiTS 非商业软件许可 1.0](LICENSE)。只可按许可免费分享，须保留版权声明和许可文本并注明修改内容和日期。引用软件可使用 [CITATION.cff](CITATION.cff)。
- **NASA 影像**由 NASA 提供，使用与再分发请核对上表对应产品的条款和建议引用格式。仓库的软件许可不向 NASA 数据授予额外权利。发布结果时建议列出实际使用的产品 DOI、集合号、时空范围、访问日期和处理步骤。
- **衍生成果与外部数据**请区分 NASA 官方产品和自行处理的 Zarr、统计表或图件，标明裁剪、筛选和汇总方法。[纽约五区示例](docs/nyc.md)还使用纽约市规划局的行政边界，请按该来源的条件单独引用。
