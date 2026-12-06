# Grok (xAI) — 2026-09-20. Whole file. Local process supervisor. No containers.
"""Spawn the engine (and optional bridge), restart on crash, stop cleanly.

Health is GET /healthz on loopback. The engine binds 127.0.0.1 on purpose
(DNS-rebinding). This is a plant on the same machine, not a cloud deploy.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional

from icarus_engine.process_identity import identity

from .downloads import ingest_downloads
from .drop import ingest_drop
from .layout import ensure, plant_root, repo_root


def health_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return 200 <= r.status < 300
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def wait_health(url: str, timeout: float = 45.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if health_ok(url):
            return True
        time.sleep(0.4)
    return False


@dataclass
class Service:
    name: str
    argv: List[str]
    health_url: str
    cwd: str
    env: Dict[str, str] = field(default_factory=dict)
    pidfile: str = ""
    popen: Optional[subprocess.Popen] = None
    restarts: int = 0
    last_exit: Optional[int] = None
    next_ok: float = 0.0


def degraded_operations(failures: Mapping[str, Mapping[str, object]]) -> List[str]:
    """Operations whose last recorded attempt failed, in stable order."""
    return sorted(name for name, row in failures.items() if not row.get("ok"))


def _write_pid(path: str, pid: int) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(str(pid))


def _read_pid(path: str) -> Optional[int]:
    try:
        return int(open(path, encoding="utf-8").read().strip())
    except (OSError, ValueError):
        return None


def _kill_pid(pid: int) -> None:
    if pid <= 0:
        return
    try:
        if os.name == "nt":
            subprocess.call(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


def _alive(pid: int) -> bool:
    """True unless the PID is confirmed dead. Never signals. Windows signal 0 is CTRL_C."""
    return identity(pid) is not False


def _terminate(proc: subprocess.Popen, grace: float = 8.0) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=3)


class Plant:
    def __init__(self, root: Optional[str] = None, *, repo: Optional[str] = None):
        self.root = plant_root(root)
        self.repo = repo_root(repo)
        ensure(self.root)
        self.services: Dict[str, Service] = {}
        self._stop = False
        #: Last failure per maintenance operation, published by ``status()``.
        self.failures: Dict[str, Dict[str, object]] = {}

    def record_failure(self, operation: str, error: BaseException) -> None:
        """Remember a maintenance failure so ``status()`` can publish it.

        The count keeps climbing while the operation keeps failing and stops
        when it recovers, so a flapping ingest stays visible after it starts
        working again. Nothing is cleared: a transient error that vanished
        without a trace is exactly what made this loop a blind spot.
        """
        now = time.time()
        row = self.failures.get(operation)
        if row is None:
            row = {"count": 0, "last_ok_at": None}
            self.failures[operation] = row
        row["count"] = int(row["count"]) + 1
        row["error"] = f"{type(error).__name__}: {error}"[:500]
        row["at"] = now
        row["ok"] = False

    def record_success(self, operation: str) -> None:
        """Mark a previously failing operation as recovered, keeping its record."""
        row = self.failures.get(operation)
        if row is not None:
            row["ok"] = True
            row["last_ok_at"] = time.time()

    def add(self, svc: Service) -> None:
        self.services[svc.name] = svc

    def spawn(self, svc: Service) -> None:
        from icarus_engine.process_launch import background_kwargs
        env = os.environ.copy()
        env.update(svc.env)
        env["ICARUS_HOME"] = self.root
        log_path = os.path.join(self.root, "logs", f"{svc.name}.log")
        # Popen duplicates/inherits the output handle it needs. Close the parent's
        # file object immediately after spawn so repeated crash/restart cycles do
        # not leak one descriptor/handle per restart.
        with open(log_path, "ab") as log:
            kw: Dict[str, object] = dict(
                cwd=svc.cwd,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            # Grok (xAI) — 2026-09-20: start_new_session is POSIX-only; Windows needs a new process group.
            if os.name == "nt":
                kw["creationflags"] = (
                    int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
                    | background_kwargs().get("creationflags", 0)
                )
            else:
                kw["start_new_session"] = True
            svc.popen = subprocess.Popen(svc.argv, **kw)  # type: ignore[arg-type]
        if svc.pidfile:
            _write_pid(svc.pidfile, svc.popen.pid)

    def stop_one(self, svc: Service) -> None:
        if svc.popen is not None:
            _terminate(svc.popen)
            svc.last_exit = svc.popen.poll()
            svc.popen = None
        pid = _read_pid(svc.pidfile) if svc.pidfile else None
        if pid and _alive(pid):
            _kill_pid(pid)
        if svc.pidfile and os.path.isfile(svc.pidfile):
            os.remove(svc.pidfile)

    def stop(self) -> None:
        self._stop = True
        for svc in self.services.values():
            self.stop_one(svc)
        plant_pid = os.path.join(self.root, "run", "plant.pid")
        if os.path.isfile(plant_pid):
            os.remove(plant_pid)

    def reap_and_restart(self, now: Optional[float] = None) -> None:
        now = now or time.time()
        for svc in self.services.values():
            if svc.popen is not None:
                code = svc.popen.poll()
                if code is None:
                    continue
                svc.last_exit = code
                svc.popen = None
                if self._stop:
                    continue
                svc.restarts += 1
                svc.next_ok = now + min(30.0, 2 ** min(svc.restarts, 5))
            if (
                svc.popen is None
                and not self._stop
                and svc.argv
                and now >= svc.next_ok
                and svc.last_exit is not None
            ):
                self.spawn(svc)

    def status(self) -> Dict[str, object]:
        items = []
        for svc in self.services.values():
            pid = svc.popen.pid if svc.popen and svc.popen.poll() is None else _read_pid(svc.pidfile)
            items.append({
                "name": svc.name,
                "pid": pid,
                "alive": bool(pid and _alive(pid)),
                "health": health_ok(svc.health_url) if svc.health_url else None,
                "health_url": svc.health_url,
                "restarts": svc.restarts,
                "last_exit": svc.last_exit,
            })
        failures = {name: dict(row) for name, row in self.failures.items()}
        degraded = degraded_operations(failures)
        return {
            "root": self.root,
            "repo": self.repo,
            "ok": all(i["alive"] and i["health"] for i in items if i["health_url"]) and not degraded,
            "degraded": degraded,
            "failures": failures,
            "services": items,
        }

    def loop(self, *, poll: float = 5.0, drop: bool = True, downloads: bool = True) -> None:
        _write_pid(os.path.join(self.root, "run", "plant.pid"), os.getpid())

        def _term(*_a: object) -> None:
            self._stop = True

        try:
            signal.signal(signal.SIGTERM, _term)
        except (ValueError, OSError, AttributeError):
            pass
        try:
            while not self._stop:
                if drop:
                    try:
                        ingest_drop(self.root)
                    except Exception as exc:
                        self.record_failure("ingest_drop", exc)
                    else:
                        self.record_success("ingest_drop")
                    if downloads:
                        try:
                            ingest_downloads(self.root)
                        except Exception as exc:
                            self.record_failure("ingest_downloads", exc)
                        else:
                            self.record_success("ingest_downloads")
                self.reap_and_restart()
                try:
                    write_status(self.root, self.status())
                except Exception as exc:
                    # The payload could not be published, so this record waits
                    # in memory and appears in the next status write that works.
                    self.record_failure("write_status", exc)
                else:
                    self.record_success("write_status")
                time.sleep(poll)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()


def default_engine_service(root: str, repo: str, *, assets: str = "NQ", port: int = 8791,
                           token: str = "icarus", offline: bool = False, preset: str = "NQ-20m-ultracoded",
                           feed: Optional[str] = None) -> Service:
    ensure(root)
    selected_feed = "file" if offline else (feed or os.environ.get("ICARUS_FEED", "yahoo")).strip().lower()
    if selected_feed not in ("yahoo", "file", "databento"):
        raise ValueError(f"unsupported ICARUS feed {selected_feed!r}")
    env = {
        "ICARUS_HOME": root,
        "ICARUS_FEED": selected_feed,
        "PYTHONPATH": repo + os.pathsep + os.environ.get("PYTHONPATH", ""),
    }
    db = os.path.join(root, "icarus_engine.db")
    argv = [
        sys.executable, "-m", "icarus_engine.cli", "run",
        "--assets", assets, "--port", str(port), "--token", token,
        "--preset", preset, "--db", db,
    ]
    if selected_feed != "yahoo":
        argv += ["--feed", selected_feed]
    return Service(
        name="engine",
        argv=argv,
        health_url=f"http://127.0.0.1:{port}/healthz",
        cwd=repo,
        env=env,
        pidfile=os.path.join(root, "run", "engine.pid"),
    )


def default_bridge_service(root: str, repo: str, *, port: int = 8787) -> Service:
    ensure(root)
    env = {
        "ICARUS_HOME": root,
        "PYTHONPATH": repo + os.pathsep + os.environ.get("PYTHONPATH", ""),
        "HOST": "127.0.0.1",
        "PORT": str(port),
    }
    argv = [sys.executable, "-m", "icarus_bridge.cli", "serve", "--tunnel", "none", "--port", str(port)]
    return Service(
        name="bridge",
        argv=argv,
        health_url=f"http://127.0.0.1:{port}/healthz",
        cwd=repo,
        env=env,
        pidfile=os.path.join(root, "run", "bridge.pid"),
    )


def persisted_failures(root: str) -> Dict[str, Dict[str, object]]:
    """Read the maintenance failures the supervisor last published.

    ``Plant.status()`` on a fresh process cannot know what the loop observed, so
    ``plant status`` merges this record with its live service rows instead of
    reporting an empty one.
    """
    path = os.path.join(root, "run", "status.json")
    if not os.path.isfile(path):
        # No loop has published anything yet: that is not a failure.
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, ValueError) as exc:
        return _unreadable_record(exc)
    if not isinstance(payload, dict):
        return _unreadable_record(ValueError("status record is not an object"))
    failures = payload.get("failures")
    if failures is None:
        # A payload from before failure tracking existed: nothing recorded.
        return {}
    if not isinstance(failures, dict):
        return _unreadable_record(ValueError("failures is not an object"))
    return {
        str(name): dict(row)
        for name, row in failures.items()
        if isinstance(row, dict)
    }


def _unreadable_record(exc: BaseException) -> Dict[str, Dict[str, object]]:
    """Report a status record that exists but cannot be read as a failure.

    Returning an empty record would make a truncated status.json look exactly
    like a healthy plant, which is the silent swallow this function exists to
    undo.
    """
    return {
        "status_record": {
            "ok": False,
            "count": 1,
            "error": f"{type(exc).__name__}: {exc}"[:500],
            "at": time.time(),
        }
    }


def write_status(root: str, payload: Dict[str, object]) -> None:
    """Publish supervisor status atomically so readers never observe truncated JSON."""
    path = os.path.join(root, "run", "status.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
