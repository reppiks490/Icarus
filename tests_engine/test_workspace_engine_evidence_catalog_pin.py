"""Offline Git fixtures for checkout and blob pinning."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from icarus_engine.engine_evidence_catalog import (
    ENGINE_REPO,
    EVIDENCE,
    MAX_BYTES,
    EvidenceCatalogError,
    build_real_engine_evidence_catalog,
)
from icarus_engine.engine_evidence_workspace import workspace_engine_evidence_snapshot


CL_PATH = "automation_intelligence/cl_lab/federation_health.json"


class EngineEvidencePinTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "--quiet", "--object-format=sha1")
        no_authority = {
            "execution_authorized": False,
            "production_decision_authorized": False,
            "automatic_model_promotion": False,
        }
        documents = {
            "ingestion_manifest": {
                "schema_version": "icarus-data-ingestion-manifest-v1",
                "policy": {"required_for_every_ai_unit": True},
                "sources": [{"id": "local-test"}],
            },
            "provider_context": {
                "authority": "RESEARCH_CONTEXT_ONLY",
                "providers": {},
                **no_authority,
            },
            "sentinel_health": {"counts": {"OK": 1}},
            "sec_edgar": {
                "schema": "icarus.sec_edgar/2",
                "status": "ok",
                "fact_rows": 1,
                "filing_rows": 1,
                "facts_sha256": "a" * 64,
                "filing_sha256": "b" * 64,
                "tickers": {"TEST": {}},
            },
            "native_research": {
                "execution_authorized": False,
                "lanes": {"local-test": {}},
            },
            "interrepo": {
                "execution_authorized": False,
                "canonical_acceptance": {
                    "authority": "RESEARCH",
                    "producer_repository": ENGINE_REPO,
                    **no_authority,
                },
            },
        }
        for name, body in documents.items():
            path = self.root / EVIDENCE[name]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(json.dumps(body).encode() + b"\n")
        self.git("add", ".")
        self.commit()
        self.sentinel = EVIDENCE["sentinel_health"]

    def git(self, *args: str, data: bytes | None = None) -> bytes:
        return subprocess.run(
            [
                "git", "-C", str(self.root),
                "-c", "core.autocrlf=false",
                "-c", "gc.auto=0",
                "-c", f"core.hooksPath={self.root / 'disabled-hooks'}",
                "-c", "user.name=Offline catalog test",
                "-c", "user.email=catalog-test@example.invalid",
                *args,
            ],
            input=data, capture_output=True, check=True, timeout=10,
        ).stdout

    def commit(self):
        self.git("commit", "--quiet", "--no-gpg-sign", "-m", "Local fixture")
        self.head = self.git("rev-parse", "HEAD").decode("ascii").strip()

    def catalog(self):
        return build_real_engine_evidence_catalog(self.root, expected_commit=self.head)

    def test_pins_committed_bytes_across_staged_edit_and_working_tree_removal(self):
        raw = self.git("show", f"{self.head}:{self.sentinel}")
        path = self.root / self.sentinel
        path.write_bytes(b'{"counts":{"OK":999}}\n')
        self.git("add", "--", self.sentinel)

        catalog = self.catalog()
        self.assertEqual(catalog["sentinel_counts"], {"OK": 1})
        self.assertEqual(catalog["evidence_files"]["sentinel_health"], {
            "path": self.sentinel, "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
        path.unlink()
        self.assertEqual(self.catalog(), catalog)

    def test_working_tree_file_does_not_satisfy_missing_committed_path(self):
        self.git("rm", "--cached", "--", self.sentinel)
        self.commit()
        self.assertTrue((self.root / self.sentinel).is_file())
        with self.assertRaises(EvidenceCatalogError):
            self.catalog()

    def test_committed_symlink_cannot_be_read_as_regular_evidence(self):
        link = self.git("hash-object", "-w", "--stdin", data=b"other.json").decode("ascii").strip()
        self.git("update-index", "--cacheinfo", f"120000,{link},{self.sentinel}")
        self.commit()
        self.assertTrue((self.root / self.sentinel).is_file())
        with self.assertRaises(EvidenceCatalogError):
            self.catalog()

    def test_oversized_committed_blob_cannot_be_hidden_by_small_working_copy(self):
        path = self.root / self.sentinel
        small = path.read_bytes()
        path.write_bytes(small + b" " * MAX_BYTES)
        self.git("add", "--", self.sentinel)
        self.commit()
        path.write_bytes(small)
        with self.assertRaisesRegex(EvidenceCatalogError, "invalid evidence file size"):
            self.catalog()

    def test_replace_refs_do_not_change_committed_blob(self):
        original = self.git("rev-parse", f"{self.head}:{self.sentinel}").decode("ascii").strip()
        changed = b'{"counts":{"OK":999}}\n'
        replacement = self.git(
            "hash-object", "-w", "--stdin", data=changed,
        ).decode("ascii").strip()
        # Use the replacement ref when probing Git directly to confirm the fixture.
        with patch.dict(os.environ):
            os.environ.pop("GIT_NO_REPLACE_OBJECTS", None)
            self.git("replace", original, replacement)
            self.assertEqual(self.git("-c", "core.useReplaceRefs=true", "cat-file", "blob", original), changed)
            self.assertEqual(self.catalog()["sentinel_counts"], {"OK": 1})

    def test_missing_local_blob_does_not_fetch_from_promisor_or_read_working_tree(self):
        oid = self.git("rev-parse", f"{self.head}:{self.sentinel}").decode("ascii").strip()
        raw = (self.root / self.sentinel).read_bytes()
        promisor = self.root / ".git" / "promisor.git"
        with patch.dict(os.environ, {"GIT_ALLOW_PROTOCOL": "file", "GIT_NO_LAZY_FETCH": "0"}):
            self.git("clone", "--quiet", "--bare", "--no-hardlinks", str(self.root), str(promisor))
            self.git("remote", "add", "origin", str(promisor))
            self.git("config", "remote.origin.promisor", "true")
            blob = self.root / ".git" / "objects" / oid[:2] / oid[2:]
            blob.chmod(0o600)
            blob.unlink()
            with self.assertRaises(EvidenceCatalogError):
                self.catalog()
            with patch.dict(os.environ, {"GIT_ALLOW_PROTOCOL": ":", "GIT_NO_LAZY_FETCH": "1"}):
                with self.assertRaises(subprocess.CalledProcessError):
                    self.git("cat-file", "blob", oid)
            with patch.dict(os.environ, {"GIT_ALLOW_PROTOCOL": ":"}):
                with self.assertRaises(subprocess.CalledProcessError):
                    self.git("ls-remote", str(promisor))
            # The same object is recoverable by ordinary Git against the local fixture.
            self.assertEqual(self.git("cat-file", "blob", oid), raw)

    def test_exact_expected_head_is_still_required(self):
        with self.assertRaisesRegex(EvidenceCatalogError, "checkout mismatch"):
            build_real_engine_evidence_catalog(self.root, expected_commit="0" * 40)

    def commit_cl(self, raw):
        path = self.root / CL_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        self.git("add", "--", CL_PATH)
        self.commit()
        return path

    def test_recorded_cl_reaches_the_workspace_from_pinned_bytes(self):
        raw = b'{"lane":"CL","checked_at":"2026-01-10T00:00:00-06:00","verdict":"RED",' \
              b'"reasons":["watchdog cadence gap"],"execution_authorized":false}\n'
        path = self.commit_cl(raw)
        path.write_bytes(b'{}\n')
        with patch.dict(os.environ, {
            "ICARUS_ENGINE_EVIDENCE_ROOT": str(self.root),
            "ICARUS_ENGINE_EVIDENCE_COMMIT": self.head,
        }):
            report = workspace_engine_evidence_snapshot()

        self.assertEqual(report["status"], "AVAILABLE")
        self.assertEqual(report["sentinel_counts"], {"OK": 1})
        self.assertEqual(report["recorded_cl_delivery"], {
            "status": "RECORDED",
            "lane": "CL",
            "producer_commit": self.head,
            "path": CL_PATH,
            "execution_authorized": False,
            "checked_at_utc": "2026-01-10T06:00:00+00:00",
            "verdict": "RED",
            "reasons": ["watchdog cadence gap"],
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
        })

    def test_missing_cl_keeps_mandatory_evidence_available(self):
        catalog = self.catalog()
        self.assertEqual(catalog["sentinel_counts"], {"OK": 1})
        self.assertEqual(catalog["recorded_cl_delivery"]["status"], "UNAVAILABLE")
        self.assertEqual(catalog["recorded_cl_delivery"]["reason"], "REPORT_NOT_COMMITTED")

    def test_invalid_optional_cl_does_not_change_sentinel(self):
        base = {
            "lane": "CL", "checked_at": "2026-01-10T06:00:00Z",
            "verdict": "RED", "reasons": ["watchdog cadence gap"],
            "execution_authorized": False,
        }
        for update in (
            {"lane": "ALL"}, {"execution_authorized": True},
            {"production_decision_authorized": True}, {"verdict": "LIVE"},
            {"verdict": "GREEN"}, {"reasons": []},
            {"checked_at": "2026-01-10T06:00:00"},
            {"checked_at": "9999-12-30T00:00:00Z"},
        ):
            with self.subTest(update=update):
                self.commit_cl(json.dumps({**base, **update}).encode())
                catalog = self.catalog()
                self.assertEqual(catalog["sentinel_counts"], {"OK": 1})
                self.assertEqual(catalog["recorded_cl_delivery"]["status"], "INVALID")
                self.assertNotIn("verdict", catalog["recorded_cl_delivery"])
