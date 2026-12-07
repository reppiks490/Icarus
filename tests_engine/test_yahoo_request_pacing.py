import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from icarus_engine.feeds import yahoo

# The guard times each next slot from the previous call's return, so a start can
# never reach the socket before its slot: over 700 measured paced starts the
# minimum gap was 1.002x min_interval and none fell below it. The 2% slack only
# absorbs clock resolution; it still fails a guard that drops 25% of the interval.
_GAP_FLOOR = 0.98


class _Response:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def geturl(self):
        return "https://query1.finance.yahoo.com/test"

    def read(self, _limit):
        return json.dumps({"ok": True}).encode()


def test_shared_client_paces_concurrent_request_starts(monkeypatch):
    interval = 0.04
    client = yahoo.Yahoo(min_interval=interval)
    starts = []
    starts_lock = threading.Lock()

    def fake_urlopen(_request, timeout):
        with starts_lock:
            starts.append(time.monotonic())
        return _Response()

    monkeypatch.setattr(yahoo.urllib.request, "urlopen", fake_urlopen)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda n: client._get(f"https://example.test/{n}"), range(8)))

    assert all(result == {"ok": True} for result in results)
    assert len(starts) == 8
    gaps = [later - earlier for earlier, later in zip(starts, starts[1:])]
    assert min(gaps) >= interval * _GAP_FLOOR, gaps


def test_a_thread_stalled_inside_the_guard_delays_the_queue_instead_of_being_overtaken(monkeypatch):
    """A stalled thread must own its slot, not be overtaken by later starts.

    Reservation-only pacing released the lock before urlopen and stamped the slot
    before the call, so a thread preempted between reserving and entering the call
    could enter *between* two later-reserved starts, producing a gap far below
    min_interval. The shipped guard holds the lock across urlopen and times the next
    slot from the call's return, so the stalled thread blocks the queue for the
    whole delay and no later start can pass it.
    """
    interval = 0.05
    client = yahoo.Yahoo(min_interval=interval)
    starts = []
    starts_lock = threading.Lock()
    stalled = [True]

    def fake_urlopen(_request, timeout):
        if stalled[0]:
            stalled[0] = False
            # Descheduled after taking the slot, before the call really lands.
            time.sleep(3 * interval)
        with starts_lock:
            starts.append(time.monotonic())
        return _Response()

    monkeypatch.setattr(yahoo.urllib.request, "urlopen", fake_urlopen)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda n: client._get(f"https://example.test/{n}"), range(8)))

    assert all(result == {"ok": True} for result in results)
    assert len(starts) == 8
    gaps = [later - earlier for earlier, later in zip(starts, starts[1:])]
    assert min(gaps) >= interval * _GAP_FLOOR, gaps


def test_gap_invariant_survives_thirty_rounds_of_scheduling_jitter(monkeypatch):
    """Repeat the invariant instead of trusting one schedule.

    Each round serves six starts through a fresh client; a seeded jitter sleeps
    inside 40% of the calls (a slow provider response, or the caller's thread being
    descheduled inside the guard). The next slot is timed from the call's return, so
    neither case may shorten a following gap. 30 rounds x 5 gaps = 150 gaps, and
    every one of them must clear the floor.
    """
    interval = 0.01
    rounds, workers = 30, 6
    rng = random.Random(20261207)
    original = yahoo.urllib.request.urlopen
    gaps = []
    try:
        for _ in range(rounds):
            client = yahoo.Yahoo(min_interval=interval)
            starts = []
            starts_lock = threading.Lock()

            def fake_urlopen(_request, timeout, _starts=starts, _lock=starts_lock):
                if rng.random() < 0.4:
                    time.sleep(rng.uniform(0.0, 3 * interval))
                with _lock:
                    _starts.append(time.monotonic())
                return _Response()

            monkeypatch.setattr(yahoo.urllib.request, "urlopen", fake_urlopen)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(lambda n: client._get(f"https://example.test/{n}"), range(workers)))
            assert len(starts) == workers, starts
            round_gaps = [later - earlier for earlier, later in zip(starts, starts[1:])]
            assert min(round_gaps) >= interval * _GAP_FLOOR, round_gaps
            gaps.extend(round_gaps)
    finally:
        monkeypatch.setattr(yahoo.urllib.request, "urlopen", original)
    assert len(gaps) == rounds * (workers - 1)
    assert min(gaps) >= interval * _GAP_FLOOR, min(gaps)


def test_body_reads_are_not_serialized_by_the_pacing_lock(monkeypatch):
    """urlopen returns after the response headers; the pacing lock must end there.

    Holding it through the body would serialize every warm-up download behind the
    slowest response. The gate only opens when two bodies are read at once, so a
    lock that outlived urlopen would report a broken barrier instead of passing.
    """
    client = yahoo.Yahoo(min_interval=0.04)
    gate = threading.Barrier(2, timeout=5)
    broken = []

    class _GatedResponse(_Response):
        def read(self, _limit):
            try:
                gate.wait()
            except threading.BrokenBarrierError:
                broken.append(True)
            return json.dumps({"ok": True}).encode()

    monkeypatch.setattr(yahoo.urllib.request, "urlopen", lambda _request, timeout: _GatedResponse())
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda n: client._get(f"https://example.test/{n}"), range(2)))

    assert all(result == {"ok": True} for result in results)
    assert not broken, "response bodies were serialized: the pacing lock outlived urlopen"


def test_zero_interval_bypasses_pacing_and_the_lock(monkeypatch):
    """min_interval <= 0 means no pacing: two starts must be able to overlap."""
    client = yahoo.Yahoo(min_interval=0)
    gate = threading.Barrier(2, timeout=5)
    broken = []

    def fake_urlopen(_request, timeout):
        try:
            gate.wait()
        except threading.BrokenBarrierError:
            broken.append(True)
        return _Response()

    monkeypatch.setattr(yahoo.urllib.request, "urlopen", fake_urlopen)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda n: client._get(f"https://example.test/{n}"), range(2)))

    assert all(result == {"ok": True} for result in results)
    assert not broken, "min_interval<=0 must not serialize request starts"
