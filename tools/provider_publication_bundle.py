"""Retain exact provider evidence for review through a normal protected-main PR.

This tool reads local derived files and writes a new allowlisted bundle. It makes
no provider or GitHub requests, publishes no Git objects, and needs no secrets.
The manifest records a candidate, never successful promotion to main.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import stat
import subprocess

REPOSITORY = "reppiks490/Icarus"
WORKFLOW = ".github/workflows/provider-exhaustive-collection.yml"
COLLECTION = "automation_intelligence/provider_collection_v1"
PROVIDERS = frozenset({"massive", "twelve", "fmp", "eodhd", "tiingo", "intrinio",
                       "quiver", "fred", "alpaca", "bybit", "tickstream"})
MAX_JSON = 4 * 1024 * 1024
MAX_CHECKPOINT = 64 * 1024 * 1024
SENSITIVE_FIELD = re.compile(
    r"api.?key|password|secret|authorization|private.?key|credentials$|"
    r"(?:^|[_-])(?:access[_-]?|refresh[_-]?)?token(?:$|[_-])|"
    r"raw_payload|response_body|request_headers", re.I)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def source_identity(provider, run_id, attempt, head_sha, repository):
    require(provider in PROVIDERS, "unsupported provider")
    require(type(run_id) is int and run_id > 0 and type(attempt) is int and attempt > 0,
            "invalid source run or attempt")
    require(isinstance(head_sha, str) and re.fullmatch(r"[0-9a-f]{40}", head_sha),
            "invalid source commit")
    require(repository == REPOSITORY, "unexpected source repository")
    return dict(repository=repository, workflow=WORKFLOW, run_id=run_id,
                run_attempt=attempt, head_sha=head_sha,
                collection_run_id=f"providers-{run_id}-{attempt}-{provider}")


def checkout_head(root):
    result = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                            capture_output=True, encoding="utf-8", text=True, timeout=15, check=False)
    require(result.returncode == 0, "cannot identify source checkout")
    return result.stdout.strip()


def read_owned(root, relative, limit=MAX_JSON):
    path = root
    require(not path.is_symlink(), "symlinked evidence root")
    for part in Path(relative).parts:
        require(part not in {"", ".", ".."}, "invalid evidence path")
        path = path / part
        require(not path.is_symlink(), "symlinked evidence input")
    try:
        info = path.stat()
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit,
                f"invalid evidence file size or type: {relative}")
        raw = path.read_bytes()
    except OSError as error:
        raise ValueError(f"missing or unreadable evidence: {relative}") from error
    require(len(raw) == info.st_size, f"evidence changed during read: {relative}")
    return raw


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def _nonfinite(_value):
    raise ValueError("nonfinite JSON")


def _derived_json(raw):
    try:
        value = json.loads(raw, object_pairs_hook=_pairs, parse_constant=_nonfinite)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise ValueError("invalid derived JSON") from error
    require(isinstance(value, dict), "expected derived JSON object")
    _check_fields(value)
    return value


def _check_fields(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "raw_payloads_public":
                require(child is False, "raw payloads cannot be public")
            else:
                require(not SENSITIVE_FIELD.search(key), "sensitive field in derived evidence")
            _check_fields(child)
    elif isinstance(value, list):
        for child in value:
            _check_fields(child)
    elif isinstance(value, float):
        require(math.isfinite(value), "nonfinite derived number")


def _validate_evidence(receipt, latest, event, source, provider, receipt_path):
    run = source["collection_run_id"]
    require(json_bytes(receipt) == json_bytes(latest), "latest does not match the current cycle receipt")
    require(receipt.get("run_id") == run and receipt.get("execution_authorized") is False,
            "receipt identity or execution boundary mismatch")
    require(receipt.get("databento_excluded") is True and
            receipt.get("chatgpt_tokens_used") == 0 and receipt.get("paid_model_calls") == 0,
            "receipt acquisition boundary mismatch")
    schema = receipt.get("schema_version")
    if schema == "icarus-provider-collection-cycle-v1":
        providers = receipt.get("providers")
        require(isinstance(providers, dict) and set(providers) == {provider},
                "receipt provider mismatch")
        require(isinstance(providers[provider], dict) and isinstance(providers[provider].get("status"), str),
                "missing provider status")
        require(receipt.get("raw_payloads_public") is False, "missing derived-only boundary")
        require(isinstance(receipt.get("completed_at_utc"), str) and receipt["completed_at_utc"],
                "cycle is incomplete")
        require(isinstance(receipt.get("catalog"), dict), "missing cycle coverage")
        status = providers[provider]["status"]
        suffix = "-provider-coverage"
        require(event.get("at_utc") == receipt["completed_at_utc"], "event completion time mismatch")
        expected_evidence = dict(classification="FACT", provider_status={provider: status}, catalog=receipt["catalog"])
    elif schema == "icarus-provider-owner-standby-v1":
        require(receipt.get("provider") == provider and receipt.get("status") == "STANDBY_PREFERRED_OWNER",
                "standby identity mismatch")
        require("checkpoint_status" not in receipt, "standby cannot attest a current checkpoint")
        status, suffix = receipt["status"], "-provider-standby"
        expected_evidence = dict(classification="FACT", preferred_repository=receipt.get("preferred_repository"),
                                 credential_present=receipt.get("credential_present"))
    else:
        raise ValueError("unsupported provider receipt schema")
    require(event.get("schema_version") == "icarus-mcp-event-v1" and
            event.get("event_id") == run + suffix and event.get("execution_authorized") is False,
            "MCP event identity or execution boundary mismatch")
    require(event.get("category") == "AUDIT" and event.get("source") == "MACRO_AUTOMATION" and
            event.get("paths") == [receipt_path] and json_bytes(event.get("evidence")) == json_bytes([expected_evidence]),
            "MCP event does not describe the exact provider cycle")
    return status


def _checkpoint(raw):
    # Encryption is attested by the producer's current receipt. This tool has no
    # decryption key; it rejects obvious plaintext and records the exact bytes.
    require(len(raw) >= 28 and not raw.startswith(b"SQLite format 3\x00"),
            "invalid encrypted checkpoint envelope")
    try:
        json.loads(raw)
    except (ValueError, UnicodeError):
        return
    raise ValueError("plaintext checkpoint is not an encrypted envelope")


def _bundle_contents(root, source, provider):
    run = source["collection_run_id"]
    paths = {
        "cycle_receipt": f"{COLLECTION}/cycles/{run}/receipt.json",
        "latest": f"{COLLECTION}/latest/{provider}.json",
        "mcp_event": f"automation_intelligence/mcp_interface/events/provider-coverage-{run}.json",
    }
    originals = {role: read_owned(root, path) for role, path in paths.items()}
    parsed = {role: _derived_json(raw) for role, raw in originals.items()}
    status = _validate_evidence(parsed["cycle_receipt"], parsed["latest"], parsed["mcp_event"],
                                source, provider, paths["cycle_receipt"])
    include_checkpoint = parsed["cycle_receipt"].get("checkpoint_status") == "ENCRYPTED_AES256_GCM"
    if include_checkpoint:
        paths["encrypted_checkpoint"] = f"{COLLECTION}/checkpoints/{provider}.enc"
        raw = read_owned(root, paths["encrypted_checkpoint"], MAX_CHECKPOINT)
        _checkpoint(raw)
        originals["encrypted_checkpoint"] = raw
    entries = sorted((dict(role=role, path=paths[role], sha256=sha256(raw), size_bytes=len(raw))
                      for role, raw in originals.items()), key=lambda item: item["path"])
    manifest = {
        "schema_version": "icarus-provider-publication-bundle-v1",
        "publication_status": "REVIEW_PROMOTION_PENDING", "execution_authorized": False,
        "source": source, "provider": provider, "collection_status": status,
        "artifact_name": f"provider-publication-{provider}-{source['run_id']}-{source['run_attempt']}",
        "checkpoint": "CURRENT_RECEIPT_ATTESTED_ENCRYPTED_BYTES_NOT_DECRYPTED" if include_checkpoint else "NOT_PRODUCED_THIS_CYCLE",
        "files": entries,
    }
    files = {"files/" + paths[role]: raw for role, raw in originals.items()}
    files["manifest.json"] = json_bytes(manifest)
    files["SHA256SUMS"] = "".join(f"{sha256(raw)}  {name}\n" for name, raw in sorted(files.items())).encode()
    return manifest, files


def verify_bundle(bundle, provider, run_id, attempt, head_sha, repository=REPOSITORY):
    """Verify exact allowlisted bytes against independently supplied source IDs.

    The caller still verifies the GitHub artifact's origin and archive digest;
    these local hashes alone do not authenticate a remote workflow run.
    """
    source = source_identity(provider, run_id, attempt, head_sha, repository)
    bundle = Path(bundle)
    require(bundle.is_dir() and not bundle.is_symlink(), "invalid review bundle directory")
    manifest, expected = _bundle_contents(bundle / "files", source, provider)
    observed = set()
    for path in bundle.rglob("*"):
        require(not path.is_symlink(), "symlink in review bundle")
        if path.is_file():
            observed.add(path.relative_to(bundle).as_posix())
    require(observed == set(expected), "unexpected or missing review bundle members")
    for name, raw in expected.items():
        require(read_owned(bundle, name, MAX_CHECKPOINT) == raw, "review bundle bytes or hashes mismatch")
    return manifest


def prepare_bundle(root, output, provider, run_id, attempt, head_sha, repository=REPOSITORY):
    source = source_identity(provider, run_id, attempt, head_sha, repository)
    root, output = Path(root), Path(output)
    require(not output.exists() and not output.is_symlink(), "review output already exists")
    require(checkout_head(root) == head_sha, "checkout differs from the source workflow commit")
    manifest, files = _bundle_contents(root, source, provider)
    output.mkdir(parents=True, exist_ok=False)
    for name, raw in files.items():
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as handle:
            handle.write(raw)
    verify_bundle(output, provider, run_id, attempt, head_sha, repository)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path, metavar="NEW_DIRECTORY")
    mode.add_argument("--verify", type=Path, metavar="BUNDLE_DIRECTORY")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--provider", required=True, choices=sorted(PROVIDERS))
    parser.add_argument("--source-run-id", required=True, type=int)
    parser.add_argument("--source-attempt", required=True, type=int)
    parser.add_argument("--source-head", required=True)
    parser.add_argument("--repository", default=REPOSITORY)
    args = parser.parse_args()
    identity = dict(provider=args.provider, run_id=args.source_run_id, attempt=args.source_attempt,
                    head_sha=args.source_head, repository=args.repository)
    try:
        if args.prepare:
            manifest = prepare_bundle(args.root, args.prepare, **identity)
        else:
            manifest = verify_bundle(args.verify, **identity)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Provider publication candidate rejected: {error}\n")
    print(f"REVIEW_PROMOTION_PENDING: {manifest['artifact_name']}; {len(manifest['files'])} allowlisted evidence files. "
          "Promote through a normal PR and required repository checks.")


if __name__ == "__main__":
    main()
