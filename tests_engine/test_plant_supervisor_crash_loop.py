"""Opt-in bounded restart policy for the plant supervisor.

The historical policy is intentionally unlimited: a paper/plant engine may be
kept alive indefinitely with a capped exponential backoff. H2 needs a bounded
policy for owners who prefer a terminal CRASH_LOOP state. These tests pin both
the unchanged default and the opt-in limit without starting a process, network
feed, provider, or broker.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from icarus_plant.supervisor import CrashLoop, Plant, Service


class _Exited:
    """Stand-in for a Popen whose child has already exited."""

    def __init__(self, code: int) -> None:
        self.code = code

    def poll(self) -> int:
        return self.code


class _Running:
    """Stand-in for a live child process."""

    pid = 4242

    def poll(self) -> None:
        return None


def _service(**overrides) -> Service:
    values = {
        "name": "engine",
        "argv": ["python", "-m", "icarus_engine.cli"],
        "health_url": "",
        "cwd": ".",
    }
    values.update(overrides)
    return Service(**values)


def _bare_plant(*services: Service) -> Plant:
    plant = object.__new__(Plant)
    plant.root = "/nonexistent-icarus-test-root"
    plant.repo = plant.root
    plant.services = {svc.name: svc for svc in services}
    plant._stop = False
    return plant


def _plant(*services: Service):
    plant = _bare_plant(*services)
    spawned: list[str] = []

    def spawn(svc: Service) -> None:
        spawned.append(svc.name)
        svc.popen = _Running()

    plant.spawn = spawn  # type: ignore[assignment]
    return plant, spawned


def test_default_restart_policy_remains_unlimited():
    svc = _service(popen=_Exited(1), last_exit=None)
    plant, spawned = _plant(svc)

    now = 100.0
    plant.reap_and_restart(now=now)
    for _ in range(8):
        now = svc.next_ok
        plant.reap_and_restart(now=now)
        assert spawned
        svc.popen = _Exited(1)
        now += 0.1
        plant.reap_and_restart(now=now)

    assert svc.max_restarts == 0
    assert svc.crash_loop is False
    assert svc.restarts > 8


def test_bounded_policy_stops_after_the_configured_number_of_consecutive_restarts():
    svc = _service(max_restarts=2, popen=_Exited(1), last_exit=None)
    plant, spawned = _plant(svc)

    plant.reap_and_restart(now=100.0)
    assert svc.restarts == 1
    assert svc.consecutive_restarts == 1
    assert svc.next_ok == 102.0
    assert svc.crash_loop is False
    assert spawned == []

    plant.reap_and_restart(now=102.0)
    assert spawned == ["engine"]

    svc.popen = _Exited(1)
    plant.reap_and_restart(now=103.0)
    assert svc.restarts == 2
    assert svc.consecutive_restarts == 2
    assert svc.next_ok == 107.0
    assert svc.crash_loop is False

    plant.reap_and_restart(now=107.0)
    assert spawned == ["engine", "engine"]

    svc.popen = _Exited(1)
    plant.reap_and_restart(now=108.0)
    assert svc.restarts == 3
    assert svc.consecutive_restarts == 3
    assert svc.crash_loop is True
    assert svc.next_ok == float("inf")
    assert spawned == ["engine", "engine"]

    # No amount of later polling can resurrect a terminal crash loop.
    plant.reap_and_restart(now=10_000.0)
    assert spawned == ["engine", "engine"]


def test_one_alive_poll_does_not_reset_the_streak_for_a_short_lived_child():
    # H2 regression: a child that survives one five-second poll but dies before
    # the 30-second stable window must not erase the crash streak, or a
    # repeatable short-lived loop can restart forever while reporting healthy.
    svc = _service(max_restarts=1, popen=_Exited(1), last_exit=None)
    plant, spawned = _plant(svc)

    plant.reap_and_restart(now=100.0)
    assert (svc.restarts, svc.consecutive_restarts) == (1, 1)

    plant.reap_and_restart(now=102.0)
    assert spawned == ["engine"]

    svc.popen = _Running()
    plant.reap_and_restart(now=107.0)  # alive for one 5-second poll
    assert (svc.restarts, svc.consecutive_restarts) == (1, 1)
    assert svc.crash_loop is False

    svc.popen = _Exited(1)
    plant.reap_and_restart(now=108.0)
    assert (svc.restarts, svc.consecutive_restarts) == (2, 2)
    assert svc.crash_loop is True
    assert spawned == ["engine"]


def test_stable_uptime_resets_the_streak_without_hiding_total_restarts():
    svc = _service(max_restarts=1, popen=_Exited(1), last_exit=None)
    plant, spawned = _plant(svc)

    plant.reap_and_restart(now=100.0)
    assert (svc.restarts, svc.consecutive_restarts) == (1, 1)

    plant.reap_and_restart(now=102.0)
    assert spawned == ["engine"]

    # A genuinely stable run clears the streak; the total remains visible.
    svc.popen = _Running()
    plant.reap_and_restart(now=133.0)
    assert (svc.restarts, svc.consecutive_restarts) == (1, 0)
    assert svc.crash_loop is False

    svc.popen = _Exited(1)
    plant.reap_and_restart(now=134.0)
    assert (svc.restarts, svc.consecutive_restarts) == (2, 1)
    assert svc.crash_loop is False, "a single crash after a stable run is not a loop"


def test_add_refuses_to_replace_a_terminal_service():
    terminal = _service(crash_loop=True)
    replacement = _service()
    plant = _bare_plant(terminal)

    with pytest.raises(CrashLoop, match="terminal crash loop"):
        plant.add(replacement)

    assert plant.services["engine"] is terminal

    with pytest.raises(CrashLoop, match="terminal crash loop"):
        _bare_plant().add(_service(crash_loop=True))


def test_spawn_refuses_a_terminal_crash_loop():
    svc = _service(crash_loop=True)
    plant = _bare_plant(svc)

    with pytest.raises(CrashLoop, match="terminal crash loop"):
        plant.spawn(svc)

    assert svc.popen is None


def test_stable_run_resets_streak_when_the_child_exits_between_polls():
    svc = _service(max_restarts=1, popen=_Exited(1), last_exit=None)
    plant, spawned = _plant(svc)

    plant.reap_and_restart(now=100.0)
    assert (svc.restarts, svc.consecutive_restarts) == (1, 1)

    plant.reap_and_restart(now=102.0)
    assert spawned == ["engine"]
    assert svc.started_at == 102.0

    # The child survives 38 seconds but exits before the next poll. The exit
    # path must apply the same stable-window reset as the alive-poll path.
    svc.popen = _Exited(1)
    plant.reap_and_restart(now=140.0)
    assert (svc.restarts, svc.consecutive_restarts) == (2, 1)
    assert svc.crash_loop is False


def test_spawn_refuses_replacement_service_for_terminal_name():
    terminal = _service(crash_loop=True)
    replacement = _service()
    plant = _bare_plant(terminal)

    with pytest.raises(CrashLoop, match="terminal crash loop"):
        plant.spawn(replacement)

    assert replacement.popen is None
    assert plant.services["engine"] is terminal


def test_status_exposes_crash_loop_and_makes_plant_unhealthy():
    svc = _service(max_restarts=1, popen=_Exited(1), last_exit=None)
    plant, spawned = _plant(svc)

    plant.reap_and_restart(now=100.0)
    plant.reap_and_restart(now=102.0)
    assert spawned == ["engine"]

    svc.popen = _Exited(1)
    plant.reap_and_restart(now=103.0)

    status = plant.status()
    assert status["ok"] is False
    assert status["services"] == [
        {
            "name": "engine",
            "pid": None,
            "alive": False,
            "health": None,
            "health_url": "",
            "restarts": 2,
            "consecutive_restarts": 2,
            "last_exit": 1,
            "max_restarts": 1,
            "crash_loop": True,
        }
    ]


def test_status_is_not_ok_for_a_dead_service_without_a_health_url():
    svc = _service(popen=None, last_exit=1, restarts=1)
    plant, _ = _plant(svc)

    status = plant.status()

    assert status["services"][0]["alive"] is False
    assert status["ok"] is False


def test_start_help_exposes_opt_in_restart_cap(capsys):
    from icarus_plant.cli import main as plant_main

    with pytest.raises(SystemExit) as raised:
        plant_main(["start", "--help"])

    assert raised.value.code == 0
    output = " ".join(capsys.readouterr().out.split())
    assert "--max-restarts" in output
    assert "0 keeps the unlimited default" in output


def test_start_parser_passes_max_restarts_to_the_command(monkeypatch):
    import icarus_plant.cli as plant_cli

    seen = {}

    def fake_start(args):
        seen.update(vars(args))
        return 0

    monkeypatch.setattr(plant_cli, "cmd_start", fake_start)

    assert plant_cli.main(["start", "--max-restarts", "3"]) == 0
    assert seen["max_restarts"] == 3


def test_start_applies_restart_cap_to_engine_and_bridge(tmp_path, monkeypatch):
    import icarus_plant.cli as plant_cli

    instances = []

    class FakePlant:
        def __init__(self, root, repo=None):
            self.services = {}
            instances.append(self)

        def add(self, service):
            self.services[service.name] = service

        def loop(self, **_kwargs):
            return None

        def status(self):
            return {"ok": True, "services": []}

    def fake_service(name):
        return Service(name=name, argv=[], health_url="", cwd=".")

    monkeypatch.setattr(plant_cli, "plant_root", lambda _root: str(tmp_path))
    monkeypatch.setattr(plant_cli, "ensure", lambda _root: None)
    monkeypatch.setattr(plant_cli, "health_ok", lambda _url: False)
    monkeypatch.setattr(plant_cli, "_read_pid", lambda _path: None)
    monkeypatch.setattr(plant_cli, "ingest_drop", lambda _root: [])
    monkeypatch.setattr(plant_cli, "ingest_downloads", lambda _root: [])
    monkeypatch.setattr(plant_cli, "preflight", lambda _root: [])
    monkeypatch.setattr(plant_cli, "_auto_select_feed", lambda _assets: "yahoo")
    monkeypatch.setattr(plant_cli, "Plant", FakePlant)
    monkeypatch.setattr(
        plant_cli, "default_engine_service", lambda *_a, **_k: fake_service("engine")
    )
    monkeypatch.setattr(
        plant_cli, "default_bridge_service", lambda *_a, **_k: fake_service("bridge")
    )
    monkeypatch.setattr(plant_cli, "_start_plant", lambda *_a, **_k: 0)
    monkeypatch.setattr(plant_cli, "write_status", lambda *_a, **_k: None)

    args = SimpleNamespace(
        root=str(tmp_path), assets="NQ", offline=False, feed=None, bridge=True,
        max_restarts=4, engine_port=8791, bridge_port=8787, token="icarus",
        preset="NQ-20m-ultracoded", poll=5.0, no_browser=True, no_downloads=True,
    )

    assert plant_cli.cmd_start(args) == 0
    assert instances
    assert instances[-1].services["engine"].max_restarts == 4
    assert instances[-1].services["bridge"].max_restarts == 4

    args.max_restarts = -1
    with pytest.raises(SystemExit, match="--max-restarts"):
        plant_cli.cmd_start(args)
