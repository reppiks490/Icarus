"""The closed replay policy executes the native aggregator and emulator."""
from copy import deepcopy
from dataclasses import replace
import threading
from types import SimpleNamespace

import pytest

from icarus_engine import backtest
from icarus_engine.assets import AssetSpec
from icarus_engine.pine.timeframe import Bar
from icarus_engine.runtime import RunnerConfig
from icarus_engine.strategy.inputs import Inputs


def mechanism(weight=1.0):
    return {"type": "aura_cross_sectional_signal_v1", "operator": "weighted_sum",
            "inputs": ["signal"], "weights": {"signal": weight}, "outputs": ["score"]}


def source(prices=(100, 110, 120, 130, 140, 150), *, chart_tf="1", commission=1, slippage=1):
    spec = AssetSpec("TEST", "Declared synthetic fixture", "coinbase", "TEST-USD", "crypto", .5, 2,
                     kind="crypto", chart_tf=chart_tf, capital=1000, commission=commission,
                     slippage_ticks=slippage, security_source="standard")
    inp = Inputs()
    cfg = RunnerConfig(spec, inp, warmup_bars=0, fixed_pts_scale=1.0, mintick=.5,
                       sources=["synthetic test bars"], pts_ref_price=0)
    bars = [(Bar(i * 60, p, p + 1, p - 1, p, 10), 1) for i, p in enumerate(prices)]
    src = SimpleNamespace(spec=spec, cfg=cfg, inputs_base=inp, inputs=inp, mintick=.5,
                          pts_scale=1.0, T_w=0, chains={}, deep={}, subbars=bars,
                          lock=threading.RLock())
    return SimpleNamespace(runners={"TEST": src}, preset_for=lambda _: None,
                           profile="nq", base_dir=".", feeds={})


def row(clock, value, sample=None):
    return {"sample_id": sample or f"sample-{clock}", "instrument": "TEST",
            "observed_at": clock, "available_at": clock, "local_received_at": clock,
            "decision_at": clock, "features": {"signal": value}}


def policy(rows=None, *, flatten=300, weight=1.0):
    return {"schema_version": "icarus-native-weighted-sum-policy-v1", "role": "candidate",
            "mechanism": mechanism(weight), "decision_rows": rows or [row(60, 1), row(120, 1), row(180, -1)],
            "score_to_position": {"deadband": 0.0, "quantity": 1},
            "decision_start_at": 60, "flatten_decision_at": flatten}


def run(port=None, replay_policy=None, **kwargs):
    return backtest.run_backtest(port or source(), "TEST", replay_policy=replay_policy or policy(),
                                capture_evidence=True, window_start=0, window_end=360, **kwargs)


def test_real_policy_native_intents_fills_and_independent_cash_oracle(monkeypatch):
    def no_pulse(*args, **kwargs):
        raise AssertionError("replay must never initialize Pulse")
    monkeypatch.setattr(backtest.AssetRunner, "_init_strategy", no_pulse)
    result = run()
    trace = result["native_replay"]
    assert [d["score"] for d in trace["decisions"]] == [1.0, 1.0, -1.0, None]
    assert [d["target_position"] for d in trace["decisions"]] == [1, 1, -1, 0]
    assert [i["method"] for i in trace["intents"]] == ["entry", "entry", "close"]
    assert [f["kind"] for f in trace["fills"]] == ["entry", "reverse", "entry", "close"]
    assert [(f["bar"], f["ts"], f["price"]) for f in trace["fills"]] == [
        (1, 60, 110.5), (3, 180, 129.5), (3, 180, 129.5), (5, 300, 150.5)]
    # Native cash-per-contract fees are paid at entry AND exit, slippage is in price.
    oracle = (129.5 - 110.5) * 2 - 2 + (129.5 - 150.5) * 2 - 2
    assert oracle == -8
    assert trace["terminal"]["net_profit"] == result["summary"]["net_profit"]["all"] == oracle
    assert trace["terminal"]["equity"] == 1000 + oracle
    assert trace["terminal"]["open_lots"] == trace["terminal"]["pending_entries"] == []
    assert len(trace["consumed_bars"]) == 6
    assert trace["counts"]["fills"] == 4
    for name in ("decisions", "intents", "fills", "consumed_bars"):
        assert trace["hashes"][name] == backtest._snapshot_hash(trace[name])
    for fill in trace["fills"]:
        intent = trace["intents"][fill["intent_sequence"] - 1]
        decision = trace["decisions"][intent["decision_sequence"] - 1]
        assert fill["bar"] > decision["chart_bar_index"]
        assert fill["ts"] >= decision["decision_at"]


