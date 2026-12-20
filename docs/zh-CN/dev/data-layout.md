# 数据目录与职责

[English](../../dev/data-layout.md)

[开发文档](README.md)。本页维护运行数据、开发材料与发行产物的目录约定；表结构见[SQLite 存储参考](reference/storage.md)，整理记录见[开发与发行目录分离](issues/development-release-directories.md)。

## 数据位置

数据目录按「启动参数 → PICTIDE_DATA_DIR → 旧 PICTIDE_WEB_DATA_DIR → Windows 记住的位置 → 默认 data」选择。源码版默认使用项目内 `data/`。Windows 和 Linux 发行包默认使用程序旁的 `data/`；macOS 应用默认使用包外的 `~/Library/Application Support/Pictide/`。替换 macOS 应用保留个人数据，移动 Windows 或 Linux 整个便携目录会同时带走包内数据；Windows 外部数据目录保持在所选位置。

Windows 可交互入口在应用初始化和下载前确认数据位置，并在程序旁（源码启动时为项目根目录）的 `pictide.local.json` 记住选择。该启动文件只保存目录指针，运行内容仍统一放在所选目录。程序内部路径相对保存，外部路径绝对保存。`--setup` 可重新选择；更换目录保留原数据，不自动迁移。显式参数和环境变量继续优先。源码启动会先准备 Python 环境，再进入应用引导。

