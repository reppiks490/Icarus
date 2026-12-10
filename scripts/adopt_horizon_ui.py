#!/usr/bin/env python3
"""Guarded, local-only ICARUS Horizon CSS/JS adoption; no engine restart.

Use only on the operator's own PC, after proving the serving package path.
This program makes no authenticated or non-loopback HTTP requests.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

VERSION = "icarus-horizon-adopter-v1"
MERGE_COMMIT = "55b73b8a3fa2f4b06f952706de96a736204a6570"
ASSETS = ("experience-ui.js", "experience-ui.css")
TARGET_SHA256 = {
    "experience-ui.js": "d671d03d75a1e26a9f5723d49a9cc310e9681495abb79e0bdf4982805b4c7a09",
    "experience-ui.css": "5b75514e37873d99fc28d2cd6cbb4436bd8dd5a68e7097b37a56e27de52d30d6",
}
LEGACY_BLOBS = {
    "experience-ui.js": "011b9888e447d5980e10b0d15d946d8d8e3c0fcd",
    "experience-ui.css": "a3562385199ce3a2c9a078bf5c5336d434095a4d",
}
LIMIT = 8 * 1024 * 1024


class Blocked(RuntimeError):
    """A preflight or verification gate is not established."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git_blob(data: bytes) -> str:
    return hashlib.sha1((f"blob {len(data)}\0").encode("ascii") + data).hexdigest()


