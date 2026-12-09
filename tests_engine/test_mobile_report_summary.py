import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from icarus_mobile_gateway.cli import build_parser
from icarus_mobile_gateway.report_summary import FOCUS, REPORT_LIMIT, read_summary
from icarus_mobile_gateway.server import SnapshotCache, make_server


class FixedUpstream:
    def snapshot(self):
        return {"cursor": "engine-1", "status": {"assets": []}}


class MobileReportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "report.json"
        self.data = {
            "observed_through": "2025-01-03T00:00:00Z",
            "artifact": {"artifact_id": 123, "repository": "reppiks490/divine-providence",
                         "federation_verified": True},
            "repositories": {"reppiks490/" + name: {"coverage": "observed"} for name in FOCUS},
            "federation": {"verdict": "RED", "checkedAt": "2025-01-02T00:00:00Z",
                           "reasons": ["private test detail"]},
            "hub": {"sample": "private test detail"}, "extra": "private test detail",
        }
        self.write()

    def write(self):
        replacement = self.path.with_suffix(".tmp")
        replacement.write_text(json.dumps(self.data), encoding="utf-8")
        replacement.replace(self.path)

    def test_allowlist_and_stale_clocks(self):
        self.data["repositories"]["reppiks490/Icarus"]["coverage"] = "unknown"
        self.write()
        self.assertEqual(read_summary(self.path), {
            "version": 1, "available": True, "artifact_id": 123,
            "observed_at": "2025-01-03T00:00:00+00:00", "repositories_observed": 5,
            "repositories_expected": 6, "older_than_24h": True,
            "federation": {"verdict": "RED", "checked_at": "2025-01-02T00:00:00+00:00",
                           "older_than_24h": True},
        })
        self.data["artifact"]["federation_verified"] = False
        self.write()
        self.assertIsNone(read_summary(self.path)["federation"])

    def test_unavailable_inputs_reveal_no_paths_or_free_text(self):
        unavailable = {"version": 1, "available": False}
        for content in (b"{", b"X" * (REPORT_LIMIT + 1), b"[]"):
            self.path.write_bytes(content)
            self.assertEqual(read_summary(self.path), unavailable)
        self.path.unlink()
        self.assertEqual(read_summary(self.path), unavailable)
        self.data["observed_through"] = "2999-01-01T00:00:00Z"
        self.write()
        self.assertEqual(read_summary(self.path), unavailable)

    def test_report_changes_wake_waiter_and_unconfigured_cache_preserves_cursor(self):
        plain = SnapshotCache(FixedUpstream())
        plain.start()
        try:
            self.assertEqual(plain.wait_after("starting", 2), FixedUpstream().snapshot())
        finally:
            plain.close()
        cache = SnapshotCache(FixedUpstream(), interval=0.5, operator_report=self.path)
        cache.start()
        try:
            initial = cache.wait_after("starting", 2)
            self.data["federation"]["verdict"] = "GREEN"
            self.write()
            changed = cache.wait_after(initial["cursor"], 3)
            self.assertEqual(changed["operator_report"]["federation"]["verdict"], "GREEN")
            self.assertNotEqual(changed["cursor"], initial["cursor"])
            self.assertIsNone(cache.wait_after(changed["cursor"], 0.6))
        finally:
            cache.close()

    def test_existing_paired_snapshot_serves_summary_and_existing_revoke_still_applies(self):
        parsed = build_parser().parse_args(["serve", "--operator-report", str(self.path)])
        secret = "local-synthetic-fixture"
        server = make_server("127.0.0.1", 0, data_dir=self.root, pairing_secret=secret,
                             upstream=FixedUpstream(), operator_report=parsed.operator_report)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def call(path, body=None, token=None):
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = "Bearer " + token
            req = Request(f"http://127.0.0.1:{server.server_port}" + path,
                          data=json.dumps(body).encode() if body is not None else None, headers=headers)
            with urlopen(req, timeout=3) as response:
                return json.load(response)
        try:
            server.gateway_context.cache.wait_after("starting", 2)
            with self.assertRaises(HTTPError) as err:
                call("/v1/snapshot")
            self.assertEqual(err.exception.code, 401)
            paired = call("/v1/observe/pair", {"device_name": "fixture", "pairing_secret": secret})
            token = paired["session_token"]
            body = call("/v1/snapshot", token=token)
            self.assertEqual(body["operator_report"]["artifact_id"], 123)
            self.assertNotIn("private test detail", json.dumps(body))
            call("/v1/revoke", {}, token)
            with self.assertRaises(HTTPError) as err:
                call("/v1/snapshot", token=token)
            self.assertEqual(err.exception.code, 401)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
