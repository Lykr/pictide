# Focused smoke checks

[简体中文](../zh-CN/dev/testing.md)

Use a small group for the behavior you changed. The shared entry point works from any directory and does not discover or run the full suite:

```shell
python scripts/check.py core
python scripts/check.py ui
python scripts/check.py corpus
python scripts/check.py browser
```

Run commands from the repository root, or pass an absolute path to `scripts/check.py`. Add `--list` to inspect a group without running it. A failed check returns a nonzero exit code.

Scroll playback changes use `web/tests/unit/roam-scroll.test.mjs`, `scroll-animation.test.mjs`, the existing playback/navigation unit checks, `web/tests/browser/roam-scroll.spec.mjs`, and `roam-playback.spec.mjs`. They verify pixel continuity, a single native effect across long-window rebasing and pauses, explicit held keyframes, rapid retargeting, center-image feedback, visible liked markers, fully visible portrait and wide image edges in standalone/PWA layout, generation waits, manual pause versus resume after Like, settings retention, and desktop/mobile immersion. Backend display settings are covered by `RoamPlaybackSettingsTests.test_scroll_settings_preserve_generation_and_survive_restart` and `RoamOptionsStoreTests.test_display_upgrade_preserves_old_settings_and_partial_saves`; all providers and pictures are fixtures.

Use Python 3.12 to match release CI.

Recommendation posterior-cache changes use `python -m unittest tests.backend.recommendation.test_recommendation_cache tests.backend.recommendation.test_recommendation_core tests.backend.recommendation.test_recommendation_mean tests.backend.recommendation.test_preferences tests.backend.recommendation.test_recommendation_store tests.backend.recommendation.test_preference_reset_store tests.backend.application.test_feedback_background -v`. They check shared Standard/Strong/inspection reuse, one decomposition per newly learned revision, full-matrix sampling equivalence with unseen tags, metadata-only SQLite reads, failed-commit isolation, interleaved external learning/reset, bounded cache lifetime, signed feedback/withdrawal and read-only recovery behavior. Providers and encoders remain simulated. The core group includes a shared-cache regression; performance measurements use separate synthetic data rather than the user's running database.

First-use, export, LAN-listener, and unlike-grace changes additionally run `tests.backend.application.test_liked_export`, `tests.backend.runtime.test_network_access`, `tests.backend.store.test_unlike_grace`, existing cleanup and desktop-launcher checks, and `web/tests/browser/first-use.spec.mjs`. These use temporary images and local services to verify exact exported bytes, interrupted-transfer cleanup, runtime listener changes and graceful process exit, 24-hour protection across restarts, canonical workflow bindings, and desktop/phone controls. They submit no GPU or image-provider requests.

Liked-recovery changes also use `tests.backend.application.test_recent_unlikes`, `web/tests/unit/recent-unlikes.test.mjs`, and `web/tests/browser/liked-recovery.spec.mjs`. They cover hidden images, deadline ordering and stable pagination after restoring a cursor image, server-relative expiry, late requests, Undo, score sorting, blur, empty collections, failed-read retry, and desktop/phone controls.

Thumbnail changes use `tests.backend.store.test_thumbnails`, `tests.backend.application.test_thumbnails`, existing cleanup/export checks, and `web/tests/browser/thumbnails.spec.mjs`. They cover WebP dimensions, unchanged originals, orientation/alpha/animation, cache reuse and replacement, conditional HTTP reads, bounded concurrent conversions, disconnect/shutdown and deletion races, and preview versus original requests across all three grids.

User-data transfer and Settings → User data changes use `python -m unittest tests.backend.store.test_user_data tests.backend.application.test_user_data tests.backend.recommendation.test_recommendation_store -v` and `web/tests/browser/user-data.spec.mjs`. They cover selective liked-image and preference archives, at least one category, legacy full archives, conditional import, learning boundaries, checksums and version rejection, liked-image round trips, exact prompt JSON, complete preference state, duplicate imports, active-task protection, automatic database backup, localhost-only HTTP access, tab placement, preference and cleanup ownership, export naming, import confirmation, and imported/skipped counts.

