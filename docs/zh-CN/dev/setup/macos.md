# macOS 开发与构建

[English](../../../dev/setup/macos.md)

[开发流程](../development.md) · [macOS 安装与启动](../../guides/setup/macos.md)

以下命令在项目根目录执行。准备 Git、Python、Node.js 和 `web/package.json` 声明的 pnpm 版本，见[开发环境要求](../development.md#首次准备检出目录)。

## 从源码准备

```bash
project_dev="$PWD/dev"
mkdir -p "$project_dev/tmp"
export TMPDIR="$project_dev/tmp" TEMP="$project_dev/tmp" TMP="$project_dev/tmp"
(cd web && pnpm install --frozen-lockfile && pnpm run typecheck && pnpm run build)
chmod +x start.sh start.command
./start.command
```

源码启动器在 `data/` 下准备 Python 环境，并在启动 HTTP 前校验下载词库和推荐依赖。源码启动保留终端；便携 `.app` 提供原生准备窗口与菜单栏生命周期。

## 端口与数据目录

```bash
./start.sh --lan --port 8191 --data-dir dev/verification/macos/data
```

测试使用独立端口与运行目录，不要共享用户 Application Support 目录。源码环境准备好后直接调用 Host 可查看 `python -m backend.host --help`。

## 构建便携包

在装有 Xcode Command Line Tools 的原生 macOS 上构建。先确认 Swift 编译器可用：

```bash
xcrun --find swiftc
```

一次性准备独立 Python 构建环境：

```bash
python3.12 -m venv dev/runtime/builder
./dev/runtime/builder/bin/python -m pip install -r backend/requirements-release.txt
```

使用该解释器执行构建：

```bash
./dev/runtime/builder/bin/python scripts/build_portable.py
```

构建会用系统 AppKit 编译 `scripts/macos_launcher.swift`、打包服务并生成包含 `Pictide.app` 的 ZIP。输出、报告与自动清理规则见[构建便携包](../development.md#构建便携包)；词库和 MiniLM 文件在首次启动时下载。签名采用 ad-hoc，暂不接入 Developer ID 或 Apple 公证。

`Contents/MacOS/Pictide` 负责准备进度、菜单栏、会话锁与子服务，`PictideService` 运行 Host；浏览器在 HTTP 就绪后打开，退出时请求服务正常关闭。CLI 参数委托引擎处理：

```bash
/Applications/Pictide.app/Contents/MacOS/Pictide --cli
```

默认个人数据目录位于用户 Application Support 下，替换 `.app` 会保留数据；显式路径和环境变量优先。Intel 与 Apple Silicon 各自进行原生 CI 构建和启动检查；实机验证请使用校验和匹配的 Actions 产物，见[GitHub Actions 发版](../development.md#github-actions-发版)。
