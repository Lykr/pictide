# 词库版本

[English](../../guides/vocabularies.md)

[文档导航](../index.md) · [提示词与预设](prompts.md)

词库帮助 Pictide 组合提示词，与应用本体分开下载。已存在的有效词库（含自定义词库）会直接复用。

如果本地没有有效词库，交互式终端会询问下载哪一版；非交互启动（含桌面后台服务）默认下载 `filtered`。也可在启动命令中加 `--vocabulary filtered` 或 `--vocabulary all-ratings` 显式指定（仅在没有有效词库时生效）。

下载版本固定并会校验大小、SHA-256 和 SQLite 完整性，中断后重启可续传；已安装词库位于数据目录的 `libraries/` 下。

## 选择版本

| 版本 | 内容范围 |
| --- | --- |
| `filtered`（推荐，非交互默认） | 使用 `general` 和 `sensitive` 评级的数据，不含 `questionable`、`explicit` 来源 |
| `all-ratings` | 使用全部四种评级的数据，包含露骨素材。**可能生成露骨内容。** |

词库决定可组合的提示词，最终画面也取决于模型和生图服务。

## 下载与切换

为已有安装切换词库或提前准备离线启动时，下载所需词库：

- [filtered](https://github.com/Lykr/pictide/releases/download/corpus-editions-ae66f4f4064b5daf85ac1304acdd82ea55be3df60e1882917f63b0c2d7ec0965/pictide-vocabulary-filtered.sqlite3)
- [all-ratings](https://github.com/Lykr/pictide/releases/download/corpus-editions-ae66f4f4064b5daf85ac1304acdd82ea55be3df60e1882917f63b0c2d7ec0965/pictide-vocabulary-all-ratings.sqlite3)

当前词库版本内置了 Danbooru 标签类型（`tag_types`），用于锚点分组和标签类型固定；旧安装若使用不含标签类型的旧词库，下载并上传最新版本即可启用。

在「提示词 → 词库 → 上传」中选择下载的 `.sqlite3` 或 `.sqlite3.gz` 文件，上传后自动选用。两版可以并存，之后从词库列表切换即可。

切换会用于后续生成提示词，个人预设、已有图片和任务保留。

想释放磁盘空间，可点击词库操作栏旁的删除按钮。删除当前词库后会自动切换到下一个可用词库或空词库 fallback，个人预设、图片、任务、反馈和学习偏好均会保留。