自定义目录按系统查阅：[Windows](../guides/setup/windows.md#端口与数据目录) · [Linux](../guides/setup/linux.md#端口与数据目录) · [macOS](../guides/setup/macos.md#端口与数据目录)。相对路径按运行命令时所在目录解析。

## 运行数据

以下路径相对于所选 data：

| 路径 | 内容 |
| --- | --- |
| `db/pictide.sqlite3` | 图片、任务、反馈、后端、设置和推荐学习；运行时可能存在 WAL/SHM |
| `db/candidate.sqlite3` | 个人提示词预设、固定词、自定义标签类型与当前词库选择 |
| `libraries/*.sqlite3` | 可选择的只读统计词库（及可选的内置 `tag_types`/`tag_type_members` 分类表） |
| `credentials/` | 私密 ChatGPT OAuth 会话（Windows 为 `chatgpt.dpapi`，macOS/Linux 为仅所有者可读的 `chatgpt.json`）与 `chatgpt.lock` |
| `models/minilm/` | 启动前校验的推荐依赖，包含 model.onnx、tokenizer.json、config.json、tokenizer_config.json、special_tokens_map.json；中断下载保留 `.part` 文件 |
| `models/generation/` | Windows 本地准备下载的生图模型，按 ComfyUI 的 `diffusion_models/`、`text_encoders/`、`vae/` 等类型分目录；清理缓存时保留 |
| `images/` | 图片及同名提示词 JSON，仅含 positive / negative |
| `workflows/` | API 工作流；.backups 保存更新或删除前的版本 |
| `history-cleanup.json` | 历史图片保留天数，缺省 1 天 |
| `runtime/` | 源码 Python 环境；现有 Linux 包也在此保存随包程序。新 Windows 与 macOS 包的程序依赖位于用户数据之外 |
| `runtime/comfyui/` | Pictide 在 Windows 准备的 ComfyUI 与便携 Python 环境 |
| `runtime/local-generation.json` | 本地准备选择、安装版本与安装状态 |
| `runtime/comfyui-lifecycle.json` | 可选本地 ComfyUI 启停开关、关联生图 API、安装/Python/入口路径、工作目录与参数；独立于安装器状态 |
| `cache/` | Python、pip 等运行缓存，可重新生成 |
| `cache/thumbnails/` | 按需生成的 480px WebP 缩略图，按图片 ID 缓存并在原图变化后重建；删除不影响原图与反馈 |
| `cache/downloads/` | 本地生图安装归档与可续传的下载分段；`vocabularies/` 保存未完成的固定版本词库下载；模型权重放入 `models/generation/` |
| `cache/updates/` | 用户手动下载并校验的更新包 |
| `tmp/updates/` | 更新计划、辅助进程日志及结果 |
| `backups/updates/` | 更新前的程序备份与供手动恢复的数据库快照 |
| `tmp/` | 运行临时文件 |
| `logs/pictide.log` | 启动、应用事件、生图任务与异常 |
| `logs/comfyui.log` | Pictide 启动的 ComfyUI 输出；使用外部服务时不产生 |
| `backups/` | 数据备份，含用户数据导入前自动生成的 `before-user-data-import-<timestamp>/pictide.sqlite3` 快照 |

词库添加与选择见[提示词指南](../guides/prompts.md#添加与切换词库)。MiniLM 是推荐运行所需资源，独立放在 models，日常缓存清理保留该目录。源码与便携启动在提供页面前按固定清单补齐、校验文件，有效文件离线复用，详见[启动准备](../guides/getting-started.md#推荐依赖准备)。前端构建成品由程序提供，源码中的 web/node_modules 指向根目录 dev/runtime/frontend/node_modules。

## 运行日志

两类日志使用 UTF-8，单份达到 1 MiB 后轮换，各保留三份备份（`.1` 至 `.3`）。默认 INFO；启动前设置 `PICTIDE_LOG_LEVEL=DEBUG` 可启用调试消息。HTTP 访问日志保持关闭。任务事件包含标识、生图后端、耗时及带调用栈的失败信息；不主动记录完整提示词、API 凭据与请求正文。

托盘与菜单栏「查看日志」直接打开 `logs/pictide.log`，启动进度也写入其中。桌面启动器在 `tmp/` 中保留临时原始输出，启动成功后删除；失败时各平台仅保留最近三份。旧命名的历史日志保持原样。开发验证输出放入 `dev/verification/`。

## 开发材料

开发材料和发行产物相对于项目根目录组织，data 专用于程序运行：

| 路径 | 内容 |
| --- | --- |
| [`corpus/`](corpus.md) | 版本管理的离线下载、可配置统计处理工具和依赖清单 |
| [`docs/dev/`](../../dev/README.md) | 英文开发文档、架构与接口参考，纳入版本管理 |
| [`docs/zh-CN/`](../index.md) | 中文译文，以及中文开发流程、设计规范与需求记录 |
| `dev/datasets/` | 长期保留的原始 Parquet、下载清单、可选标签分类缓存（`danbooru-tag-taxonomy/tags.csv`）及手动离线处理产物 |
| `dev/runtime/frontend/`、`dev/runtime/importer/`、`dev/runtime/builder/` | 前端依赖、离线导入环境与独立便携构建环境 |
| `dev/models/` | 历史构建模型资源；当前构建不使用该目录，已有文件保留 |
| `dev/cache/portable/` | 可重建的便携统计状态、成品词库、报告与 `exports/<fingerprint>/` 下的预构建导出 |
| `dev/cache/`、`dev/tmp/` | 其他开发缓存与临时文件 |
| `dev/build/` | 临时前端产物、PyInstaller 工作区与便携包展开目录；构建成功或失败后自动回收 |
| `dev/verification/` | 独立验证实例、截图和报告；便携构建报告保存在 `portable/版本-平台-架构/build-report.json`，失败时也保留 |
| `dev/maintenance/` | 本机维护脚本和执行记录 |
| `dev/designs/`、`dev/previews/` | 设计素材及历史截图 |
| `dev/legacy/` | 退役的词库目录、模型下载缓存与历史临时材料 |
| `releases/` | 最终 `pictide-版本-平台-架构.zip` 便携包与 `vocabularies-<contentfingerprint12>/` 下完成的独立词库发行资源；构建展开目录与验证报告归入 `dev/` |

便携构建将下载清单与应用本体解耦。`scripts/build_portable.py` 自动安装锁定的前端依赖、检查类型并构建临时前端产物后再打包，保留源码运行目录 `web/dist/`；词库数据库与模型权重均不进入发行包。`backend/setup/vocabularies.json` 固定两版已发布词库，`backend/recommendation/model.json` 固定 MiniLM。启动时自动下载缺失资源并校验，词库放入 `libraries/`、MiniLM 放入 `models/minilm/`，未完成的词库下载保留在 `cache/downloads/vocabularies/`；已有有效本地词库直接复用。

最终包默认输出到 `releases/`，`--output-dir DIR` 可指定已有目录；归档检查完成后原子替换同名 ZIP。原始元数据、`corpus/resources.json`（同时固定原始数据集与 `taxonomy` 标签分类数据集）及离线词库缓存仍属于开发者资源，详见[数据处理](corpus.md)。Windows 可选本地生图下载使用独立锁定的环境清单与模型配方，便携 ZIP 不捆绑 ComfyUI 或生图权重。

源码版与发行版使用相同的个人数据职责与相对路径。源码启动环境是 `data/runtime/venv`。Windows 将 `Pictide.exe`、`_internal/` 与 `data/` 并列；macOS 将原生 `Pictide` 入口、`PictideService` 引擎、framework 和随包资源封装在 `Pictide.app` 内。Linux 保留 `data/runtime/pictide/`。历史报告中的路径反映当时位置，当前映射见 dev/maintenance。独立安装的 ComfyUI 保留自己的目录；Pictide 受管版本的环境、模型、下载状态与日志放在所选 data 内，通过额外模型路径暴露 `models/generation/`，服务日志为 `logs/comfyui.log`。保存的工作流与生图 API 沿用现有工作流和数据库存储。

## 数据生命周期

Docker 将完整运行数据根目录挂载到 `/data`；默认 Compose 命名卷在替换容器时保留数据库、图片、反馈、按清单下载的词库/模型、缓存与日志，镜像层只包含应用代码与构建好的前端资源。卷权限与重建命令见 [Docker 部署](../guides/setup/docker.md)。

开发缓存、前端备份和验证文件可使用[项目清理脚本](cleanup.md)生成审核清单，保留长期资源与个人数据。

- 后端保存产生不可变修订，已有任务引用提交时快照；工作流编辑前保留版本备份。
- 喜欢图片跨栏目保留。清理未喜欢图片会回收图片与提示词 JSON，任务历史继续保存。
- 从喜欢图开始漫游会写入 `roam_origins` 引用与提示词快照，不复制图片/任务也不改变原来源；`roam_images` 视图合并原生漫游图与引用原图，`artifact_revision_offset` 确保隐藏原图恢复可见时修订号单调递增。
- 生成、喜欢与最近取消喜欢网格共用缩略图缓存；既有删除队列会同步回收对应缩略图，并在写入/清理时与删除墓碑串行化。
- 撤回喜欢会在图片记录中写入 24 小时保护截止时间，自动过期和漫游数量清理跨重启遵守该期限；生成页显式清空维持原有语义。
- 时间清理和漫游历史数量清理在启动与操作入口执行，说明见[设置与清理](../guides/settings.md#历史图片清理)。
- 反馈与待学习记录同事务落库，推荐在后台处理；历史记录按生成时快照解释。提示词快照保留完整源标签与正/负通道，但不单独记录某词当时是预设固定、手动锚点还是随机抽取，旧图逐词锚点无法精确还原。

备份与恢复步骤见[用户指南](../guides/backup.md#备份与恢复)。需要保留本机开发环境、原始数据或发行产物时，另行备份根目录 `dev/` 与 `releases/`。
