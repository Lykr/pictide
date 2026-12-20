# Vocabulary editions

[简体中文](../zh-CN/guides/vocabularies.md)

[Documentation](../README.md) · [Prompts and presets](prompts.md)

Vocabularies help Pictide compose prompts. They are downloaded separately from the application. An existing valid vocabulary is reused, including a custom library.

When no valid vocabulary is found, an interactive terminal asks which edition to download. Unattended startup, including desktop workers and background services, defaults to `filtered` without waiting for input. To choose explicitly, add `--vocabulary filtered` or `--vocabulary all-ratings` to your launch command. This option applies only when no valid vocabulary exists.

Downloads are pinned to a published version and verified by size, SHA-256, and SQLite integrity before selection. Interrupted downloads resume after restarting; installed libraries remain in `libraries/` under your data directory.

## Choose an edition

| Edition | Content range |
| --- | --- |
| `filtered` (recommended; unattended default) | Uses sources rated `general` and `sensitive`, excluding `questionable` and `explicit` sources |
| `all-ratings` | Uses all four source ratings, including explicit material. **May generate explicit content.** |

The vocabulary shapes prompt combinations; the model and image service also shape the final image.

## Download and switch

To switch an existing installation or prepare first launch offline, download the vocabulary you want:

- [filtered](https://github.com/Lykr/pictide/releases/download/corpus-editions-ae66f4f4064b5daf85ac1304acdd82ea55be3df60e1882917f63b0c2d7ec0965/pictide-vocabulary-filtered.sqlite3)
- [all-ratings](https://github.com/Lykr/pictide/releases/download/corpus-editions-ae66f4f4064b5daf85ac1304acdd82ea55be3df60e1882917f63b0c2d7ec0965/pictide-vocabulary-all-ratings.sqlite3)

Current editions include built-in Danbooru tag types (`tag_types`) for grouped Anchors and tag-type pinning. If an existing installation uses an older library without tag types, download and upload a current edition to enable them.

Open **Prompts → Library → Upload** and select the downloaded `.sqlite3` or `.sqlite3.gz` file. Uploading selects it automatically. Both editions can coexist; use the library list to switch later.

Switching applies to future prompt generation. Your presets, existing images, and tasks remain.

To reclaim disk space, use the delete button beside the library controls. Deleting the selected vocabulary switches to the next available vocabulary or the empty fallback. Your presets, images, tasks, feedback, and learned preferences remain.
