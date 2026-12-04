import json
import threading
from types import SimpleNamespace

import pytest

from icarus_engine.emulator import Emulator
from icarus_engine.runtime import AssetRunner, Portfolio
from icarus_engine.shadow_twin import MirroredEmulator


def _mutate(emulator):
    emulator.entry("Long", 1, 2, limit=100.0, comment="entry")
    emulator.exit("LongStop", "Long", qty=2, stop=95.0, comment_loss="stop")
    emulator.close("Long", comment="flatten")
    emulator.cancel("LongStop")


@pytest.mark.parametrize("emulator_factory", [
    Emulator,
    lambda: MirroredEmulator(Emulator(), asset="MNQ"),
])
def test_emulator_facades_observe_all_order_mutations_as_unauthorized(emulator_factory):
    emulator = emulator_factory()
    observed = []
    emulator._set_intent_observer(observed.append)

    _mutate(emulator)

    assert [record["method"] for record in observed] == [
        "entry", "exit", "close", "cancel",
    ]
    assert observed[0]["args"]["id"] == "Long"
    assert observed[0]["args"]["direction"] == 1
    assert observed[1]["args"]["stop"] == 95.0
    assert all(record["execution_authorized"] is False for record in observed)
    json.dumps(observed, allow_nan=False)


def test_emulator_observer_is_optional_and_validated():
    emulator = Emulator()
    emulator.entry("Long", 1, 1)
    with pytest.raises(TypeError, match="callable or None"):
        emulator._set_intent_observer(object())


class _ObserverEmulator:
    def __init__(self):
        self.observer = None

    def _set_intent_observer(self, observer):
        self.observer = observer


def _runner_for_intent_capture(sink):
    runner = object.__new__(AssetRunner)
    runner._strategy_intent_sink = sink
    runner._strategy_intent_sink_failure = None
    runner._strategy_intent_seq = 0
    runner._strategy_intent_run_id = "run-1"
    runner._capture_live_strategy_intents = False
    runner._strategy_intent_bar_ts = 1700000000
    runner.symbol = "MNQ"
    runner.bar_index = 12
    runner.runtime_error = ""
    runner.paused = False
    runner.strat = SimpleNamespace(paused=False)
    runner.journal = SimpleNamespace(log=lambda level, message: None)
    runner.em = _ObserverEmulator()
    runner.lock = threading.RLock()
    return runner


def test_asset_runner_emits_only_live_strategy_proposals_and_never_authorizes():
    observed = []
    runner = _runner_for_intent_capture(observed.append)

    runner.set_strategy_intent_sink(observed.append)
    assert runner.em.observer == runner._on_strategy_order_intent
    assert callable(runner._strategy_intent_sink)
    assert runner._capture_live_strategy_intents is False

    runner._on_strategy_order_intent({
        "method": "entry",
        "args": {"id": "Long", "direction": 1, "qty": 1},
    })
    assert observed == []

    runner._capture_live_strategy_intents = True
    runner._on_strategy_order_intent({
        "method": "entry",
        "args": {"id": "Long", "direction": 1, "qty": 1, "price": float("nan")},
    })

    assert len(observed) == 1
    assert observed[0] == {
        "schema_version": "icarus.strategy-order-intent/1",
        "intent_id": "MNQ:run-1:1",
        "sequence": 1,
        "source": "PulseStrategy",
        "asset": "MNQ",
        "bar_index": 12,
        "bar_ts": 1700000000,
        "method": "entry",
        "args": {"id": "Long", "direction": 1, "qty": 1, "price": None},
        "execution_authorized": False,
    }
    json.dumps(observed, allow_nan=False)


