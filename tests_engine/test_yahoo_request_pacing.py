import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from icarus_engine.feeds import yahoo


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
    assert min(gaps) >= interval * 0.75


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
