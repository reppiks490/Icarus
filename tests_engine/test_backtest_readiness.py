"""Replay admission must be backed by the rows the native replay actually reads."""
from dataclasses import replace
import json
from types import SimpleNamespace

import pytest

from icarus_engine import backtest
from icarus_engine.assets import AssetSpec
from icarus_engine.pine.timeframe import Bar
from icarus_engine.runtime import AssetRunner, Journal, RunnerConfig
from icarus_engine.strategy.inputs import Inputs


def rows(minutes, count=4, *, start=0):
    return [(Bar(start + i * minutes * 60, 100 + i, 101 + i, 99 + i, 100 + i, 1), minutes)
            for i in range(count)]


@pytest.fixture
def source(tmp_path):
    spec = AssetSpec("TEST", "Synthetic replay", "yahoo", "TEST", "crypto", .25, 1,
                     chart_tf="20", capital=100000, commission=1, roll="none")
    inputs = Inputs(htf_tf_1="2", htf_tf_2="5", htf_tf_3="20", htf_tf_4="60", htf_tf_5="D",
                    use_tide=False, use_eod_flat=False, use_session=False)
    runner = AssetRunner(RunnerConfig(spec, inputs, fixed_pts_scale=1, mintick=.25), Journal(":memory:"))
    port = SimpleNamespace(runners={"TEST": runner}, preset_for=lambda _: None,
                           base_dir=str(tmp_path), profile="nq", feeds={})
    return port, runner


