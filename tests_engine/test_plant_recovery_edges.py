"""Runtime-recovery edges for the plant supervisor.

``Plant.reap_and_restart`` is the only automatic respawn path. The timing policy
is pinned in ``test_plant_supervisor_recovery.py``; this file covers the state
transitions around it:

* a crash loop must stay rate-limited at the 30 s ceiling instead of becoming a
  restart storm,
* a live pidfile must block a second engine (supervisor restart after a hard
  kill, or two concurrent reapers),
* ``stop`` must not signal a PID that now belongs to an unrelated process, and
  must stay idempotent when pidfiles are missing or corrupt,
* a truncated ``status.json`` must not break the supervisor or its readers.

Nothing here starts the real engine: children are ``time.sleep`` processes or
in-memory stand-ins, and every spawned process is terminated.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time

import pytest

import icarus_plant.supervisor as supervisor
from icarus_plant.supervisor import (
    AlreadyRunning,
    Plant,
    Service,
    _identity_path,
    _read_pid,
    _write_pid,
)


class _Running:
    pid = 4242

    def poll(self):
        return None


class _Exited:
    def __init__(self, code: int = 1) -> None:
        self.code = code

    def poll(self):
        return self.code


def _service(**overrides) -> Service:
    values = dict(
        name="engine",
        argv=[sys.executable, "-c", "pass"],
        health_url="",
        cwd=".",
    )
    values.update(overrides)
    return Service(**values)


def _plant(*services: Service) -> tuple[Plant, list[str]]:
    plant = object.__new__(Plant)
    plant.root = "/nonexistent-icarus-test-root"
    plant.repo = plant.root
    plant.services = {svc.name: svc for svc in services}
    plant._stop = False
    spawned: list[str] = []

    def spawn(svc: Service) -> None:
        spawned.append(svc.name)
        svc.popen = _Running()

    plant.spawn = spawn  # type: ignore[assignment]
    return plant, spawned


def _sleep_child() -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def test_crash_loop_stays_rate_limited_at_the_ceiling():
    # A service that crashes immediately after every respawn must still restart
    # at most once per 30 s once the exponential backoff reaches its cap.
    svc = _service(popen=_Exited(1), last_exit=None)
    plant, spawned = _plant(svc)

    now = 100.0
    spawned_at: list[float] = []
    for _ in range(240):  # four simulated minutes, one tick per second
        now += 1.0
        if svc.popen is not None:
            svc.popen = _Exited(1)  # crash again before the next reap
        plant.reap_and_restart(now=now)
        if len(spawned) > len(spawned_at):
            spawned_at.append(now)

    # Uncapped exponential growth would spawn on almost every tick (~240).
    assert len(spawned_at) <= 11, f"restart storm: spawned at {spawned_at}"
    assert spawned_at[0] == 103.0, "first restart must wait the 2 s floor"
    gaps = [later - earlier for earlier, later in zip(spawned_at, spawned_at[1:])]
    # 2, 4, 8, 16 s while ramping, then never below the 30 s ceiling.
    assert gaps[:4] == [5.0, 9.0, 17.0, 31.0], gaps
    assert min(gaps[4:]) >= 30.0, f"restart gap below the 30 s ceiling: {gaps}"
    assert svc.next_ok - now <= 30.0


def test_live_pidfile_blocks_a_second_engine(tmp_path):
    child = _sleep_child()
    try:
        pidfile = str(tmp_path / "run" / "engine.pid")
        _write_pid(pidfile, child.pid)
        plant = Plant(str(tmp_path), repo=str(tmp_path))
        svc = _service(cwd=str(tmp_path), pidfile=pidfile)
        plant.add(svc)

        with pytest.raises(AlreadyRunning):
            plant.spawn(svc)

        assert _read_pid(pidfile) == child.pid
        assert child.poll() is None
        assert svc.popen is None
    finally:
        child.terminate()
        child.wait(timeout=10)


def test_reaper_defers_instead_of_duplicating_a_live_owner(tmp_path):
    child = _sleep_child()
    try:
        pidfile = str(tmp_path / "run" / "engine.pid")
        _write_pid(pidfile, child.pid)
        plant = Plant(str(tmp_path), repo=str(tmp_path))
        svc = _service(cwd=str(tmp_path), pidfile=pidfile, popen=_Exited(1), last_exit=None)
        plant.add(svc)

        plant.reap_and_restart(now=100.0)  # records the crash, backoff to 102
        plant.reap_and_restart(now=102.0)  # would spawn, but the pidfile is live

        assert svc.popen is None, "reaper launched a duplicate engine"
        assert svc.next_ok == 132.0, "refused spawn must be rate-limited, not retried every poll"
        assert child.poll() is None
    finally:
        child.terminate()
        child.wait(timeout=10)


def test_concurrent_reap_calls_spawn_exactly_once():
    svc = _service(popen=_Exited(1), last_exit=None)
    plant, spawned = _plant(svc)

    def slow_spawn(target: Service) -> None:
        spawned.append(target.name)
        time.sleep(0.2)
        target.popen = _Running()

    plant.spawn = slow_spawn  # type: ignore[assignment]
    plant.reap_and_restart(now=100.0)  # crash recorded, next_ok=102

    start = threading.Barrier(2)
    errors: list[BaseException] = []

    def reap() -> None:
        try:
            start.wait(timeout=5)
            plant.reap_and_restart(now=102.0)
        except BaseException as exc:  # pragma: no cover - failure reporting
            errors.append(exc)

    workers = [threading.Thread(target=reap) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=5)

    assert errors == []
    assert spawned == ["engine"], "two concurrent reapers launched two engines"


def test_stop_does_not_signal_a_reused_pid(tmp_path):
    child = _sleep_child()
    try:
        pidfile = str(tmp_path / "run" / "engine.pid")
        _write_pid(pidfile, child.pid)
        # Simulate a reboot + PID reuse: the recorded birth token belongs to the
        # dead process, while this PID now belongs to our unrelated child.
        with open(_identity_path(pidfile), "w", encoding="ascii") as fh:
            fh.write("0")
        plant = Plant(str(tmp_path), repo=str(tmp_path))
        svc = _service(cwd=str(tmp_path), pidfile=pidfile)
        plant.add(svc)

        plant.stop()
        time.sleep(0.2)

        assert child.poll() is None, "stop() signalled a process it no longer owns"
        assert not os.path.isfile(pidfile)
        assert not os.path.isfile(_identity_path(pidfile))
    finally:
        child.terminate()
        child.wait(timeout=10)


def test_stop_is_idempotent_and_tolerates_corrupt_state(tmp_path):
    plant = Plant(str(tmp_path), repo=str(tmp_path))
    svc = _service(cwd=str(tmp_path), pidfile=str(tmp_path / "run" / "engine.pid"))
    plant.add(svc)

    plant.stop()  # before any start
    plant.stop()  # twice
    assert not os.path.exists(svc.pidfile)

    os.makedirs(os.path.dirname(svc.pidfile), exist_ok=True)
    with open(svc.pidfile, "w", encoding="ascii") as fh:
        fh.write("not-a-pid")
    plant.stop()
    assert not os.path.exists(svc.pidfile)


def test_dead_pidfile_does_not_block_recovery(tmp_path):
    crashed = subprocess.Popen([sys.executable, "-c", "pass"])
    crashed.wait(timeout=10)
    pidfile = str(tmp_path / "run" / "engine.pid")
    _write_pid(pidfile, crashed.pid)
    plant = Plant(str(tmp_path), repo=str(tmp_path))
    svc = _service(
        cwd=str(tmp_path),
        pidfile=pidfile,
        argv=[sys.executable, "-c", "import time; time.sleep(30)"],
        popen=None,
        last_exit=1,
    )
    plant.add(svc)
    try:
        plant.reap_and_restart(now=100.0)
        assert svc.popen is not None and svc.popen.poll() is None
    finally:
        plant.stop()


def test_corrupt_status_file_is_replaced_and_status_survives(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True)
    status_path = run_dir / "status.json"
    status_path.write_text("{truncated", encoding="utf-8")

    plant = Plant(str(tmp_path), repo=str(tmp_path))
    payload = plant.status()
    supervisor.write_status(str(tmp_path), payload)

    assert json.loads(status_path.read_text(encoding="utf-8"))["root"] == str(tmp_path)
    assert plant.status()["services"] == []


def test_cli_stop_refuses_a_reused_pid(tmp_path):
    # ``icarus-plant stop`` must apply the same birth-token check as the
    # supervisor: a pidfile left behind after a hard kill can name a PID that now
    # belongs to something else, and that process must never be signalled.
    import argparse

    from icarus_plant.cli import cmd_stop

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        run = tmp_path / "run"
        run.mkdir(parents=True)
        pidfile = run / "plant.pid"
        pidfile.write_text(str(child.pid), encoding="ascii")
        (run / "plant.pid.birth").write_text("forged-birth-token", encoding="ascii")

        assert cmd_stop(argparse.Namespace(root=str(tmp_path))) == 1
        assert child.poll() is None, "a reused PID must not be signalled by stop"
    finally:
        child.terminate()
        child.wait(timeout=5)


def test_cli_start_refuses_an_already_running_service(tmp_path, capsys):
    # Plant.spawn raises AlreadyRunning for a live pidfile; the CLI must refuse
    # cleanly *without* stopping the engine the user already owns or deleting
    # its pidfile. A fake plant whose stop() only flips a flag hid that break.
    import icarus_plant.supervisor as supervisor_module
    from icarus_plant import cli
    from icarus_plant.supervisor import Plant, Service

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        plant = Plant(str(tmp_path))
        pidfile = os.path.join(str(tmp_path), "run", "engine.pid")
        os.makedirs(os.path.dirname(pidfile), exist_ok=True)
        supervisor_module._write_pid(pidfile, child.pid)
        plant.add(Service(
            name="engine", argv=[], health_url="", cwd=".", pidfile=pidfile,
        ))

        feed = os.path.join(str(tmp_path), "run", "feed.txt")
        with open(feed, "w", encoding="ascii") as fh:
            fh.write("yahoo\n")

        assert cli._start_plant(plant, str(tmp_path), "databento") == 1
        assert child.poll() is None, "refusing to start must not stop the live engine"
        assert os.path.isfile(pidfile), "refusing to start must not delete a live pidfile"
        with open(feed, encoding="ascii") as fh:
            assert fh.read() == "yahoo\n", "a refusal must not mutate the saved feed"
        assert "refusing to start" in capsys.readouterr().err
    finally:
        for path in (
            os.path.join(str(tmp_path), "run", "engine.pid"),
            os.path.join(str(tmp_path), "run", "engine.pid.birth"),
        ):
            try:
                os.remove(path)
            except OSError:
                pass
        child.terminate()
        child.wait(timeout=5)
