import queue
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import unittest
from unittest.mock import patch

from icarus_mobile_gateway import server

class ClockedPause:
    def __init__(self, now):
        self.now = now
        self.stop = threading.Event()
        self.report_done = queue.Queue()
        self.paused = queue.Queue()
        self.gates = []

    def is_set(self):
        return self.stop.is_set()

    def set(self):
        self.stop.set()
        for event in self.gates:
            event.set()

    def wait(self, timeout):
        event = threading.Event()
        self.gates.append(event)
        name = threading.current_thread().name
        if name == "icarus-mobile-report":
            self.report_done.put(event)
        else:
            self.paused.put((self.now[0] + timeout, event))
        assert event.wait(5), "unreleased gate"
        return self.is_set()

def exercise(monkeypatch, outcome):
    now = [100.0]
    calls = []
    alerts = []
    initial = threading.Event()
    pause = ClockedPause(now)
    samples = iter([
        {"version": 1, "available": True, "artifact_id": "A", "verdict": "GREEN"},
        {"version": 1, "available": True, "artifact_id": "B", "verdict": "RED"},
    ])
    monkeypatch.setattr(server, "time", SimpleNamespace(
        time=lambda: now[0], monotonic=lambda: now[0], monotonic_ns=lambda: int(now[0] * 1e9)))
    monkeypatch.setattr(server, "read_summary", lambda _: next(samples))
    def failed():
        assert initial.wait(3)
        calls.append(now[0])
        raise RuntimeError("synthetic unavailable")
    cache = server.SnapshotCache(SimpleNamespace(snapshot=failed), 2,
        lambda prior, new: alerts.extend(server.system_alerts(prior, new)),
        operator_report=Path("synthetic-only"))
    cache._stop = pause
    native_wait = cache._cond.wait
    def instrumented_wait(timeout=None):
        if threading.current_thread().name == "icarus-mobile-snapshot":
            pause.paused.put((now[0] + timeout, None))
            return native_wait(3)
        return native_wait(timeout)
    cache._cond.wait = instrumented_wait
    def release(next_wait):
        _, event = next_wait
        if event is not None:
            event.set()
        else:
            with cache._cond:
                cache._cond.notify_all()
    def advance(to):
        with cache._cond:
            now[0] = to
            cache._cond.notify_all()
    cache.start()
    try:
        report_next = pause.report_done.get(timeout=2)
        initial.set()
        # Refresh the same GREEN read at each elapsed deadline: long outage,
        # but the currently published synthetic report is still fresh.
        for _ in range(5):
            waiting = pause.paused.get(timeout=2)
            if len(calls) == 5:
                break
            deadline = calls[-1] + 2 * 2 ** len(calls)
            with cache._cond:
                stamp, green = cache._report_sample
                cache._report_sample = (deadline, green)
            now[0] = deadline
            release(waiting)
        assert len(calls) == 5
        old = cache.current()
        assert old["operator_report"]["verdict"] == "GREEN" and old["error"]
        deadline = calls[-1] + 60
        # Fake time only advances 1/6 seconds while the actual engine waits.
        if outcome == "change":
            advance(calls[-1] + 1)
            report_next.set()
            pause.report_done.get(timeout=2)
        else:
            advance(calls[-1] + 6)
        until = time.monotonic() + 0.4
        changed = None
        while time.monotonic() < until and changed is None:
            changed = cache.wait_after(old["cursor"], 0)
            if changed is None:
                threading.Event().wait(0.005)
        assert changed is not None, "report update hidden until next engine retry"
        assert cache.current() == changed
        assert changed["error"] == old["error"]
        assert changed["generated_at"] == old["generated_at"]
        assert len(calls) == 5 and not alerts
        summary = changed["operator_report"]
        if outcome == "change":
            assert summary["artifact_id"] == "B" and summary["verdict"] == "RED"
        else:
            assert summary == {"version": 1, "available": False}
        # The original deadline is neither shortened nor deferred by the update.
        advance(deadline)
        if waiting[1] is not None:
            release(waiting)
        limit = time.monotonic() + 2
        while len(calls) < 6:
            pause.paused.get(timeout=max(0.01, limit - time.monotonic()))
        assert len(calls) == 6 and calls[-1] == deadline and not alerts
    finally:
        release(waiting) if 'waiting' in locals() else None
        initial.set()
        cache.close()
        cache._report_thread.join(1)


class OutageTest(unittest.TestCase):
    def test_changed_report(self):
        exercise(self, "change")

    def test_report_expiry(self):
        exercise(self, "expiry")

    def setattr(self, obj, name, value):
        patcher = patch.object(obj, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)
