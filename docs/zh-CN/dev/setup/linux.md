# Linux 开发与构建

[English](../../../dev/setup/linux.md)

[开发流程](../development.md) · [Linux 安装与启动](../../guides/setup/linux.md)

以下命令在项目根目录执行。准备 Git、含 venv 的 Python、Node.js 和 `web/package.json` 声明的 pnpm 版本，见[开发环境要求](../development.md#首次准备检出目录)。

## 从源码准备

```bash
project_dev="$PWD/dev"
mkdir -p "$project_dev/tmp"
export TMPDIR="$project_dev/tmp" TEMP="$project_dev/tmp" TMP="$project_dev/tmp"
(cd web && pnpm install --frozen-lockfile && pnpm run typecheck && pnpm run build)
bash start.sh
```

启动器在 `data/` 下准备隔离的 Python 环境，并在启动 HTTP 前下载词库和推荐依赖，不向系统 Python 安装应用依赖。Linux 保留终端运行，按 Ctrl+C 停止。

## 端口与数据目录

```bash
bash start.sh --lan --port 8191 --data-dir dev/verification/linux/data
```

每个验证实例使用独立端口与数据目录，不要与个人数据库、词库或图片共用。源码环境准备好后直接调用 Host 可查看 `python -m backend.host --help`。

## 构建便携包

一次性准备原生构建环境：

```bash
python3.12 -m venv dev/runtime/builder
./dev/runtime/builder/bin/python -m pip install -r backend/requirements-release.txt
```

随后执行构建：

```bash
./dev/runtime/builder/bin/python scripts/build_portable.py
```

构建器按锁文件安装前端依赖、检查类型、构建隔离产物、携带固定的资源下载清单并校验 ZIP。输出目录、报告与自动清理规则见[构建便携包](../development.md#构建便携包)；词库和 MiniLM 文件均在首次启动时下载，不打进发行包。

从 `releases/` 解压最终 ZIP 后运行 `./start.sh`。Linux x64 原生 CI 冒烟验证隔离启动、词库初始化、模型准备与 HTTP 就绪，不代表真实 GPU 出图兼容性；源码变更按需运行[分组检查](../testing.md)。
