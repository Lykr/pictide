# 候选词库与预设

[English](../../../../dev/reference/api/candidate.md)

[API 索引](../../api.md) · [通用约定与错误](../../api.md#通用约定)

## 词库文件管理

| 方法 | 路径 | 请求 | 响应 |
| --- | --- | --- | --- |
| GET | `/api/candidate/library` | 无 | `{selected,libraries:[{filename,tag_count,relation_count,bytes}]}` |
| POST | `/api/candidate/library` | multipart/form-data，字段 `file`，`.sqlite3` 或 `.sqlite3.gz` | 201，`{filename,tag_count,relation_count,bytes}` |
| PUT | `/api/candidate/library` | JSON `{filename}` | `{selected}`，立即使用 |
| DELETE | `/api/candidate/library` | JSON `{filename}` | `{selected,libraries,deleted}` |

文件放在所选数据目录的 `libraries/`。GET 刷新目录和所选文件状态；有效文件需要 tags、correlations、dataset 表，来源为 ready，dataset.min_cooccurrence 是词库保留关系的正整数下限。上传和 gzip 解压各支持最大 2 GiB，同名自动编号，仅复制统计表（及可选的内置 `tag_types`、`tag_type_members` 表）。页面在上传成功后调用 PUT 自动选用。选择保存到个人配置库，已有预设、任务和预取保留，状态变化复用 candidate 事件。

DELETE 永久删除一个已验证的词库文件。删除当前词库后按文件名顺序切换到下一个有效词库；没有其他词库时切换到内置空词库。预设、图片、任务、反馈和学习偏好不变；无效、缺失或正在使用的文件返回 `400`，当前选择保持不变。

## 候选词库、预设与预览

| 方法 | 路径 | 请求 | 响应 |
| --- | --- | --- | --- |
| GET | `/api/candidate/tags` | `query`，`page=1`，`page_size=15`（1–200） | `{tags:[{id,name,post_count}],total,page,page_size}` |
| GET | `/api/candidate/dataset` | 无 | 数据状态、来源、修订、图片总数、`tag_count` 和词库下限 `min_cooccurrence` |
| GET | `/api/candidate/presets` | 无 | `{presets:[{id,name}]}` |
| GET | `/api/candidate/presets/{id}` | 无 | `{id,name,document}` |
| POST | `/api/candidate/presets` | `{name,document,id?}` | 保存后的 `{id,name,document}` |
| DELETE | `/api/candidate/presets/{id}` | `{}` | `{deleted:布尔值,id}` |
| POST | `/api/candidate/generate` | 候选生成参数 | 完整组合及报告 |
| POST | `/api/candidate/relations` | `{anchor,terms:[完整词项]}` | `{anchor:{text,known},relations:[{text,known,pmi,count}]}` |
| GET | `/api/candidate/tag-types` | 可选 `query` | `{tag_types:[{id,name,source,count,tags?}]}`；合并自定义与内置类型 |
| POST | `/api/candidate/tag-types` | `{name,tags:[词项],id?}` | `200`；新建的自定义标签类型 `{id,name,source:"custom",count,tags}` |
| PUT | `/api/candidate/tag-types/{id}` | `{name,tags:[词项]}` | 更新后的自定义标签类型 |
| DELETE | `/api/candidate/tag-types/{id}` | `{}` | `{deleted:布尔值,id}`；同步从漫游 `pinned_types` 移除 |
| POST | `/api/candidate/tag-types/resolve` | `{tags:[词项]}` | `{types:{tag:[{id,name,source}]}}`；将标签映射到全部匹配的内置和自定义类型 |

标签类型 `POST`/`PUT` 请求体上限为 256,000 字节；自定义名称须为 1–80 字符且不区分大小写唯一，标签须为 1–500 个非空字符串。`builtin:` 类型来自当前词库且只读；`custom:` 类型可编辑并存于个人配置库。

词库只读，无添加、编辑、删除词库词项的 HTTP 接口。原名保留下划线，例如 black_hair；搜索支持空格等价匹配，按词频降序、同频名称排序。候选最终输出使用逗号分隔、空格连接词。

预设 POST 省略 id 创建，提供已有 id 更新。预设是可编辑的固定词和共现参数，不修改只读词库。保存与生成均使用 max(预设最低共现次数, 当前词库下限)；切换词库保留已存预设，页面只自动提高不足的草稿值，保存才写入。

### 预设 document

个人预设库为空时，启动创建 `default` 预设，初始值为 `base_positive:["general"]`、`base_negative:[]`；已有预设保持原值。下表默认值用于校验提交文档时补齐省略字段，显式传入的空数组保持为空。

| 字段 | 范围 | 默认 |
| --- | --- | --- |
| `base_positive` / `base_negative` | 完整词项字符串数组，允许自定义文本 | `[]` |
| `min_tags` | 整数 1–1000 | 10 |
| `max_tags` | 整数 min_tags–1000 | 30 |
| `pmi_threshold` | 有限数值 | 0 |
| `min_cooccurrence` | 正整数，最大安全整数；有效值至少为当前词库下限 | max(10, 词库下限) |
| `change_budget` | 整数 0–2000 | 2 |
| `blocked_keywords` | 关键词字符串数组 | `[]` |

固定正向词数不得超过 max_tags。新增正向词必须与已有词库正向词满足 PMI 和最低共现次数。当参与条件的锚点达到 4 个及以上且严格全交集已无可用候选时（漫游可通过 `relax_enabled`、`relax_min_anchors`、`relax_pool_target` 调整；独立 `/api/candidate/generate` 使用该默认值），扩展会按需切换为法定人数宽松回退（从最高匹配数向下取至至少匹配 2 个锚点，若无则回退至 1 个，尽量凑足 `relax_pool_target` 个候选；按全部活跃锚点的平均 PMI 评分，未命中且无冲突的锚点按 `min(0, pmi_threshold)` 计，并叠加轻量词频抑制 `1 / log2(max(4, post_count))`）。宽松模式下仍对全部锚点与每步新增随机标签执行严格冲突排斥：表内 `pmi <= -1.0` 的显式负相关对，或表中缺失但按独立期望共现隐含 `pmi <= -1.0`（`post_count(a) * post_count(b) >= 2 * dataset.min_cooccurrence * dataset.post_count`）的高频互斥对会被直接剔除。顺流引用校验在达到锚点阈值时也采用同等宽松规则（至少匹配 2 个锚点）与冲突排斥。当词库包含 `tag_types` 时，候选权重会优先提升尚未覆盖的视觉类型（`2.0×`）并抑制已覆盖类型（`1 / (1 + count)`）。自定义固定词无统计，不参与相关性门槛，负向词不参与 PMI 比较，但自动抽取会排除与负向列表完整同名的词（忽略大小写，空格/下划线等价）；显式固定正向词保留。关键词只过滤新抽取词，大小写不敏感，空格与下划线等价。

### 候选生成参数

| 字段 | 范围及默认 |
| --- | --- |
| `preset_id` | 必填，非空预设 ID |
| `mode` | `random_each_run / fixed_seed / sequence`，默认 random_each_run |
| `seed` | 整数 0–9007199254740991，默认 0，提示词种子 |
| `sequence_step` | 整数 0–1000，默认 0，仅 sequence 使用 |
| `max_steps` | 整数 1–1000000，省略时 100；所有模式的扩展搜索上限 |
| `seed_control` / `step_control` | `fixed / increment / decrement / randomize`，默认 fixed |
| `document` | 可选预设草稿，覆盖已保存预设内容 |
| `pinned_types` | 可选，最多 10 个标签类型 ID（`builtin:<slot>` 或 `custom:<id>`）；每个类型强制随机抽取一个成员标签（优先共现相关性，回退词频/均匀抽样） |
| `backend_id` | 可选，预览转换使用的已保存生图 API；省略时只生成标签，自然语言后端会增加 `rendered`。这是 App 编排参数，不属于 Candidate 算法参数 |

生成后控制用于任务多轮生成时推进下一轮参数；单次预览返回当前结果，不自动推进。random_each_run 每次生成新的提示词种子；图像种子在任务请求中单独设置。

响应包括 `positive,negative,seed,selected_tags,candidate_id,source_id,preset_id,mode,report`。selected_tags 每项含 `id,text,categories,channel,source_id`。`report` 为 `{stop_reason,tag_count,unrecognized_fixed}`；sequence 另有 `{seed,step,change_budget,changes}`。

自然语言预览保留原有标签字段，增加 `rendered:{positive,negative,preparation_id,signature,prompt_type}`。主动预览会调用配置的 LLM，读取历史结果不会。向[任务提交](jobs.md)传入准备 ID 与相同标签，可复用完全一致的文本；配置变化或准备记录过期时返回 409，不会静默替换预览结果。独立预览调用之间不沿用之前的自然语言措辞。

目标长度在上下限内均匀抽取，共现不足或搜索上限到达时返回当前组合，不因未达到目标长度报错。stop_reason 可能为 `target_length,search_limit,no_eligible_tags,budget_zero`。数据未 ready 或参数无效仍返回错误。

Relations 仅查询当前词项关系，不创建生成任务；已知词对缺记录表示未保留统计，pmi/count 为 null；当前试用词库按共现 ≥1,000 次保留关系；自定义词 known=false，无统计。不能将 null 当作零共现或 PMI=0。
