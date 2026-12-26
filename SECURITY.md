# 安全与隐私

[项目首页](README.md) · [数据来源与认证配置](DATA_ACCESS.md) · [下载回执说明](docs/download.md)

## 保护账户和凭据

- 仅在 NASA 官方页面注册和管理 Earthdata 账户。每位用户使用自己的授权。维护者无需收取用户名、密码、令牌、Cookie 或登录文件。
- 将 `EARTHDATA_TOKEN` 限定在下载进程或当前终端。环境变量可被子进程继承。避免把令牌写进脚本、命令历史、Notebook 或截图。
- `.netrc` 和 Windows 的 `_netrc` 含明文密码，请保存在用户主目录，限制文件权限。程序仅在需要 Earthdata 登录且重定向到 HTTPS 的 `urs.earthdata.nasa.gov` 时使用该主机的登录项。
- 在提交或打包前检查文件和 Git 暂存内容。不要提交认证文件、原始影像、私人清单、下载日志、签名链接或含有输出的 Notebook。Git 提交会记录作者邮箱，公开贡献前可配置 [GitHub 隐私邮箱](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address)。

`auth check` 只在本机判断凭据是否配置。显式使用 `--online` 会联系所选 NASA 服务验证一个固定样本。工具不保存该请求的凭据或影像正文。

## 哪些信息会被记录

查询公开目录时，NASA 服务会收到所请求的产品和日期目录。实际下载时，服务还会收到文件请求并进行账户认证。使用已有文件建库、核验和提取时间序列可离线完成。

| 本地文件 | 可能包含的信息 |
|---|---|
| 清单、选择记录与批次目录 | 产品、日期、瓦片、来源文件名、文件大小和校验值 |
| `_download_logs/fetch-*/budget.json` 与 `files.csv` | 下载入口、预算、可用空间、文件状态、无签名地址、传输量和 SHA-256 |
| 失败日志、终端输出和分析结果 | 错误详情、本地路径、选点坐标、研究区域和时间范围 |

标准下载回执不记录登录名、密码或令牌，不能用于识别具体账户。分享前仍需检查路径、位置、时间范围和错误文本。优先用[合成数据](examples/offline.py)复现问题。

## 凭据泄露或发现安全问题

1. 若令牌或密码已公开，先在 [Earthdata Login](https://urs.earthdata.nasa.gov/) 撤销相关令牌或更改密码，更新本机配置。删除当前文件无法撤回 Git 历史或他人保存的副本。
2. 如需报告安全问题，请在[仓库的安全页面](https://github.com/ottoKae/NTL-GRiTS/security)查看是否提供 **Report a vulnerability**。若未开放私密报告，可在公开 Issue 中仅请求维护者提供私密联系渠道。请勿公开敏感细节。
3. 私下报告时提供受影响版本、操作系统、相关命令、影响范围和脱敏复现步骤。用占位符替换凭据、用户目录及私有位置，省略认证请求头和完整重定向地址。