def test_runtime_admin_cancel_reaches_sink_outside_live_bar_capture():
    observed = []
    runner = _runner_for_intent_capture(observed.append)
    runner._strategy_intent_bar_ts = None
    runner.em = Emulator()
    runner.em.entry("Long", 1, 1)
    runner.strat = SimpleNamespace(
        paused=False, w_slot_queue=[], tod_hour_queue=[], rate_pend_dir=1, rate_pend_bar=12,
    )
    runner.set_strategy_intent_sink(observed.append)

    with runner.lock:
        assert runner._cancel_pending_entries() == 1

    assert len(observed) == 1
    assert observed[0]["source"] == "ICARUS_ADMIN"
    assert observed[0]["method"] == "cancel_pending_entries"
    assert observed[0]["args"]["entry_ids"] == ["Long"]
    assert observed[0]["bar_ts"] is None
    assert observed[0]["execution_authorized"] is False


def test_intent_sink_failure_latches_pause_and_does_not_retry_implicitly():
    calls = []

    def fail(record):
        calls.append(record)
        raise RuntimeError("gateway unavailable")

    runner = _runner_for_intent_capture(fail)
    runner.set_strategy_intent_sink(fail)
    runner._capture_live_strategy_intents = True

    intent = {"method": "entry", "args": {"id": "Long", "direction": 1, "qty": 1}}
    runner._on_strategy_order_intent(intent)
    runner._on_strategy_order_intent(intent)

    assert len(calls) == 1
    assert runner.paused is True
    assert runner.strat.paused is True
    assert "delivery failed" in runner.runtime_error
    assert runner._strategy_intent_sink_failure.startswith("RuntimeError:")


def test_intent_sink_rejection_result_latches_pause_and_does_not_retry_implicitly():
    calls = []

    def reject(record):
        calls.append(record)
        return {"accepted": False, "reason": "durable store unavailable"}

    runner = _runner_for_intent_capture(reject)
    runner.set_strategy_intent_sink(reject)
    runner._capture_live_strategy_intents = True
    intent = {"method": "entry", "args": {"id": "Long", "direction": 1, "qty": 1}}
    runner._on_strategy_order_intent(intent)
    runner._on_strategy_order_intent(intent)

    assert len(calls) == 1
    assert runner.paused is True
    assert runner.strat.paused is True
    assert "delivery failed" in runner.runtime_error
    assert runner._strategy_intent_sink_failure.startswith("RuntimeError: intent sink rejected")


def test_portfolio_intent_sink_attaches_to_existing_and_future_runners(monkeypatch):
    from icarus_engine import runtime as runtime_module
    from icarus_engine.assets import resolve

    sink = lambda _intent: None
    attached = []

    class ExistingRunner:
        def set_strategy_intent_sink(self, value):
            attached.append(value)

    portfolio = object.__new__(Portfolio)
    portfolio._lock = threading.RLock()
    portfolio._strategy_intent_sink = None
    portfolio.runners = {"MNQ": ExistingRunner()}
    result = portfolio.set_strategy_intent_sink(sink)

    assert result == {
        "status": "ATTACHED",
        "runner_count": 1,
        "execution_authorized": False,
        "orders_blocked": True,
    }
    assert attached == [sink]

    class FutureRunner:
        def __init__(self, *_args):
            self.sink = None
            self.latency_telemetry = None

        def set_strategy_intent_sink(self, value):
            self.sink = value

    monkeypatch.setattr(runtime_module, "resolve_inputs", lambda *_args: ({}, None, []))
    monkeypatch.setattr(runtime_module, "AssetRunner", FutureRunner)
    portfolio.feed_mode = "file"
    portfolio.profile = "nq"
    portfolio.preset = None
    portfolio.warmup_bars = 10
    portfolio.pts_ref_symbol = "MNQ"
    portfolio.pts_ref_price = 0.0
    portfolio.base_dir = "/tmp"
    portfolio.feeds = {}
    portfolio.shadow_real_fills = False
    portfolio.journal = SimpleNamespace(log=lambda *_args: None)
    portfolio.latency_telemetry = None

    future = portfolio.make_runner(resolve("MNQ"))

    assert future.sink is sink
    assert future.latency_telemetry is None