def read_regular(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file() or not stat.S_ISREG(path.lstat().st_mode):
        raise Blocked(f"not a regular, non-symlinked file: {path}")
    if path.stat().st_size > LIMIT:
        raise Blocked(f"file exceeds {LIMIT} bytes: {path}")
    return path.read_bytes()


def require_package(directory: Path) -> Path:
    if not directory.is_absolute() or directory.is_symlink() or not directory.is_dir():
        raise Blocked("--target-package must be an existing absolute, non-symlinked directory")
    read_regular(directory / "server.py")
    template = read_regular(directory / "dashboard.html")
    required = (b"IcarusExperience", b"experience-ui.js", b"experience-ui.css", b"eqChart")
    if any(part not in template for part in required):
        raise Blocked("serving dashboard template lacks the expected Horizon extension hooks/equity host")
    server = read_regular(directory / "server.py")
    if b'"/experience-ui.js"' not in server or b'"/experience-ui.css"' not in server:
        raise Blocked("target server lacks expected static UI routes")
    if b'"/blackbox"' not in server or b'"/chronofold-ui.js"' not in server:
        raise Blocked("research/navigation routes unqualified on serving package")
    if not (directory / "chronofold-ui.js").is_file() or not (directory / "blackbox.html").is_file():
        raise Blocked("required Horizon or Chronofold navigation assets missing")
    for name in ASSETS:
        read_regular(directory / name)
    return directory


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Blocked(f"loopback route unexpectedly redirected (HTTP {code})")


class LocalProbe:
    def __init__(self, port: int = 8791):
        if not 1 <= port <= 65535:
            raise Blocked("invalid loopback port")
        self.url = f"http://127.0.0.1:{port}"
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def get(self, path: str) -> bytes:
        if path not in ("/healthz", "/experience-ui.js", "/experience-ui.css"):
            raise Blocked("unsupported probe path")
        try:
            request = Request(self.url + path, headers={"Accept": "application/octet-stream"})
            with self.opener.open(request, timeout=4) as response:
                if response.status != 200:
                    raise Blocked(f"{path} HTTP {response.status}; expected 200")
                data = response.read(LIMIT + 1)
                if len(data) > LIMIT:
                    raise Blocked(f"{path} exceeds bounded response size")
                return data
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            raise Blocked(f"local dashboard endpoint {path} unavailable: {type(exc).__name__}") from exc

    def health(self) -> dict:
        try:
            result = json.loads(self.get("/healthz"))
        except (ValueError, UnicodeError) as exc:
            raise Blocked("invalid JSON from local /healthz") from exc
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise Blocked("local engine did not report healthz.ok=true")
        return {"ok": True, "warm": result.get("warm") is True}

    def verify(self, files: dict[str, bytes]) -> None:
        self.health()
        for name in ASSETS:
            served = self.get("/" + name)
            if served != files[name]:
                raise Blocked(f"served {name} bytes differ from target-package file; wrong runtime or stale route")


def target_bytes(package: Path) -> dict[str, bytes]:
    return {name: read_regular(package / name) for name in ASSETS}


def source_bytes(root: Path) -> dict[str, bytes]:
    if not root.is_absolute():
        raise Blocked("--source-root must be an absolute GitHub checkout path")
    return {name: read_regular(root / "icarus_engine" / name) for name in ASSETS}


def check_source(source: dict[str, bytes]) -> None:
    for name in ASSETS:
        if sha256(source[name]) != TARGET_SHA256[name]:
            raise Blocked(f"source {name} does not match reviewed merge {MERGE_COMMIT}; do not install")


def atomic_bytes(path: Path, data: bytes, old_mode: int) -> None:
    # Staging in the target directory keeps os.replace on one filesystem.
    fd, tmp = tempfile.mkstemp(prefix=".icarus-horizon-stage-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, stat.S_IMODE(old_mode))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_receipt(path: Path, receipt: dict) -> None:
    data = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if path.is_symlink():
        raise Blocked("receipt path is a symlink")
    atomic_bytes(path, data, 0o600)


@contextmanager
def exclusive_lock(parent: Path):
    lock = parent / "adoption.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise Blocked(f"another adoption lock exists: {lock}; inspect before removing") from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(f"pid={os.getpid()}\n")
        yield
    finally:
        lock.unlink(missing_ok=True)


def owner_dir() -> Path:
    parent = Path.home() / ".icarus-horizon-adoption"
    if parent.is_symlink():
        raise Blocked("receipt storage directory must not be a symlink")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(parent, 0o700)
    return parent


def adopt(source_root: Path, package: Path, probe: LocalProbe, apply: bool) -> dict:
    package = require_package(package)
    source = source_bytes(source_root)
    check_source(source)
    current = target_bytes(package)
    probe.verify(current)  # proves which files the actual running server serves
    old = {name: git_blob(current[name]) for name in ASSETS}
    newest = {name: sha256(current[name]) == TARGET_SHA256[name] for name in ASSETS}
    if all(newest.values()):
        return {"state": "already-installed", "merge": MERGE_COMMIT, "served_verified": True}
    if any(newest.values()):
        raise Blocked("mixed legacy/new target assets; refuse partial update")
    for name in ASSETS:
        if old[name] != LEGACY_BLOBS[name]:
            raise Blocked(f"unknown target {name} blob {old[name]}; reconcile active PC changes")
    if not apply:
        return {"state": "ready", "merge": MERGE_COMMIT, "served_verified": True,
                "legacy_blobs": old, "changes": list(ASSETS)}

    receipts = owner_dir()
    with exclusive_lock(receipts):
        # Recheck while holding the lock: preflight must still match exactly.
        latest = target_bytes(package)
        if latest != current:
            raise Blocked("target files changed since preflight")
        probe.verify(latest)
        receipt_dir = Path(tempfile.mkdtemp(prefix="adoption-", dir=str(receipts)))
        os.chmod(receipt_dir, 0o700)
        for name in ASSETS:
            atomic_bytes(receipt_dir / (name + ".bak"), current[name], 0o600)
        receipt_path = receipt_dir / "receipt.json"
        receipt = {"schema": VERSION, "merge": MERGE_COMMIT, "state": "prepared",
                   "target_package": str(package), "utc": datetime.now(timezone.utc).isoformat(),
                   "previous_sha256": {n: sha256(current[n]) for n in ASSETS},
                   "reviewed_sha256": dict(TARGET_SHA256),
                   "backups": {n: n + ".bak" for n in ASSETS}}
        write_receipt(receipt_path, receipt)
        try:
            for name in ASSETS:
                atomic_bytes(package / name, source[name], (package / name).stat().st_mode)
            if target_bytes(package) != source:
                raise Blocked("post-replace disk bytes do not match reviewed source")
            probe.verify(source)
            receipt["state"] = "applied"
            receipt["served_verified"] = True
            write_receipt(receipt_path, receipt)
        except BaseException as exc:
            rollback_errors = []
            for name in ASSETS:
                try:
                    atomic_bytes(package / name, current[name], (package / name).stat().st_mode)
                except OSError as rollback_exc:
                    rollback_errors.append(f"{name}:{type(rollback_exc).__name__}")
            try:
                probe.verify(current)
            except Exception as rollback_exc:
                rollback_errors.append(f"served:{type(rollback_exc).__name__}")
            receipt["state"] = "rollback-failed" if rollback_errors else "rolled-back"
            receipt["failure"] = type(exc).__name__
            receipt["rollback_errors"] = rollback_errors
            write_receipt(receipt_path, receipt)
            raise Blocked(f"adoption verification failed; state={receipt['state']}; receipt={receipt_path}") from exc
        return {"state": "applied", "merge": MERGE_COMMIT, "served_verified": True,
                "receipt": str(receipt_path)}


def restore(receipt_path: Path, package: Path, probe: LocalProbe) -> dict:
    package = require_package(package)
    if not receipt_path.is_absolute() or receipt_path.is_symlink() or receipt_path.parent.is_symlink():
        raise Blocked("--restore must name an absolute, regular receipt")
    receipt_bytes = read_regular(receipt_path)
    try:
        receipt = json.loads(receipt_bytes)
    except (ValueError, UnicodeError) as exc:
        raise Blocked("invalid receipt JSON") from exc
    if (not isinstance(receipt, dict) or receipt.get("schema") != VERSION or receipt.get("merge") != MERGE_COMMIT
            or receipt.get("target_package") != str(package)
            or receipt.get("reviewed_sha256") != TARGET_SHA256
            or receipt.get("state") not in ("prepared", "applied", "rollback-failed")):
        raise Blocked("receipt identity/state not eligible for restore")
    receipts = owner_dir()
    if receipt_path.parent.parent != receipts:
        raise Blocked("receipt not under this operator's protected backup root")
    originals = {name: read_regular(receipt_path.parent / (name + ".bak")) for name in ASSETS}
    previous_hashes = {name: sha256(originals[name]) for name in ASSETS}
    previous_blobs = {name: git_blob(originals[name]) for name in ASSETS}
    if previous_hashes != receipt.get("previous_sha256") or previous_blobs != LEGACY_BLOBS:
        raise Blocked("backup integrity changed")
    current = target_bytes(package)
    for name in ASSETS:
        if sha256(current[name]) not in (TARGET_SHA256[name], previous_hashes[name]):
            raise Blocked(f"{name} changed after deployment; refuse to overwrite new work")
    with exclusive_lock(receipts):
        if read_regular(receipt_path) != receipt_bytes:
            raise Blocked("receipt changed during rollback preflight")
        if target_bytes(package) != current:
            raise Blocked("files changed during rollback preflight")
        probe.verify(current)
        try:
            for name in ASSETS:
                atomic_bytes(package / name, originals[name], (package / name).stat().st_mode)
            if target_bytes(package) != originals:
                raise Blocked("post-restore disk bytes do not match the backup")
            probe.verify(originals)
            receipt["state"] = "restored"
            receipt["restored_utc"] = datetime.now(timezone.utc).isoformat()
            write_receipt(receipt_path, receipt)
        except BaseException as exc:
            recovery_errors = []
            for name in ASSETS:
                try:
                    atomic_bytes(package / name, current[name], (package / name).stat().st_mode)
                except OSError as recovery_exc:
                    recovery_errors.append(f"{name}:{type(recovery_exc).__name__}")
            try:
                probe.verify(current)
            except Exception as recovery_exc:
                recovery_errors.append(f"served:{type(recovery_exc).__name__}")
            if recovery_errors:
                receipt["state"] = "restore-failed"
                receipt["restore_recovery_errors"] = recovery_errors
                try:
                    write_receipt(receipt_path, receipt)
                except OSError as receipt_exc:
                    recovery_errors.append(f"receipt:{type(receipt_exc).__name__}")
            raise Blocked("restore verification failed; " +
                          ("pre-restore asset bytes recovered" if not recovery_errors else
                           "restore recovery FAILED; inspect target files; errors=" + ",".join(recovery_errors))) from exc
        return {"state": "restored", "served_verified": True, "receipt": str(receipt_path)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source-root", type=Path, help="absolute path to reviewed GitHub Icarus checkout")
    p.add_argument("--target-package", type=Path, required=True, help="absolute serving icarus_engine package path on this PC")
    p.add_argument("--port", type=int, default=8791, help="loopback engine port (default 8791)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="apply reviewed JS/CSS after safe preflight")
    mode.add_argument("--restore", type=Path, help="restore exact prior assets from saved receipt")
    args = p.parse_args(argv)
    try:
        probe = LocalProbe(args.port)
        if args.restore:
            outcome = restore(args.restore, args.target_package, probe)
        else:
            if args.source_root is None:
                raise Blocked("--source-root required for dry run or --apply")
            outcome = adopt(args.source_root, args.target_package, probe, args.apply)
        print(json.dumps(outcome, sort_keys=True))
        return 0
    except (Blocked, OSError, ValueError, KeyError) as exc:
        print(json.dumps({"state": "blocked", "reason": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
