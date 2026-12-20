# 架构与模块边界

[English](../../dev/architecture.md)

[文档导航](README.md)。本页只说明模块、职责和依赖；具体调用顺序见[调用和数据流](architecture/flows.md)，推荐内部见[推荐模块](architecture/recommendation.md)，兼容便携包升级见[手动应用更新](architecture/updates.md)。

Pictide 是前后端分离的本地 Web 应用。`web/` 是唯一浏览器入口，`backend/` 提供业务 API；部署时由同一 Python 进程提供已编译前端与 API，正常运行不需要 Node 服务。

## 架构图

当前模块职责如下。Web 后端中的应用编排层是交互核心，统一传递候选、评分、生成请求与反馈；候选、推荐、任务模块之间不直接调用或互相依赖。HTTP 宿主是独立 Web 服务；ComfyUI、OpenAI Images 与 Gemini 只承担生图能力，云端提示词会离开本地应用。

```mermaid
flowchart TD
    UI["浏览器：图片 Feed / 喜好 / 生成设置"]
    Host["Web 后端接入：HTTP API / 实时事件 / 生命周期"]
    App["应用编排核心：生成 / 反馈 / 预取 / 模块协调"]
    Rules["候选模块：共现扩展 / 完整提示词组合 / 连续变化预算"]
    Rec["推荐模块：候选组合评分 / MiniLM 特征 / 正负偏好学习"]
    Jobs["任务模块：调度 / 恢复 / 结果关联"]
    Backend["生成后端接口"]
    Comfy["ComfyUI API"]
    Cloud["OpenAI Images / Gemini Interactions"]
    Store["存储接口"]
    DB[("SQLite + 图片文件")]

    UI <--> Host
    Host <--> App
    App <--> Rules
    App <--> Rec
    App --> Prompt["提示词转换：所选标签转为自然语言"]
    Prompt --> LLM["OpenAI-compatible API / ChatGPT Responses"]
    App <--> Jobs
    Jobs --> Backend
    Backend --> Comfy
    Backend --> Cloud
    App --> Store
    Rules --> Store
    Rec --> Store
    Jobs --> Store
    Store --> DB
```


## 目录映射

```text
pictide/
  web/                         唯一前端，npm 包名 pictide-web
    index.html                 单一 HTML 入口
    src/main.tsx               React 应用入口与视图导航
    src/                       页面、交互控制器、共享组件与主题
    dist/                      Vite 发布资源
  backend/
    host.py                    HTTP API、SSE、静态资源、启动与关闭
    listeners.py               Host 持有的 runner、本机/局域网监听与运行时访问控制
    desktop/                   桌面会话、启动器、本地化文案和 Windows 托盘
    setup/                     本地生图资源/会话、Windows 准备界面与硬件检测
    application.py             生成、候选、评价、清理等应用编排
    domain.py                  公共输入校验及错误
    paths.py                   数据路径与本进程运行环境
    runtime_logging.py         有界日志、异常记录与启动输出收尾
    network.py                 共享系统代理选择与同步资源下载
    candidate/                 只读共现词库、预设、连续变化预算、宽松回退与标签类型
    recommendation/            组合特征、MiniLM、贝叶斯评分与学习
    task/                      调度、恢复、取消与结果关联
    generation/                生图接口、ComfyUI 工作流、OpenAI Images 与 Gemini
    prompting/                 自然语言转换、文本 API 协议与 ChatGPT 会话
    prompt_preparation.py      App 所有的转换复用、串行处理与新鲜度检查
    store/                     SQLite、图片/JSON、清理策略及回收
    updates/                   手动检查、下载、校验、替换与恢复
    update_cli.py              普通启动前的命令行更新编排
  corpus/                      离线元数据处理和发行词库配置
  data/                        可替换的数据根目录
  dev/                         开发环境、数据集、缓存和验证
  releases/                    最终发行归档
  docs/                        文档入口
    guides/                    使用指南
    dev/                       开发文档与主题概览
      architecture/            架构与流程细节
      reference/               API、数据与设计参考
    zh-CN/                     中文译文和开发历史
      dev/issues/              中文需求设计、变更与交付记录
  scripts/
    macos_launcher.swift       系统 AppKit 入口：准备窗口、菜单栏与服务生命周期
  tests/
    backend/                   按应用模块分组的 Python 检查
    corpus/                    离线处理检查
    scripts/                   打包、清理与启动脚本检查
    browser_server.py          供 web/tests/browser/ 使用的隔离 Python 服务
  start.cmd
  start.ps1
  start.sh
  start.command
```

