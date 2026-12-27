# 漫游

[English](../../../../dev/reference/api/roam.md)

[API 索引](../../api.md) · [通用约定与错误](../../api.md#通用约定)

## 漫游

| 方法 | 路径 | 请求 | 响应 |
| --- | --- | --- | --- |
| GET | `/api/settings/roam` | 无 | 漫游配置与状态，见下表 |
| PUT | `/api/settings/roam` | 配置字段，见更新规则 | 保存后的配置与状态 |
| GET | `/api/roam/view` | 无 | `{artifact_id,viewed_at}` |
| PUT | `/api/roam/view` | `{artifact_id,viewed_at}` | 实际保存并解析后的观看位置 |
| POST | `/api/roam/start` | `{artifact_id}`；已喜欢的图片 ID | 新的观看位置 `{artifact_id,viewed_at}` |
| POST | `/api/roam/regenerate` | `{artifact_id}`；当前可见的漫游图片 ID | `{job}`；按当前漫游后端、随机 `seed: -1` 与该图原有提示词（及兼容尺寸或固定画幅）直接入队 1 个新漫游任务，不清空预取、不重复调用 LLM；漫游顺序中紧随原图之后插入，保留前方已预取图片供继续浏览复用，同时保持真实 `created_at` 以确保喜欢排序与过期清理准确；若图片已隐藏、清理或非可见漫游图则返回 `404` |
| POST | `/api/roam/ensure` | `{anchor_id:null或图片ID,demand:false}`；两项均可省略 | 预取状态，可能包含新建的 `job` |

### 配置

| 字段 | 类型及范围 | 默认 |
| --- | --- | --- |
| `prefetch_count` | 整数 0–20；0 关闭自动预取 | 2 |
| `max_history_images` | 整数 0–100000；0 关闭数量清理 | 20 |
| `backend_id` / `preset_id` | 字符串；空串自动选择 | 空串 |
| `playback_interval_seconds` | 整数 1–600 | 8 |
| `playback_style` | `single / scroll` | `single` |
| `scroll_speed` | `slow / normal / fast`；24 / 48 / 80 CSS 像素/秒 | `normal` |
| `liked_tags_only` | 布尔值；喜欢范围 / 全部范围 | `false` |
| `use_canvas_pool` | 布尔值；从当前生图 API 的画幅池随机选可用尺寸，false 沿用 API 固定尺寸 | `true` |
| `prompt_mode` | `random` 漂流 / `along` 顺流（旧库 `stay` 值自动迁移为 `random`） | `random` |
| `candidate_count` | 整数 1–20 | 10 |
| `recommendation_strength` | `standard / strong` | `standard` |
| `strong_candidate_multiplier` | 整数 1–5 | 2 |
| `relax_enabled` | 布尔值；高锚点时是否启用法定人数宽松回退与词频抑制 | `true` |
| `relax_min_anchors` | 整数 2–50；触发宽松回退的最少锚点数 | 4 |
| `relax_pool_target` | 整数 10–500；严格交集无可用候选切换宽松回退后，尽量维持的候选池规模 | 60 |
| `max_tags_limit` | 整数 0–1000；漫游单次正向标签总数上限（含预设固定词、锚点与随机标签），0 表示不额外限制；锚点已超上限时全部保留且不再补充随机词 | 45 |
| `pinned_canvas` | `{width,height}`，1–16384 的整数像素，须受当前 API 支持；null 恢复漫游设置 | `null` |
| `pinned_positive` | 非空完整词项的字符串数组 | `[]` |
| `excluded_positive` | 非空完整词项的字符串数组，忽略大小写且空格与下划线等价 | `[]` |
| `pinned_types` | 最多 10 个标签类型 ID（`builtin:<slot>` 或 `custom:<id>`）；每个类型每次随机抽取一个成员标签 | `[]` |
| `preset_base_positive` | 只读，当前预设的固定正向词 | `[]` |

响应还包含 `artifact_revision,paused,preference_learning`，暂停时可附 `error`。`epoch` 为内部状态，不作为 HTTP 字段提交。

PUT 可单独更新以下任意一项或组合：`playback_interval_seconds,playback_style,scroll_speed,liked_tags_only,prompt_mode,candidate_count,recommendation_strength,strong_candidate_multiplier,relax_enabled,relax_min_anchors,relax_pool_target,max_tags_limit,pinned_positive,excluded_positive,pinned_types,use_canvas_pool,pinned_canvas`。更新预取数量、历史数量、后端或预设时须携带 `prefetch_count`，其他未传项保留。切换到另一云端后端时，本次保存强制 `prefetch_count=0`；同一后端之后再次明确保存可开启。创建首个云端后端或将当前后端改为云端时也关闭自动预取。Danbooru 云端生成要求预设负向提示词为空。

切换范围、方式、后端、预设、锚点、宽松回退设置或画幅池模式会保留当前图并使后续旧预取失效；执行中的旧结果完成后隐藏。只改播放间隔、播放方式、画轴速度、候选数量、推荐力度或强力候选倍数保留已有预取。预设固定词优先，与之重复的锚点会被移除；新增的有效（未排除）`pinned_positive` 锚点会同步上移本次生成的 `min_tags` / `max_tags`，上限为 `max_tags_limit`（默认 `45`，设为 `0` 时上限为 `1000`），且不低于 `effective_count`（预设固定词 + 有效正向锚点 + `pinned_types` 数量）。数量清理仅统计当前图之前的漫游图片，超限未喜欢图清理，喜欢图仅从漫游隐藏。

排除项优先于漫游中的固定与随机正向词，并在保存时移除冲突的手动锚点；顺流模式下若上一组可变标签包含排除项则重新生成。排除列表仅作为漫游范围内的候选约束生效。

非空 `pinned_canvas` 优先于画幅池和 API 固定尺寸。保存或清除固定会保留当前图，使后续旧结果失效；重复保存相同值不改变 epoch。浏览器与提示词锚点一样，等下一次导航再准备新预取。固定画幅期间修改画幅池不影响已有预取；即使池内容变化，固定像素仍保留。之后的 API 配置若不支持该尺寸，需清除固定或选择可用值。

画幅池模式对当前 API 的可用尺寸均匀抽样，未关联时沿用固定尺寸。App 在自然语言准备之后、任务落库之前确定宽高；Task 在提交和恢复时复用已保存像素，不改变 Candidate、Recommendation 或 LLM 输入。参见[画幅池配置](backends.md#画幅池)。

### 观看位置与预取

`POST /api/roam/start` 从任意已喜欢的原图（含生成页图片与已从漫游隐藏的图片）开始漫游。存储层在同一事务中建立引用、恢复其漫游可见性、推进观看位置和列表修订号，并使旧未来预取失效；排队中的旧任务被取消，已接受的旧任务完成后隐藏。原文件、来源、喜欢状态和偏好证据保持不变。此操作以图片原有正向标签（排除当前预设固定词，按空格/下划线等价与忽略大小写去重）替换手动锚点，自然语言任务使用保存的源标签；同时清除排除项、已固定标签类型和固定画幅。预设固定词与其他漫游设置保留，不创建新图片任务。浏览器打开该图并保持暂停，正常 Ensure 请求会恢复预取。顺流按当前词库和预设解析源标签，不兼容时回退为新候选。不可用或不再喜欢的图片返回 `404`，畸形请求返回 `400`。

`artifact_id` 可为 null；非空时必须是可见漫游图片。`viewed_at` 为非负安全整数，仅严格较新的时间戳更新。原图已隐藏或清理时 GET 可解析到邻近图。

画轴（Scroll）播放以覆盖视口中心（若中心落在间隙则取最近边缘）的图片为准，通过同一观看位置接口持久化，确保锚点改动保留正在观看的图片。刷新后恢复该图，更早图片受历史数量上限约束。纯展示选项保留生成设置、预取和暂停错误；单图展示时间在画轴模式下保留保存值。

Ensure 响应包括 `enabled,prefetch_count,target,waiting_for_liked_tags,preference_learning,ready,pending,roam_pending,paused`，按实际情况附 `job,error,recommendation_error,backend_id,preset_id`。`ready` 为锚点之后可看图片数，`pending` 为全应用未完成任务数，`roam_pending` 为未失效的漫游未完成任务数。

一次调用最多创建一个漫游任务，不等待图片生成完成；`demand:true` 在关闭预取时仍可主动请求下一张。喜欢范围空池时返回 `waiting_for_liked_tags:true`，不回退全词库。自动播放计时在浏览器中处理，Ensure 不启动定时投喂循环。

自然语言后端通过 `preparing_prompt:true` 报告图片任务创建前的异步文本转换阶段。重复调用共享同一次准备，完成后发布 jobs 事件；失败会暂停当前 epoch，不提交图片，也不静默重试。暂停时，即使全部值未变，完整保存漫游设置也会明确开启新 epoch。该操作不修改生图 API 配置或已有图片任务；读取和仅更新选项不会授权重试。漂流请求重新措辞；顺流提供此前标签与文本，并在标签未变时复用兼容文本。自然语言云端配置可以保留负向概念，由 LLM 融入正向描述。
