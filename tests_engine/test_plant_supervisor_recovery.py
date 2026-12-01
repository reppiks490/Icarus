"""Fail-closed runtime-recovery policy for the plant supervisor.

``Plant.reap_and_restart`` is the only automatic runtime-recovery path that can
respawn the engine after a crash. Its timing policy had no regression coverage,
so a future edit could silently turn the capped exponential backoff into a tight
restart loop or respawn a service while the plant is stopping. These tests pin
the policy without starting a process, provider call or broker connection.
"""
from __future__ import annotations

from icarus_plant.supervisor import Plant, Service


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


def _plant(*services: Service):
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


def _service(**overrides) -> Service:
    values = dict(name="engine", argv=["python", "-m", "icarus_engine.cli"],
                  health_url="", cwd=".")
    values.update(overrides)
    return Service(**values)


def test_running_service_is_never_reaped():
    svc = _service(popen=_Running(), last_exit=None)
    plant, spawned = _plant(svc)

    plant.reap_and_restart(now=100.0)

    assert svc.restarts == 0
    assert svc.popen is not None and svc.popen.poll() is None
    assert spawned == []


def test_crash_sets_capped_exponential_backoff_before_respawn():
    svc = _service(popen=_Exited(1), last_exit=None)
    plant, spawned = _plant(svc)

    plant.reap_and_restart(now=100.0)
    assert svc.restarts == 1
    assert svc.last_exit == 1
    assert svc.popen is None
    assert svc.next_ok == 102.0, "first restart must wait 2**1 seconds"
    assert spawned == []

    plant.reap_and_restart(now=101.9)
    assert spawned == [], "respawned before the backoff deadline"

    plant.reap_and_restart(now=102.0)
    assert spawned == ["engine"], "eligible service was not respawned at its deadline"

    # Repeated crashes must never exceed the 30-second ceiling.
    now = 102.0
    for expected_restarts in range(2, 8):
        svc.popen = _Exited(1)
        now += 1.0
        plant.reap_and_restart(now=now)
        assert svc.restarts == expected_restarts
        assert svc.next_ok - now <= 30.0
    assert svc.next_ok == now + 30.0


def test_stopping_plant_does_not_respawn_a_crashed_service():
    svc = _service(popen=_Exited(9), last_exit=None)
    plant, spawned = _plant(svc)
    plant._stop = True

    plant.reap_and_restart(now=100.0)

    assert spawned == []
    assert svc.popen is None


def test_freshly_added_service_is_not_spawned_by_reaper():
    # last_exit is None until a child has run, so the reaper must not launch the
    # first process itself; startup remains an explicit operator/plant action.
    svc = _service(popen=None, last_exit=None)
    plant, spawned = _plant(svc)

    plant.reap_and_restart(now=100.0)

    assert spawned == []
    assert svc.restarts == 0