def forbid_construction(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unsupported replay must fail before constructing an isolated AssetRunner")
    monkeypatch.setattr(backtest, "AssetRunner", forbidden)


def capture_replay(monkeypatch):
    created = []

    def construct(*args, **kwargs):
        runner = AssetRunner(*args, **kwargs)
        created.append(runner)
        return runner

    monkeypatch.setattr(backtest, "AssetRunner", construct)
    return created


def test_allocated_two_and_five_minute_chains_do_not_qualify_twenty_minute_tape(source, monkeypatch):
    port, runner = source
    runner.subbars = rows(20)
    assert {2, 5}.issubset(runner.chains)
    forbid_construction(monkeypatch)
    with pytest.raises(ValueError, match=r"cached history unavailable.*\[2, 5\]"):
        backtest.run_backtest(port, "TEST")


def test_allocated_empty_chains_and_empty_deep_lists_do_not_prove_readiness(source, monkeypatch):
    port, runner = source
    runner.deep = {minutes: [] for minutes in runner.chains}
    forbid_construction(monkeypatch)
    with pytest.raises(ValueError, match=r"cached history unavailable.*\[2, 5, 20, 60, 1440\]"):
        backtest.run_backtest(port, "TEST")


def test_compatible_one_minute_tape_reaches_actual_two_and_five_minute_consumers(source, monkeypatch):
    port, runner = source
    runner.subbars = rows(1, 60)
    before = list(runner.subbars)
    created = capture_replay(monkeypatch)
    result = backtest.run_backtest(port, "TEST")
    assert len(created) == 1 and result["bars"] == 3
    assert created[0].chains[2].bars == 30
    assert created[0].chains[5].bars == 12
    assert runner.subbars == before and not runner.deep


def test_smaller_nondivisor_subbars_are_not_lossless_history(source, monkeypatch):
    port, runner = source
    runner.subbars = rows(3)
    forbid_construction(monkeypatch)
    with pytest.raises(ValueError, match=r"cached history unavailable.*5"):
        backtest.run_backtest(port, "TEST", inputs={f"htf_tf_{n}": "5" for n in range(1, 6)})


@pytest.mark.parametrize("deep_minutes", [3, 20])
def test_nonempty_five_minute_deep_label_cannot_hide_incompatible_rows(source, monkeypatch, deep_minutes):
    port, runner = source
    runner.subbars = rows(20)
    runner.deep = {2: rows(2, start=-240), 5: rows(deep_minutes, start=-1200)}
    forbid_construction(monkeypatch)
    with pytest.raises(ValueError, match=r"cached.*deep.*5"):
        backtest.run_backtest(port, "TEST")


def test_incompatible_deep_row_is_rejected_even_when_other_rows_supply_readiness(source, monkeypatch):
    port, runner = source
    runner.subbars = rows(1, 60)
    runner.deep = {5: rows(1, start=-1200) + rows(20, 1, start=-600)}
    forbid_construction(monkeypatch)
    with pytest.raises(ValueError, match=r"cached.*deep.*5"):
        backtest.run_backtest(port, "TEST")


def test_deep_rows_from_another_chain_do_not_feed_requested_two_and_five_minutes(source, monkeypatch):
    port, runner = source
    runner.subbars = rows(20)
    runner.deep = {60: rows(1, 60, start=-3600)}
    forbid_construction(monkeypatch)
    with pytest.raises(ValueError, match=r"cached history unavailable.*\[2, 5\]"):
        backtest.run_backtest(port, "TEST")


def test_compatible_direct_deep_history_is_replayed_only_into_its_own_chains(source, monkeypatch):
    port, runner = source
    runner.subbars = rows(20)
    runner.deep = {2: rows(1, 10, start=-1200), 5: rows(5, 4, start=-1200)}
    created = capture_replay(monkeypatch)
    result = backtest.run_backtest(port, "TEST")
    assert result["bars"] == 4
    assert created[0].chains[2].bars == 5
    assert created[0].chains[5].bars == 4
    assert result["config"]["reproducibility"]["deep_counts"] == {"2": 10, "5": 4}


def test_unused_deep_chain_is_not_treated_as_a_replay_consumer(source):
    port, runner = source
    runner.subbars = rows(1, 60)
    runner.deep = {7: rows(20)}
    assert backtest.run_backtest(port, "TEST")["bars"] == 3


def test_source_chain_dropped_by_input_override_does_not_validate_unused_deep_rows(source):
    port, runner = source
    runner.subbars = rows(20)
    runner.deep = {60: rows(7)}
    result = backtest.run_backtest(port, "TEST", inputs={f"htf_tf_{n}": "20" for n in range(1, 6)})
    assert result["bars"] == 4


def test_compatible_direct_deep_can_supply_a_target_not_preallocated_in_source(source, monkeypatch):
    port, runner = source
    runner.subbars = rows(1, 60)
    runner.deep = {720: rows(60, 12, start=-43200)}
    assert 720 not in runner.chains
    created = capture_replay(monkeypatch)
    result = backtest.run_backtest(port, "TEST", inputs={"htf_tf_1": "720"})
    assert result["bars"] == 3
    assert created[0].chains[720].bars == 1


@pytest.mark.parametrize("minutes", [0, -1, True, "1", 1.5])
def test_malformed_subbar_granularity_fails_before_construction(source, monkeypatch, minutes):
    port, runner = source
    runner.subbars = [(Bar(0, 100, 101, 99, 100, 1), minutes)]
    forbid_construction(monkeypatch)
    with pytest.raises(ValueError, match="cached.*sub.bar.*minutes"):
        backtest.run_backtest(port, "TEST")


@pytest.mark.parametrize("minutes", [0, -1, True, "1", 1.5])
def test_malformed_direct_deep_granularity_fails_before_construction(source, monkeypatch, minutes):
    port, runner = source
    runner.subbars = rows(1, 60)
    runner.deep = {5: [(Bar(-1200, 100, 101, 99, 100, 1), minutes)]}
    forbid_construction(monkeypatch)
    with pytest.raises(ValueError, match="cached.*deep.*5"):
        backtest.run_backtest(port, "TEST")


def test_mixed_cache_preserves_coarse_history_and_compatible_fine_tail(source, monkeypatch):
    port, runner = source
    runner.subbars = rows(20, 2) + rows(1, 40, start=2400)
    created = capture_replay(monkeypatch)
    result = backtest.run_backtest(port, "TEST")
    assert result["bars"] == 4
    assert created[0].chains[2].bars == 20 and created[0].chains[5].bars == 8
    assert result["config"]["reproducibility"]["subbars_count"] == 42


def test_requested_htf_resolution_uses_explicit_preset_then_overrides(source, monkeypatch, tmp_path):
    port, runner = source
    runner.subbars = rows(20)
    preset_dir = tmp_path / "presets"
    preset_dir.mkdir()
    (preset_dir / "coarse.json").write_text(json.dumps({f"htf_tf_{n}": "20" for n in range(1, 6)}))
    result = backtest.run_backtest(port, "TEST", preset="coarse")
    assert result["bars"] == 4
    assert result["config"]["reproducibility"]["effective_config"]["base_inputs"]["htf_tf_1"] == "20"
    forbid_construction(monkeypatch)
    with pytest.raises(ValueError, match=r"cached history unavailable.*\[5\]"):
        backtest.run_backtest(port, "TEST", preset="coarse", inputs={"htf_tf_1": "5"})


def test_readiness_keeps_frozen_source_rows_when_live_cache_changes(source, monkeypatch):
    port, runner = source
    runner.subbars = rows(1, 60)
    frozen = backtest.freeze_replay_port(port, "TEST")
    runner.subbars = rows(20)
    result = backtest.run_backtest(frozen, "TEST")
    assert result["bars"] == 3
    forbid_construction(monkeypatch)
    with pytest.raises(ValueError, match=r"cached history unavailable.*\[2, 5\]"):
        backtest.run_backtest(port, "TEST")


def test_readiness_does_not_add_unrequested_ltf_requirements(source):
    port, runner = source
    runner.inputs_base = replace(runner.inputs_base, **{f"htf_tf_{n}": "20" for n in range(1, 6)})
    runner.subbars = rows(20)
    assert backtest.run_backtest(port, "TEST")["bars"] == 4


def test_unrequested_ltf_deep_rows_still_need_compatible_granularity_when_consumed(source, monkeypatch):
    port, runner = source
    runner.subbars = rows(20)
    runner.deep = {5: rows(20)}
    forbid_construction(monkeypatch)
    with pytest.raises(ValueError, match=r"cached.*deep.*5"):
        backtest.run_backtest(port, "TEST", inputs={f"htf_tf_{n}": "20" for n in range(1, 6)})


def test_native_job_reports_unsupported_cache_without_constructing_replay(source, monkeypatch):
    port, runner = source
    runner.subbars = rows(20)
    pending = []

    class DeferredThread:
        def __init__(self, *, target, **kwargs):
            self.target = target

        def start(self):
            pending.append(self.target)

    monkeypatch.setattr(backtest.threading, "Thread", DeferredThread)
    monkeypatch.setattr(backtest, "JOBS", {})
    forbid_construction(monkeypatch)
    job_id = backtest.start_job(port, {"asset": "TEST"})
    assert len(pending) == 1
    pending.pop()()
    job = backtest.JOBS[job_id]
    assert job["status"] == "error" and job["result"] is None
    assert "ValueError: TEST: cached history unavailable" in job["error"]
    assert "[2, 5]" in job["error"]
