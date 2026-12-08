import io
import json
import subprocess
import unittest
import zipfile
from unittest.mock import patch

from tools import federation_acceptance_review as review


def archive(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as bundle:
        for name, raw in files.items():
            bundle.writestr(name, raw)
    return stream.getvalue()


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        self.run = {"id": 3, "run_attempt": 2, "head_repository": {"full_name": review.REPO},
                    "head_branch": "main", "path": review.GATE, "event": "schedule", "status": "completed",
                    "conclusion": "failure", "head_sha": self.head}
        self.jobs = {"total_count": 1, "jobs": [{"name": review.JOB, "conclusion": "success"}]}
        self.receipt = {"icarus_commit": self.head}
        self.acceptance = {"execution_authorized": False, "peer_packet_id": "packet-a"}
        self.candidate = (json.dumps(self.acceptance, sort_keys=True, indent=2) + "\n").encode()
        self.raw = {}
        self.artifacts = []
        self.record(7, "live-engine-federation-receipt-2", {review.RECEIPT: json.dumps(self.receipt)})
        self.record(8, "federation-acceptance-candidate-2", {
            review.ACCEPTANCE: self.candidate,
            "SHA256SUMS": f"{review.sha256(self.candidate)}  {review.ACCEPTANCE}\n"})
        # The existing receipt validator has its own suite. Isolate artifact provenance here.
        self.validator = self.enter_patch(patch.object(review, "build_acceptance", return_value=self.acceptance))

    def enter_patch(self, patcher):
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def record(self, number, name, contents):
        raw = archive(contents)
        self.raw[f"artifacts/{number}/zip"] = raw
        self.artifacts.append({"name": name, "id": number, "expired": False, "size_in_bytes": len(raw),
                               "workflow_run": {"id": 3, "head_sha": self.head},
                               "digest": "sha256:" + review.sha256(raw)})

    def fetch(self, path):
        if path in self.raw:
            return self.raw[path]
        return json.dumps({"runs/3/attempts/2": self.run, "runs/3/attempts/2/jobs?per_page=100": self.jobs,
                           "runs/3/artifacts?per_page=100": {"total_count": len(self.artifacts),
                                                            "artifacts": self.artifacts}}[path]).encode()

    def bundle(self):
        return review.review_bundle(3, 2, fetch=self.fetch)

    def test_completed_bilateral_from_red_aggregate(self):
        result = self.bundle()
        self.assertEqual(result[review.ACCEPTANCE], self.candidate)
        source = json.loads(result[review.SOURCE])
        self.assertEqual((source["run_id"], source["attempt"], source["validator_commit"]), (3, 2, self.head))
        self.assertEqual(source["acceptance_sha256"], review.sha256(self.candidate))
        self.validator.assert_called_once_with(self.receipt)

    def test_only_the_recorded_main_attempt_is_eligible(self):
        for changed in ({"run_attempt": 1}, {"head_branch": "topic"}, {"event": "pull_request"},
                        {"head_repository": {"full_name": "another/Icarus"}}, {"path": "other.yml"}):
            with self.subTest(changed=changed), patch.dict(self.run, changed), self.assertRaises(ValueError):
                self.bundle()

    def test_non_ancestor_and_failed_bilateral(self):
        with patch.object(review.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaisesRegex(ValueError, "ancestor"):
                self.bundle()
        self.jobs["jobs"][0]["conclusion"] = "cancelled"
        with self.assertRaisesRegex(ValueError, "bilateral"):
            self.bundle()

    def test_artifact_failures(self):
        row = self.artifacts[0]
        for changed in ({"expired": True}, {"digest": "sha256:bad"}, {"size_in_bytes": 3},
                        {"workflow_run": {"id": 4, "head_sha": self.head}}):
            with self.subTest(changed=changed), patch.dict(row, changed), self.assertRaises(ValueError):
                self.bundle()
        self.artifacts.append(row)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.bundle()

    def test_mismatched_candidate_cannot_be_reproduced(self):
        self.validator.return_value = dict(self.acceptance, peer_packet_id="packet-b")
        with self.assertRaisesRegex(ValueError, "differs"):
            self.bundle()
