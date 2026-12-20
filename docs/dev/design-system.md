# UI design system

[简体中文](../zh-CN/dev/design-system.md)

[Developer documentation](README.md) · [Development workflow](development.md)

Keep browsing and guiding images simple. Use compact controls, a clear hierarchy, and progressive disclosure so images remain the focus across Roam, Generate, Liked, Prompts, and Settings.

## Design principles

| Principle | Design consequence |
| --- | --- |
| Give each page a clear job | Roam discovers, Generate creates deliberately, Liked collects, Prompts prepares reusable descriptions, and Settings connects and configures. Put the next useful action ahead of secondary tools and advanced detail. |
| Keep the image and the user's work stable | Preserve the current image, drafts, selection, focus, and scroll through unrelated updates. An edit changes its intended target; background refresh must not silently choose another target. |
| Match meaning before appearance | The same action uses the same name, icon, state, and shared component recipe. Intentional differences follow context, such as thumbnail cropping versus full-image containment, or desktop versus touch targets. |
| Make effects and scope explicit | Distinguish a draft from saved configuration, this session from the next launch, task acceptance from completion, and removing a view item from deleting its file. Users should know what an action changes. |
| Make feedback proportional | A changed heart or selection can acknowledge a direct action. Keep waiting beside the affected work; use notifications for results or problems that need separate attention. Preserve a clear way to pause, retry, or recover where the product supports it. |

These principles guide new cases; the references below own their concrete rules. Document a deliberate variation with its user-facing reason rather than copying a local exception into another page. Product scope remains in [About Pictide](../guides/about.md#product-scope).

## Shared foundation

The [shadcn preset](https://ui.shadcn.com/create?preset=b1VlIttI) uses Radix, Luma, Neutral, Inter, and Lucide. Its configuration lives in `web/shadcn-preset.json` and `web/components.json`. Reuse `web/src/components/ui/`; shared tokens and recipes belong in `web/src/styles/theme.css`. Page styles own layout and business presentation.

| Topic | Reference |
| --- | --- |
| Theme, typography, spacing, and state colors | [Visual foundation](reference/design/visual.md) |
| Controls, help, notifications, forms, and lists | [Components](reference/design/components.md) |
| Pages, responsive behavior, image controls, and accessibility | [Layout and interaction](reference/design/layout.md) |
| Implementation and verification | [Development and validation](reference/design/validation.md) |

## Product terminology

Vocabulary tags are complete labels from the dataset. Ratings are `general`, `sensitive`, `questionable`, and `explicit`; the interface does not expose raw Danbooru author, character, or work category columns, though it supports built-in taxonomy slot types and user-defined custom tag types for grouping and random type pinning. A preset combines fixed positive terms, negative terms, and cooccurrence settings over a read-only SQLite vocabulary. Prompts groups vocabulary, tag types, composition, and preview; it does not expose an editable tag library or slot solver.

Blocked keywords use a shared Textarea, one per line. Preserve editing line breaks; normalize and deduplicate on save. Matching is case-insensitive substring matching with equivalent spaces and underscores. Blocking affects newly drawn terms, not fixed terms, negative terms, or terms retained across Flow steps or Regenerate.

Fixed terms support search, free text, keyboard selection, removal, and ordering by drag handle or move controls. Enter adds a selected or complete term, while IME composition remains editable. Adding a term clears the entry. Unknown free text is allowed and contributes no vocabulary cooccurrence statistics. Term badges distinguish vocabulary and free-text states using normalized exact matching; loading and unresolved states remain distinct. Reuse the existing related-term data rather than adding a second query contract.

## Implementation

React, TypeScript, Tailwind, and shared shadcn components serve the single `web/index.html → web/src/main.tsx` entry. React feature components own layout and markup; feature models own drafts and actions. Preserve semantic targets, draft values, and save behavior when changing presentation. See [frontend ownership](web.md#code-entry-points).

Visible Select, Checkbox, Radio, Toggle, Dialog, and Collapsible controls use the shared Radix components. Pass values and callbacks directly; do not mirror state through hidden native controls. Preserve keyboard focus, disabled states, form constraints, and validation.

Node.js is a development and build dependency. Runtime serves built assets through aiohttp, with bundled fonts and no CDN or Node process. Third-party notices live in `web/src/THIRD_PARTY_NOTICES.md`.

Before adding a primitive, check the shared library and official shadcn Vite instructions. Apply preset changes in an isolated checkout, review the diff, and reuse the shared component recipes. Use the pinned pnpm version and commit its lockfile. Follow the [development workflow](development.md) for builds and publishing assets.

## Terminal interaction

Interactive startup uses `backend/desktop/terminal.py` for one refreshed viewport, shared spacing, Unicode wrapping, and keyboard handling. Menus use Up/Down to select, Enter to confirm, and Esc to return; numeric selection and numbered-input fallbacks are not used. Directory entry stays within the same frame and supports editing, Enter, and Esc. Long menus keep the focused option and keyboard help visible in a small terminal.

Installation, vocabulary/model downloads, ComfyUI readiness, errors, and the ready summary replace the current frame. Keep detailed events in the existing log files. Use determinate percentages only for known totals; service readiness keeps elapsed time and an indeterminate indicator. Windows desktop workers inherit the parent terminal's rendering capability and dimensions. Redirected and unattended output stays plain text, never waits for menu input, and retains the default filtered vocabulary behavior. `--check-updates` retains its JSON command output.
