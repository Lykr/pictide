"""Backend tests for page access password protection and session enforcement."""
import tempfile
import unittest
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from backend.host import create_app, main as host_main
from backend.store.access_lock import AccessLockStore, MAX_FAILED_ATTEMPTS
from tests.backend.application.test_app import FakeBackend


class AccessLockTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.directory.name) / "data"
        self.backend = FakeBackend()
        self.app = create_app(self.data_dir, lambda config, session: self.backend)
        self.server = TestServer(self.app)
        self.client = TestClient(self.server)
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.directory.cleanup()

    async def _new_anonymous_client(self):
        other = TestClient(self.server)
        other._server = self.server
        return other

    async def test_full_lifecycle_session_cookie_and_enforcement(self):
        # Default: disabled and authenticated.
        res = await self.client.get("/api/auth/status")
        self.assertEqual(res.status, 200)
        self.assertEqual(await res.json(), {"enabled": False, "authenticated": True})
        self.assertEqual((await self.client.get("/api/bootstrap")).status, 200)

        # Enable password protection.
        res = await self.client.put("/api/auth/password", json={"new_password": "secret-pass-1"})
        self.assertEqual(res.status, 200)
        self.assertEqual(await res.json(), {"enabled": True, "authenticated": True})
        cookie_header = res.headers.get("Set-Cookie", "")
        self.assertIn("pictide_session=", cookie_header)
        self.assertIn("HttpOnly", cookie_header)
        self.assertIn("SameSite=Lax", cookie_header)
        # Session-only cookie: no Max-Age or Expires.
        self.assertNotIn("Max-Age=", cookie_header)
        self.assertNotIn("Expires=", cookie_header)

        # Credential file is stored outside SQLite and never stores plaintext.
        lock_file = self.data_dir / "credentials" / "access_lock.json"
        self.assertTrue(lock_file.is_file())
        self.assertNotIn("secret-pass-1", lock_file.read_text(encoding="utf-8"))

        # Caller remains authenticated on protected routes.
        self.assertEqual((await self.client.get("/api/bootstrap")).status, 200)

        # Separate unauthenticated client is blocked on all protected APIs, including SSE and settings writes.
        anon = await self._new_anonymous_client()
        try:
            st = await anon.get("/api/auth/status")
            self.assertEqual(st.status, 200)
            self.assertEqual(await st.json(), {"enabled": True, "authenticated": False})

            # Theme/language read stays open for lock screen styling.
            gen = await anon.get("/api/settings/general")
            self.assertEqual(gen.status, 200)

            for method, path, body in [
                ("GET", "/api/bootstrap", None),
                ("GET", "/api/events", None),
                ("GET", "/api/artifacts", None),
                ("GET", "/api/jobs", None),
                ("PUT", "/api/settings/general", {"theme": "dark"}),
                ("PUT", "/api/auth/password", {"new_password": "hijack"}),
                ("DELETE", "/api/auth/password", {"current_password": "secret-pass-1"}),
            ]:
                resp = await anon.request(method, path, json=body)
                self.assertEqual(resp.status, 401, f"Expected 401 for {method} {path}")
                payload = await resp.json()
                self.assertTrue(payload.get("locked"))

            # Wrong password fails cleanly.
            bad = await anon.post("/api/auth/unlock", json={"password": "wrong"})
            self.assertEqual(bad.status, 400)

            # Correct password unlocks session.
            ok = await anon.post("/api/auth/unlock", json={"password": "secret-pass-1"})
            self.assertEqual(ok.status, 200)
            self.assertEqual(await ok.json(), {"enabled": True, "authenticated": True})
            self.assertEqual((await anon.get("/api/bootstrap")).status, 200)

            # Changing password on client 1 revokes client 2's session immediately.
            changed = await self.client.put(
                "/api/auth/password",
                json={"current_password": "secret-pass-1", "new_password": "secret-pass-2"},
            )
            self.assertEqual(changed.status, 200)
            self.assertEqual((await self.client.get("/api/bootstrap")).status, 200)
            self.assertEqual((await anon.get("/api/bootstrap")).status, 401)

            # Re-unlock client 2 with new password, then lock all sessions from client 1.
            self.assertEqual((await anon.post("/api/auth/unlock", json={"password": "secret-pass-2"})).status, 200)
            self.assertEqual((await anon.get("/api/bootstrap")).status, 200)

            locked_all = await self.client.post("/api/auth/lock", json={"all_sessions": True})
            self.assertEqual(locked_all.status, 200)
            self.assertEqual(await locked_all.json(), {"enabled": True, "authenticated": False})
            self.assertEqual((await self.client.get("/api/bootstrap")).status, 401)
            self.assertEqual((await anon.get("/api/bootstrap")).status, 401)

            # Re-unlock client 1, then disable with wrong password (fails) and right password (succeeds).
            self.assertEqual((await self.client.post("/api/auth/unlock", json={"password": "secret-pass-2"})).status, 200)
            wrong_disable = await self.client.delete("/api/auth/password", json={"current_password": "nope"})
            self.assertEqual(wrong_disable.status, 400)
            disabled = await self.client.delete("/api/auth/password", json={"current_password": "secret-pass-2"})
            self.assertEqual(disabled.status, 200)
            self.assertEqual(await disabled.json(), {"enabled": False, "authenticated": True})
            self.assertFalse(lock_file.exists())
            self.assertEqual((await anon.get("/api/bootstrap")).status, 200)
        finally:
            await anon.session.close()

    async def test_rate_limit_and_cli_reset(self):
        res = await self.client.put("/api/auth/password", json={"new_password": "valid-password"})
        self.assertEqual(res.status, 200)
        await self.client.post("/api/auth/lock", json={})

        for attempt in range(MAX_FAILED_ATTEMPTS - 1):
            r = await self.client.post("/api/auth/unlock", json={"password": f"wrong-{attempt}"})
            self.assertEqual(r.status, 400)

        blocked = await self.client.post("/api/auth/unlock", json={"password": "wrong-final"})
        self.assertEqual(blocked.status, 429)
        data = await blocked.json()
        self.assertGreaterEqual(data.get("retry_after", 0), 1)
        self.assertIn("Retry-After", blocked.headers)

        # CLI --reset-password clears the lock cleanly.
        host_main(["--data-dir", str(self.data_dir), "--reset-password"])
        self.assertFalse(AccessLockStore(self.data_dir).enabled)
        self.assertEqual((await self.client.get("/api/bootstrap")).status, 200)


if __name__ == "__main__":
    unittest.main()
