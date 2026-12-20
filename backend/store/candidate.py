"""SQLite persistence for the read-only PMI library and editable presets."""
import json
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import uuid


STATISTICS_SCHEMA = """
CREATE TABLE IF NOT EXISTS tags(
 id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, post_count INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS tags_frequency ON tags(post_count DESC,name);
CREATE TABLE IF NOT EXISTS correlations(
 tag_a INTEGER NOT NULL, tag_b INTEGER NOT NULL, pmi REAL NOT NULL, count INTEGER NOT NULL,
 PRIMARY KEY(tag_a,tag_b)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS correlations_b ON correlations(tag_b,tag_a);
CREATE TABLE IF NOT EXISTS dataset(
 id INTEGER PRIMARY KEY CHECK(id=1), source TEXT, revision TEXT, post_count INTEGER, status TEXT,
 min_cooccurrence INTEGER NOT NULL CHECK(min_cooccurrence >= 1));
CREATE TABLE IF NOT EXISTS tag_types(
 id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS tag_type_members(
 type_id INTEGER NOT NULL, tag_id INTEGER NOT NULL,
 PRIMARY KEY(type_id,tag_id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS tag_type_members_tag ON tag_type_members(tag_id,type_id);
"""


class SQLiteCandidateStore:
    def __init__(self, path, library_path=None):
        self.path = Path(path)
        self.library_path = Path(library_path) if library_path is not None else self.path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS presets("
                       "id TEXT PRIMARY KEY, name TEXT NOT NULL, document TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS custom_tag_types("
                       "id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, tags TEXT NOT NULL)")
            if self.library_path == self.path:
                db.executescript(STATISTICS_SCHEMA)

    def with_library(self, path):
        return SQLiteCandidateStore(self.path, path)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @contextmanager
    def connect_library(self):
        db = sqlite3.connect(self.library_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    def list_tags(self, query, page, page_size):
        query = query.replace(" ", "_")
        where, args = (" WHERE instr(lower(name), lower(?)) > 0", [query]) if query else ("", [])
        with self.connect_library() as db:
            total = db.execute("SELECT count(*) FROM tags" + where, args).fetchone()[0]
            tags = [dict(row) for row in db.execute(
                "SELECT id,name,post_count FROM tags" + where + " ORDER BY post_count DESC,name LIMIT ? OFFSET ?",
                [*args, page_size, (page-1)*page_size])]
        return dict(tags=tags, total=total, page=page, page_size=page_size)

    def find_tag(self, text):
        with self.connect_library() as db:
            row = db.execute("SELECT id,name,post_count FROM tags WHERE name=?",
                             (text.replace(" ", "_"),)).fetchone()
        return dict(row) if row else None

    def find_tags(self, names):
        """Resolve a unique pool in batches, preserving library spelling."""
        names = sorted(set(name.strip().replace(" ", "_") for name in names))
        result = []
        with self.connect_library() as db:
            for offset in range(0, len(names), 800):
                batch = names[offset:offset+800]
                marks = ",".join("?" for _ in batch)
                result.extend(dict(row) for row in db.execute(
                    f"SELECT id,name,post_count FROM tags WHERE name IN ({marks})", batch))
        return result

    def pair_relations(self, anchor_id, other_ids):
        result = {}
        with self.connect_library() as db:
            for offset in range(0, len(other_ids), 400):
                ids = other_ids[offset:offset+400]
                marks = ",".join("?" for _ in ids)
                rows = db.execute(f"""
                    SELECT tag_b AS id,pmi,count FROM correlations WHERE tag_a=? AND tag_b IN ({marks})
                    UNION ALL
                    SELECT tag_a AS id,pmi,count FROM correlations WHERE tag_b=? AND tag_a IN ({marks})
                """, [anchor_id, *ids, anchor_id, *ids])
                result.update((row["id"], dict(pmi=row["pmi"], count=row["count"])) for row in rows)
        return result

    def generation_tags(self):
        """Read immutable tag metadata once for a generation batch."""
        with self.connect_library() as db:
            cursor = db.cursor()
            cursor.row_factory = None
            return tuple(cursor.execute("SELECT id,name,post_count FROM tags ORDER BY id"))

    def qualified_relations(self, anchor_id, pmi_threshold, minimum, candidate_ids=None):
        """Read indexed qualified neighbours, optionally restricted to remaining IDs."""
        if candidate_ids is not None:
            candidate_ids = sorted(set(candidate_ids) - {anchor_id})
            if not candidate_ids:
                return ()
        with self.connect_library() as db:
            cursor = db.cursor()
            cursor.row_factory = None
            if candidate_ids is None:
                return tuple(cursor.execute("""
                    SELECT tag_b,pmi FROM correlations
                    WHERE tag_a=? AND tag_b!=? AND pmi>=? AND count>=?
                    UNION ALL
                    SELECT tag_a,pmi FROM correlations
                    WHERE tag_b=? AND tag_a!=? AND pmi>=? AND count>=?
                """, (anchor_id, anchor_id, pmi_threshold, minimum,
                      anchor_id, anchor_id, pmi_threshold, minimum)))
            result = []
            for offset in range(0, len(candidate_ids), 400):
                batch = candidate_ids[offset:offset+400]
                marks = ",".join("?" for _ in batch)
                result.extend(cursor.execute(f"""
                    SELECT tag_b,pmi FROM correlations
                    WHERE tag_a=? AND tag_b IN ({marks}) AND pmi>=? AND count>=?
                    UNION ALL
                    SELECT tag_a,pmi FROM correlations
                    WHERE tag_b=? AND tag_a IN ({marks}) AND pmi>=? AND count>=?
                """, [anchor_id, *batch, pmi_threshold, minimum,
                      anchor_id, *batch, pmi_threshold, minimum]))
        return tuple(result)

    def anchor_relations(self, anchor_id, candidate_ids=None):
        """Read all stored correlations (positive and negative) for an anchor."""
        if candidate_ids is not None:
            candidate_ids = sorted(set(candidate_ids) - {anchor_id})
            if not candidate_ids:
                return ()
        with self.connect_library() as db:
            cursor = db.cursor()
            cursor.row_factory = None
            if candidate_ids is None:
                return tuple(cursor.execute("""
                    SELECT tag_b,pmi,count FROM correlations WHERE tag_a=? AND tag_b!=?
                    UNION ALL
                    SELECT tag_a,pmi,count FROM correlations WHERE tag_b=? AND tag_a!=?
                """, (anchor_id, anchor_id, anchor_id, anchor_id)))
            result = []
            for offset in range(0, len(candidate_ids), 400):
                batch = candidate_ids[offset:offset+400]
                marks = ",".join("?" for _ in batch)
                result.extend(cursor.execute(f"""
                    SELECT tag_b,pmi,count FROM correlations WHERE tag_a=? AND tag_b IN ({marks})
                    UNION ALL
                    SELECT tag_a,pmi,count FROM correlations WHERE tag_b=? AND tag_a IN ({marks})
                """, [anchor_id, *batch, anchor_id, *batch]))
        return tuple(result)

    def list_presets(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT id,name FROM presets ORDER BY rowid")]

    def load_preset(self, preset_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM presets WHERE id=?", (preset_id,)).fetchone()
        if row is None:
            raise KeyError(preset_id)
        return dict(id=row["id"], name=row["name"], document=json.loads(row["document"]))

    def save_preset(self, preset_id, name, document):
        preset_id = preset_id or uuid.uuid4().hex
        with self.connect() as db:
            db.execute("INSERT INTO presets VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET "
                       "name=excluded.name,document=excluded.document",
                       (preset_id, name, json.dumps(document, ensure_ascii=False, allow_nan=False)))
        return self.load_preset(preset_id)

    def delete_preset(self, preset_id):
        with self.connect() as db:
            deleted = db.execute("DELETE FROM presets WHERE id=?", (preset_id,)).rowcount > 0
        return dict(deleted=deleted, id=preset_id)

    @staticmethod
    def _has_tag_types(db):
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {"tag_types", "tag_type_members"} <= tables

    def tag_type_map(self):
        """Read built-in tag-to-type memberships once for diversity weighting."""
        with self.connect_library() as db:
            if not self._has_tag_types(db):
                return {}
            cursor = db.cursor()
            cursor.row_factory = None
            grouped = {}
            for tag_id, type_id in cursor.execute(
                "SELECT tag_id, type_id FROM tag_type_members ORDER BY tag_id, type_id"
            ):
                grouped.setdefault(tag_id, []).append(type_id)
        return {tag_id: tuple(type_ids) for tag_id, type_ids in grouped.items()}

    def list_tag_types(self, query=""):
        needle = query.strip().lower().replace("_", " ")
        matches = lambda name: not needle or needle in name.lower().replace("_", " ").replace(":", " ")
        result = []
        with self.connect() as db:
            for row in db.execute("SELECT id, name, tags FROM custom_tag_types ORDER BY lower(name)"):
                tags = json.loads(row["tags"])
                if matches(row["name"]):
                    result.append(dict(id="custom:" + row["id"], name=row["name"], source="custom",
                                       count=len(tags), tags=tags))
        with self.connect_library() as db:
            if self._has_tag_types(db):
                rows = db.execute("""
                    SELECT t.name, count(m.tag_id) AS member_count
                    FROM tag_types t
                    LEFT JOIN tag_type_members m ON m.type_id=t.id
                    GROUP BY t.id, t.name
                    HAVING member_count > 0
                    ORDER BY t.name
                """).fetchall()
                for row in rows:
                    if matches(row["name"]):
                        result.append(dict(id="builtin:" + row["name"], name=row["name"], source="builtin",
                                           count=row["member_count"]))
        return result

    def get_tag_type(self, type_id):
        if not isinstance(type_id, str):
            return None
        if type_id.startswith("custom:"):
            raw_id = type_id[len("custom:"):]
            with self.connect() as db:
                row = db.execute("SELECT id, name, tags FROM custom_tag_types WHERE id=?", (raw_id,)).fetchone()
            if row is None:
                return None
            tags = json.loads(row["tags"])
            found = {tag["name"]: tag["id"] for tag in self.find_tags(tags)}
            tag_ids = []
            extra_texts = []
            for text in tags:
                key = text.replace(" ", "_")
                if key in found:
                    tag_ids.append(found[key])
                else:
                    extra_texts.append(text)
            return dict(id=type_id, name=row["name"], source="custom", count=len(tags),
                        tags=tags, tag_ids=tuple(dict.fromkeys(tag_ids)), extra_texts=tuple(extra_texts))
        if type_id.startswith("builtin:"):
            name = type_id[len("builtin:"):]
            with self.connect_library() as db:
                if not self._has_tag_types(db):
                    return None
                row = db.execute("SELECT id, name FROM tag_types WHERE name=?", (name,)).fetchone()
                if row is None:
                    return None
                tag_ids = tuple(r[0] for r in db.execute(
                    "SELECT tag_id FROM tag_type_members WHERE type_id=? ORDER BY tag_id", (row["id"],)))
            return dict(id=type_id, name=row["name"], source="builtin", count=len(tag_ids),
                        tag_ids=tag_ids, extra_texts=())
        return None

    def resolve_tag_types(self, names):
        cleaned = [name.strip().replace("_", " ") for name in names if isinstance(name, str) and name.strip()]
        if not cleaned:
            return {}
        by_key = {text.lower(): text for text in cleaned}
        underscore_to_key = {text.replace(" ", "_"): text.lower() for text in cleaned}
        result = {text.lower(): [] for text in cleaned}
        with self.connect_library() as db:
            if self._has_tag_types(db):
                lookups = sorted(underscore_to_key)
                for offset in range(0, len(lookups), 400):
                    batch = lookups[offset:offset + 400]
                    marks = ",".join("?" for _ in batch)
                    rows = db.execute(f"""
                        SELECT g.name AS tag_name, t.name AS type_name
                        FROM tags g
                        JOIN tag_type_members m ON m.tag_id=g.id
                        JOIN tag_types t ON t.id=m.type_id
                        WHERE g.name IN ({marks})
                        ORDER BY t.name
                    """, batch).fetchall()
                    for row in rows:
                        key = underscore_to_key.get(row["tag_name"])
                        if key is not None:
                            result[key].append(dict(id="builtin:" + row["type_name"], name=row["type_name"], source="builtin"))
        with self.connect() as db:
            for row in db.execute("SELECT id, name, tags FROM custom_tag_types ORDER BY lower(name)"):
                entry = dict(id="custom:" + row["id"], name=row["name"], source="custom")
                for tag in json.loads(row["tags"]):
                    key = tag.strip().replace("_", " ").lower()
                    if key in result:
                        result[key].append(entry)
        return {by_key[key]: items for key, items in result.items() if items}

    def save_custom_tag_type(self, type_id, name, tags):
        raw_id = type_id[len("custom:"):] if isinstance(type_id, str) and type_id.startswith("custom:") else (type_id or uuid.uuid4().hex)
        payload = json.dumps(tags, ensure_ascii=False, allow_nan=False)
        with self.connect() as db:
            conflict = db.execute("SELECT id FROM custom_tag_types WHERE lower(name)=lower(?) AND id!=?", (name, raw_id)).fetchone()
            if conflict is not None:
                raise ValueError(f"标签类型「{name}」已存在。")
            db.execute(
                "INSERT INTO custom_tag_types(id, name, tags) VALUES(?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET name=excluded.name, tags=excluded.tags",
                (raw_id, name, payload),
            )
        return dict(id="custom:" + raw_id, name=name, source="custom", count=len(tags), tags=list(tags))

    def delete_custom_tag_type(self, type_id):
        raw_id = type_id[len("custom:"):] if isinstance(type_id, str) and type_id.startswith("custom:") else type_id
        with self.connect() as db:
            deleted = db.execute("DELETE FROM custom_tag_types WHERE id=?", (raw_id,)).rowcount > 0
        return dict(deleted=deleted, id="custom:" + str(raw_id))

    def dataset_status(self):
        with self.connect_library() as db:
            row = db.execute("SELECT * FROM dataset WHERE id=1").fetchone()
            count = db.execute("SELECT count(*) FROM tags").fetchone()[0]
        return {**(dict(row) if row else {"status": "empty", "source": "", "revision": "", "post_count": 0, "min_cooccurrence": 1}),
                "tag_count": count}
