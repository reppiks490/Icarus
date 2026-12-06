from icarus_mobile_gateway.server import SnapshotCache


class ScriptedUpstream:
    def __init__(self, replies):
        self.replies = iter(replies)

    def snapshot(self):
        value = next(self.replies)
        if isinstance(value, Exception):
            raise value
        return value


class StopAfter:
    def __init__(self, cache, count):
        self.cache = cache
        self.count = count
        self.delays = []
        self.payloads = []

    def is_set(self):
        return len(self.delays) >= self.count

    def wait(self, delay):
        self.delays.append(delay)
        self.payloads.append(self.cache.current())
        return self.is_set()


def run(replies, interval=2.0):
    changes = []
    cache = SnapshotCache(ScriptedUpstream(replies), interval=interval, on_change=lambda a, b: changes.append((a, b)))
    stop = StopAfter(cache, len(replies))
    cache._stop = stop
    cache._run()
    return stop, changes


def good(cursor):
    return {"cursor": cursor, "generated_at": 123.0, "status": {"assets": []}}


def test_failure_backoff_is_bounded_and_resets_on_success():
    stop, _ = run([good("a")] + [TimeoutError("synthetic")] * 8 + [good("b"), TimeoutError("synthetic")])
    assert stop.delays == [2, 4, 8, 16, 32, 60, 60, 60, 60, 2, 4]


def test_error_is_sanitized_and_cursor_stable_for_outage():
    stop, changes = run([good("a"), RuntimeError("private test string"), TimeoutError("different private text"), good("b")])
    a, b = stop.payloads[1:3]
    assert a["cursor"] == b["cursor"]
    assert a["generated_at"] == b["generated_at"]
    assert a["error"] == b["error"] == "engine snapshot unavailable"
    assert "private" not in str(a)
    assert "status" not in a
    assert len(changes) == 2


def test_separate_outages_get_distinct_cursors():
    stop, _ = run([TimeoutError(), good("a"), TimeoutError()])
    assert stop.payloads[0]["cursor"] != stop.payloads[2]["cursor"]


def test_invalid_snapshot_does_not_kill_worker():
    stop, _ = run([None, {}, good("recovered")])
    assert stop.delays == [4, 8, 2]
    assert stop.payloads[-1]["cursor"] == "recovered"


def test_normal_cadence_is_unchanged():
    stop, _ = run([good("a"), good("b"), good("c")], interval=0.5)
    assert stop.delays == [0.5, 0.5, 0.5]

def test_two_outages_in_one_clock_tick_still_get_distinct_cursors(monkeypatch):
    # Windows monotonic_ns() is millisecond-granular, so the clock alone cannot
    # separate two outages; a long-polling client would miss the second one.
    monkeypatch.setattr("icarus_mobile_gateway.server.time.monotonic_ns", lambda: 123)
    stop, _ = run([TimeoutError(), good("a"), TimeoutError()])
    assert stop.payloads[0]["cursor"] != stop.payloads[2]["cursor"]
    assert stop.payloads[0]["cursor"] == "error-123-1"
    assert stop.payloads[2]["cursor"] == "error-123-2"
