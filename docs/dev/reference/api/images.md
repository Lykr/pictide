# Images, Feedback, and Preference Scores

[简体中文](../../../zh-CN/dev/reference/api/images.md)

[API index](../../api.md) · [Common conventions and errors](../../api.md#general-conventions)

## Images and feedback

| Method | Path | Request | Response |
| --- | --- | --- | --- |
| GET | `/api/artifacts` | Image list query parameters | Image window; see below |
| GET | `/api/artifacts/{id}/image` | None | Image file binary |
| GET | `/api/artifacts/{id}/image?thumbnail=1` | None | Cached WebP preview, longest edge at most 480px |
| GET | `/api/artifacts/{id}/image?download=1` | None | Original file attachment, restricted to a currently liked image |
| POST | `/api/liked/export` | `{ids:[image_id,...]}` | ZIP attachment of selected original images |
| GET | `/api/liked/recently-unliked` | `limit` (1–200, default 100), opaque `before` cursor | `{artifacts,has_more,next_cursor,total,server_time,revision}` |
| GET | `/api/artifacts/{id}/prompts` | None | JSON download: `{positive,negative,source_prompts?}` |
| PUT | `/api/artifacts/{id}/feedback` | `{value:1 or -1 or null}` | `{artifact,artifact_revision}` |
| DELETE | `/api/generated` | `{}` | `{removed,hidden,revision,pending_files}` |
| DELETE | `/api/generated/{id}` | `{}` | Same as above, for one image on the Generate page |

### Image queries

| Parameter | Description |
| --- | --- |
| `liked` | `1` returns liked images only; otherwise includes all feedback states |
| `limit` | 1–200; default 200; the Liked page client uses 100 |
| `before` | `next_cursor` from the previous window, to continue reading older images |
| `source` | `all / roam / generate`; default all |
| `around` | Image ID at the center of the Roam window; only for source=roam; cannot be combined with before or liked=1 |
| `tag` | Repeatable, e.g. `?liked=1&tag=smile&tag=long%20hair`; only for filtering liked images; multiple conditions use AND |

The response is `{artifacts,has_more,has_newer,anchor_id,next_cursor,total,counts,source,revision}`. Images are normally ordered newest first by time and ID. `counts` contains global counts for `artifacts,roam,generate,liked`; `total` is the count for the current filter. `next_cursor` is the last item's ID when older images remain, or null otherwise.

`source=roam` selects visible Roam membership, including liked Generate originals chosen through [Roam from here](roam.md#viewing-position-and-prefetching). Each artifact's `source` still identifies its original generation source. A referenced original can therefore appear in both Roam and Generate; the section counts need not sum to `artifacts`.

### Artifact

Main fields: `id,job_id,node_id,output_index,created_at,local_path,content_type,deleted_at,generated_hidden_at,roam_hidden_at,unliked_protected_until,positive,negative,source_prompts?,seed,width,height,feedback,source,backend_kind,seed_applied,image_url`. `image_url` points to the same-origin image endpoint. `seed` is the image seed; `seed_applied` indicates whether it was actually applied by the backend; it is false for OpenAI Images and Gemini. `backend_kind` identifies the generation adapter; an internal stored seed does not imply a deterministic cloud image. Term information reflects the actual text used at generation time. Nullable `width,height` are the immutable requested task size, rather than measured output dimensions. Roam uses them for Pin current; older/fixed tasks fall back to the loaded image’s native dimensions.

Feedback values are `1` for like, `-1` for dislike, and `null` to withdraw feedback and return to unrated. The response is returned after feedback is persisted. Preference learning and cleanup triggered by this feedback are handled in the background by the orchestration layer, so scoring may temporarily use the previous preference state. Repeatedly setting the same state does not count again toward learning.

Transitioning from liked to another feedback state atomically records a 24-hour `unliked_protected_until` deadline. Automatic age and Roam-count cleanup skip the image until that deadline, including across restarts. Feedback and preference learning still change immediately. Repeating an already withdrawn state preserves the deadline.

Recently unliked returns current non-liked images with an unexpired protection deadline and no deletion tombstone, including images hidden from Roam or Generate. It ignores the Liked page's tag filter and sort. Order is descending protection deadline (unlike time), then descending ID. Pass `next_cursor` unchanged as `before`; it carries the deadline and ID, so restoring or unliking the boundary image again does not invalidate pagination. `server_time` is the UTC read time used for the window; clients use it with each artifact's `unliked_protected_until` for remaining-time labels. At the deadline the image leaves this recovery list; its files follow normal cleanup rules rather than an immediate-deletion promise. Restore through the existing feedback PUT with `value:1`, which also restores its preference contribution. Original-image export still requires a current like.

Export accepts 1–1000 IDs and deduplicates them. Every selected image must currently be liked. The server builds a temporary ZIP containing the original bytes under unique image-ID filenames, streams it, and removes the temporary file after transfer or disconnection. Export actions appear in Liked. Prompt JSON downloads remain separate.

`thumbnail=1` uses the same active-artifact check and legacy original-fetch path, then returns an on-demand preview from `cache/thumbnails/`. Previews preserve aspect ratio, alpha and EXIF orientation, never upscale, omit source metadata, and use the first frame for animated images. Concurrent requests for one image share conversion; at most two conversions run at once. Cache files track the original's modification time and are atomically replaced when it changes. Responses explicitly use `image/webp`, private revalidation and ordinary ETag/304 support. A deleted artifact returns 404 even if its cache has not yet been reclaimed. `download=1` takes precedence over `thumbnail=1` and always exports the original, subject to the current-like requirement.

Generated image cleanup clears visibility from unliked image records and reclaims local image files and prompt JSON. Liked images are only hidden from the Generate page and remain on the Liked page. Job history is preserved. This endpoint cannot clean up Roam images.

## Like filters and image preference scores

| Method | Path | Request | Response |
| --- | --- | --- | --- |
| GET | `/api/liked/tags` | None | `{tags:[{text,count}],revision}` |
| GET | `/api/liked/ranked` | Repeatable `tag`, as in liked-image filtering | `{artifacts,revision,state_revision,score_min,score_max,scoring_available,error,refreshed_at}` |
| POST | `/api/liked/ranked/refresh` | `{tags:[]}`, or an array of current filter terms | Same as ranked; explicitly recalculates scores for that scope |
| GET | `/api/artifacts/{id}/preference-score` | None | Image preference score; see below |

Tag counts are the number of liked images containing that positive term, counted once per term per image. The list uses lexicographic order by default. Ranked returns all images within the current filter, and the client paginates them at 100 images per page. Images are sorted by descending raw preference score, then descending time and ID for ties; images without scores appear last.

A single-image score returns `{status,score,love_score,score_min,score_max,state_revision,feature_version,reason}`:

- `status`: `scored / missing_snapshot / unavailable`.
- `score`: the deterministic posterior mean score, as a raw value; it is neither the sampled selection score nor a percentage.
- `love_score`: a relative 0–100 value converted using the historical score range: `100 × (score-score_min)/(score_max-score_min)`. It is null when the range is unavailable or its endpoints are equal, and does not represent the probability of a like.
- `state_revision,feature_version`: the learning-state and feature versions of this cached score. When scoring is unavailable, the relevant fields are null and `reason` explains why.

Scores are persistently cached in image metadata. Normal reads only fill missing cache entries; they do not rescore historical images after every learning update. An explicit refresh recalculates scores for the selected scope and updates `refreshed_at`; normal reads do not update that timestamp. Resetting preferences clears the score cache. Existing cached scores may still be shown while recommendations are temporarily unavailable. A failed refresh preserves the old cache; check `scoring_available,error`.
