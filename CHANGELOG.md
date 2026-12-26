# Changelog

All notable changes to Pictide are documented in this file. During tagged releases (`vX.Y.Z`), `.github/workflows/release.yml` automatically uses the matching `## vX.Y.Z` section as the GitHub Release notes.

## v1.5.0

Pictide v1.5.0 improves visual richness and coherence under dense Roam anchors, adds one-click Roam regeneration that reuses prefetched images, refines keyboard shortcut and popover focus behavior, and polishes UI copy and documentation.

### Highlights

- **High-anchor visual richness & configurable relaxation.** Adding manual Roam anchors now shifts random tag bounds upward (capped by a configurable `max_tags_limit`, default `45`) so pinning multiple tags no longer starves random exploration. When strict all-anchor intersections narrow, Roam can switch to a configurable quorum-relaxed fallback (`relax_enabled`, `relax_min_anchors`, `relax_pool_target` under **Settings → Roam**) with tag-type diversity weighting and mild frequency damping.
- **Statistical conflict veto & improved relaxed scoring.** Even in relaxed mode, candidate expansion and Flow validation now strictly veto conflicting tags across both initial anchors and every newly sampled tag—filtering explicit negative correlations (`PMI <= -1.0`, such as `indoors`/`outdoors` or `short_hair`/`long_hair`) as well as statistically mutually exclusive missing pairs (such as `censored`/`uncensored`, `day`/`night`, or `solo`/`2girls`). Relaxed scoring now averages PMI across all active anchors so broadly compatible tags consistently outrank partial matches.
- **Roam Regenerate (`R`) with prefetch reuse.** Added a **Regenerate** button to the Roam toolbar (`R` shortcut, `POST /api/roam/regenerate`) that re-rolls the current image with its exact prompts and a new random seed—without re-calling the LLM or discarding prefetched images. Regenerated images are placed immediately after the source image in Roam order (`roam_positions`) so already-prefetched images remain ahead and are reused on Next or autoplay, while preserving real creation timestamps for **Liked** sorting and retention cleanup. The legacy `stay` roam mode has been removed and automatically migrates to **Drift** (`random`).
- **Keyboard shortcuts, popover focus, cloud proxy & polish.** Fixed immersive Roam popovers auto-focusing the `?` help button and refined shortcut guards so non-text controls and open Roam popovers no longer trap navigation or panel shortcuts. Allowed proxy-routed and HTTP-gateway cloud image URLs while continuing to block non-public hosts. Audited and refined English/Chinese UI copy and repository documentation across all views.

### Getting started

Existing users on v0.5.0 through v1.4.x can update directly from **Settings → General** where automatic installation is supported, or replace the portable application while keeping the selected data directory. Existing databases migrate automatically (`roam_positions`, `roam_relaxation_settings`, and `stay` → `random`); images, likes, and learned preferences are preserved.

Portable downloads are provided for Windows x64, Linux x64, macOS Apple Silicon, and macOS Intel. Use `SHA256SUMS` to verify downloads.

For Docker, download `compose.yaml` from this release and run:

```shell
docker compose pull
docker compose up -d
```

The Compose file pins `ghcr.io/lykr/pictide:1.5.0`; `latest` follows stable releases. Downloadable `*-docker.tar.gz` files are also available for offline import. All portable packages and both Docker architectures share the source commit recorded in `release-diagnostics.zip`.

[Docker guide](https://github.com/Lykr/pictide/blob/v1.5.0/docs/guides/setup/docker.md) · [Chinese guide](https://github.com/Lykr/pictide/blob/v1.5.0/docs/zh-CN/guides/setup/docker.md)

**Full Changelog**: https://github.com/Lykr/pictide/compare/v1.4.0...v1.5.0

## v1.4.0

Pictide v1.4.0 introduces Hybrid Tag Types for structured, randomized prompt anchoring, improves desktop web ergonomics across every view, and hardens the backend across API, storage, tasks, recommendation, and updates.

### Highlights

- **Hybrid Tag Types (built-in taxonomy + custom types).** Built-in Danbooru taxonomy slots (33 approved `category:subcategory` slots from `Mexes/danbooru-tag-taxonomy`) are baked directly into the first-launch vocabulary release, alongside user-defined custom tag types editable under **Prompts → Tag types**. Pinning a tag type in Roam's Anchors forces one randomly sampled member tag on each generation (preferring coherent co-occurring tags, respecting exclusions/blocked keywords/liked scope, and preferring fresh picks in Flow mode).
- **Grouped Roam Anchors with Type View toggle.** Roam's Anchors panel organizes tags into sorted type blocks (by type name, then tag name) with 1-click group headers to pin/unpin any tag type, combined type + tag autocomplete search, and a persisted Show / Hide type view toggle.
- **Desktop Web UI ergonomics.** Expanded desktop Roam to a taller edge-to-edge stage with sidebar brand/status integration; gave Generate independent scrolling form and results panes; added a side-by-side Arrange + Preview split workbench on wide Prompts screens; added Comfortable/Compact grid density and `Shift`-click range selection in Liked export mode; added global keyboard shortcuts (`P`, `A`, `I`, `F`, `?`) with a shortcuts help dialog; and code-split Settings tabs for faster loading.
- **Backend reliability & security hardening.** Fixed credential handling across origin changes, localhost host-header validation on update endpoints, strict image URL checks, atomic database/asset/archive operations, cancelled ComfyUI job slot release, and recommendation/SSE edge cases.

**Full Changelog**: https://github.com/Lykr/pictide/compare/v1.3.0...v1.4.0