def test_signal_is_not_filled_at_observed_bar_open_or_close():
    port = source((10, 100, 90, 80, 70, 60), commission=0, slippage=0)
    # Seeing the first bar's final close at 100 would falsely buy the earlier 10 open.
    port.runners["TEST"].subbars[0] = (Bar(0, 10, 100, 10, 100, 1), 1)
    result = run(port, policy([row(60, 1)], flatten=120))
    assert [fill["price"] for fill in result["native_replay"]["fills"]] == [100, 90]
    assert result["summary"]["net_profit"]["all"] == -20


def test_future_suffix_cannot_change_earlier_decisions_intents_or_fills():
    original = source()
    changed = source((100, 110, 120, 130, 400, 500))
    left, right = run(original)["native_replay"], run(changed)["native_replay"]
    for name, clock in (("decisions", "decision_at"), ("intents", "decision_at"), ("fills", "ts")):
        assert [x for x in left[name] if x[clock] < 240] == [x for x in right[name] if x[clock] < 240]


def test_frozen_source_does_not_reread_live_cache():
    live = source()
    frozen = backtest.freeze_replay_port(live, "TEST")
    before = run(frozen)
    live.runners["TEST"].subbars.clear()
    live.runners["TEST"].spec.commission = 900
    assert run(frozen) == before


@pytest.mark.parametrize("change,match", [
    (lambda s: s.subbars.pop(2), "complete.*grid"),
    (lambda s: s.subbars.pop(), "complete.*grid|liquidation"),
    (lambda s: s.subbars.insert(2, s.subbars[1]), "complete.*grid|duplicate"),
    (lambda s: s.subbars.__setitem__(0, (s.subbars[0][0], 20)), "one.minute"),
    (lambda s: s.subbars.__setitem__(0, (replace(s.subbars[0][0], h=1), 1)), "OHLC"),
    (lambda s: setattr(s, "pts_scale", 2), "literal"),
])
def test_native_admission_rejects_incomplete_or_unsupported_source(change, match):
    port = source()
    change(port.runners["TEST"])
    with pytest.raises(ValueError, match=match):
        run(port)


@pytest.mark.parametrize("mutation", [
    lambda p: p.update(code="raise AssertionError('never executed')"),
    lambda p: p["decision_rows"][0].update(label=10),
    lambda p: p["decision_rows"][0].update(local_received_at=61),
    lambda p: p["decision_rows"][0]["features"].update(signal=True),
    lambda p: p["score_to_position"].update(quantity=True),
])
def test_closed_policy_rejects_code_labels_future_features_and_bad_numbers(mutation):
    value = policy()
    mutation(value)
    with pytest.raises(ValueError):
        run(replay_policy=value)


def test_incomplete_final_chart_bucket_is_refused():
    port = source(chart_tf="2")
    with pytest.raises(ValueError, match="boundary|liquidation|chart"):
        backtest.run_backtest(port, "TEST", replay_policy=policy([row(120, 1)], flatten=240),
                              capture_evidence=True, window_start=0, window_end=300)


def test_complete_two_minute_native_chart_uses_all_one_minute_sources():
    port = source(chart_tf="2")
    port.runners["TEST"].spec.capital = 100000.0
    value = policy([row(120, 1)], flatten=240)
    value["decision_start_at"] = 120
    result = run(port, value)
    assert result["bars"] == 3
    assert [fill["bar"] for fill in result["native_replay"]["fills"]] == [1, 2]
    assert result["summary"]["net_profit"]["all"] == 36
    assert len(result["native_replay"]["consumed_bars"]) == 6


def test_expected_grid_size_is_checked_before_allocation(monkeypatch):
    def bounded_range(start, end, step=1):
        assert (end - start) // step <= 4096, "unbounded range allocation attempted"
        return range(start, end, step)
    monkeypatch.setattr(backtest, "range", bounded_range, raising=False)
    with pytest.raises(ValueError, match="4096|bound"):
        backtest.run_backtest(source(), "TEST", replay_policy=policy(), window_start=0, window_end=60_000_000_000)


def test_boolean_scale_cannot_impersonate_literal_point_scale():
    port = source()
    port.runners["TEST"].pts_scale = True
    with pytest.raises(ValueError, match="literal"):
        run(port)


def test_native_journal_is_closed_when_policy_execution_fails(monkeypatch):
    journals = []
    actual = backtest.Journal
    def journal(*args, **kwargs):
        value = actual(*args, **kwargs)
        journals.append(value)
        return value
    monkeypatch.setattr(backtest, "Journal", journal)
    def fail(*args, **kwargs):
        raise RuntimeError("native failure")
    monkeypatch.setattr(backtest, "tv_summary", fail)
    with pytest.raises(RuntimeError, match="native failure"):
        run()
    import sqlite3
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        journals[-1].con.execute("SELECT 1")
