# Windows 开发与构建

[English](../../../dev/setup/windows.md)

[开发流程](../development.md) · [Windows 安装与启动](../../guides/setup/windows.md)

以下命令在项目根目录执行。准备 Git、Python、Node.js 和 `web/package.json` 声明的 pnpm 版本，见[开发环境要求](../development.md#首次准备检出目录)。

## 从源码准备

将开发临时文件保留在检出目录内，按锁文件安装前端依赖并构建：

```powershell
$projectDev = Join-Path (Get-Location) 'dev'
New-Item -ItemType Directory -Path "$projectDev\tmp" -Force | Out-Null
$env:TEMP = "$projectDev\tmp"
$env:TMP = $env:TEMP
Push-Location web
pnpm install --frozen-lockfile
pnpm run typecheck
pnpm run build
Pop-Location
.\start.cmd
```

源码启动器在 `data/` 下准备运行环境，并在开放网页前下载词库和推荐依赖。桌面启动展示临时进度后驻留系统托盘，启动失败时保留错误提示。托盘可重开网页、查看日志或退出；提示与菜单跟随系统语言（简体中文或英文）。

交互式首启引导会先确认数据目录，再提供接入已有 API、本地准备 ComfyUI 或稍后配置。准备好模型后会自动保存完整默认工作流，网页可直接从「开始漫游」开始。NVIDIA 本地准备已实机验证；AMD、Intel 与 CPU 仅完成配置与模拟检查。详见[用户指南](../../guides/setup/windows.md)。

## 端口与数据目录

验证使用独立端口与数据目录：

```powershell
.\start.cmd -Cli -Lan -Port 8191 -DataDir dev/verification/windows/data
```

源码启动器使用 `-Cli`、`-Lan`、`-Port`、`-DataDir`，便携可执行文件使用 `--cli`、`--lan`、`--port`、`--data-dir`：

```powershell
.\Pictide.exe --cli --lan --port 8191 --data-dir dev/verification/windows/data
```

CLI 和无浏览器启动默认不交互；使用便携包重新打开准备引导时显式添加 `--setup`。临时实例勿与个人 SQLite、词库和图片共用。

## 构建便携包

一次性准备独立原生构建环境：

```powershell
py -3.12 -m venv dev/runtime/builder
.\dev\runtime\builder\Scripts\python.exe -m pip install -r backend/requirements-release.txt
```

使用该解释器执行构建：

```powershell
.\dev\runtime\builder\Scripts\python.exe scripts/build_portable.py
```

构建器负责锁定前端安装、类型检查、临时产物构建、打包与归档校验；词库和 MiniLM 文件均在首次启动时下载。输出、缓存与自动清理规则见[构建便携包](../development.md#构建便携包)。

最终 ZIP 输出到 `releases/`，报告留在 `dev/verification/portable/`。解压后运行最外层 `Pictide.exe`，保持 `_internal/` 与其并列。交付前运行相关[分组检查](../testing.md)；模拟生成不代表真实 GPU 兼容性。
