# NTL-GRiTS 开发与审查

从 [GitHub 主仓库](https://github.com/ottoKae/NTL-GRiTS) 检出并使用短期功能分支。沿用已有 Python 包和 CLI 名 `nltgrits`。代码遵循 [GRiTS 非商业软件许可 1.0](LICENSE)，NASA 产品和其他外部数据单独引用。项目历史、当前软件版本和每批实际覆盖时段分别记录。

## 创建开发环境

在独立检出的仓库根使用 Python 3.12。以下为 PowerShell 命令，Linux 环境将解释器路径换成 `.venv/bin/python`。`requirements.txt` 声明核心依赖，由 `pyproject.toml` 读入。`download` 引入 requests，`plot` 引入 Matplotlib，`dev` 引入测试、格式检查和打包工具。`analysis` 包含绘图、STL 和时区数据，运行五个交互示例时再加入 `notebooks`。真实数据与 Notebook 输出保留在本地实验目录，代码仓库只收无输出模板。

```powershell
uv venv --python 3.12 .venv
$py = ".\.venv\Scripts\python.exe"
uv pip install --python $py -e ".[dev,download,analysis]"
uv pip check --python $py
$run = Join-Path ".test-tmp" ([guid]::NewGuid().ToString("N").Substring(0,8))
New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
& $py -m pytest -q -p no:cacheprovider --basetemp "$run/tests"
& $py -m ruff check --no-cache nltgrits tests examples notebooks
& $py -m ruff format --check --no-cache nltgrits tests examples notebooks
& $py examples/offline.py "$run/demo"
& $py -m nltgrits verify "$run/demo/batch" --raw-root "$run/demo"
```

pytest 可能清空 `--basetemp`，始终使用新的独立目录。Windows 请保持检出路径简短，避免长图层名与临时路径叠加超限。离线测试生成原生尺寸合成文件。下载故障测试使用回环 HTTP 服务，无需 Earthdata 凭据。实样、报告和大文件单独保存。

## 构建、安装与交付

```powershell
& $py -m build --outdir "$run/dist"
& $py tests/check_distribution.py "$run/dist"
Get-FileHash "$run/dist/*" -Algorithm SHA256
```

取该次构建出的 wheel，安装到另一新建环境，切到检出目录之外。用新环境的解释器运行 `python -I <检出目录>/examples/offline.py <独立新目录> --console`。脚本检查导入位置并对照两种 CLI 的输出。只安装 wheel 即可执行离线样例。完整流程参考 [CI](.github/workflows/ci.yml)，本地检查与 GitHub 托管执行分别登记。

## 变更审查

- 从 `main` 建短分支。测试放在 `tests/`，示例放在 `examples/`。涉及网格、QA 或格式的改动需给出可独立计算的预期值、受影响产品、旧版读取与回退方案。
- 明确记录合成样例、真实目录、真实原件三类证据。指出筛选范围、缺口含义和分母。未取得原件时保留待验收状态。
- 提交前逐项审阅 `git status --short`、`git diff --cached` 和归档成员。禁止提交本地凭据、原下载脚本、原始影像、生产清单、私人路径、构建缓存或测试输出。保留数据和失败证据。
- 版本号以 `nltgrits/__init__.py` 为准，同步 `CITATION.cff` 与 [CHANGELOG.md](CHANGELOG.md)。记录提交、软件包哈希与验证范围。正式发版、上传数据与改变许可需要项目维护者另行决定。