Vocabulary deletion changes use `tests.backend.candidate.test_candidate_libraries`. Checks cover deleting the active library, deterministic next-library selection, empty fallback, preserved personal presets, invalid paths, missing files, and selection retention after failure.

| Group | Checks | Requirements |
| --- | --- | --- |
| `core` (default) | 22 focused smokes: terminal keyboard/frame consistency, startup vocabulary download/offline reuse, local ComfyUI lifecycle, macOS update restart mode, preset-to-roam flow, Scroll playback settings, blocked queue recovery, database migration, reversible feedback and shared posterior caching, WebP thumbnail caching, OpenAI and Gemini protocol requests, natural-language regenerate reuse and explicit prefetch retry, named LLM references, immutable canvas-pool task dimensions, persistent canvas anchors, Generate size/replay snapshots, local user-data export/import, and OAuth callback verification | Application Python dependencies |
| `ui` | 13 Node test files: local ComfyUI startup drafts, tour state and placement, generation drafts, notifications, theme/language races, API key editing, HTTP-compatible request IDs, Roam playback/navigation/scroll/animation, and standalone PWA chrome | Node.js |
| `corpus` | Three offline smokes: post filtering, stale/corrupt prebuilt rejection, vocabulary editions | Python environment with `corpus/requirements.txt` |
| `browser` | Real-page flows: shared layouts and safe areas, notifications, tours, API forms, explicit updates, Roam feedback and autoplay, standalone request IDs, and desktop/mobile natural-language configuration and preview | Application Python dependencies, frontend dependencies, compiled test frontend and a browser |

`ui` and `browser` also have frontend shortcuts: `pnpm --dir web test` and `pnpm --dir web run test:browser`. The shared Python entry point passes its own interpreter to the browser fixture; the frontend shortcut uses `python` on `PATH`.

Python checks mirror backend responsibilities under `tests/backend/`, with offline checks in `tests/corpus/` and tooling checks in `tests/scripts/`. Packages use explicit imports and share `tests.ROOT` for repository resources. Frontend units live in `web/tests/unit/` and browser flows in `web/tests/browser/`. To run one Python module, use its package name, for example `python -m unittest tests.backend.desktop.test_desktop_launcher -v`.

## Browser preparation