| 图中模块 | 实际位置 | 职责与边界 |
| --- | --- | --- |
| UI | `web/` | 展示、草稿、键盘与交互；通过 HTTP/SSE 与宿主通信 |
| Host | `backend/host.py` | 请求与响应、来源检查、错误映射、静态资源、事件与生命周期；调用应用编排 |
| App | `backend/application.py` | 连接候选、推荐、任务与存储，编排漫游缓冲、设置版本与暂停条件 |
| Rules | `backend/candidate/` | 只读词库、共现预设与候选生成、序列预算；不调用生图服务 |
| Rec | `backend/recommendation/` | 完整组合评分、标签特征编码与正负偏好学习；不生成候选或调用生图服务 |
| Prompt / LLM | `backend/prompting/`, `backend/prompt_preparation.py` | 自然语言转换、OpenAI-compatible 与 ChatGPT Responses 协议、串行化与准备结果复用 |
| Jobs | `backend/task/` | 任务状态、幂等、恢复、取消与产物关联；依赖生图及存储接口 |
| Backend / Comfy / Cloud | `backend/generation/` | 注册适配器与能力，准备请求、提交、按能力查询并读取图片结果 |
| Store / DB | `backend/store/` | SQLite 与文件存储、原子反馈、图片提示词关联及懒清理 |

## 依赖规则

