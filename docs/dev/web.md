# Pictide Web

[简体中文](../zh-CN/dev/web.md)

Pictide's only browser entry point; npm package `pictide-web`. See the [User Guides](../README.md#guides) for product operations and the [API Index](api.md) for interfaces.

## Code Entry Points

Code paths in this section are relative to `web/` at the project root.

- `index.html` → `src/main.tsx`: the only React root. It creates one application session and provides it through `shared/application-context.tsx`. Mounting binds browser listeners and SSE; unmounting releases them.
- `src/feed.tsx`: application shell, navigation, and Roam. `src/features/` contains the six controlled forms: Generate, Image API, LLM API (`prompt-settings.tsx`), Canvas pools (`canvas-pools.tsx`), Roam settings, and History.
- `src/editor.tsx`: React-managed workspaces for read-only libraries, tag types (`components/tag-types-editor.tsx`, `shared/tag-types.ts`), generation presets, and previews; no separate page entry point.
- `src/shared/notifications.mjs`, `src/components/notifications.tsx`: the shared floating notification layer for errors and operation results; behavior is defined in the [component guidelines](reference/design/components.md#floating-notifications).
- `src/controllers/`: browser state, events, and API calls. The backend Candidate module handles preset validation, co-occurrence expansion, and continuous generation within a budget.
- `src/controllers/app.js`: composes the page controllers and coordinates navigation, galleries, Roam (including `regenerateRoamImage` → `POST /api/roam/regenerate` with deferred prefetch), and realtime refresh. `controllers/pwa-roam-chrome.mjs` coordinates standalone auto-hiding glass chrome shared by `feed.tsx` and `generated-viewer.tsx`. `canvas-pools.js` owns reusable pixel-pool drafts, rows and explicit CRUD actions; `backend-settings.js` owns Image API/workflow drafts and save/test actions; `prompt-settings.js` independently owns named LLM configurations and ChatGPT sign-in state; `generation-controller.js` owns the Generate form, prompt counters, and uncertain submissions. `local-generation.js` owns local ComfyUI startup drafts, explicit discovery/save actions, and status; it preserves unsaved edits across navigation and SSE refreshes. `components/job-history.tsx` renders task records from the pager state.
- `src/components/ui/`, `src/styles/theme.css`: shared shadcn/ui components and design tokens. See [Design Guidelines](design-system.md).

React owns page markup and controlled inputs. Feature services store ordinary draft data in small observable models (`shared/model.mjs`); `useModel` subscribes with `useSyncExternalStore`. Actions accept values and return results or promises. Use shared shadcn/Radix components directly; do not introduce hidden proxy controls, native property interception, or DOM-based business-state synchronization.

`shared/ui-state.mjs` retains immutable UI facts for the tour and shared views, with explicitly bound application commands for cross-feature actions. `shared/signals.mjs` carries lifecycle invalidations such as theme or library changes. Persistent data belongs in models/facts, not transient events. DOM refs remain appropriate for browser capabilities: focus, measurement, scrolling, fullscreen, image animation, and file selection.

Frontend unit checks live in `web/tests/unit/`; real-page checks and fixtures live in `web/tests/browser/`. Their temporary Python service is `tests/browser_server.py`. See [focused smoke checks](testing.md) for the shared entry points.

## Pages and State

Internal routes are `#feed`, `#generate`, `#liked`, `#prompts`, and `#settings/general|roam|backend|llm|canvas|user-data|history`. User data owns the data location, liked-image and preference transfer, preference review/reset, and image cleanup. Task records remain in Settings' History section, with no separate Tasks section.

Each feature model owns its draft; React views remain mounted across navigation. Server refreshes update service data without replacing unsaved drafts. Image windows distinguish Generate and Roam by source; Liked spans sources. The backend saves the viewing position. The UI does not access files, SQLite, or Python modules directly; business algorithms run in the backend.

`components/generated-results.tsx` and `generated-viewer.tsx` manage the Generate/Liked grids and full-size viewer. The roam controller manages the current image, prefetch, and autoplay; `components/page-controls.tsx` manages ordinary pagination. The [Image API](reference/api/images.md) defines source, count, and feedback semantics.

Liked supplies the shared viewer's optional Roam action. The application controller calls [Start Roam](reference/api/roam.md#viewing-position-and-prefetching), rereads the saved settings so the selected image's new anchors reach the UI before any refill, replaces the Roam window and cursor, then navigates paused. An explicit start creates a new scroll presentation session; ordinary refreshes retain the existing scroll coordinates. Store tracks Roam membership separately from generation source, so a Generate original can also appear in Roam.

`controllers/recent-unlikes.mjs` owns the recovery dialog's independent cursor window, cancellation, and server-relative protection clock. `components/recent-unlikes.tsx` renders it from the Liked header. Application feedback and artifact events invalidate an open window; closing releases its request and timer. Like again uses the application's existing feedback path, including preference learning. `components/artifact-image.tsx` shares thumbnail loading and failure states with the main grids.

Grid images request `image?thumbnail=1` through `ArtifactImage`, with lazy loading and asynchronous decoding. The backend generates and caches bounded WebP previews. Full-size viewers and original/ZIP downloads retain their original-image URLs; frontend display size and blur remain independent of stored image size.

Image-list invalidation preserves the displayed Roam image's identity and loaded state until rendering selects a different image. A retained image keeps the same `src`, so the browser will not emit another load event; resetting its readiness would stall autoplay.

The entire application shares one `/api/events` EventSource. Existing polling fallback remains on disconnection; switching sections does not create a second connection. Candidate uses `/api/candidate/library|tags|tag-types|presets|dataset|generate|relations`; see the [Candidate API](reference/api/candidate.md) for methods and fields.

Scroll playback uses `controllers/roam-scroll.mjs` for pixel geometry and smooth retargeting, and `components/roam-scroll.tsx` for a bounded window of original images. Pictures keep absolute strip coordinates anchored to the current picture across virtual-window changes and history prefix cleanup; only offscreen nodes enter or leave, and the compositor track keeps its viewport-sized bounds. Measured dimensions stay cached while their artifacts remain in the loaded history. Navigation carries position and velocity between destinations. `components/scroll-animation.mjs` keeps one native transform animation for navigation, automatic movement and pauses, updating the remaining trajectory from the visible position without cancelling the effect. A completed curve retains its final fill without rewriting keyframes; explicit mid-motion pauses hold both endpoints at the same position. Animation-frame sampling keeps feedback and model geometry synchronized with elapsed time, including window rebasing; ordinary sampling does not rebuild the effect. `components/scroll-privacy.tsx` draws privacy blur into a bounded in-memory bitmap when an image loads or its display height changes; playback moves that bitmap without a live CSS filter. Revealing reuses the decoded original, and unmounting releases the preview. React owns image elements; animation refs update only transforms and attached marker positions. `app.js` retains feedback, prefetch, and viewing-position persistence. The shared playback controller retains play/pause and resume-after-like intent, with its single-image timer disabled in Scroll. Feedback and the saved viewing position follow the image covering the viewport center. Anchor changes retain that image, and history cleanup follows the configured limit.

## Build

Run `pnpm install --frozen-lockfile`, `pnpm run typecheck`, and `pnpm run build` in `web/`. The [Development Workflow](development.md) defines initial setup, validation, and release order. Do not clear dist directly in a directory currently serving pages.

Builds use dependencies under the project root's `dev/runtime/frontend/` and caches under `dev/cache/`. `web/node_modules` points to the actual dependencies, and `web/dist` contains distribution assets. Node.js is used only for builds; the Python host serves `/static/ui/` at runtime.

Compiled JavaScript and CSS filenames include content hashes, and the HTML entry is revalidated with `Cache-Control: no-cache`. Publish new assets before the HTML entry and retain previous assets for pages still using the old build. Already-open pages keep their current code until reloaded; Home Screen apps may need to be fully closed and reopened after deployment.

## Further Reading

- [Shared Components, Theme, and Page Guidelines](design-system.md)
- [Module Boundaries](architecture.md)
- [Image Operations and Keyboard Shortcuts](../guides/roam.md#browsing-and-autoplay)
- [Third-Party Component Notices](../../web/src/THIRD_PARTY_NOTICES.md)
