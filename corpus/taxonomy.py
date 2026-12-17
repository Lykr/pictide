"""Attach Mexes/danbooru-tag-taxonomy tag types to a Pictide vocabulary SQLite file."""
from __future__ import annotations

import argparse
from contextlib import closing
import csv
from pathlib import Path
import sqlite3

from .download import download_file

SOURCE = "Mexes/danbooru-tag-taxonomy"
PINNED_REVISION = "60652e06f1b50af7ab3ab0f13c63e7082fdfd9e3"
PINNED_CSV = {
    "path": "tags.csv",
    "bytes": 9135840,
    "sha256": "48400396ff964ae13f427d2ba290601f619986960ed2504966de37b8d5f128f1",
}
EXCLUDED_SLOTS = frozenset({"", "other:unclassified"})

TAXONOMY_SCHEMA = """
CREATE TABLE IF NOT EXISTS tag_types (
 id INTEGER PRIMARY KEY,
 name TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS tag_type_members (
 type_id INTEGER NOT NULL,
 tag_id INTEGER NOT NULL,
 PRIMARY KEY(type_id,tag_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS tag_type_members_tag ON tag_type_members(tag_id,type_id);
"""


def download_taxonomy(destination, *, revision=PINNED_REVISION):
    """Download and verify the pinned tags.csv snapshot for offline reuse."""
    target = Path(destination)
    if target.is_dir() or target.suffix == "":
        target = target / "tags.csv"
    url = f"https://huggingface.co/datasets/{SOURCE}/resolve/{revision}/{PINNED_CSV['path']}?download=true"
    download_file(url, target, PINNED_CSV)
    return target


def _iter_rows(taxonomy_path):
    path = Path(taxonomy_path)
    if path.suffix.lower() == ".parquet":
        import pyarrow.parquet as pq
        table = pq.read_table(path, columns=["tag", "slot", "confidence", "status"])
        data = table.to_pydict()
        for tag, slot, confidence, status in zip(data["tag"], data["slot"], data["confidence"], data["status"]):
            yield tag, slot, confidence, status
        return
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            yield row.get("tag", ""), row.get("slot", ""), row.get("confidence", ""), row.get("status", "")


def apply_taxonomy(vocabulary_path, taxonomy_path, *, min_confidence=0.0, approved_only=True):
    """Populate tag_types and tag_type_members in an existing vocabulary SQLite file."""
    vocabulary_path = Path(vocabulary_path)
    with closing(sqlite3.connect(vocabulary_path)) as db:
        db.executescript(TAXONOMY_SCHEMA)
        vocab = {name: tag_id for tag_id, name in db.execute("SELECT id, name FROM tags")}
        type_names = set()
        pairs = []
        for raw_tag, raw_slot, raw_confidence, status in _iter_rows(taxonomy_path):
            tag = (raw_tag or "").strip().replace(" ", "_")
            slot = (raw_slot or "").strip()
            if not tag or tag not in vocab or slot in EXCLUDED_SLOTS:
                continue
            if approved_only and status and status != "approved":
                continue
            try:
                confidence = float(raw_confidence) if raw_confidence not in (None, "") else 1.0
            except (TypeError, ValueError):
                confidence = 0.0
            if confidence < min_confidence:
                continue
            type_names.add(slot)
            pairs.append((slot, vocab[tag]))
        with db:
            db.execute("DELETE FROM tag_type_members")
            db.execute("DELETE FROM tag_types")
            db.executemany("INSERT INTO tag_types(name) VALUES (?)", [(name,) for name in sorted(type_names)])
            type_ids = {name: type_id for type_id, name in db.execute("SELECT id, name FROM tag_types")}
            db.executemany(
                "INSERT OR IGNORE INTO tag_type_members(type_id, tag_id) VALUES (?, ?)",
                [(type_ids[slot], tag_id) for slot, tag_id in pairs],
            )
            db.execute("ANALYZE")
        type_count = db.execute("SELECT count(*) FROM tag_types").fetchone()[0]
        member_count = db.execute("SELECT count(*) FROM tag_type_members").fetchone()[0]
    return {"type_count": type_count, "member_count": member_count}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vocabulary", required=True, help="Target vocabulary .sqlite3 file")
    parser.add_argument("--taxonomy", help="Path to local tags.csv or tags.parquet (downloads pinned CSV if omitted)")
    parser.add_argument("--cache-dir", default="dev/datasets/danbooru-tag-taxonomy", help="Download cache directory")
    parser.add_argument("--min-confidence", type=float, default=0.0)
    parser.add_argument("--include-unapproved", action="store_true")
    args = parser.parse_args(argv)
    taxonomy_path = Path(args.taxonomy) if args.taxonomy else download_taxonomy(args.cache_dir)
    result = apply_taxonomy(
        args.vocabulary,
        taxonomy_path,
        min_confidence=args.min_confidence,
        approved_only=not args.include_unapproved,
    )
    print(f"Applied {result['type_count']} tag types ({result['member_count']} tag memberships) to {args.vocabulary}")


if __name__ == "__main__":
    main()