- Host 负责传输、来源检查和生命周期，通过 App 执行用例；不承载候选求解、推荐算法或 SQL。
- App 是候选、推荐、任务之间的唯一交互核心。它获取完整候选池、请求组合评分、选择组合并提交任务；评分不会回传候选进行重新抽取。
- Candidate、Recommendation、Task 不直接相互调用或导入。共享推荐请求/结果位于 `backend/recommendation/contracts.py`，候选快照位于 `backend/candidate/contracts.py`。
- Candidate 通过 Host 注入的存储接口读取在线词库和预设，不导入 SQLite 适配器；离线下载、导入工具独立使用 SQLite，不放入在线启动或请求链。
- Task 依赖 Generation 和 Store，负责确定任务的提交、事件核实、恢复、取消与结果关联；Generation 隔离协议差异；ComfyUI 返回远端任务引用，OpenAI Images 与 Gemini 在一次 HTTP 请求中返回完整结果。云端结果不确定的提交不自动重试。
- 对 `natural_language` 后端，App 在选定标签后、创建图片任务前调用 Prompting。Prompting 不选择候选，也不调用生图 API；其 ChatGPT 适配器通过注入的受保护凭据存储管理 OAuth 会话。`PromptPreparation` 经 `PromptStore` 协调已保存结果，Candidate 与 Recommendation 继续接收标签快照。详见[转换流程](architecture/flows.md#自然语言准备)。
- 浏览器通过 HTTP/SSE 管理展示、输入和草稿，不直接读写配置或数据库。提示词页是同一前端中的视图，没有额外站点或 iframe。
- Store 持久化任务、图片、反馈、快照和学习状态。反馈学习依据实际生成快照，不用当前词库覆盖历史语义。

## 前端引导

首次使用引导位于 `web/src/onboarding/`，分为通用可观察状态机、纯 Pictide 步骤规则和状态适配器。业务控制器与组件通过 `shared/ui-state.mjs` 发布已确认事实，通过 `shared/ui-targets.ts` 注册语义化元素引用，不导入引导步骤。`components/onboarding/` 的 React 展示层随布局变化测量组件，在目标附近展示带箭头和聚焦的提示卡，通过纯几何函数避开操作控件。

引导观察测试、保存、反馈、锚点变更的成功结果和图片实际载入状态。新引导在 bootstrap 已有生图 API 时从 `roam-start` 开始，否则先配置 API。Windows 本地准备在 HTTP/bootstrap 前保存并选择完整模型工作流，复用这一规则，不增加安装专用引导 API 或标记。导航沿用既有 UI 意图入口，生成与数据修改由用户操作原有控件触发。浏览器本地只保存引导进度和必要图片标识。详见[引导设计与验证](issues/first-run-guide.md)。

## 启动准备

每个默认本地模型必须声明独立显存、物理内存和支持环境。Windows TUI 在要求不满足或无法确认时阻止模型选择，安装器在下载该模型环境的资源前再次检查。DXGI 按单卡读取独立显存，共享内存和不同卡的容量不相加；未绑定执行卡时，对同品牌显卡按最小容量保守检查。详见[默认模型硬件要求](issues/model-hardware-requirements.md)。

源码与便携启动共用 `backend/application.py` 的 `PictideApplication.prepare_startup()`。它先调用 `backend/setup/vocabulary.py` 复用有效的本地词库，或从 `backend/setup/vocabularies.json` 固定的版本下载词库（交互式终端可选版，非交互默认 `filtered`，`--vocabulary` 可显式指定；下载断点存于 `cache/downloads/vocabularies/`，校验后导入并保留既有预设与历史）；再通过 `backend/recommendation/resources.py` 校验或下载固定 MiniLM 文件到所选运行数据目录。准备成功后，Host 才启动 HTTP/SSE 并打开浏览器；失败终止启动，保留未完成下载供下次重试。编码器只读取准备好的本地文件，离线 corpus 工具继续独立于启动链路。详见[推荐依赖准备](architecture/recommendation.md#推荐依赖准备)。

Windows 首次本地生图准备已实现，当前 NVIDIA 便携环境已验证；AMD、Intel 与 CPU 具有配置和模拟检查，尚未对应硬件实测。可交互桌面入口在运行目录初始化前确认数据位置，在 Windows 程序旁记住目录指针，并显式传给隐藏 worker；随后提供已有 API、本地 ComfyUI 准备与稍后配置，见[目录选择设计](issues/setup-data-directory.md)；`--setup` 显式重开，CLI 和无浏览器启动默认不提问。标准库 TUI 选择固定版本的官方 Windows 便携环境及可选模型配方，确认下载后展示下载、校验、解压和启动进度。每个推荐配方携带全部模型文件、完整默认 API 工作流与提示词/种子/输出绑定。准备好模型后，Host 启动自己拥有的 ComfyUI 子进程，通过既有应用接口保存并选择连接，再提供 HTTP/bootstrap，漫游和生成页可直接使用。已有配置保留，仅安装环境时继续手动配置流程。Host 负责子进程退出；安装器不操作业务数据库，不改变候选、推荐、任务或生图协议。详见 [Windows 准备设计与验证记录](issues/windows-first-run-tui.md)。

Windows 启动入口选择 `--desktop`：临时进度进程以 `CREATE_NO_WINDOW` 启动服务、转发启动输出，托盘注册成功后退出，兼容由 Windows Terminal 承载的启动终端。`backend/desktop/session.py` 在准备资源前取得数据目录锁并预留 HTTP 端口，HTTP 就绪后注册原生托盘并打开浏览器。启动失败时保留错误信息，托盘不可用时回退到原终端。托盘线程使用 Per-Monitor V2 DPI 感知，按任务栏 DPI 加载图标，不修改系统设置。托盘只负责打开网页、应用日志和请求 Host 正常退出，不承载业务状态。启动进度和托盘文案按系统显示语言使用简体中文或英文。`--cli` 与 `--no-browser` 保留终端模式；Linux 沿用既有终端入口。详见[桌面生命周期设计](issues/desktop-launcher.md)。

macOS `.app` 使用从 `scripts/macos_launcher.swift` 编译的轻量系统 AppKit 入口。`Contents/MacOS/Pictide` 负责准备窗口、菜单栏、数据目录会话锁和服务子进程；`PictideService` 以 `--cli --no-browser` 运行现有 Host。准备输出更新窗口，HTTP 就绪后打开浏览器；退出时向自己拥有的服务发送正常停止信号并等待结束。CLI 参数委托引擎处理，不新增业务 API 或 GUI 运行时。`backend/paths.py` 将 macOS 包的默认数据目录解析到用户的 Application Support，显式路径与环境变量继续优先。Windows 包通过最外层的 `Pictide.exe` 直接使用既有桌面生命周期。详见[桌面分发设计与验证状态](issues/desktop-distribution.md)。

可选的本地 ComfyUI 生命周期管理位于 `backend/setup/comfy_lifecycle.py`。Host 注入只读后端查询并负责启动和关闭；仅 localhost 可用的设置与识别接口不会把进程管理交给生图协议或 Task。`runtime/comfyui-lifecycle.json` 的显式配置将一个直接访问本机回环 HTTP 地址的已保存 ComfyUI API，关联到 Python、`main.py`、工作目录与参数列表，下次启动时生效。没有显式配置时，原有 Windows 托管安装继续保留自动模型/工作流交接，其他安装默认关闭。

`comfy_discovery.py` 只读检查已验证的便携/虚拟环境布局、Comfy Desktop 安装记录和 `/system_stats` 启动信息，不修改环境。识别保留模型与输入/输出参数，监听地址由关联 API 决定。生命周期服务先探测地址，复用可识别的已运行 ComfyUI，不取得其进程所有权。端口占用、路径无效和达到启动等待上限等错误会被报告，同时保持 Pictide 页面可访问。`comfy_process.py` 与原有安装器托管服务共用干净的子进程环境、有界日志、Windows Job Object 所有权和 POSIX 进程组清理。应用关闭后只停止本次会话创建的子进程；识别、保存设置和读取状态都不启动进程或提交生成任务。

ComfyUI 启动沿用 stdout 交接，显示不代表确定百分比的终端等待条、已用时间和最近一条经过截断与脱敏的日志。`backend/desktop/startup_progress.py` 只负责渲染，不根据耗时或日志推测完成百分比；成功仍以 `/system_stats` 就绪为准。Windows 启动器将实际终端能力与宽度传给隐藏 worker，使重定向输出保持纯文本并限频；直接 CLI 终端可原地动画。就绪、失败或取消都会正常结束等待行。进程所有权、启动顺序、HTTP 契约与日志保留继续由原有模块负责。

## 对外网络请求

资源下载与生图适配器共用 `backend/network.py`：`proxy_for_url()` 为 aiohttp 请求和 ComfyUI WebSocket 选择 HTTP(S) 代理，`open_url()` 为同步下载及每个跳转目标应用相同规则。代理发现与绕过沿用 Python 标准库，环境变量优先，其次是平台支持的系统配置。回环、非全局 IP、无点主机名及 `.localhost`、`.local`、`.lan` 始终直连；其他内网域名使用系统绕过列表或 `NO_PROXY`，分类不额外查询 DNS。PAC 脚本与 SOCKS 代理不在解析范围。共享 `tls_context()` 在 macOS 上通过 `truststore` 使用系统证书信任，为资源下载和生图会话提供 TLS 上下文；Windows 和 Linux 沿用 Python 默认信任配置。不注入全局 SSL 替换、不修改系统证书。本机启动探测保持直连，TLS 校验保持开启，云端图片独立下载会话继续隔离 API 凭据。用户说明见[网络代理](../guides/getting-started.md#网络代理)。

## 继续阅读

| 要了解的内容 | 主题 |
| --- | --- |
| 生成、预取与反馈的模块调用 | [调用和数据流](architecture/flows.md) |
| 推荐内部职责、特征和当前能力 | [推荐模块](architecture/recommendation.md) |
| 手动应用更新与安装恢复 | [应用更新](architecture/updates.md) |
| 所有 HTTP 字段与状态码 | [API 参考](api.md) |
| 数据文件、备份与表的归属 | [数据目录](data-layout.md)、[存储参考](reference/storage.md) |
| 如何新增前端或生图适配器 | [开发流程](development.md)、[页面设计规范](design-system.md) |
| 当时的设计决定与验证 | [需求记录](issues/README.md) |
