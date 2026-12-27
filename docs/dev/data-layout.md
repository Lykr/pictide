# Data Layout and Responsibilities

[简体中文](../zh-CN/dev/data-layout.md)

[Developer Documentation](README.md). This page defines directories for runtime data, development materials, and release artifacts. See the [SQLite Storage Reference](reference/storage.md) for tables.

## Data Location

The data directory is selected in this order: startup argument → PICTIDE_DATA_DIR → legacy PICTIDE_WEB_DATA_DIR → remembered Windows location → default data. Source deployments default to `data/` inside the project. Windows and Linux packages default to `data/` beside the program; the macOS app defaults to `~/Library/Application Support/Pictide/`, outside its bundle. Replacing the macOS app preserves personal data; moving a Windows or Linux portable directory includes data stored inside it. External Windows data stays at its selected location.

The Windows interactive launcher confirms the data location before application initialization or downloads and remembers it in `pictide.local.json` beside the executable (in the project root for source startup). This launcher file contains only the directory pointer; all runtime content stays under the selected root. Paths inside the program directory are stored relatively; external paths are absolute. `--setup` reopens the choice. Changing the location leaves previous data in place without migration. Explicit arguments and environment variables retain precedence. Source bootstrapping prepares its Python environment before the application guide.

For custom directories, follow your platform's guide: [Windows](../guides/setup/windows.md#port-and-data-directory) · [Linux](../guides/setup/linux.md#port-and-data-directory) · [macOS](../guides/setup/macos.md#port-and-data-directory). Relative paths resolve from the working directory where the command is run.

## Runtime Data

The following paths are relative to the selected data directory:

| Path | Contents |
| --- | --- |
| `db/pictide.sqlite3` | Images, tasks, feedback, backends, settings, and recommendation learning; WAL/SHM files may exist at runtime |
| `db/candidate.sqlite3` | Personal prompt presets, fixed terms, custom tag types, and current library selection |
| `libraries/*.sqlite3` | Selectable read-only statistical libraries (and optional built-in `tag_types`/`tag_type_members` taxonomy tables) |
| `credentials/` | Private ChatGPT OAuth session storage (`chatgpt.dpapi` on Windows, owner-only `chatgpt.json` on macOS/Linux), `chatgpt.lock`, and optional page access lock credentials (`access_lock.json`, scrypt password hash and session signing key) |
| `models/minilm/` | Recommendation dependency files (MiniLM), verified before startup: model.onnx, tokenizer.json, config.json, tokenizer_config.json, special_tokens_map.json; interrupted downloads use `.part` files |
| `models/generation/` | Models downloaded by Windows local generation preparation, grouped by ComfyUI type such as `diffusion_models/`, `text_encoders/`, and `vae/`; retained across cache cleanup |
| `images/` | Images and matching prompt JSON files containing only positive / negative |
| `workflows/` | API workflows; .backups holds versions from before updates or deletion |
| `history-cleanup.json` | Historical image retention in days; defaults to 1 day |
| `runtime/` | Source Python environment; the existing Linux package also keeps its bundled program here. New Windows and macOS packages keep program dependencies outside user data |
| `runtime/comfyui/` | ComfyUI and its portable Python environment prepared by Pictide on Windows |
| `runtime/local-generation.json` | Local preparation selection, installed versions, and installation state |
| `runtime/comfyui-lifecycle.json` | Optional local ComfyUI startup switch, linked image API, installation/Python/entry paths, working directory and arguments; separate from installer state |
| `cache/` | Regenerable runtime caches for Python, pip, and related tools |
| `cache/thumbnails/` | On-demand 480px WebP image previews, keyed by image ID and rebuilt after the original changes; disposable without losing originals or feedback |
| `cache/downloads/` | Local generation installation archives and resumable partial downloads; `vocabularies/` holds unfinished verified-edition downloads; model weights belong under `models/generation/` |
| `tmp/` | Runtime temporary files |
| `logs/pictide.log` | Startup, application events, image tasks, and exceptions |
| `logs/comfyui.log` | Output from ComfyUI started by Pictide; absent when using an external service |
| `backups/` | Data backups, including consistent `before-user-data-import-<timestamp>/pictide.sqlite3` snapshots created before a user-data archive is applied |
| `cache/updates/`, `tmp/updates/` | Explicitly downloaded updates, staging, operation leases, helper output, and installation results |
| `backups/updates/` | Program recovery copies and consistent database snapshots created by user-requested upgrades; database snapshots are retained for manual recovery |