After preparing the [development environment](development.md#prepare-a-checkout), build an isolated frontend and install Chromium:

```shell
pnpm --dir web run typecheck
pnpm --dir web run build --out-dir ../dev/verification/browser/dist
pnpm --dir web exec playwright install chromium
python scripts/check.py browser
```

Alternatively, use an already installed Edge with `python scripts/check.py browser --channel msedge`. On Linux CI, Playwright installs browser system dependencies on the runner with `playwright install --with-deps chromium`.

Each browser test starts its own local HTTP service on an available port, uses temporary data under `dev/verification/browser/`, and closes the service and removes that data afterward. Settings, likes, and generated images do not leak between tests. Generation uses a fake backend, a tiny neutral vocabulary and a deterministic test encoder; it downloads no models and submits no GPU or paid API requests. These checks verify application behavior, not real model compatibility or image quality.

Failures retain screenshots, traces and a JSON report in `dev/verification/browser/`. Inspect a trace with `pnpm --dir web exec playwright show-trace TRACE_PATH`. The browser runner has no automatic retries.

Application-update changes additionally use `python -m unittest tests.backend.updates.test_updates -v` and `web/tests/browser/updates.spec.mjs`. They cover explicit actions, equal/older published versions, unsaved drafts, version reload, bounded restart waiting, and mobile manual-update/error presentation. Release CI adds `--previous-release` to the portable smoke: the actual previous stable package prepares settings and data, a replacement failure restores the old program, and a successful upgrade must serve the target version while preserving data and models. Use `--previous-archive PATH` for an already downloaded older ZIP. Only a successful cross-version native smoke enables direct installation; same-version self-replacement is reported separately.

Controlled-form coverage lives in `web/tests/unit/generation-draft.test.mjs` and `web/tests/browser/react-forms.spec.mjs`. It checks uncertain-submit request IDs, duplicate submission, draft retention, workflow node/JSON editing, validation, and stale workflow responses. Browser task-history checks retain metadata and disclosure state across navigation.

Natural-language changes use `python -m unittest tests.backend.application.test_natural_prompts -v` and `web/tests/browser/natural-prompts.spec.mjs`. They cover tag/text separation, historical feedback, Drift/Flow and Roam regenerate behavior, preview reuse, partial batch recovery, settings invalidation, interrupted automatic requests, cloud negative-channel constraints, JSON protocol validation, masked credentials, and read-only previews at desktop/phone widths. The LLM and image API are mocked; semantic fidelity and sentence-structure stability still require separately authorized real-service verification.

## Release checks

Docker changes use `docker build -t pictide:local .` followed by `python scripts/smoke_docker.py --image pictide:local`. The Docker workflow runs on native Linux amd64/arm64 runners for relevant pull requests, manual dispatches, and unified releases. Checks cover a fresh named volume, real vocabulary/MiniLM download, non-root HTTP/frontend startup, actual CPU inference, host-gateway access to a neutral API, graceful stop, and offline container replacement with persistent data. It uses no image-generation service or GPU. See [Docker builds](development.md#build-and-verify-docker).

Unified-release changes also run `python -m unittest tests.scripts.test_release_artifacts -v`. These checks reject mixed source commits/versions, missing platforms, changed tested archives, mismatched image IDs/source labels, failed smokes, and existing versioned images. They verify publication uses tested digests, downloadable images are gzip streams, and prereleases leave `latest` unchanged. Actual release jobs additionally check anonymous registry manifests and pulls for both architectures.

Release-download changes run `python -m unittest tests.scripts.test_release_assets tests.scripts.test_release_updates -v`. They check the ten-file public asset list, byte-for-byte preservation of all diagnostics inside one ZIP, exclusion of unrelated files, checksums for the actual downloads, and rejection of changed binaries or incomplete reports. The update manifest remains a separate download used by the application updater.

The release workflow runs `core`, `ui`, `browser`, and the packaging checks below once before the four native builds, both on version-tag pushes and on a manual full rerun of an existing tag. It creates the static directory required by HTTP core fixtures before compiling the isolated browser frontend. The offline `corpus` group remains available separately when data processing changes. Each native build retains its own extracted-package startup smoke.

Packaging changes additionally run `python -m unittest tests.scripts.test_portable_startup tests.scripts.test_portable_audit -v`. Build checks reject mixed interpreter dependencies, duplicated native binaries, loose Python sources, and bundled databases/model weights. The native `scripts/smoke_portable.py` then requests a preference score for inert completed history in disposable data, forcing real CPU MiniLM inference with an empty embedding cache. It checks finite normalized 384-dimensional vectors; model-file availability alone does not establish inference. The fixture creates no active image backend or provider request. Use the previous-release options above to verify upgrades too.

Ordinary branch pushes do not trigger Actions.

Anchor layout changes additionally run `web/tests/browser/anchor-layout.spec.mjs`. It compares every chip’s order, position, width, height and scroll position before/during/after pinning and exclusions, including keyboard activation, normal/immersive views and phone layouts. Canvas controls retain a single row and touch targets; shared search and canvas behavior remain covered by `anchor-suggestions` and `canvas-anchors`.

The group lists live in `scripts/check.py` and `web/scripts/test.mjs`. Keep them focused on user-visible outcomes and durable data behavior. Run individual existing tests when a change needs more specific coverage. Playwright setup and browser options follow the [official documentation](https://playwright.dev/docs/browsers).

Roam-from-Liked changes use `tests.backend.roam.test_roam_start`, the manual-origin case in `test_roam_modes`, and `web/tests/browser/liked-roam-start.spec.mjs`. Verify Generate and hidden Roam origins, original-file/source/feedback preservation, increasing list revisions, old prefetch invalidation, prompt-preparation cancellation, and Flow reference prompts. Browser checks cover single/scroll playback, desktop/phone/PWA layouts, reload, English labels, pending dismissal and failed-start retry. These fixtures use simulated providers and temporary data.

LLM connection changes additionally run `tests.backend.application.test_llm_connections`, `tests.backend.application.test_chatgpt`, and `web/tests/browser/llm-connections.spec.mjs`. OAuth tests sign local identity fixtures, exercise the actual loopback callback, and mock all provider endpoints. Real account eligibility and provider authorization are separate manual verification; no paid inference is used in automated checks.

Local ComfyUI lifecycle changes use `python -m unittest tests.backend.setup.test_comfy_lifecycle tests.backend.setup.test_local_generation_session tests.backend.desktop.test_desktop_launcher -v` and `web/tests/browser/local-generation.spec.mjs`. They cover explicit next-start saves, real lightweight child-service startup/reuse/shutdown, process-tree ownership, disabled/legacy configurations, failure/timeout recovery, loopback-only configuration, read-only installation discovery, drafts, multiple candidates and desktop/mobile layouts. Fixtures submit no image jobs and load no GPU models. Cross-platform lifecycle code still needs native verification on each claimed platform; simulated services do not establish compatibility with every ComfyUI distribution.

Terminal/startup-display changes additionally use `python -m unittest tests.backend.desktop.test_terminal tests.backend.setup.test_windows_setup_ui tests.backend.setup.test_vocabulary tests.backend.desktop.test_startup_progress tests.backend.desktop.test_desktop_text tests.backend.runtime.test_managed_output_logging -v`. These checks exercise arrow/Enter/Esc menus, editable Chinese paths, narrow terminals and scrolling focus, shared resource/progress frames, Chinese/English elapsed time, indeterminate readiness without invented percentages, plain redirected output, log sanitization, and actual Windows worker stdout/readiness handoff. The delayed service fixtures load no ComfyUI models and submit no image requests.

Pixel-size pool changes additionally use `python -m unittest tests.backend.application.test_canvas_pools -v`, `node --test web/tests/unit/workflow-panel.test.mjs`, and `web/tests/browser/canvas-pools.spec.mjs`. These checks cover independent reusable pools, invalid sizes and deletion references, fixed/mixed Roam, natural-language task snapshots, restart retention, exact mocked ComfyUI/OpenAI payloads, explicit workflow bindings, unsaved drafts, and desktop/mobile pixel-only editing. They make no image-provider or GPU requests; provider-specific accepted sizes and image quality require real-service verification.

Generate size selection also runs `tests.backend.application.test_generation_sizes`, `web/tests/unit/generation-draft.test.mjs`, and `web/tests/browser/generation-sizes.spec.mjs`. They cover manual and candidate/natural-language batches, invalid/unsupported dimensions before conversion, persistent batch replay after configuration changes, retained drafts, lost-response retries, API switching, and desktop/mobile pixel choices. Image and LLM providers remain mocked.

Canvas-anchor changes additionally run `tests.backend.application.test_canvas_anchors` and `web/tests/browser/canvas-anchors.spec.mjs`. They cover pin/follow precedence, strict size validation, preserving the current image while discarding future results, unchanged saves, additive migration, in-flight text freshness, current-image size reuse, reload retention, and desktop/phone/fullscreen interaction. All providers remain mocked.

Startup vocabulary changes additionally run `tests.backend.setup.test_vocabulary`, `tests.backend.candidate.test_candidate_libraries`, `tests.backend.runtime.test_model_resources`, `tests.backend.desktop.test_desktop_launcher`, and `tests.scripts.test_portable_startup`. They cover terminal choices, unattended defaults, explicit all-ratings warnings, size/SHA-256/SQLite validation, resume and ignored-range responses, invalid-library recovery, desktop-worker handoff, no bundled databases, and existing data preservation. Neutral fixtures mock resource downloads; native extracted-package smokes additionally download the pinned filtered edition before HTTP readiness.

Tag-type, high-anchor relaxation, standalone PWA Roam, and desktop ergonomics changes additionally use `tests.backend.candidate.test_tag_types`, `tests.backend.candidate.test_high_anchor_richness`, `web/tests/browser/tag-types.spec.mjs`, `web/tests/browser/pwa-roam.spec.mjs`, and `web/tests/browser/desktop-ergonomics.spec.mjs`.
