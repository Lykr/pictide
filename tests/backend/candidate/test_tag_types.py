"""Tests for hybrid built-in + custom tag types, corpus taxonomy import, and sampling."""
import csv
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from aiohttp import FormData
from aiohttp.test_utils import TestClient, TestServer

from backend.host import APPLICATION, create_app
from backend.store.candidate import STATISTICS_SCHEMA
from corpus.taxonomy import apply_taxonomy
from tests.backend.application.test_app import configuration


def _build_typed_vocabulary(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.executescript(STATISTICS_SCHEMA)
        db.executemany(
            "INSERT INTO tags VALUES(?,?,?)",
            [
                (1, "blue_sky", 500),
                (2, "long_hair", 800),
                (3, "short_hair", 700),
                (4, "ponytail", 600),
                (5, "school_uniform", 650),
                (6, "sundress", 550),
                (7, "garden", 400),
            ],
        )
        # Make every pair correlated so coherence-weighted picks work predictably.
        pairs = []
        for a in range(1, 8):
            for b in range(a + 1, 8):
                pmi = 2.0 if (a, b) in {(1, 2), (2, 5), (1, 5)} else 0.8
                pairs.append((a, b, pmi, 100))
        db.executemany("INSERT INTO correlations VALUES(?,?,?,?)", pairs)
        db.execute("INSERT INTO dataset VALUES(1,'synthetic','typed-test',5000,'ready',1)")


class TagTypesTests(unittest.IsolatedAsyncioTestCase):
    def test_apply_taxonomy_populates_approved_slots_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            vocab = root / "vocab.sqlite3"
            _build_typed_vocabulary(vocab)
            csv_path = root / "tags.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=["tag", "danbooru_category", "category", "subcategory", "slot", "confidence", "status", "post_count", "aliases"],
                )
                writer.writeheader()
                writer.writerows([
                    {"tag": "long_hair", "slot": "appearance:hair", "status": "approved"},
                    {"tag": "short hair", "slot": "appearance:hair", "status": "approved"},
                    {"tag": "ponytail", "slot": "appearance:hair", "status": "approved"},
                    {"tag": "school_uniform", "slot": "clothing:outfit", "status": "approved"},
                    {"tag": "sundress", "slot": "clothing:outfit", "status": "approved"},
                    {"tag": "blue_sky", "slot": "other:unclassified", "status": "approved"},
                    {"tag": "garden", "slot": "scenery:location", "status": "needs_review"},
                    {"tag": "not_in_vocab", "slot": "appearance:eyes", "status": "approved"},
                ])
            stats = apply_taxonomy(vocab, csv_path)
            self.assertEqual(stats["type_count"], 2)
            self.assertEqual(stats["member_count"], 5)
            with sqlite3.connect(vocab) as db:
                names = [row[0] for row in db.execute("SELECT name FROM tag_types ORDER BY name")]
                self.assertEqual(names, ["appearance:hair", "clothing:outfit"])
                hair_tags = [
                    row[0]
                    for row in db.execute(
                        "SELECT t.name FROM tag_type_members m JOIN tag_types tt ON tt.id = m.type_id "
                        "JOIN tags t ON t.id = m.tag_id WHERE tt.name = 'appearance:hair' ORDER BY t.name"
                    )
                ]
                self.assertEqual(hair_tags, ["long_hair", "ponytail", "short_hair"])

    async def test_api_crud_library_copy_sampling_and_roam_integration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            static = root / "static"
            static.mkdir()
            incoming = root / "incoming.sqlite3"
            _build_typed_vocabulary(incoming)
            with sqlite3.connect(incoming) as db:
                db.executemany("INSERT INTO tag_types VALUES(?,?)", [(1, "appearance:hair"), (2, "clothing:outfit")])
                db.executemany(
                    "INSERT INTO tag_type_members VALUES(?,?)",
                    [(1, 2), (1, 3), (1, 4), (2, 5), (2, 6)],
                )

            with patch("backend.host.STATIC", static):
                app = create_app(root)
                service = app[APPLICATION]

                async with TestClient(TestServer(app)) as client:
                    # Library upload + select must preserve built-in tag_types and tag_type_members.
                    form = FormData()
                    form.add_field("file", incoming.read_bytes(), filename="typed.sqlite3", content_type="application/octet-stream")
                    up = await client.post("/api/candidate/library", data=form)
                    self.assertEqual(up.status, 201, await up.text())
                    added = await up.json()
                    sel = await client.put("/api/candidate/library", json={"filename": added["filename"]})
                    self.assertEqual(sel.status, 200, await sel.text())

                    preset_doc = dict(
                        base_positive=["blue sky"],
                        base_negative=["blurry"],
                        min_tags=3,
                        max_tags=4,
                        pmi_threshold=0.0,
                        min_cooccurrence=10,
                        blocked_keywords=[],
                    )
                    service.candidates.save_preset({"id": "typed", "name": "Typed", "document": preset_doc})
                    # 1. List built-in tag types.
                    res = await client.get("/api/candidate/tag-types")
                    self.assertEqual(res.status, 200)
                    listing = (await res.json())["tag_types"]
                    self.assertEqual([item["name"] for item in listing], ["appearance:hair", "clothing:outfit"])
                    self.assertEqual(listing[0]["id"], "builtin:appearance:hair")
                    self.assertEqual(listing[0]["count"], 3)

                    # 2. Create custom tag type (overlapping one built-in tag + one free-text tag).
                    res = await client.post(
                        "/api/candidate/tag-types",
                        json={"name": "Lighting", "tags": ["golden hour", "long_hair", "neon glow"]},
                    )
                    self.assertEqual(res.status, 200, await res.text())
                    custom = await res.json()
                    self.assertTrue(custom["id"].startswith("custom:"))
                    self.assertEqual(custom["tags"], ["golden hour", "long hair", "neon glow"])

                    # Duplicate name (case-insensitive) rejected.
                    dup = await client.post("/api/candidate/tag-types", json={"name": "lighting", "tags": ["sunlight"]})
                    self.assertEqual(dup.status, 400)

                    # 3. Update custom tag type.
                    res = await client.put(
                        f"/api/candidate/tag-types/{custom['id']}",
                        json={"name": "Lighting Style", "tags": ["golden hour", "neon glow", "long hair"]},
                    )
                    self.assertEqual(res.status, 200, await res.text())
                    updated = await res.json()
                    self.assertEqual(updated["name"], "Lighting Style")

                    # 4. Resolve multi-type membership: long hair belongs to both builtin hair and custom Lighting Style.
                    res = await client.post(
                        "/api/candidate/tag-types/resolve",
                        json={"tags": ["long hair", "sundress", "blue sky"]},
                    )
                    self.assertEqual(res.status, 200)
                    resolved = (await res.json())["types"]
                    long_hair_ids = [item["id"] for item in resolved["long hair"]]
                    self.assertIn("builtin:appearance:hair", long_hair_ids)
                    self.assertIn(custom["id"], long_hair_ids)
                    self.assertEqual([item["id"] for item in resolved["sundress"]], ["builtin:clothing:outfit"])
                    self.assertNotIn("blue sky", resolved)

                    # 5. Type-constrained generation via HTTP preview.
                    res = await client.post(
                        "/api/candidate/generate",
                        json={
                            "preset_id": "typed",
                            "mode": "fixed_seed",
                            "seed": 7,
                            "pinned_types": ["builtin:appearance:hair", "builtin:clothing:outfit"],
                        },
                    )
                    self.assertEqual(res.status, 200, await res.text())
                    gen = await res.json()
                    terms = [t.strip() for t in gen["positive"].split(",")]
                    self.assertTrue(any(t in {"long hair", "short hair", "ponytail"} for t in terms), terms)
                    self.assertTrue(any(t in {"school uniform", "sundress"} for t in terms), terms)

                    # 6. Respect exclusions + blocked keywords + custom free-text fallback.
                    only_custom = service.candidates.save_tag_type(
                        {"name": "Mood", "tags": ["cinematic haze", "soft rim light"]}
                    )
                    pool = service.candidates.provider.generate(
                        {"preset_id": "typed", "mode": "fixed_seed", "seed": 11},
                        {
                            "count": 1,
                            "pinned_types": ["builtin:appearance:hair", only_custom["id"]],
                            "excluded_positive": ["long hair", "short hair"],
                        },
                    )
                    chosen = [t.strip() for t in pool[0].positive.split(",")]
                    self.assertIn("ponytail", chosen)
                    self.assertTrue(any(t in {"cinematic haze", "soft rim light"} for t in chosen), chosen)

                    # 7. Flow (along) mode re-rolls pinned type preferring a fresh tag.
                    first = service.candidates.provider.generate(
                        {"preset_id": "typed", "mode": "fixed_seed", "seed": 42},
                        {"count": 1, "pinned_types": ["builtin:appearance:hair"]},
                    )[0]
                    first_hair = next(t.text for t in first.terms if t.text in {"long hair", "short hair", "ponytail"})
                    reference = dict(
                        candidate_id=first.id,
                        positive=first.positive,
                        negative=first.negative,
                        terms=[
                            dict(source_id=t.source_id, id=t.id, text=t.text, categories=list(t.categories), channel=t.channel)
                            for t in first.terms
                        ],
                    )
                    second = service.candidates.provider.generate(
                        {"preset_id": "typed", "mode": "fixed_seed", "seed": 43},
                        {
                            "count": 1,
                            "prompt_mode": "along",
                            "pinned_types": ["builtin:appearance:hair"],
                            "previous_candidate": reference,
                        },
                    )[0]
                    second_hair = next(
                        (t.text for t in second.terms if t.text in {"long hair", "short hair", "ponytail"}),
                        None,
                    )
                    self.assertIsNotNone(second_hair)
                    self.assertNotEqual(second_hair, first_hair)

                    # 8. Roam settings persistence, validation, stay-mode lock, delete pruning, and roam/start clear.
                    bad = await client.put("/api/settings/roam", json={"pinned_types": ["builtin:nonexistent"]})
                    self.assertEqual(bad.status, 400)

                    ok = await client.put(
                        "/api/settings/roam",
                        json={"prefetch_count": 0, "preset_id": "typed", "pinned_types": ["builtin:appearance:hair", custom["id"]]},
                    )
                    self.assertEqual(ok.status, 200, await ok.text())
                    roam = await ok.json()
                    self.assertEqual(roam["pinned_types"], ["builtin:appearance:hair", custom["id"]])

                    # Stay mode blocks pinned_types mutation.
                    await client.put("/api/settings/roam", json={"prompt_mode": "stay"})
                    blocked = await client.put("/api/settings/roam", json={"pinned_types": []})
                    self.assertEqual(blocked.status, 400)
                    await client.put("/api/settings/roam", json={"prompt_mode": "random"})

                    # Deleting custom type automatically prunes it from persisted pinned_types.
                    deleted = await client.delete(f"/api/candidate/tag-types/{custom['id']}", json={})
                    self.assertEqual(deleted.status, 200, await deleted.text())
                    roam_after_delete = await (await client.get("/api/settings/roam")).json()
                    self.assertEqual(roam_after_delete["pinned_types"], ["builtin:appearance:hair"])

                    # Starting a new roam from a liked artifact clears pinned_types along with anchors.
                    service.storage.save_backend({**configuration(), "id": "local"})
                    job = service.storage.create_job({
                        "request_id": "roam-start-clear-types",
                        "backend_id": "local",
                        "positive": "blue sky, long hair",
                        "negative": "",
                        "seed": 1,
                    })
                    img = service.paths.images / "a.png"
                    img.write_bytes(b"img")
                    service.storage.complete(job["id"], [{
                        "node_id": "9",
                        "index": 0,
                        "local_path": img.relative_to(service.paths.root).as_posix(),
                        "content_type": "image/png",
                    }])
                    artifact = next(a for a in service.storage.artifacts() if a["job_id"] == job["id"])
                    service.storage.rate(artifact["id"], 1)
                    started = await client.post("/api/roam/start", json={"artifact_id": artifact["id"]})
                    self.assertEqual(started.status, 200, await started.text())
                    roam_after_start = await (await client.get("/api/settings/roam")).json()
                    self.assertEqual(roam_after_start["pinned_types"], [])

    def test_vocabulary_inputs_and_enrich_vocabularies_embed_taxonomy(self):
        import hashlib, json
        from corpus.portable import vocabulary_inputs
        from scripts.export_vocabularies import enrich_vocabularies

        inputs = vocabulary_inputs(Path("corpus/profiles/compact.json"))
        self.assertIn("taxonomy", inputs)
        self.assertEqual(inputs["taxonomy"]["source"], "Mexes/danbooru-tag-taxonomy")
        self.assertRegex(inputs["taxonomy_processor_sha256"], r"^[0-9a-f]{64}$")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / "src"
            src.mkdir()
            out = root / "out"
            catalog = root / "vocabularies.json"
            tax_csv = root / "tags.csv"
            tax_csv.write_text(
                "tag,danbooru_category,category,subcategory,slot,confidence,status,post_count,aliases\n"
                "long_hair,0,appearance,hair,appearance:hair,0.95,approved,800,\n"
                "sundress,0,clothing,outfit,clothing:outfit,0.95,approved,550,\n",
                encoding="utf-8",
            )
            tax_bytes = tax_csv.read_bytes()
            lock_path = root / "resources.json"
            lock_path.write_text(json.dumps({
                "dataset": {"source": "fixture/ds", "revision": "r1", "files": []},
                "taxonomy": {
                    "source": "fixture/tax",
                    "revision": "t1",
                    "files": [{"path": "tags.csv", "bytes": len(tax_bytes),
                               "sha256": hashlib.sha256(tax_bytes).hexdigest()}],
                },
            }), encoding="utf-8")
            for edition in ("filtered", "all-ratings"):
                db_path = src / f"pictide-vocabulary-{edition}.sqlite3"
                _build_typed_vocabulary(db_path)
                (src / f"pictide-vocabulary-{edition}.report.json").write_text(json.dumps({
                    "identity": {"dataset": {"source": "fixture/ds", "revision": "r1", "files": []},
                                 "options": {}, "processor_sha256": "0" * 64, "dependencies": {}},
                    "fingerprint": "a" * 64,
                    "statistics": {"tags": 7},
                    "edition": edition,
                    "file": {"path": db_path.name, "bytes": db_path.stat().st_size, "sha256": "b" * 64},
                }), encoding="utf-8")
            result = enrich_vocabularies(src, tax_csv, output_dir=out, lock_path=lock_path, write_catalog=catalog)
            manifest = result["manifest"]
            self.assertEqual(manifest["release_tag"], "corpus-editions-" + manifest["fingerprint"])
            self.assertEqual(json.loads(catalog.read_text(encoding="utf-8")), manifest)
            for edition in ("filtered", "all-ratings"):
                with sqlite3.connect(out / f"pictide-vocabulary-{edition}.sqlite3") as db:
                    types = [row[0] for row in db.execute("SELECT name FROM tag_types ORDER BY name")]
                    self.assertEqual(types, ["appearance:hair", "clothing:outfit"])


if __name__ == "__main__":
    unittest.main()
