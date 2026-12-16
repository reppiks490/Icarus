import json
import threading
from collections import deque

from icarus_engine.assets import AssetSpec
from icarus_engine.pine.timeframe import Bar
from icarus_engine.runtime import AssetRunner, Journal, RunnerConfig
from icarus_engine.strategy.inputs import Inputs


def make_runner_with_history(count=8):
    spec = AssetSpec("TEST", "TEST", "yahoo", "TEST", "crypto", 1, 1,
                     chart_tf="1", commission=0, roll="none")
    runner = AssetRunner(
        RunnerConfig(spec, Inputs(use_tide=False, use_eod_flat=False)),
        Journal(":memory:"),
    )
    runner.bars = deque(
        [Bar(index * 60, 100 + index, 101 + index, 99 + index, 100.5 + index, 1)
         for index in range(count)],
        maxlen=runner.bars.maxlen,
    )
    runner.overlays = deque(
        [{"ts": index * 60, "marker": index} for index in range(count)],
        maxlen=runner.overlays.maxlen,
    )
    runner.recent_fills = deque(
        [{"ts": index * 60, "id": f"fill-{index}"} for index in range(count)],
        maxlen=runner.recent_fills.maxlen,
    )
    return runner


def test_chart_history_pages_align_bars_overlays_fills_and_metadata():
    runner = make_runner_with_history()

    page = runner.chart(n=3, offset=2)

    assert [row[0] for row in page["bars"]] == [180, 240, 300]
    assert [row["ts"] for row in page["overlays"]] == [180, 240, 300]
    assert [row["id"] for row in page["fills"]] == ["fill-3", "fill-4", "fill-5"]
    assert page["history"] == {
        "available": 8, "offset": 2, "page_size": 3,
        "has_older": True, "has_newer": True,
    }


def test_chart_history_latest_page_and_empty_out_of_range_page():
    runner = make_runner_with_history()

    latest = runner.chart(n=3)
    assert [row[0] for row in latest["bars"]] == [300, 360, 420]
    assert latest["history"]["has_older"] is True
    assert latest["history"]["has_newer"] is False

    beyond_history = runner.chart(n=3, offset=99)
    assert beyond_history["bars"] == []
    assert beyond_history["overlays"] == []
    assert beyond_history["fills"] == []
    assert beyond_history["history"] == {
        "available": 8, "offset": 99, "page_size": 3,
        "has_older": False, "has_newer": True,
    }


def test_chart_history_direct_page_arguments_are_bounded():
    runner = make_runner_with_history()

    empty = runner.chart(n=0, offset=-4)
    assert len(empty["bars"]) == 1
    assert empty["history"]["page_size"] == 1
    assert empty["history"]["offset"] == 0

    far = runner.chart(n=9_000, offset=60_000)
    assert far["bars"] == []
    assert far["history"]["page_size"] == 5_000
    assert far["history"]["offset"] == 50_000


def test_small_chart_page_only_formats_requested_closed_bars():
    # Count field reads instead of using a timing threshold on shared CI runners.
    volume_reads = []

    class ObservedBar(Bar):
        def __getattribute__(self, name):
            if name == "v":
                volume_reads.append(self.ts)
            return super().__getattribute__(name)

    runner = make_runner_with_history(500)
    runner.bars = deque((ObservedBar(b.ts, b.o, b.h, b.l, b.c, b.v) for b in runner.bars),
                        maxlen=runner.bars.maxlen)
    for nonblocking in (False, True):
        volume_reads.clear()
        page = runner.chart(10, offset=20, nonblocking=nonblocking)
        assert [b[0] for b in page["bars"]] == list(range(470 * 60, 480 * 60, 60))
        assert volume_reads == [b[0] for b in page["bars"]]
        assert page["history"]["available"] == 500

    volume_reads.clear()
    runner.lock = threading.Lock()
    with runner.lock:
        older = runner.chart(7, offset=120, nonblocking=True)
    assert older["view_stale"] is True
    assert volume_reads == list(range(373 * 60, 380 * 60, 60))


