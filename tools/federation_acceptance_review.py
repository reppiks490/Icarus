"""Reproduce a proposed research acceptance from an immutable GitHub Actions attempt."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import zipfile
from pathlib import Path

from icarus_engine.federation_acceptance import build_acceptance

REPO = "reppiks490/Icarus"
GATE = ".github/workflows/live-engine-federation-gate.yml"
JOB = "Validate live bilateral Adaptive Brain federation"
RECEIPT = "live-engine-federation-receipt.json"
ACCEPTANCE = "icarus_engine_acceptance.json"
SOURCE = "icarus_engine_acceptance_source.json"
NATIVE_RECEIPT = "icarus_engine_acceptance_receipt.json"
MAX_MEMBER = 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def api(path):
    # Archive redirect errors can include short-lived signed URLs on stderr.
    result = subprocess.run(["gh", "api", f"repos/{REPO}/actions/{path}"], capture_output=True, timeout=120)
    if result.returncode:
        raise RuntimeError(f"GitHub Actions read failed for {path} (exit {result.returncode})")
    return result.stdout


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def artifact_files(artifacts, name, names, run, fetch):
    matches = [row for row in artifacts if row["name"] == name]
    require(len(matches) == 1, f"missing or ambiguous artifact: {name}")
    artifact = matches[0]
    origin = artifact["workflow_run"]
    require(artifact["expired"] is False and origin["id"] == run["id"] and
            origin["head_sha"] == run["head_sha"], f"expired or unrelated artifact: {name}")
    require(0 < artifact["size_in_bytes"] <= 2 * MAX_MEMBER, "invalid archive size")
    raw = fetch(f"artifacts/{artifact['id']}/zip")
    require(len(raw) == artifact["size_in_bytes"] and artifact["digest"] == "sha256:" + sha256(raw),
            f"archive digest or size mismatch: {name}")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        require(sorted(archive.namelist()) == sorted(names), f"unexpected archive contents: {name}")
        require(all(entry.file_size <= MAX_MEMBER for entry in archive.infolist()), "artifact member too large")
        return {member: archive.read(member) for member in names}


def review_bundle(run_id, attempt, *, fetch=api, base="HEAD"):
    require(all(type(n) is int and n > 0 for n in (run_id, attempt)), "invalid run ID or attempt")
    endpoint = f"runs/{run_id}/attempts/{attempt}"
    run = json.loads(fetch(endpoint))
    require(run["id"] == run_id and run["run_attempt"] == attempt and
            run["head_repository"]["full_name"] == REPO and run["head_branch"] == "main" and
            run["path"] == GATE and run["event"] in {"push", "schedule", "workflow_dispatch"} and
            run["status"] == "completed", "expected a completed main federation gate attempt")
    head = run["head_sha"]
    require(isinstance(head, str) and re.fullmatch("[0-9a-f]{40}", head), "invalid validator revision")
    ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", head, base], check=False)
    require(ancestor.returncode == 0, "validator revision is not an ancestor of the review base")
    jobs = json.loads(fetch(f"{endpoint}/jobs?per_page=100"))
    require(len(jobs["jobs"]) == jobs["total_count"], "incomplete job listing")
    bilateral = [j for j in jobs["jobs"] if j["name"] == JOB]
    require(len(bilateral) == 1 and bilateral[0]["conclusion"] == "success", "bilateral validation did not pass")
    listing = json.loads(fetch(f"runs/{run_id}/artifacts?per_page=100"))
    require(len(listing["artifacts"]) == listing["total_count"], "incomplete artifact listing")
    artifacts = listing["artifacts"]
    receipt_raw = artifact_files(artifacts, f"live-engine-federation-receipt-{attempt}", [RECEIPT], run, fetch)[RECEIPT]
    candidate = artifact_files(artifacts, f"federation-acceptance-candidate-{attempt}",
                               [ACCEPTANCE, "SHA256SUMS"], run, fetch)
    raw = candidate[ACCEPTANCE]
    require(candidate["SHA256SUMS"] == f"{sha256(raw)}  {ACCEPTANCE}\n".encode(), "candidate checksum mismatch")
    receipt = json.loads(receipt_raw)
    require(receipt["icarus_commit"] == head, "receipt belongs to another validator revision")
    expected = json.dumps(build_acceptance(receipt), sort_keys=True, indent=2, allow_nan=False) + "\n"
    require(raw == expected.encode(), "uploaded candidate differs from the validated receipt")
    source = {"run_id": run_id, "attempt": attempt, "validator_commit": head,
              "receipt_sha256": sha256(receipt_raw), "acceptance_sha256": sha256(raw)}
    return {ACCEPTANCE: raw, NATIVE_RECEIPT: receipt_raw, SOURCE: (json.dumps(source, sort_keys=True, indent=2) + "\n").encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path, metavar="NEW_DIRECTORY")
    mode.add_argument("--verify", type=Path, metavar="PROPOSED_DIRECTORY")
    parser.add_argument("--run-id", type=int)
    parser.add_argument("--attempt", type=int)
    args = parser.parse_args()
    run_id, attempt = args.run_id, args.attempt
    if args.verify:
        if run_id is not None or attempt is not None:
            parser.error("verification reads the run and attempt from the proposed source")
        source = json.loads((args.verify / SOURCE).read_bytes())
        run_id, attempt = source["run_id"], source["attempt"]
    files = review_bundle(run_id, attempt)
    if args.prepare:
        args.prepare.mkdir(parents=True, exist_ok=False)
        for name, raw in files.items():
            (args.prepare / name).write_bytes(raw)
    else:
        for name, raw in files.items():
            require((args.verify / name).read_bytes() == raw, f"proposed {name} differs from the review bundle")
    print(f"Verified research acceptance for {REPO} run {run_id}, attempt {attempt}")


if __name__ == "__main__":
    main()
