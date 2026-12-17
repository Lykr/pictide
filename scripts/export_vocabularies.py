"""Export filtered and all-ratings vocabularies as one versioned release resource."""
import argparse
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from corpus import download, taxonomy
from corpus.portable import DEFAULT_LOCK, fingerprint, prepare_vocabulary


def json_bytes(document):
    return (json.dumps(document, indent=2, ensure_ascii=False) + '\n').encode('utf-8')


def _finalize_export(copies, editions, files, documents, output_dir=None, *, write_catalog=None):
    contents = dict(editions=editions, files=files)
    key = fingerprint(contents)
    manifest = dict(**contents, fingerprint=key, release_tag='corpus-editions-' + key)
    documents['manifest.json'] = json_bytes(manifest)
    manifest_file = dict(path='manifest.json', sha256=hashlib.sha256(documents['manifest.json']).hexdigest())
    documents['SHA256SUMS'] = ''.join(
        f'{item["sha256"]}  {item["path"]}\n' for item in [*files, manifest_file]
    ).encode('utf-8')
    output = Path(output_dir or ROOT / 'releases' / ('vocabularies-' + key[:12])).expanduser().resolve()
    expected_names = set(copies) | set(documents)
    if output.exists():
        if (not output.is_dir() or {item.name for item in output.iterdir()} != expected_names
                or any(not download.verified(output / item['path'], item) for item in files)
                or any((output / name).read_bytes() != payload for name, payload in documents.items())):
            raise ValueError('Export already exists with different/incomplete contents; choose a new --output-dir')
        print(f'Export verified: {output}', flush=True)
    else:
        output.mkdir(parents=True)
        for name, library in copies.items():
            shutil.copyfile(library, output / name)
        for name, payload in documents.items():
            (output / name).write_bytes(payload)
        print(f'Export ready: {output}', flush=True)
    if write_catalog is not None:
        Path(write_catalog).write_bytes(documents['manifest.json'])
        print(f'Catalog updated: {write_catalog}', flush=True)

    command = ['gh', 'release', 'create', manifest['release_tag'],
               *(str(output / name) for name in [*(item['path'] for item in files), 'manifest.json', 'SHA256SUMS']),
               '--title', 'Pictide vocabularies: filtered and all ratings',
               '--notes', 'Statistical vocabularies with built-in Danbooru tag taxonomy, processing provenance, and SHA-256 checksums. '
               'Startup downloads a separate vocabulary when needed. Unattended startup defaults to filtered; all-ratings may generate explicit content.',
               '--prerelease', '--latest=false']
    print('Upload arguments: ' + json.dumps(command), flush=True)
    print(shlex.join(command), flush=True)
    return dict(output=str(output), manifest=manifest, upload_arguments=command)


def export_vocabularies(dataset_dir, cache_dir, *, output_dir=None, profiles=None, lock_path=None, write_catalog=None):
    """Reuse processing caches and export both editions without changing prebuilt.json."""
    profiles = profiles or {
        'filtered': ROOT / 'corpus/profiles/compact.json',
        'all-ratings': ROOT / 'corpus/profiles/all-ratings.json',
    }
    if set(profiles) != {'filtered', 'all-ratings'}:
        raise ValueError('Provide profiles for filtered and all-ratings')
    arguments = {'lock_path': lock_path} if lock_path is not None else {}
    copies, documents, editions, files = {}, {}, {}, []
    for edition in ('filtered', 'all-ratings'):
        profile = Path(profiles[edition]).resolve()
        library, production = prepare_vocabulary(
            dataset_dir, cache_dir, profile, **arguments,
            progress=lambda message: print(message, flush=True))
        name = f'pictide-vocabulary-{edition}.sqlite3'
        report_name = f'pictide-vocabulary-{edition}.report.json'
        library_file = {**production['file'], 'path': name}
        report = {**production, 'edition': edition, 'file': library_file}
        payload = json_bytes(report)
        report_file = dict(path=report_name, bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest())
        copies[name] = library
        documents[report_name] = payload
        files.extend((library_file, report_file))
        profile_name = profile.relative_to(ROOT).as_posix() if profile.is_relative_to(ROOT) else str(profile)
        editions[edition] = dict(profile=profile_name, fingerprint=production['fingerprint'],
                                 file=library_file, report=report_file)
        print(f'{edition}: ' + json.dumps(production['statistics'], ensure_ascii=False), flush=True)
    return _finalize_export(copies, editions, files, documents, output_dir=output_dir, write_catalog=write_catalog)


