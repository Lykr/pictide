"""Focused regression tests for backend security, concurrency, storage, and runtime fixes."""
import asyncio
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from aiohttp.test_utils import TestClient, TestServer

from backend.candidate.errors import CandidateError
from backend.candidate.service import CandidateService, validate_document
from backend.desktop.terminal import read_key
from backend.domain import BackendError, ValidationError
from backend.events import EventHub
from backend.generation.cloud import CloudBackend, _safe_image_url
from backend.host import APPLICATION, NETWORK, create_app
from backend.paths import DataPaths
from backend.recommendation import policy
from backend.recommendation.contracts import FeedbackUpdate, ScoreCandidate, ScoreTerm
from backend.recommendation.service import RecommendationService
from backend.setup.comfy_discovery import endpoint as comfy_endpoint
from backend.store.candidate import SQLiteCandidateStore
from backend.store.candidate_libraries import CandidateLibraries
from backend.store.recommendation import SQLiteRecommendationStore, _decode as decode_candidate
from backend.store.sqlite import Repository
from backend.store.user_data import export_user_data, import_user_data
from backend.store.workflow_library import WorkflowLibrary
from backend.task.service import JobService
from backend.updates.apply import alive as pid_alive
from backend.updates.contracts import Installation, Release
from backend.updates.installation import extract_package


class _FakeEncoder:
    version = "minilm:test-v1"
    dimension = 384
    error = None

    def available(self):
        return True

    def encode(self, texts):
        return [[1.0 if i == 0 else 0.0 for i in range(self.dimension)] for _ in texts]


class _UnknownComfyBackend:
    async def inspect(self, prompt_id):
        return {"state": "unknown", "outputs": []}

    async def cancel(self, prompt_id):
        return False

    async def start_events(self, on_event):
        return False

    async def stop_events(self):
        pass


class BackendAuditRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_api_key_not_leaked_across_base_url_origin_change(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(directory)
            client = TestClient(TestServer(app))
            await client.start_server()
            try:
                application = app[APPLICATION]
                application.storage.save_backend({
                    "id": "cloud1", "name": "Cloud", "kind": "openai",
                    "base_url": "https://api.openai.com/v1", "api_key": "sk-secret-123",
                    "model": "gpt-image-1", "prompt_type": "natural_language",
                })
                same = await application.connection_draft("cloud1", {
                    "kind": "openai", "base_url": "https://api.openai.com/v1/extra", "model": "gpt-image-1",
                })
                self.assertEqual(same["api_key"], "sk-secret-123")
                changed = await application.connection_draft("cloud1", {
                    "kind": "openai", "base_url": "http://127.0.0.1:9999/v1", "model": "gpt-image-1",
                })
                self.assertEqual(changed.get("api_key", ""), "")

                application.prompting.store.save_connection({
                    "id": "llm1", "name": "LLM", "kind": "openai",
                    "base_url": "https://api.openai.com/v1", "api_key": "sk-llm-secret", "model": "gpt-4o-mini",
                })
                await application.save_llm("llm1", {
                    "name": "LLM", "kind": "openai",
                    "base_url": "https://evil.example/v1", "model": "gpt-4o-mini",
                })
                self.assertEqual(application.prompting.store.settings("llm1")["api_key"], "")
            finally:
                await client.close()

    async def test_updates_routes_enforce_localhost_host_header(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(directory, allow_lan=True)
            client = TestClient(TestServer(app))
            await client.start_server()
            try:
                app[NETWORK].wildcard = True
                headers = {"Host": f"192.168.50.10:{client.port}"}
                status = await client.get("/api/updates", headers=headers)
                self.assertEqual(status.status, 200)
                body = await status.json()
                self.assertFalse(body["can_download"])
                self.assertEqual(body["reason"], "local_access_required")
                download = await client.post("/api/updates/download", json={}, headers=headers)
                self.assertEqual(download.status, 403)
            finally:
                await client.close()

    async def test_cancelled_comfy_job_becoming_unknown_releases_dispatch_slot(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = DataPaths(directory).ensure()
            repo = Repository(paths.database)
            repo.save_backend({"id": "local", "name": "Local", "kind": "comfyui",
                               "base_url": "http://127.0.0.1:8188", "workflow": {"1": {"inputs": {"text": ""}}},
                               "bindings": {"positive": {"node_id": "1", "input": "text"}}})
            job = repo.create_jobs({"backend_id": "local", "request_id": "req-1", "positive": "cat", "negative": "", "seed": 1}, 1)[0]
            self.assertTrue(repo.claim_job(job["id"]))
            repo.attach_prompt(job["id"], "prompt-1")
            repo.update_job(job["id"], "cancelled", error="cancelled")
            service = JobService(repo, None, lambda cfg, session: _UnknownComfyBackend(), paths=paths)
            advanced = await service._tick_window()
            self.assertTrue(advanced)
            after = repo.job(job["id"])
            self.assertEqual(after["status"], "cancelled")
            self.assertEqual(repo.dispatch_jobs(), [])

    def test_cloud_ssrf_and_mime_validation(self):
        self.assertEqual(
            _safe_image_url(" https://cdn.example.com/img.png ", "https://api.openai.com/v1"),
            "https://cdn.example.com/img.png",
        )
        for bad in ("http://127.0.0.1:8188/view", "http://localhost:8189/api/artifacts/1/image",
                    "https://169.254.169.254/latest", "http://cdn.example.com/img.png"):
            with self.assertRaises(BackendError):
                _safe_image_url(bad, "https://api.openai.com/v1")
        # Local test/dev servers allow same-origin image downloads only.
        self.assertEqual(
            _safe_image_url("http://127.0.0.1:9999/img.png", "http://127.0.0.1:9999/v1"),
            "http://127.0.0.1:9999/img.png",
        )
        with self.assertRaises(BackendError):
            _safe_image_url("http://127.0.0.1:8189/img.png", "http://127.0.0.1:9999/v1")
        backend = CloudBackend({"id": "g", "name": "G", "kind": "gemini",
                                "base_url": "https://generativelanguage.googleapis.com/v1beta",
                                "model": "imagen"}, None)
        with self.assertRaises(BackendError):
            backend._output(url="https://cdn.example.com/a.png", mime=["image/png"], index=0)

    def test_candidate_normalization_blocks_underscore_and_edge_commas(self):
        with self.assertRaises(CandidateError):
            validate_document({"base_positive": ["_"]})
        with self.assertRaises(CandidateError):
            validate_document({"base_positive": [","]})
        doc = validate_document({"base_positive": ["_blue_sky_,"]})
        self.assertEqual(doc["base_positive"], ["blue sky"])
        with tempfile.TemporaryDirectory() as directory:
            paths = DataPaths(directory).ensure()
            libs = CandidateLibraries(paths)
            svc = CandidateService(SQLiteCandidateStore(paths.candidate_database, libs.selected_path()), libs)
            with self.assertRaises(CandidateError):
                svc.normalize_roam_anchors("default", ["_"], [])
            with self.assertRaises(CandidateError):
                svc.save_preset({"name": None, "document": {}})

    def test_rebuild_from_events_preserves_existing_evidence_and_superseded_feedback_no_spin(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = DataPaths(directory).ensure()
            repo = Repository(paths.database)
            store = SQLiteRecommendationStore(repo)
            rec = RecommendationService(store, _FakeEncoder())
            version = rec.status().feature_version
            c1 = ScoreCandidate("c1", "garden", "", (ScoreTerm("garden", "positive"),))
            c2 = ScoreCandidate("c2", "sky", "", (ScoreTerm("sky", "positive"),))
            with repo.connection() as db:
                db.execute("INSERT INTO recommendation_events(user_id,artifact_id,value,candidate) VALUES ('local','a1',1,?)",
                           (json.dumps({"candidate_id": "c1", "positive": "garden", "negative": "", "terms": [{"text": "garden", "channel": "positive"}]}, separators=(",", ":")),))
                r1 = db.execute("SELECT last_insert_rowid()").fetchone()[0]
            self.assertEqual(rec.apply_feedback(FeedbackUpdate("local", "a1", r1, 1, c1, version)).status, "applied")
            with repo.connection() as db:
                db.execute("INSERT INTO recommendation_events(user_id,artifact_id,value,candidate) VALUES ('local','a2',1,?)",
                           (json.dumps({"candidate_id": "c2", "positive": "sky", "negative": "", "terms": [{"text": "sky", "channel": "positive"}]}, separators=(",", ":")),))
                r2 = db.execute("SELECT last_insert_rowid()").fetchone()[0]
            rebuilt = rec.rebuild_from_events("local")
            self.assertEqual(rebuilt.status, "rebuilt")
            self.assertEqual(len(store.load_evidence("local", version)), 2)
            # Superseded revision returns unchanged immediately instead of spinning to pending.
            with repo.connection() as db:
                db.execute("INSERT INTO recommendation_events(user_id,artifact_id,value,candidate) VALUES ('local','a2',-1,?)",
                           (json.dumps({"candidate_id": "c2", "positive": "sky", "negative": "", "terms": [{"text": "sky", "channel": "positive"}]}, separators=(",", ":")),))
            self.assertEqual(rec.apply_feedback(FeedbackUpdate("local", "a2", r2, 1, c2, version)).status, "unchanged")

    def test_user_data_filters_pre_reset_events_and_rejects_bad_candidate_json(self):
        with self.assertRaises(ValueError):
            decode_candidate("null")
        with tempfile.TemporaryDirectory() as directory:
            paths = DataPaths(directory).ensure()
            repo = Repository(paths.database)
            store = SQLiteRecommendationStore(repo)
            with repo.connection() as db:
                db.execute("INSERT INTO recommendation_events(user_id,artifact_id,value,candidate) VALUES ('local','a1',1,?)",
                           (json.dumps({"candidate_id": "c1", "positive": "garden", "negative": "", "terms": [{"text": "garden", "channel": "positive"}]}),))
            store.reset_user("local", "req-reset", 0)
            archive, _ = export_user_data(paths, repo, "1.3.0", "v1", policy.POLICY_VERSION, include_liked=False, include_preferences=True)
            try:
                with zipfile.ZipFile(archive) as bundle:
                    data = json.loads(bundle.read("data.json"))
                self.assertEqual(data["recommendation"]["events"], [])
            finally:
                archive.unlink(missing_ok=True)

    def test_workflow_library_recovers_from_stale_lock_file(self):
        with tempfile.TemporaryDirectory() as directory:
            wf_dir = Path(directory) / "workflows"
            wf_dir.mkdir()
            (wf_dir / ".write.lock").write_bytes(b"stale")
            lib = WorkflowLibrary(wf_dir, lambda doc: doc)
            saved = lib.save_as({"name": "Recovered", "workflow": {"1": {"inputs": {"text": ""}}},
                                 "bindings": {"positive": {"node_id": "1", "input": "text"}}, "output_nodes": []})
            self.assertEqual(saved["name"], "Recovered")
            self.assertFalse((wf_dir / ".write.lock").exists())

    async def test_event_hub_coalesces_distinct_topics(self):
        hub = EventHub()
        stream = hub.stream()
        await anext(stream)
        hub.publish("prompting")
        hub.publish("roam_settings")
        event = await anext(stream)
        self.assertEqual(event["topic"], "roam_settings")
        self.assertEqual(event["topics"], ["prompting", "roam_settings"])
        hub.close()

    def test_updates_symlinked_destination_and_chained_symlink_blocked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real_dest = root / "real"
            real_dest.mkdir()
            link_dest = root / "link"
            link_dest.symlink_to(real_dest)
            archive = root / "pkg.zip"
            meta = json.dumps({"schema": 1, "version": "1.4.0", "platform": "linux", "arch": "amd64"}).encode()
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("Pictide/start.sh", b"#!/bin/sh\n")
                zf.writestr("Pictide/README.txt", b"readme")
                zf.writestr("Pictide/LICENSE", b"license")
                zf.writestr("Pictide/NOTICE", b"notice")
                zf.writestr("Pictide/licenses/mit.txt", b"mit")
                zf.writestr("Pictide/data/runtime/pictide/_internal/resources/installation.json", meta)
                zf.writestr("Pictide/data/runtime/pictide/Pictide", b"bin")
                zf.writestr("Pictide/data/runtime/pictide/target.txt", b"ok")
                info = zipfile.ZipInfo("Pictide/data/runtime/pictide/sub/link.txt")
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                zf.writestr(info, "../target.txt")
            install = Installation(str(root), "linux", "amd64", "1.3.0")
            release = Release("1.4.0", "", True, "", {"name": "pkg.zip", "unpacked_bytes": 100000})
            extract_package(archive, link_dest / "out", release, install)
            self.assertTrue((link_dest / "out/Pictide/data/runtime/pictide/sub/link.txt").is_symlink())

            # Chained symlink traversal is rejected.
            bad = root / "bad.zip"
            with zipfile.ZipFile(bad, "w") as zf:
                i1 = zipfile.ZipInfo("Pictide/a/b")
                i1.external_attr = (stat.S_IFLNK | 0o777) << 16
                zf.writestr(i1, "..")
                zf.writestr("Pictide/a/b/evil.txt", b"x")
            with self.assertRaisesRegex(ValueError, "symlink traversal"):
                extract_package(bad, link_dest / "out2", release, install)

    def test_misc_guards_alive_port_zero_and_terminal_eof(self):
        self.assertFalse(pid_alive(True))
        with patch("backend.updates.apply.os.kill", side_effect=PermissionError):
            self.assertFalse(pid_alive(12345))
        with self.assertRaises(ValidationError):
            comfy_endpoint({"kind": "comfyui", "base_url": "http://127.0.0.1:0"})
        r_fd, w_fd = os.pipe()
        try:
            os.write(w_fd, b"\x1b")
            os.close(w_fd)
            w_fd = None
            with os.fdopen(r_fd, "rb", closefd=False) as fake_stdin:
                fake_stdin.encoding = "utf-8"
                with patch("backend.desktop.terminal.sys.stdin", fake_stdin):
                    self.assertEqual(read_key(block=True), "escape")
        finally:
            os.close(r_fd)
            if w_fd is not None:
                os.close(w_fd)


if __name__ == "__main__":
    unittest.main()
