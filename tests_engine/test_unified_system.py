"""Tests for the research composition seam and its owner HTTP entry point."""

from datetime import datetime, timezone
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from icarus_engine.brain import SUBSYSTEMS, record_brain_event, _journal_path
from icarus_engine.runtime import Journal, Portfolio
from icarus_engine.server import serve
from icarus_engine import unified_system as system


ROOT = Path(__file__).resolve().parents[1]
FIRST = "2026-09-20T14:30:00Z"
SECOND = "2026-09-20T14:31:00Z"
FINAL = "2026-09-20T14:32:00Z"
NOW = datetime(2026, 9, 20, 14, 35, tzinfo=timezone.utc)
ROUTE = "/api/unified-system"


class UnifiedSystemTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)

    def record(self, source, lineage, stance, received=SECOND, observed=FIRST, question="source-window"):
        with patch("icarus_engine.brain._utc_now", return_value=received):
            return record_brain_event(self.folder, {
                "kind": "subsystem", "subject": source, "summary": "Synthetic test report",
                "evidence": [key * 64 for key in lineage],
                "details": {"unified_claim": {"schema": system.CLAIM_SCHEMA, "question": question,
                            "context": "frozen-window-v1", "horizon_seconds": 60, "stance": stance,
                            "confidence": 0.8, "observed_at": observed}},
            })

    def test_full_registry_shared_replay_and_historical_boundary(self):
        current = system.snapshot(self.folder, ROOT, now=NOW)
        rows = {row["id"]: row for row in current["members"]}
        self.assertTrue({row["id"] for row in SUBSYSTEMS} <= rows.keys())
        self.assertEqual(current["coverage"]["with_contributions"], 0)
        self.assertEqual(current["replay"]["receipt"]["counts"]["opportunities"], 48)
        self.assertEqual(current["replay"]["receipt"]["horizon_operational"]["upper"], "-13/48")
        expected = current["replay"]["receipt"]["receipt_id"]
        for key in ("causal-router", "csv-evidence-lab", "daedalus", "aion", "horizon"):
            self.assertIn(expected, {receipt["reference"] for receipt in rows[key]["receipts"]})
        self.assertEqual(rows["aegis"]["realization"], "REGISTRY_ONLY")
        before = system.snapshot(self.folder, ROOT, as_of=FIRST, now=NOW)
        self.assertEqual(before["replay"], {"status": "CURRENT_ONLY", "receipt": None})
        self.assertTrue(all(not row["receipts"] for row in before["members"]))
        self.assertFalse(_journal_path(self.folder).exists())

    def test_transitive_overlap_conflict_and_source_revision(self):
        self.record("aion", "a", .8, received=FIRST, observed=FIRST)
        self.record("nexus", "ab", .7)
        self.record("daedalus", "b", -.5)
        self.record("aion", "c", .4, received=FINAL)
        historical = system.snapshot(self.folder, ROOT, as_of=SECOND, now=NOW)["findings"][0]
        self.assertEqual(historical["status"], "DISPUTED")
        self.assertIsNone(historical["consensus_stance"])
        self.assertEqual(historical["family_count"], 1)
        self.assertEqual(historical["source_count"], 3)
        latest = system.snapshot(self.folder, ROOT, as_of=FINAL, now=NOW)["findings"][0]
        self.assertEqual(latest["family_count"], 2)
        self.assertEqual([claim["stance"] for claim in latest["contributors"] if claim["source"] == "aion"], [.4])
        self.assertTrue(latest["directional_conflict"])
        early = system.snapshot(self.folder, ROOT, as_of=FIRST, now=NOW)["findings"][0]
        self.assertEqual(early["status"], "COMPOSED")
        self.assertAlmostEqual(early["consensus_stance"], .8)

    def test_incompatible_or_future_claims_cannot_fuse(self):
        self.record("aion", "a", .5)
        self.record("nexus", "b", -.5, question="other-question")
        self.record("daedalus", "c", 1, observed=FINAL)
        result = system.snapshot(self.folder, ROOT, as_of=SECOND, now=NOW)
        self.assertEqual(result["journal"]["status"], "PARTIAL")
        self.assertEqual(result["journal"]["rejected"], 1)
        self.assertEqual(len(result["findings"]), 2)
        self.assertTrue(all(item["consensus_stance"] is None for item in result["findings"]))
        with self.assertRaises(ValueError):
            system.snapshot(self.folder, ROOT, as_of="2026-09-21T00:00:00Z", now=NOW)

    def test_torn_or_bounded_journal_withholds_aggregate(self):
        self.record("nexus", "a", .5)
        path = _journal_path(self.folder)
        with path.open("ab") as handle:
            handle.write(b'{"incomplete":')
        partial = system.snapshot(self.folder, ROOT, as_of=FINAL, now=NOW)
        self.assertEqual(partial["findings"][0]["status"], "PARTIAL_JOURNAL")
        with patch.object(system, "JOURNAL_BYTES", 32):
            clipped = system.snapshot(self.folder, ROOT, as_of=FINAL, now=NOW)
        self.assertTrue(clipped["journal"]["window_limited"])
        self.assertEqual(clipped["findings"], [])

    def test_modified_replay_is_unavailable(self):
        path = self.folder / "receipt.json"
        path.write_bytes(system.REPLAY_FILE.read_bytes() + b" ")
        with patch.object(system, "REPLAY_FILE", path):
            self.assertEqual(system._load_replay(), {"status": "UNAVAILABLE", "receipt": None})

    def test_owner_http_surface_and_assets(self):
        portfolio = Portfolio(Journal(":memory:"), str(self.folder))
        server = serve(portfolio, 0, token="unified-test-owner", start=False)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def request(path, token="unified-test-owner", body=None):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            headers = {"Authorization": "Bearer " + token} if token else {}
            if body is not None:
                headers["Content-Type"] = "application/json"
            try:
                connection.request("POST" if body is not None else "GET", path, body, headers)
                response = connection.getresponse()
                return response.status, dict(response.getheaders()), response.read()
            finally:
                connection.close()

        try:
            self.assertEqual(request(ROUTE, token=None)[0], 401)
            code, _, body = request("/admin/access/add", body='{"label":"Unified test viewer"}')
            self.assertEqual(code, 201)
            viewer = json.loads(body)["user"]["token"]
            self.assertEqual(request(ROUTE, token=viewer)[0], 403)
            self.assertEqual(request(ROUTE, body="{}")[0], 405)
            self.assertEqual(request(ROUTE + "?as_of=")[0], 400)
            self.assertEqual(request(ROUTE + "?as_of=x&as_of=y")[0], 400)
            self.assertEqual(request(ROUTE + "?unexpected=1")[0], 400)
            code, headers, body = request(ROUTE)
            self.assertEqual(code, 200)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertIs(json.loads(body)["execution_authorized"], False)
            for path, mime in (("/unified-system", "html"), ("/unified-system.js", "javascript"),
                               ("/unified-system.css", "css")):
                code, headers, body = request(path, token=None)
                self.assertEqual(code, 200)
                self.assertIn(mime, headers["Content-Type"])
                self.assertTrue(body)
            for path in ("/", "/dashboards/cc4", "/blackbox"):
                self.assertIn(b'href="/unified-system"', request(path)[2])
        finally:
            server.shutdown()
            thread.join(5)
            server.server_close()
            portfolio.journal.con.close()
