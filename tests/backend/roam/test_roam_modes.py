"""Two integration smokes for roam modes and prefetch invalidation; no GPU."""
import itertools
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from aiohttp.test_utils import TestClient, TestServer
from backend.host import APPLICATION, create_app
from backend.store.candidate import SQLiteCandidateStore
from tests.backend.application.test_app import FakeBackend, configuration

class RoamModesSmoke(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        static = self.root / "static"
        static.mkdir()
        self.static_patch = patch("backend.host.STATIC", static)
        self.static_patch.start()
        self.addCleanup(self.static_patch.stop)
        store = SQLiteCandidateStore(self.root / "libraries" / "neutral.sqlite3")
        with store.connect() as db:
            names = ["illustration", "garden", "sunlight", "night", "blue_sky"]
            db.executemany("INSERT INTO tags VALUES(?,?,?)", [(i+1, name, 100) for i, name in enumerate(names)])
            db.executemany("INSERT INTO correlations VALUES(?,?,?,?)", [(a,b,1,100) for a,b in itertools.combinations(range(1,6),2)])
            db.execute("INSERT INTO dataset VALUES(1,'neutral','smoke-v1',100,'ready',1)")
        await self.open_app()
        self.app.storage.save_backend(dict(configuration(), id="local"))
        self.app.candidates.save_preset(dict(id="neutral", name="Neutral", document=dict(
            base_positive=["illustration"], base_negative=["blurry"], min_tags=3, max_tags=3,
            pmi_threshold=0, min_cooccurrence=10, change_budget=2)))

    async def open_app(self):
        self.host = create_app(self.root, lambda config, session: FakeBackend())
        self.app = self.host[APPLICATION]
        self.client = TestClient(TestServer(self.host))
        await self.client.start_server()
        await self.app.tasks.stop()

    async def asyncTearDown(self):
        await self.client.close()

    async def put(self, payload):
        response = await self.client.put("/api/settings/roam", json=payload)
        data = await response.json()
        self.assertEqual(response.status, 200, data)
        return data

    async def ensure(self, anchor_id=None):
        response = await self.client.post("/api/roam/ensure", json={"anchor_id":anchor_id})
        data = await response.json()
        self.assertEqual(response.status, 200, data)
        return data

    async def rate(self, image, value):
        response = await self.client.put(f"/api/artifacts/{image['id']}/feedback", json={"value":value})
        self.assertEqual(response.status, 200, await response.text())

    def finish(self, job):
        self.app.storage.complete(job["id"], [{"node_id":"9","index":0,"filename":"neutral.png"}])
        return next(a for a in self.app.storage.artifacts(source="roam") if a["job_id"] == job["id"])

    async def test_switch_clears_old_prefetch_and_stay_retains_actual_prompt(self):
        await self.put(dict(prefetch_count=5, backend_id="local", preset_id="neutral"))
        first = (await self.ensure())["job"]
        current = self.finish(first)
        self.app.storage.roam_view(dict(artifact_id=current["id"], viewed_at=1))
        cached = self.finish((await self.ensure())["job"])
        await self.rate(cached, 1)
        queued = (await self.ensure())["job"]
        running = (await self.ensure())["job"]
        self.assertTrue(self.app.storage.claim_job(running["id"]))
        self.app.storage.attach_prompt(running["id"], "accepted-old-task")
        self.app.storage.update_job(running["id"], "running")
        events = self.app.events.stream()
        await anext(events)
        saved = await self.put({"prompt_mode":"along"})
        self.assertEqual((await anext(events))["topic"],"roam_settings")
        await events.aclose()
        self.assertEqual(saved["prompt_mode"], "along")
        self.assertEqual([a["id"] for a in self.app.storage.artifacts(source="roam")], [current["id"]])
        self.assertEqual(self.app.storage.job(queued["id"])["status"], "cancelled")
        self.app.storage.complete(running["id"], [{"node_id":"9","index":0,"filename":"late.png"}])
        self.assertEqual([a["id"] for a in self.app.storage.artifacts(source="roam")], [current["id"]])
        self.assertIn(cached["id"], [a["id"] for a in self.app.storage.artifacts(liked=True)])
        regen_resp = await self.client.post("/api/roam/regenerate", json={"artifact_id": current["id"]})
        self.assertEqual(regen_resp.status, 200, await regen_resp.text())
        regen1 = (await regen_resp.json())["job"]
        regen2_resp = await self.client.post("/api/roam/regenerate", json={"artifact_id": current["id"]})
        regen2 = (await regen2_resp.json())["job"]
        self.assertEqual((regen1["positive"],regen1["negative"]),(first["positive"],first["negative"]))
        self.assertEqual((regen2["positive"],regen2["negative"]),(first["positive"],first["negative"]))
        self.assertNotEqual(regen1["seed"], regen2["seed"])
        # Regenerate does not clear prefetch or rotate epoch; missing artifact returns 404.
        missing = await self.client.post("/api/roam/regenerate", json={"artifact_id": "missing-id"})
        self.assertEqual(missing.status, 404)
        for bad_mode in (None, "stay"):
            response = await self.client.put("/api/settings/roam", json={"prompt_mode": bad_mode})
            self.assertEqual(response.status, 400)
        self.assertEqual((await (await self.client.get("/api/settings/roam")).json())["prompt_mode"],"along")

    async def test_manual_liked_origin_supplies_flow_tags_and_anchor_reuses_source_prompts(self):
        await self.app.tasks.stop()
        job = self.app.storage.create_job({'request_id': 'manual-origin', 'backend_id': 'local',
            'positive': 'A garden under sunlight.', 'negative': '', 'seed': 7,
            'prompt_snapshot': {'positive': 'illustration, garden, sunlight', 'negative': 'blurry'}})
        image_path = self.app.paths.images / 'origin.png'
        image_path.write_bytes(b'original')
        self.app.storage.complete(job['id'], [{'node_id': '9', 'index': 0,
            'local_path': image_path.relative_to(self.app.paths.root).as_posix()}])
        image = self.app.storage.artifacts()[0]
        self.app.storage.rate(image['id'], 1)
        await self.put({'prefetch_count': 0, 'backend_id': 'local', 'preset_id': 'neutral', 'prompt_mode': 'along'})
        response = await self.client.post('/api/roam/start', json={'artifact_id': image['id']})
        self.assertEqual(response.status, 200, await response.text())
        reference = self.app.storage.roam_prompt_reference(self.app.roam.get()['epoch'], image['id'])
        self.assertEqual(reference['positive'], 'illustration, garden, sunlight')
        prepared = self.app.candidates._prepare_generation({'preset_id': 'neutral'}, previous_candidate=reference)
        self.assertEqual({tag['name'] for tag in prepared.previous}, {'garden', 'sunlight'})
        response = await self.client.post('/api/roam/ensure', json={'anchor_id': image['id'], 'demand': True})
        result = await response.json()
        self.assertEqual(response.status, 200, result)
        current = result['job']
        self.assertLessEqual(len(set(reference['positive'].split(', ')) ^ set(current['positive'].split(', '))), 2)
        regen = await self.client.post('/api/roam/regenerate', json={'artifact_id': image['id']})
        self.assertEqual(regen.status, 200, await regen.text())
        regen_job = (await regen.json())['job']
        self.assertEqual((regen_job['positive'], regen_job['negative']), ('A garden under sunlight.', ''))

    async def test_along_follows_selected_parent_instead_of_other_pool_candidates(self):
        from backend.recommendation.contracts import CandidateScore, RecommendationStatus, ScoreResult
        class LastScorer:
            def status(self): return RecommendationStatus(True,"smoke","smoke-features","smoke-policy")
            def score(self,request):
                return ScoreResult(tuple(CandidateScore(c.candidate_id,float(i)) for i,c in enumerate(request.candidates)),"smoke-features","smoke-policy",0)
        self.app.recommendation = LastScorer()
        self.app.recommendation_store = None
        await self.put(dict(prefetch_count=5,backend_id="local",preset_id="neutral"))
        initial = (await self.ensure())["job"]
        image = self.finish(initial)
        self.app.storage.roam_view(dict(artifact_id=image["id"],viewed_at=1))
        initial_snapshot = self.app.storage.roam_snapshot(initial["id"])
        calls = []
        original = self.app.candidates.provider.generate
        def record(context,constraints):
            pool = original(context,constraints)
            calls.append((constraints,pool))
            return pool
        self.app.candidates.provider.generate = record
        await self.put({"prompt_mode":"along"})
        first = (await self.ensure())["job"]
        second = (await self.ensure())["job"]
        first_snapshot = self.app.storage.roam_snapshot(first["id"])
        self.assertEqual(calls[0][0]["previous_candidate"]["candidate_id"],initial_snapshot["candidate_id"])
        self.assertEqual(first_snapshot["candidate_id"], calls[0][1][-1].id)
        self.assertEqual(calls[1][0]["previous_candidate"]["candidate_id"],first_snapshot["candidate_id"])
        for previous,current in [(initial,first),(first,second)]:
            self.assertLessEqual(len(set(previous["positive"].split(", ")) ^ set(current["positive"].split(", "))),2)
        reference = self.app.storage.roam_prompt_reference(self.app.roam.get()["epoch"],image["id"])
        self.assertEqual(reference["candidate_id"],self.app.storage.roam_snapshot(second["id"])["candidate_id"])

    async def test_regenerate_inserts_in_place_and_reuses_prefetched_images(self):
        await self.put(dict(prefetch_count=2, backend_id="local", preset_id="neutral", max_history_images=1))
        job_older = (await self.ensure())["job"]
        older = self.finish(job_older)
        job_a = (await self.ensure())["job"]
        image_a = self.finish(job_a)
        self.app.storage.roam_view(dict(artifact_id=image_a["id"], viewed_at=1))
        job_b = (await self.ensure(image_a["id"]))["job"]
        image_b = self.finish(job_b)
        job_c = (await self.ensure(image_a["id"]))["job"]
        image_c = self.finish(job_c)
        self.assertEqual(
            [a["id"] for a in self.app.storage.artifacts(source="roam")],
            [image_c["id"], image_b["id"], image_a["id"], older["id"]],
        )
        # Regenerate A once -> D sits right after A, ahead of older, behind B and C.
        regen1_resp = await self.client.post("/api/roam/regenerate", json={"artifact_id": image_a["id"]})
        self.assertEqual(regen1_resp.status, 200, await regen1_resp.text())
        job_d = (await regen1_resp.json())["job"]
        image_d = self.finish(job_d)
        self.assertEqual(
            [a["id"] for a in self.app.storage.artifacts(source="roam")],
            [image_c["id"], image_b["id"], image_d["id"], image_a["id"], older["id"]],
        )
        # True creation timestamp stays newer than C; liking D puts it first in Liked.
        self.assertGreater(image_d["created_at"], image_c["created_at"])
        await self.rate(image_d, 1)
        self.assertEqual(self.app.storage.artifacts(liked=True)[0]["id"], image_d["id"])
        # Ensure at D sees B and C as ready (2 == prefetch_count) and enqueues nothing.
        ensure_d = await self.client.post("/api/roam/ensure", json={"anchor_id": image_d["id"]})
        ensure_d_data = await ensure_d.json()
        self.assertEqual(ensure_d.status, 200, ensure_d_data)
        self.assertEqual(ensure_d_data["ready"], 2)
        self.assertNotIn("job", ensure_d_data)
        # Flow prompt reference stays at the epoch frontier (C), not regenerated D.
        ref = self.app.storage.roam_prompt_reference(self.app.roam.get()["epoch"], image_d["id"])
        self.assertEqual(ref["job_id"], job_c["id"])
        # Regenerating D again places D2 between D and B.
        regen2_resp = await self.client.post("/api/roam/regenerate", json={"artifact_id": image_d["id"]})
        self.assertEqual(regen2_resp.status, 200, await regen2_resp.text())
        job_d2 = (await regen2_resp.json())["job"]
        image_d2 = self.finish(job_d2)
        self.assertEqual(
            [a["id"] for a in self.app.storage.artifacts(source="roam")],
            [image_c["id"], image_b["id"], image_d2["id"], image_d["id"], image_a["id"], older["id"]],
        )
        # History trim with roam_view at D keeps D, A (1 older), D2, B, C and trims only `older`.
        self.app.storage.roam_view(dict(artifact_id=image_d["id"], viewed_at=2))
        self.assertEqual(self.app.storage.trim_roam_artifacts(1), 1)
        self.assertEqual(
            [a["id"] for a in self.app.storage.artifacts(source="roam")],
            [image_c["id"], image_b["id"], image_d2["id"], image_d["id"], image_a["id"]],
        )
        # Changing prompt mode discards future images (D2, B, C) while keeping D and A.
        await self.put({"prompt_mode": "along"})
        self.assertEqual(
            [a["id"] for a in self.app.storage.artifacts(source="roam")],
            [image_d["id"], image_a["id"]],
        )