See the [Prompt Guide](../guides/prompts.md#add-and-switch-libraries) for adding and selecting libraries. MiniLM is a recommendation runtime resource stored separately under models; routine cache cleanup preserves it. Source and portable startup download missing files and verify the fixed catalog before serving the application; valid files are reused offline. See [startup preparation](../guides/getting-started.md#recommendation-dependency-preparation). The program serves compiled frontend assets. In the source tree, web/node_modules points to dev/runtime/frontend/node_modules at the project root.

## Runtime Logging

Both logs use UTF-8 and rotate at 1 MiB, retaining three backups (`.1` through `.3`) per log. The default level is INFO; set `PICTIDE_LOG_LEVEL=DEBUG` before startup for debug messages. HTTP access logging stays disabled. Task events include identifiers, backend, elapsed time, and failures with tracebacks; full prompts, API credentials, and request bodies are not intentionally logged.

The tray and menu bar **View logs** action opens `logs/pictide.log`. Startup progress is also written there. Desktop launchers keep a temporary raw capture under `tmp/` only until startup succeeds; failed captures retain the latest three per platform. Historical logs using older names are preserved. Development validation output belongs in `dev/verification/`.

## Development Materials

Development materials and release artifacts are organized relative to the project root; data is dedicated to application runtime:

| Path | Contents |
| --- | --- |
| [`corpus/`](corpus.md) | Version-controlled offline download and configurable statistics processing tools, with dependency manifests |
| [`docs/dev/`](README.md) | Version-controlled English development documentation, architecture and API references |
| [`docs/zh-CN/`](../zh-CN/index.md) | Chinese translations, change proposals, design templates, and issue records |
| `dev/datasets/` | Long-lived raw Parquet, download manifests, optional tag taxonomy cache (`danbooru-tag-taxonomy/tags.csv`), and manual offline processing outputs |
| `dev/runtime/frontend/`, `dev/runtime/importer/`, `dev/runtime/builder/` | Frontend dependencies, offline import environment, and independent portable-build environment |
| `dev/models/` | Historical build model resources; current builds do not use this directory, and existing files are retained |
| `dev/cache/portable/` | Rebuildable portable statistics, completed libraries, reports, and prebuilt exports under `exports/<fingerprint>/` |
| `dev/cache/`, `dev/tmp/` | Other development caches and temporary files |
| `dev/build/` | Temporary frontend output, PyInstaller workspace, and expanded portable package; automatically removed after build success or failure |
| `dev/verification/` | Isolated validation instances, screenshots, and reports; portable build reports remain at `portable/<version>-<platform>-<architecture>/build-report.json`, including on failure |
| `dev/maintenance/` | Local maintenance scripts and execution records |
| `dev/designs/`, `dev/previews/` | Design assets and historical screenshots |
| `dev/legacy/` | Retired library directories, model download caches, and historical temporary materials |
| `releases/` | Final portable ZIP files named `pictide-<version>-<platform>-<architecture>.zip` and completed vocabulary release resources under `vocabularies-<contentfingerprint12>/`; build workspaces and validation reports stay under `dev/` |

Portable builds package download catalogs independently of runtime data. `scripts/build_portable.py` installs locked frontend dependencies, checks types, and builds temporary frontend assets before packaging, preserving the source runtime's `web/dist/`. Neither vocabulary databases nor model weights enter the archive. `backend/setup/vocabularies.json` pins both published vocabulary editions, while `backend/recommendation/model.json` pins MiniLM. Startup downloads missing resources, verifies them, and keeps installed vocabularies in `libraries/` and MiniLM in `models/minilm/`; interrupted vocabulary transfers remain under `cache/downloads/vocabularies/`. Existing valid local vocabularies are reused.

Final package output defaults to `releases/`; `--output-dir DIR` selects another directory. Builds atomically replace only the same local ZIP after archive checks succeed. Offline raw metadata, vocabulary production caches, and `corpus/prebuilt.json` remain separate developer resources, described in [Corpus Processing](corpus.md). Optional Windows local generation downloads use their own pinned runtime and model recipes. ComfyUI and generation weights remain separate from the portable ZIP.

Source and packaged deployments use the same personal data responsibilities and relative paths. The source startup environment is `data/runtime/venv`. Windows packages place `Pictide.exe` and `_internal/` beside `data/`; macOS packages place the native `Pictide` launcher, `PictideService` engine, frameworks, and bundled resources inside `Pictide.app`. Linux retains `data/runtime/pictide/`. Paths in historical reports reflect their location at the time; see dev/maintenance for the current mapping. Independently installed ComfyUI keeps its own directories. Pictide-managed ComfyUI, models, download state, and logs stay inside the selected data directory; extra model paths expose `models/generation/` to that process, and `logs/comfyui.log` holds its service log. The saved workflow and image API use the existing workflow and database storage.

## Data Lifecycle

Docker mounts the complete runtime data root at `/data`. The default Compose named volume retains databases, images, feedback, catalogs' downloaded resources, caches and logs when replacing the container. Image layers hold application code and built frontend assets. See [Docker deployment](../guides/setup/docker.md) for volume ownership and rebuild commands.

For disposable caches, frontend backups and validation files, use the [project cleanup script](cleanup.md). It previews a reviewable list and preserves long-lived resources and personal data.

- Each backend save creates an immutable revision; existing tasks reference their submission-time snapshot. Workflow versions are backed up before editing.
- Liked images are retained across sections. Cleaning up unliked images reclaims images and prompt JSON files while retaining task history.
- Starting Roam from a like stores a `roam_origins` artifact reference and prompt snapshot, with no image/job copy or source reassignment. The `roam_images` view unifies native Roam images and referenced originals for browsing and history cleanup. `artifact_revision_offset` preserves increasing list revisions when a hidden origin becomes visible again.
- Generate, Liked and Recently unliked grids share preview caches. The existing image-deletion queue also reclaims each deleted artifact's preview, preserving previews and originals still referenced by other artifacts. No preview is created at startup; cache conversion and cleanup serialize their final file changes against deletion tombstones.
- Removing a like records a 24-hour protection deadline in the image row. Age-based and Roam-count automatic cleanup honor it across restarts. Explicit Generate clearing retains its existing deletion semantics.
- Time-based cleanup and roam history count cleanup run at startup and operation entry points. See [Settings and Cleanup](../guides/settings.md#historical-image-cleanup).
- Feedback and pending learning records are persisted in one transaction; recommendation processes them in the background. Historical records are interpreted using generation-time snapshots. Prompt snapshots retain complete source terms and positive/negative channels, but do not separately record whether a term was a preset fixed term, manual pin or sampled term; old per-image anchors cannot be recovered exactly.

See the [User Guide](../guides/backup.md#backup-and-recovery) for backup and recovery. To retain local development environments, raw data, or release artifacts, separately back up `dev/` and `releases/` at the project root.
