# Corpus Processing

[简体中文](../zh-CN/dev/corpus.md)

[Developer documentation](README.md) · [Source and dependencies](../../corpus/README.md) · [Runtime storage](reference/storage.md#candidate-data)

Produce a ready-to-use Pictide statistical library from raw Parquet metadata with one importer command. Parameters control whole-post filtering, excluded tags, minimum tag frequency, and minimum pair frequency, so the same source can produce libraries of different sizes and statistical populations.

## Files and preparation

| Location | Purpose |
| --- | --- |
| `corpus/download.py` | Optional metadata downloader with a pinned revision and SHA-256 verification |
| `corpus/importer.py` | Deduplication, tag counts, pair counts, PMI, and finished SQLite export |
| `corpus/portable.py`, `corpus/resources.json` | Portable vocabulary preparation and pinned source file checksums (Danbooru Parquet and `taxonomy` snapshot) |
| `corpus/taxonomy.py` | Attach pinned `Mexes/danbooru-tag-taxonomy` (`tags.csv`) semantic slots as `tag_types` / `tag_type_members` tables |
| `scripts/prepare_vocabulary.py`, `corpus/prebuilt.json` | Export a release vocabulary and lock its downloadable files |
| `scripts/export_vocabularies.py` | Export both downloadable vocabulary editions without changing the portable resource lock |
| `corpus/profiles/compact.json` | `filtered` edition and default portable-build profile |
| `corpus/profiles/all-ratings.json` | `all-ratings` edition; includes posts from all source ratings |
| `corpus/requirements.txt` | Offline dependencies: PyArrow, SciPy, and NumPy |
| `dev/datasets/danbooru-2026/` | Long-lived raw files and download manifest; manual processing examples also write outputs here |
| `dev/cache/portable/` | Portable-build intermediate state, completed libraries, and reports |
| `dev/runtime/importer/` | Local offline processing environment |
| `data/libraries/` | Read-only libraries selected by the application |

Run commands from the project root using the Python interpreter of the offline processing environment. Prepare that environment using the instructions for [Windows](setup/windows.md#prepare-from-source), [Linux](setup/linux.md#prepare-from-source), or [macOS](setup/macos.md#prepare-from-source), then install dependencies:

```shell
python -m pip install -r corpus/requirements.txt
```

The importer processes existing local files. Downloading and environment installation are separate steps. Preserve raw data and write each finished library to a new path under `dev/datasets/`; use the application to [upload or select the result](../guides/prompts.md#add-and-switch-libraries).

## Runtime vocabulary resources

Application builds contain no vocabulary database and require no corpus-processing dependencies. `backend/setup/vocabularies.json` pins the published `filtered` and `all-ratings` editions; application startup downloads one only when no valid local library exists. See [Vocabulary editions](../guides/vocabularies.md) for startup choices and manual switching.

Offline tools below produce and validate reusable libraries independently of application packaging. Raw shards and `download.sqlite3` stay under `dev/datasets/danbooru-2026/`; intermediate statistics and reports use `dev/cache/portable/`. Clearing build caches preserves raw data.

### Cache verification

`corpus/portable.py` hashes a canonical JSON identity containing the pinned dataset revision and file metadata, normalized processing options, importer SHA-256, `taxonomy` lock metadata, `taxonomy_processor_sha256`, and producer NumPy/SciPy/PyArrow versions. That fingerprint selects `dev/cache/portable/libraries/<fingerprint>/`; changing an input selects a different cache entry. `report.json` also records `taxonomy: {type_count, member_count}`.

Reuse requires a matching report identity, the expected library size and SHA-256, a successful SQLite `quick_check`, and a `ready` dataset row. Missing or invalid cached output is rebuilt using the retained raw shards and resumable statistics. Raw datasets and build caches must occupy separate directory trees.

Prebuilt consumers additionally verify the resource lock's two files, fingerprint, release tag, and report consistency. Source, profile, and importer must match the checkout; producer dependency versions remain provenance. Verification failures stop a prebuilt build rather than downloading raw data on a runner.

### Prebuilt vocabulary

Prepare one vocabulary locally for reuse by offline consumers. This lock is separate from the application startup catalog. In the offline processing environment, with `corpus/requirements.txt` installed, run:

```shell
python scripts/prepare_vocabulary.py
```

The command downloads missing pinned raw shards, processes them or reuses a verified library cache, then exports `vocabulary.sqlite3` and `report.json`. The default export directory is `dev/cache/portable/exports/<fingerprint>/`. It also updates the tracked `corpus/prebuilt.json` resource lock with `release_tag`, `fingerprint`, and each exported file's `path`, `bytes`, and `sha256`. Use `--dataset-dir`, `--cache-dir`, `--profile`, or `--output-dir` to change the corresponding locations or processing profile.

The report records the source revision and checksums, normalized processing parameters, importer code hash, and producer NumPy/SciPy/PyArrow versions. Consumers verify that the source, profile, and importer match the checkout, and check file integrity and the ready SQLite database. Producer dependency versions remain provenance; the consumer need not install the processing dependencies or reproduce their versions.

Upload both files using the `gh release create` command printed by the preparation script. The resource tag is `corpus-<fingerprint>`; it is a prerelease excluded from the latest application release and does not match the application's `v*` workflow trigger. Authenticate GitHub CLI before uploading. Keep published resource assets unchanged; a changed vocabulary gets a new resource release. Commit and push the resulting resource lock after the upload succeeds.

Application packaging no longer consumes `corpus/prebuilt.json`. Use the paired edition export below for runtime distribution; PyArrow and SciPy remain confined to offline production.

### Export both vocabulary editions

For independent user downloads, export both editions from their checked-in profiles:

```shell
python scripts/export_vocabularies.py
```

The command prepares or reuses a verified cache for `compact.json` (`filtered`) and `all-ratings.json` (`all-ratings`). Both use the same pinned source, processed with the [edition settings](../guides/vocabularies.md#choose-an-edition). It downloads only missing raw shards and preserves them in `dev/datasets/danbooru-2026/`; statistics and reports remain in `dev/cache/portable/`.

The default export directory is `releases/vocabularies-<contentfingerprint12>/`, containing:

- `pictide-vocabulary-filtered.sqlite3` and `pictide-vocabulary-filtered.report.json`;
- `pictide-vocabulary-all-ratings.sqlite3` and `pictide-vocabulary-all-ratings.report.json`;
- `manifest.json` and `SHA256SUMS`.

Use `--dataset-dir`, `--cache-dir`, or `--output-dir` to select other locations. To attach taxonomy to existing exported editions without reprocessing Parquet, pass `--enrich-from DIR` and optional `--taxonomy PATH`; pass `--write-catalog PATH` (such as `backend/setup/vocabularies.json`) to update a runtime download catalog directly. Otherwise, the command exports locally and leaves `corpus/prebuilt.json` and the runtime download catalog unchanged. Each report records that edition's processing options and provenance; the manifest identifies the edition assets and their content.

To enrich a single existing library database with built-in Danbooru tag types, run `python -m corpus.taxonomy --vocabulary LIBRARY.sqlite3` (optional flags: `--taxonomy PATH`, `--cache-dir DIR`, `--min-confidence FLOAT`, `--include-unapproved`).

After checking the output, run the printed `gh release create` command to publish a fixed resource release with `--prerelease --latest=false`. Authenticate GitHub CLI first. Keep published assets unchanged and use a new content-based resource tag for changed exports. After publication, copy the immutable manifest into `backend/setup/vocabularies.json` to select the editions offered by subsequent application builds. Application releases continue to use the existing `v*` tag workflow. Link users to the two SQLite assets and the [download and switching guide](../guides/vocabularies.md#download-and-switch).

## One-command processing

With raw files already available, this command runs both statistical passes and exports the standard runtime library:

```shell
python -m corpus.importer dev/datasets/danbooru-2026/raw dev/datasets/danbooru-2026/candidate.sqlite3 --revision REVISION
```

Replace `REVISION` with the source revision recorded during download. By default, posts containing `questionable` or `explicit` are excluded entirely. Defaults are 100 retained posts per ordinary tag and 10 co-occurrences per pair.

The compact profile excludes posts containing `questionable` or `explicit`, removes no tags from the remaining posts, retains ordinary tags occurring in at least 100 retained posts, and retains pairs occurring in at least 1,000 retained posts:

```shell
python -m corpus.importer dev/datasets/danbooru-2026/raw dev/datasets/danbooru-2026/compact.sqlite3 --revision REVISION --exclude-posts-with-tags questionable explicit --min-tag-occurrences 100 --min-cooccurrences 1000 --report dev/datasets/danbooru-2026/compact-report.json
```

Load these settings from the compact profile:

```shell
python -m corpus.importer dev/datasets/danbooru-2026/raw dev/datasets/danbooru-2026/compact-profile.sqlite3 --revision REVISION --config corpus/profiles/compact.json
```

### Processing parameters

| Argument | Default | Meaning |
| --- | --- | --- |
| `raw` | Required | Directory searched recursively for `*.parquet`, processed in sorted path order |
| `database` | Required | New finished SQLite path; an existing file is rejected |
| `--revision` | Required | Pinned source revision recorded in the result and state |
| `--source` | `Shio-Koube/Danbooru-2026-parquet-metadata` | Source identifier |
| `--exclude-posts-with-tags [TAG ...]` | `questionable explicit` | Exclude an entire post when its original tag set contains any listed name; pass the option without names to disable this filter |
| `--exclude-tags TAG [TAG ...]` | Empty | Exact original tag names to remove; repeat the option for more names |
| `--min-tag-occurrences` | `100` | Minimum unique-post count for an ordinary tag |
| `--min-cooccurrences` | `10` | Minimum globally accumulated pair count in the finished library |
| `--config` | None | JSON object with any of `exclude_posts_with_tags`, `exclude_tags`, `min_tag_occurrences`, and `min_cooccurrences` |
| `--state` | `<database-stem>-state.sqlite3` beside the output | Intermediate statistics and resumable progress |
| `--block-size` | `256` | Tag columns per pair-computation block; positive integer |
| `--batch-size` | `16384` | Parquet rows read per batch; positive integer |
| `--report` | None | New JSON report path, separate from inputs, state, and runtime library |

Both frequency thresholds accept integers from `1` through `9007199254740991` (2^53−1). A JSON configuration has this form:

```json
{
  "exclude_posts_with_tags": ["questionable", "explicit"],
  "exclude_tags": [],
  "min_tag_occurrences": 100,
  "min_cooccurrences": 1000
}
```

Explicit CLI options override corresponding configuration values. Repeated occurrences of either exclusion option combine its CLI names; that list replaces the corresponding configuration value or default. Names match exactly, including underscores. Whole-post filtering matches the original `tag_string` and all available `tag_string_*` columns plus the mapped rating, before any tags are removed. Individual tag removal applies to the ordinary tags and rating labels used for statistics.

`exclude_posts_with_tags` removes matching posts from tag counts, pair counts, and the PMI population. For posts with tags `a b c`, `a c d`, and `a e f`, `--exclude-posts-with-tags b d` retains only the third post. `exclude_tags` only removes matching labels and relationships; those posts still contribute to the population. The frequency threshold applies only to ordinary tags: every rating observed among retained posts is retained unless explicitly removed with `exclude_tags`.

An omitted `exclude_posts_with_tags` uses `["questionable", "explicit"]`; an explicit empty list disables whole-post filtering. Use `"exclude_posts_with_tags": []` in JSON, `exclude_posts_with_tags=[]` in Python, or the CLI option without names. For example, this keeps all ratings while removing two rating labels:

```shell
python -m corpus.importer dev/datasets/danbooru-2026/raw dev/datasets/danbooru-2026/all-posts.sqlite3 --revision REVISION --exclude-posts-with-tags --exclude-tags questionable explicit
```

Existing libraries and portable packages need to be rebuilt to use a changed profile. The normalized whole-post filter is part of the portable cache fingerprint, together with the other processing options and importer hash; changing it selects a new cache directory.

For example, `--config corpus/profiles/compact.json --min-cooccurrences 2000` keeps the profile's tag selection while exporting pairs with at least 2,000 co-occurrences. Larger thresholds usually reduce size and connectivity; generation quality needs separate evaluation.

## Raw input structure

Each Parquet file must provide these columns:

| Column | Value | Interpretation |
| --- | --- | --- |
| `id` | `int64`, non-null post ID | Deduplication identity across all files and row groups |
| `tag_string_general` | `string`, whitespace-separated original names, or null | Ordinary tags; null is an empty set |
| `rating` | `string`: `g`, `s`, `q`, or `e` | Maps to `general`, `sensitive`, `questionable`, or `explicit` |

For example, `{"id": 123, "tag_string_general": "blue_hair outdoors blue_hair", "rating": "g"}` contributes once each to `blue_hair`, `outdoors`, and `general`. Optional `tag_string` and `tag_string_*` columns, including artist, character, copyright, and meta tags, are read only for whole-post filtering; they do not introduce additional tag categories into the statistics or finished library. Files without these optional columns remain valid. Other columns are ignored. Unknown or missing ratings fail processing for a unique post.

Files are sorted by path, then read in row-group and row order. The first record for each `id` wins, including when duplicates disagree. Whole-post filtering applies to that first record; an excluded ID remains seen, so a later duplicate cannot re-enter the population. Matching uses all available original tag columns and the mapped rating shown above; statistics use only ordinary tags and rating. Removing individual tags, removing rare tags, or leaving a retained post with no retained tags does not remove that post or change population size `N`.

### Optional download

The downloader fetches metadata, pins a revision, and verifies each file's byte size and SHA-256:

```shell
python -m corpus.download dev/datasets/danbooru-2026
```

The revision is printed at download start. To fetch the same revision later, add `--revision REVISION`. Raw shards remain below `raw/`, preserving source subdirectories. Partial downloads use `.part` files and support continuation.

`download.sqlite3` stores one manifest table:

| Table | Fields | Meaning |
| --- | --- | --- |
| `files` | `name` primary key, `revision`, `size`, `sha256`, `completed` | Source-relative path, pinned revision, expected bytes and digest; `completed=1` after verification |

## Statistics and output structure

Processing has two passes: count tags across retained unique posts, then count pairs among retained tags from those same posts. A tag contributes at most once per post. Pair thresholds apply after counts from all row groups have accumulated.

For distinct retained tags `a` and `b`:

```text
PMI(a, b) = log2(pair_count(a, b) × N / (post_count(a) × post_count(b)))
```

`N` is the number of unique posts remaining after whole-post filtering. Excluded posts contribute neither tag counts nor pair counts. Raising the pair threshold only drops relationships: retained tags, their frequencies, and surviving PMI values keep the same meaning. A missing relationship means its statistic was not retained; its exact count is unknown to the application.

The finished database contains three core statistical tables, two optional built-in taxonomy tables populated by `corpus/taxonomy.py` / release exports, plus SQLite-generated index statistics:

| Table | Field | Meaning |
| --- | --- | --- |
| `tags` | `id` | Integer primary key, assigned from original names in sorted order |
| | `name` | Unique original tag name, including underscores |
| | `post_count` | Unique posts containing this tag |
| `correlations` | `tag_a`, `tag_b` | Composite primary key referencing `tags.id`; each unordered pair stored once with `tag_a < tag_b` |
| | `pmi` | Base-2 PMI |
| | `count` | Unique posts containing both tags |
| `dataset` | `id` | Single row, always `1` |
| | `source`, `revision` | Source identifier and pinned revision |
| | `post_count` | Population size `N` |
| | `status` | `ready` after successful export |
| | `min_cooccurrence` | Export pair-count floor; the application uses it as its minimum selectable floor |
| `tag_types` *(optional)* | `id`, `name` | Built-in taxonomy slot ID (`category:subcategory`) and display name |
| `tag_type_members` *(optional)* | `type_id`, `tag_id` | Composite mapping linking tags to taxonomy slots (with `tag_type_members_tag` index) |

Personal presets and library selection stay in the application's separate personal database. Raw records, temporary counts, and progress stay outside the finished library.

The CLI prints a JSON summary after progress messages. With `--report`, it also writes that summary to a new file: `source`, `revision`, `source_post_count`, `excluded_post_count`, `post_count`, `status`, `min_cooccurrence`, `tag_count`, `pair_count`, `min_tag_occurrences`, `exclude_posts_with_tags`, `exclude_tags`, `database`, `bytes`, `state`, `inputs`, and `elapsed_seconds`. `source_post_count` counts unique source IDs before whole-post filtering; `excluded_post_count` counts excluded unique posts; `post_count` is the retained population `N`, so `source_post_count = excluded_post_count + post_count`. Keep reports beside libraries when comparing profiles; an existing report file is rejected.

### Intermediate state and reuse

The separate state database contains:

| Table | Fields | Meaning |
| --- | --- | --- |
| `source` | `source`, `revision` | Dataset identity |
| `inputs` | `path` primary key, `bytes` | Absolute input paths and file sizes checked on reuse |
| `processing` | `id`, `min_tag_occurrences`, `excluded_tags`, `excluded_post_tags` | Singleton configuration affecting the population, retained tags, and IDs; both exclusion lists stored as JSON |
| `posts` | `id` primary key, `included` | Every unique first-seen ID committed in the frequency pass; `included=1` contributes to statistics, `0` is excluded but remains seen |
| `frequencies` | `name` primary key, `count` | Per-tag unique-post counts |
| `groups` | `path`, `group_no`, `phase` composite primary key; `next_block`, `complete` | Row-group progress; phase `1` counts tags, phase `2` counts pairs |
| `pair_posts` | `id` primary key | Every unique first-seen ID scanned in completed pair row groups, including excluded posts; only retained posts contribute to pair matrices |
| `pair_counts` | `tag_a`, `tag_b` composite primary key; `count` | All observed retained-tag pair counts before the export floor |

Resume an interrupted statistical pass with the same state path, raw files, source, revision, minimum tag frequency, and both exclusion sets. These determine the population and the meaning of stored tag IDs. Input reuse checks paths and byte sizes; retain verified raw files unchanged. Older states missing the whole-post filter configuration or inclusion flag are rejected: use a new state path. State is not migrated.

The pair-export threshold, block size, and batch size may change with compatible state. A completed state can export another pair threshold without recomputing pair counts:

```shell
python -m corpus.importer dev/datasets/danbooru-2026/raw dev/datasets/danbooru-2026/compact-pair2000.sqlite3 --revision REVISION --config corpus/profiles/compact.json --min-cooccurrences 2000 --state dev/datasets/danbooru-2026/compact-state.sqlite3
```

This reuses state from the explicit `compact.sqlite3` example above. Changing tag frequency, tag exclusions, or whole-post exclusions requires new state. Every export requires a new output file. The importer leaves the running application's library in place; upload or select the completed library through the application.

## Verification and historical records

Importer and portable-export smoke tests (`test_importer.py`, `test_portable.py`, `test_editions.py`) use temporary Parquet and SQLite files:

```shell
python -m unittest discover -s tests/corpus -v
```

See [candidate smoke tests](../../tests/backend/candidate/README.md) for application-side checks.

Historical one-off pruning scripts and reports remain under `dev/verification/candidate-pair1000-20261019/`. Their paths and structures describe that run; use the importer above for current repeatable processing.
