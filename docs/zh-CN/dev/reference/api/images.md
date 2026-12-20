# 图片、反馈与偏好评分

[English](../../../../dev/reference/api/images.md)

[API 索引](../../api.md) · [通用约定与错误](../../api.md#通用约定)

## 图片与反馈

| 方法 | 路径 | 请求 | 响应 |
| --- | --- | --- | --- |
| GET | `/api/artifacts` | 图片列表查询参数 | 图片窗口，见下文 |
| GET | `/api/artifacts/{id}/image` | 无 | 图片文件二进制 |
| GET | `/api/artifacts/{id}/image?thumbnail=1` | 无 | 缓存的 WebP 缩略图，长边最多 480px |
| GET | `/api/artifacts/{id}/image?download=1` | 无 | 原图附件下载，仅限当前喜欢图片 |
| POST | `/api/liked/export` | `{ids:[image_id,...]}` | 所选原图的 ZIP 附件 |
| GET | `/api/liked/recently-unliked` | `limit`（1–200，默认 100）、不透明 `before` 游标 | `{artifacts,has_more,next_cursor,total,server_time,revision}` |
| GET | `/api/artifacts/{id}/prompts` | 无 | 下载 JSON：`{positive,negative,source_prompts?}` |
| PUT | `/api/artifacts/{id}/feedback` | `{value:1或-1或null}` | `{artifact,artifact_revision}` |
| DELETE | `/api/generated` | `{}` | `{removed,hidden,revision,pending_files}` |
| DELETE | `/api/generated/{id}` | `{}` | 同上，仅一张生成页图片 |

### 图片查询

| 参数 | 说明 |
| --- | --- |
| `liked` | `1` 仅喜欢图片，否则全部评价状态 |
| `limit` | 1–200，默认 200；喜欢页客户端使用 100 |
| `before` | 上一窗口的 `next_cursor`，继续读取更早图片 |
| `source` | `all / roam / generate`，默认 all |
| `around` | 漫游窗口中心图片 ID；仅 source=roam，不能与 before 或 liked=1 同用 |
| `tag` | 可重复，如 `?liked=1&tag=smile&tag=long%20hair`；仅喜欢筛选，多个条件为 AND |

响应为 `{artifacts,has_more,has_newer,anchor_id,next_cursor,total,counts,source,revision}`。通常按时间和 ID 从新到旧排列。`counts` 包含 `artifacts,roam,generate,liked`，是全局计数；`total` 为本次筛选总数。`next_cursor` 在还有更早图片时为末项 ID，否则 null。

`source=roam` 选择可见的漫游成员，包括通过[从此漫游](roam.md#观看位置与预取)引入的喜欢生成图。每张产物的 `source` 仍保留其原始生成来源，因此被引用的原图可同时出现在漫游与生成中，各分区计数之和不必等于 `artifacts`。

### Artifact

主要字段：`id,job_id,node_id,output_index,created_at,local_path,content_type,deleted_at,generated_hidden_at,roam_hidden_at,unliked_protected_until,positive,negative,source_prompts?,seed,width,height,feedback,source,backend_kind,seed_applied,image_url`。`image_url` 指向同源图片接口；`seed` 是图像种子，是否实际应用看 `seed_applied`；OpenAI Images 与 Gemini 为 false。`backend_kind` 标识生成适配器，内部保存的种子不表示云端图像可确定复现。词项信息以生成时实际文本为准。可空的 `width,height` 为任务保存的请求尺寸，不是测量的输出尺寸；漫游「固定当前」优先使用它们，旧任务或固定尺寸任务则使用已载入图片的原始像素宽高。

反馈 `1` 喜欢、`-1` 不喜欢、`null` 撤回为未评价。反馈落库后返回，偏好学习及本次反馈触发的清理由编排层后台处理；评分可能暂时使用上一版偏好。重复设置同一状态不重复计入学习。

从喜欢转为其他状态时会原子记录 24 小时 `unliked_protected_until` 截止时间，在此之前自动过期与漫游数量清理都会跳过该图（跨重启保留），反馈与偏好学习仍立即生效；重复撤回保留原截止时间。

`recently-unliked` 返回未过期缓冲内、未删除的当前非喜欢图片（含已从漫游或生成隐藏的图），忽略喜欢页标签筛选与排序，按截止时间与 ID 降序排列。将 `next_cursor` 原样传为 `before` 可稳定分页；`server_time` 为本次读取的 UTC 时间，用于计算剩余缓冲时长。恢复通过既有反馈 PUT（`value:1`）完成，同时恢复偏好贡献；原图导出仍要求当前喜欢状态。

导出接口接受 1–1000 个 ID 并去重，全部必须处于喜欢状态；服务端生成以唯一图片 ID 命名的原图临时 ZIP 并流式传输，完成或断开后清理临时文件。

`thumbnail=1` 沿用活动产物校验，按需从 `cache/thumbnails/` 返回预览（保留比例、透明通道与 EXIF 方向，不放大，去除元数据，动图取首帧）。单图并发转换共享，同时最多 2 个转换；响应返回 `image/webp` 与私有重新验证 / ETag / 304。`download=1` 优先于 `thumbnail=1`，始终返回喜欢原图。

生成图片清理：未喜欢图清除图片记录的可见状态并回收本地图片及提示词 JSON；喜欢图只从生成页隐藏，喜欢页保留；任务历史保留。不能用该接口清理漫游图。

## 喜欢筛选与图片偏好评分

| 方法 | 路径 | 请求 | 响应 |
| --- | --- | --- | --- |
| GET | `/api/liked/tags` | 无 | `{tags:[{text,count}],revision}` |
| GET | `/api/liked/ranked` | 可重复 `tag`，同喜欢图片筛选 | `{artifacts,revision,state_revision,score_min,score_max,scoring_available,error,refreshed_at}` |
| POST | `/api/liked/ranked/refresh` | `{tags:[]}`，或当前筛选词数组 | 同 ranked，主动重算该范围 |
| GET | `/api/artifacts/{id}/preference-score` | 无 | 图片偏好评分，见下文 |

标签计数为所有喜欢图中包含该正向词项的图片数，同图同词只计一次；列表默认字典序。Ranked 返回当前筛选范围的全部图片，客户端以每页 100 张分页；按原始偏好分数降序，同分按时间和 ID 降序，无评分图置后。

单图评分返回 `{status,score,love_score,score_min,score_max,state_revision,feature_version,reason}`：

- `status`：`scored / missing_snapshot / unavailable`。
- `score`：确定性后验均值分数，原始数值，不是抽样选择分，也不是百分比。
- `love_score`：按历史评分范围转换的 0–100 相对值：`100 × (score-score_min)/(score_max-score_min)`；范围不可用或相等时为 null，不代表喜欢概率。
- `state_revision,feature_version`：该缓存分数的学习状态与特征版本；无法评分时相关字段为 null，`reason` 提供说明。

分数持久缓存到图片信息；普通读取只补缺失缓存，不因每次学习而重算历史图片。主动 refresh 重算所选范围，更新 `refreshed_at`；普通读取不更新该时间。重置偏好会清除评分缓存。推荐暂不可用时仍可能展示已有缓存；刷新失败保留旧缓存，检查 `scoring_available,error`。
