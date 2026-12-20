"""Autoplay interval HTTP smokes with isolated SQLite and no generation backend."""
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from backend.host import APPLICATION, create_app


class RoamPlaybackSettingsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        static = self.root / "static"
        static.mkdir()
        static_patch = patch("backend.host.STATIC", static)
        static_patch.start()
        self.addCleanup(static_patch.stop)
        await self.open_app()

    async def open_app(self):
        self.host = create_app(self.root)
        self.app = self.host[APPLICATION]
        self.client = TestClient(TestServer(self.host))
        await self.client.start_server()
        await self.app.tasks.stop()

    async def asyncTearDown(self):
        await self.client.close()
        self.directory.cleanup()

    async def put(self, payload):
        response = await self.client.put("/api/settings/roam", json=payload)
        data = await response.json()
        self.assertEqual(response.status, 200, data)
        return data

    async def test_scroll_settings_preserve_generation_and_survive_restart(self):
        initial = await self.put({"prefetch_count": 0})
        self.assertEqual((initial["playback_style"], initial["scroll_speed"]), ("single", "normal"))
        previous = self.app.roam.get()
        self.app.storage.pause_roam(previous["epoch"], "Paused smoke")
        saved = await self.put({"playback_style": "scroll", "scroll_speed": "fast"})
        self.assertEqual(self.app.roam.get(), previous | {"playback_style": "scroll", "scroll_speed": "fast"})
        self.assertTrue(saved["paused"])
        self.assertEqual(self.app.storage.jobs(), [])
        before = self.app.roam.get()
        revision = self.app.events.revision
        for payload in ({"playback_style": "other"}, {"scroll_speed": "other"},
                        {"playback_style": None}, {"scroll_speed": False},
                        {"prefetch_count": 0, "playback_style": "scroll", "scroll_speed": []}):
            response = await self.client.put('/api/settings/roam', json=payload)
            self.assertEqual(response.status, 400, payload)
            self.assertEqual(self.app.roam.get(), before)
        self.assertEqual(self.app.events.revision, revision)
        await self.client.close()
        await self.open_app()
        saved = await (await self.client.get('/api/settings/roam')).json()
        self.assertEqual((saved["playback_style"], saved["scroll_speed"]), ("scroll", "fast"))
        self.assertEqual(self.app.storage.jobs(), [])

    async def test_default_event_and_restart_persistence(self):
        response = await self.client.get("/api/settings/roam")
        self.assertEqual(response.status, 200)
        defaults = await response.json()
        self.assertEqual({key: defaults[key] for key in
                          ("prefetch_count", "max_history_images", "playback_interval_seconds", "candidate_count")},
                         {"prefetch_count": 2, "max_history_images": 20,
                          "playback_interval_seconds": 8, "candidate_count": 10})
        preset_response = await self.client.get("/api/candidate/presets/default")
        self.assertEqual(preset_response.status, 200)
        preset = (await preset_response.json())["document"]
        self.assertEqual((preset["min_tags"], preset["max_tags"]), (10, 30))
        stream = self.app.events.stream()
        self.assertEqual((await anext(stream))["topic"], "ready")
        saved = await self.put({"playback_interval_seconds": 12})
        self.assertEqual(saved["playback_interval_seconds"], 12)
        self.assertEqual((await asyncio.wait_for(anext(stream), 1))["topic"], "roam_settings")
        await stream.aclose()
        await self.client.close()
        await self.open_app()
        response = await self.client.get("/api/settings/roam")
        self.assertEqual((await response.json())["playback_interval_seconds"], 12)
        self.assertEqual(self.app.storage.jobs(), [])

    async def test_interval_preserves_settings_epoch_pause_and_invalid_is_atomic(self):
        previous = self.app.roam.save(4, "selected-backend", "selected-preset", 25)
        self.app.storage.pause_roam(previous["epoch"], "Paused smoke")
        saved = await self.put({"playback_interval_seconds": 1})
        self.assertTrue(saved["paused"])
        self.assertEqual(saved["error"], "Paused smoke")
        self.assertEqual(self.app.roam.get(), dict(previous, playback_interval_seconds=1))
        saved = await self.put({"playback_interval_seconds": 600})
        self.assertEqual(saved["playback_interval_seconds"], 600)
        self.assertTrue(saved["paused"])
        before = self.app.roam.get()
        revision = self.app.events.revision
        for value in (0, 601, 1.5, True, None, "5"):
            for payload in ({"playback_interval_seconds": value},
                            {"prefetch_count": 0, "playback_interval_seconds": value}):
                response = await self.client.put("/api/settings/roam", json=payload)
                self.assertEqual(response.status, 400, payload)
                self.assertIn("error", await response.json())
                self.assertEqual(self.app.roam.get(), before)
        self.assertEqual(self.app.events.revision, revision)
        # Existing full settings requests keep the saved interval.
        saved = await self.put({"prefetch_count": 0, "max_history_images": 30})
        self.assertEqual(saved["playback_interval_seconds"], 600)
        self.assertEqual(saved["max_history_images"], 30)
        self.assertEqual(saved["backend_id"], "selected-backend")
        self.assertEqual(saved["preset_id"], "selected-preset")
        self.assertNotEqual(self.app.roam.get()["epoch"], before["epoch"])
        saved = await self.put({"prefetch_count": 0, "playback_interval_seconds": 8})
        self.assertEqual(saved["playback_interval_seconds"], 8)
        self.assertEqual(self.app.storage.jobs(), [])

    async def test_candidate_count_persists_and_preserves_pause(self):
        response = await self.client.get("/api/settings/roam")
        self.assertEqual((await response.json())["candidate_count"], 10)
        previous = self.app.roam.save(0, "selected-backend", "selected-preset", 25)
        self.app.storage.pause_roam(previous["epoch"], "Paused smoke")
        saved = await self.put({"candidate_count": 7})
        self.assertEqual(saved["candidate_count"], 7)
        self.assertTrue(saved["paused"])
        self.assertEqual(self.app.roam.get()["epoch"], previous["epoch"])
        saved = await self.put({"prefetch_count": 0, "max_history_images": 25,
                               "candidate_count": 12})
        self.assertTrue(saved["paused"])
        self.assertEqual(self.app.roam.get()["epoch"], previous["epoch"])
        for value in (0, 21, 1.5, True, None, "4"):
            response = await self.client.put("/api/settings/roam", json={"candidate_count": value})
            self.assertEqual(response.status, 400)
        self.assertEqual(self.app.roam.get()["candidate_count"], 12)
        await self.client.close()
        await self.open_app()
        response = await self.client.get("/api/settings/roam")
        self.assertEqual((await response.json())["candidate_count"], 12)
        self.assertEqual(self.app.storage.jobs(), [])

    async def test_recommendation_strength_persists_without_invalidating_prefetch(self):
        initial = await self.client.get("/api/settings/roam")
        document = await initial.json()
        self.assertEqual((document["recommendation_strength"], document["strong_candidate_multiplier"]), ("standard", 2))
        previous = self.app.roam.save(0, "selected-backend", "selected-preset", 25)
        self.app.storage.pause_roam(previous["epoch"], "Paused smoke")
        saved = await self.put({"recommendation_strength": "strong", "strong_candidate_multiplier": 3})
        self.assertTrue(saved["paused"])
        saved = await self.put({"prefetch_count": 0, "max_history_images": 25, "recommendation_strength": "standard"})
        self.assertTrue(saved["paused"])
        self.assertEqual(self.app.roam.get()["epoch"], previous["epoch"])
        for payload in ({"recommendation_strength": "invalid"}, {"recommendation_strength": None},
                        *({"strong_candidate_multiplier": value} for value in (0, 6, 1.5, True, None, "2"))):
            response = await self.client.put("/api/settings/roam", json=payload)
            self.assertEqual(response.status, 400)
        await self.client.close()
        await self.open_app()
        response = await self.client.get("/api/settings/roam")
        saved = await response.json()
        self.assertEqual((saved["recommendation_strength"], saved["strong_candidate_multiplier"]), ("standard", 3))
        self.assertEqual(self.app.storage.jobs(), [])

    async def test_relaxation_settings_persist_validate_and_rotate_epoch_only_on_change(self):
        initial = await (await self.client.get("/api/settings/roam")).json()
        self.assertEqual(
            (initial["relax_enabled"], initial["relax_min_anchors"], initial["relax_pool_target"], initial["max_tags_limit"]),
            (True, 4, 60, 45),
        )
        base = await self.put({"prefetch_count": 0, "backend_id": "selected-backend", "preset_id": "selected-preset", "max_history_images": 25})
        epoch_before = self.app.roam.get()["epoch"]
        # Saving unchanged values preserves the epoch.
        unchanged = await self.put({"relax_enabled": True, "relax_min_anchors": 4, "relax_pool_target": 60, "max_tags_limit": 45})
        self.assertEqual(self.app.roam.get()["epoch"], epoch_before)
        self.assertEqual((unchanged["relax_enabled"], unchanged["relax_min_anchors"], unchanged["relax_pool_target"], unchanged["max_tags_limit"]), (True, 4, 60, 45))

        # Changing any relaxation option rotates epoch and invalidates prefetch.
        changed = await self.put({"relax_enabled": False, "relax_min_anchors": 6, "relax_pool_target": 120, "max_tags_limit": 35})
        self.assertNotEqual(self.app.roam.get()["epoch"], epoch_before)
        self.assertEqual((changed["relax_enabled"], changed["relax_min_anchors"], changed["relax_pool_target"], changed["max_tags_limit"]), (False, 6, 120, 35))

        # Full save preserves relaxation fields when omitted.
        epoch_before_full = self.app.roam.get()["epoch"]
        full = await self.put({"prefetch_count": 0, "max_history_images": 25})
        self.assertEqual(self.app.roam.get()["epoch"], epoch_before_full)
        self.assertEqual((full["relax_enabled"], full["relax_min_anchors"], full["relax_pool_target"], full["max_tags_limit"]), (False, 6, 120, 35))

        # Validation rejects invalid types and out-of-range values.
        for payload in (
            {"relax_enabled": "yes"},
            {"relax_enabled": 1},
            {"relax_enabled": None},
            *({"relax_min_anchors": value} for value in (1, 51, 2.5, True, None, "4")),
            *({"relax_pool_target": value} for value in (9, 501, 60.5, False, None, "60")),
            *({"max_tags_limit": value} for value in (-1, 1001, 45.5, True, None, "45")),
        ):
            response = await self.client.put("/api/settings/roam", json=payload)
            self.assertEqual(response.status, 400, payload)

        # Persists across restart.
        await self.client.close()
        await self.open_app()
        reloaded = await (await self.client.get("/api/settings/roam")).json()
        self.assertEqual((reloaded["relax_enabled"], reloaded["relax_min_anchors"], reloaded["relax_pool_target"], reloaded["max_tags_limit"]), (False, 6, 120, 35))
        self.assertEqual(self.app.storage.jobs(), [])

    def test_roam_relaxation_migration_adds_max_tags_limit_default(self):
        import sqlite3
        from backend.paths import DataPaths
        from backend.store.roam_settings import RoamSettings
        with tempfile.TemporaryDirectory() as directory:
            paths = DataPaths(Path(directory))
            paths.database.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(paths.database) as db:
                db.execute(
                    "CREATE TABLE roam_relaxation_settings ("
                    "id INTEGER PRIMARY KEY CHECK(id=1), "
                    "relax_enabled INTEGER NOT NULL, "
                    "relax_min_anchors INTEGER NOT NULL, "
                    "relax_pool_target INTEGER NOT NULL)"
                )
                db.execute("INSERT INTO roam_relaxation_settings VALUES(1, 0, 6, 100)")
            migrated = RoamSettings(paths).get()
            self.assertEqual(
                (migrated["relax_enabled"], migrated["relax_min_anchors"], migrated["relax_pool_target"], migrated["max_tags_limit"]),
                (False, 6, 100, 45),
            )