def enrich_vocabularies(source_dir, taxonomy_path, *, output_dir=None, lock_path=DEFAULT_LOCK, write_catalog=None):
    """Apply the locked tag taxonomy to previously exported editions and re-export with updated provenance."""
    source_dir = Path(source_dir).expanduser().resolve()
    taxonomy_path = Path(taxonomy_path).expanduser().resolve()
    lock = json.loads(Path(lock_path).read_text(encoding='utf-8'))
    tax_lock = lock['taxonomy']
    if not download.verified(taxonomy_path, tax_lock['files'][0]):
        raise ValueError(f'Taxonomy file failed SHA-256 verification against {lock_path}')
    tax_processor_sha = download.sha256(Path(taxonomy.__file__))
    profiles = {'filtered': 'corpus/profiles/compact.json', 'all-ratings': 'corpus/profiles/all-ratings.json'}
    staging = ROOT / 'dev/tmp/enrich-vocabularies'
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    copies, documents, editions, files = {}, {}, {}, []
    for edition in ('filtered', 'all-ratings'):
        name = f'pictide-vocabulary-{edition}.sqlite3'
        report_name = f'pictide-vocabulary-{edition}.report.json'
        base_report = json.loads((source_dir / report_name).read_text(encoding='utf-8'))
        target = staging / name
        shutil.copyfile(source_dir / name, target)
        tax_stats = taxonomy.apply_taxonomy(target, taxonomy_path)
        identity = {**base_report['identity'], 'taxonomy': tax_lock, 'taxonomy_processor_sha256': tax_processor_sha}
        edition_key = fingerprint(identity)
        library_file = dict(path=name, bytes=target.stat().st_size, sha256=download.sha256(target))
        statistics = {**base_report['statistics'], 'taxonomy': tax_stats}
        report = dict(identity=identity, fingerprint=edition_key, statistics=statistics,
                      edition=edition, file=library_file)
        payload = json_bytes(report)
        report_file = dict(path=report_name, bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest())
        copies[name] = target
        documents[report_name] = payload
        files.extend((library_file, report_file))
        editions[edition] = dict(profile=profiles[edition], fingerprint=edition_key,
                                 file=library_file, report=report_file)
        print(f'{edition}: ' + json.dumps(statistics, ensure_ascii=False), flush=True)
    return _finalize_export(copies, editions, files, documents, output_dir=output_dir, write_catalog=write_catalog)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-dir', type=Path, default=ROOT / 'dev/datasets/danbooru-2026')
    parser.add_argument('--cache-dir', type=Path, default=ROOT / 'dev/cache/portable')
    parser.add_argument('--output-dir', type=Path,
                        help='New export directory (default: releases/vocabularies-<content fingerprint>)')
    parser.add_argument('--enrich-from', type=Path,
                        help='Directory of existing pictide-vocabulary-{filtered,all-ratings}.{sqlite3,report.json} to enrich with taxonomy')
    parser.add_argument('--taxonomy', type=Path, default=ROOT / 'dev/datasets/danbooru-tag-taxonomy/tags.csv',
                        help='Verified local tags.csv used with --enrich-from')
    parser.add_argument('--write-catalog', type=Path,
                        help='Optional path to write the updated catalog JSON (e.g. backend/setup/vocabularies.json)')
    args = parser.parse_args()
    if args.enrich_from:
        enrich_vocabularies(args.enrich_from, args.taxonomy, output_dir=args.output_dir, write_catalog=args.write_catalog)
    else:
        export_vocabularies(args.dataset_dir, args.cache_dir, output_dir=args.output_dir, write_catalog=args.write_catalog)
