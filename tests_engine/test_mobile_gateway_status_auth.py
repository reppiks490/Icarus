"""Regression tests for read-only mobile status against an authenticated engine."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from icarus_mobile_gateway.proxy import UpstreamClient, UpstreamError


class MobileStatusAuthTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        calls = self.calls

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                auth = self.headers.get("Authorization")
                calls.append((self.path, auth))
                if self.path == "/status/public" and auth != "Bearer synthetic-local-admin":
                    self.send_error(401)
                    return
                data = {"assets": [{"symbol": "NQ"}], "permissions": {"can_write": True}} if self.path == "/status/public" else {"ok": True}
                body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.server.server_port}"
        self.client = UpstreamClient(self.origin, admin_token="synthetic-local-admin")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def test_direct_status_authenticates_locally_and_is_read_only(self):
        result = self.client.mobile_get("/v1/status", {})
        self.assertEqual(result["assets"][0]["symbol"], "NQ")
        self.assertIs(result["permissions"]["can_write"], False)
        self.assertEqual(self.calls, [("/status/public", "Bearer synthetic-local-admin")])

    def test_snapshot_authenticates_status_only(self):
        result = self.client.snapshot()
        self.assertIs(result["status"]["permissions"]["can_write"], False)
        self.assertIn("cursor", result)
        self.assertEqual(self.calls, [
            ("/status/public", "Bearer synthetic-local-admin"),
            ("/api/system/audit", None),
            ("/api/briefing", None),
        ])

    def test_missing_local_credential_fails_closed_before_upstream(self):
        with self.assertRaises(UpstreamError) as ctx:
            UpstreamClient(self.origin).mobile_get("/v1/status", {})
        self.assertEqual(ctx.exception.status, 503)
        self.assertEqual(self.calls, [])

    def test_health_stays_credential_free(self):
        self.assertTrue(self.client.health()["ok"])
        self.assertEqual(self.calls, [("/healthz", None)])

    def test_unknown_and_mutation_routes_stay_blocked(self):
        with self.assertRaises(UpstreamError):
            self.client.mobile_get("/admin/flatten", {})
        with self.assertRaises(UpstreamError):
            self.client.mobile_post("/v1/status", {})
        self.assertEqual(self.calls, [])