def test_completed_native_overlay_retains_public_fields_and_real_close():
    runner = make_runner_with_history(0)
    for index in range(1, 6):
        runner.on_sub_bar(Bar(index * 60, 100, 105, 99, 100 + index, 10), 1, live=False)
    page = runner.chart(2, offset=1, nonblocking=True)
    assert len(page["overlays"]) == len(page["bars"]) == 2
    for bar, overlay in zip(page["bars"], page["overlays"]):
        assert set(overlay) == {
            "ts", "st", "up", "tp1", "tp2", "sl", "vwap", "kf",
            "pos", "tide_hi", "tide_lo", "pulse", "real_c",
        }
        assert overlay["ts"] == bar[0]
        assert overlay["real_c"] == 100 + bar[0] // 60
    json.dumps(page, allow_nan=False)
    page["overlays"][0].clear()
    assert runner.chart(2, offset=1)["overlays"][0]["ts"] == page["bars"][0][0]


def test_busy_chart_retains_full_published_window_and_detaches_nested_rows():
    runner = make_runner_with_history(20)
    runner.overlays[1]["levels"] = [{"value": 12.5}]
    runner.recent_fills[1]["details"] = {"source": "test"}
    runner.publish_read_views()
    summary = runner._public_views[0]
    fresh = runner.chart(3, nonblocking=True)
    assert runner._public_views[0] is summary
    captured = runner._public_views[1][1]
    # A caller can change its page, and the runner can begin a rewarm. Neither
    # may mutate the last publication read by a different request.
    fresh["bars"][0][1] = -1
    fresh["overlays"][0]["marker"] = -1
    runner.rewarming = True
    runner.overlays[1]["levels"][0]["value"] = -1
    runner.recent_fills[1]["details"]["source"] = "changed"
    runner.bars.clear()
    runner.overlays.clear()
    runner.recent_fills.clear()
    runner.lock = threading.Lock()
    with runner.lock:
        latest = runner.chart(3, nonblocking=True)
        first = runner.chart(3, offset=17, nonblocking=True)
        assert latest["bars"][0][1] == 117
        assert latest["overlays"][0]["marker"] == 17
        assert first["view_stale"] is True and first["rewarming"] is True
        assert first["view_captured_at"] == captured
        assert first["history"] == {
            "available": 20, "offset": 17, "page_size": 3,
            "has_older": False, "has_newer": True,
        }
        assert [r[0] for r in first["bars"]] == [0, 60, 120]
        assert [r["ts"] for r in first["fills"]] == [0, 60, 120]
        assert first["overlays"][1]["levels"] == [{"value": 12.5}]
        assert first["fills"][1]["details"] == {"source": "test"}
        first["overlays"][1]["levels"].clear()
        first["fills"][1]["details"].clear()
        again = runner.chart(3, offset=17, nonblocking=True)
        assert again["overlays"][1]["levels"] == [{"value": 12.5}]
        assert again["fills"][1]["details"] == {"source": "test"}
        empty = runner.chart(2, offset=20, nonblocking=True)
        assert empty["bars"] == empty["overlays"] == empty["fills"] == []
    assert runner.chart(2, nonblocking=True)["history"]["available"] == 0


def test_chart_nonfinite_values_and_same_timestamp_replacement():
    runner = make_runner_with_history(8)
    runner.bars[-1] = Bar(420, 12, 13, 11, 12, float("nan"))
    runner.overlays[-1]["marker"] = float("inf")
    runner.recent_fills[-1]["profit"] = float("-inf")
    page = runner.chart(1, nonblocking=True)
    assert page["bars"] == [[420, 12, 13, 11, 12, None]]
    assert page["overlays"][0]["marker"] is None
    assert page["fills"][0]["profit"] is None
    json.dumps(page, allow_nan=False)
    runner.bars[-1] = Bar(420, 17, 18, 16, 17, 9)
    runner.overlays[-1]["marker"] = 44
    runner.recent_fills[-1]["profit"] = 3
    fresh = runner.chart(1, nonblocking=True)
    assert fresh["bars"] == [[420, 17, 18, 16, 17, 9]]
    assert fresh["overlays"][0]["marker"] == 44
    assert fresh["fills"][0]["profit"] == 3
    assert page["bars"][0][4] == 12
