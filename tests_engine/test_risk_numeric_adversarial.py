from datetime import datetime, timezone
import pytest
from icarus_futures.orders import Intent
from icarus_futures.risk import PortfolioState, RiskGovernor, RiskConfig

NOW = datetime(2026, 12, 3, 14, tzinfo=timezone.utc)
NAN, INF = float("nan"), float("inf")

def state(**overrides):
    values = dict(marks={"MNQZ26": 20000.0, "ESZ26": 6000.0},
                  data_age_s={"MNQZ26": 1.0, "ESZ26": 1.0})
    values.update(overrides)
    return PortfolioState(**values)

def intent(side="BUY", qty=1):
    return Intent("offline", "MNQZ26", side, qty, "MARKET")

@pytest.mark.parametrize("age", [NAN, -INF, -1.0, True])
def test_invalid_age_cannot_admit_risk(age):
    d = RiskGovernor().evaluate(intent(), state(data_age_s={"MNQZ26": age}), NOW)
    assert not d.allowed and "INVALID_DATA_AGE" in d.codes

@pytest.mark.parametrize("price", [NAN, INF, -INF, 0.0, -20000.0, True])
def test_invalid_mark_cannot_admit_risk(price):
    d = RiskGovernor().evaluate(intent(), state(marks={"MNQZ26": price}), NOW)
    assert not d.allowed and "INVALID_MARK" in d.codes

def test_other_position_requires_its_own_mark():
    d = RiskGovernor().evaluate(intent(), state(positions={"ESZ26": 1}, marks={"MNQZ26": 20000}), NOW)
    assert not d.allowed and "NO_PRICE" in d.codes

@pytest.mark.parametrize("field,value", [
    ("pnl_today", NAN), ("pnl_today", INF), ("equity", NAN),
    ("equity_peak", INF), ("pnl_history", [NAN]), ("pnl_history", [INF]),
    ("vol_ratio", {"MNQZ26": NAN}), ("vol_ratio", {"MNQZ26": -1.0}),
])
def test_invalid_risk_state_cannot_admit_risk(field,value):
    d = RiskGovernor().evaluate(intent(), state(**{field:value}), NOW)
    assert not d.allowed and "INVALID_RISK_STATE" in d.codes

@pytest.mark.parametrize("side,qty", [("UNKNOWN", 1), ("BUY", 0), ("SELL", -1), ("BUY", 1.5), ("BUY", True)])
def test_malformed_intent_cannot_be_accepted(side,qty):
    d = RiskGovernor().evaluate(intent(side,qty), state(), NOW)
    assert not d.allowed and "INVALID_INTENT" in d.codes

def test_invalid_existing_position_cannot_admit_risk():
    d = RiskGovernor().evaluate(intent(), state(positions={"ESZ26": NAN}), NOW)
    assert not d.allowed and "INVALID_POSITION" in d.codes

def test_valid_reduction_preserved_when_market_data_unavailable():
    d = RiskGovernor().evaluate(intent("SELL"), state(positions={"MNQZ26": 2}, paused=True, marks={}, data_age_s={}), NOW)
    assert d.allowed and d.reducing

def test_invalid_side_cannot_masquerade_as_risk_reduction():
    d = RiskGovernor().evaluate(intent("UNKNOWN"), state(positions={"MNQZ26": 2}, paused=True), NOW)
    assert not d.allowed and "INVALID_INTENT" in d.codes

def test_regular_valid_trade_unchanged():
    assert RiskGovernor().evaluate(intent(), state(), NOW).allowed

@pytest.mark.parametrize("field,value", [("max_gross_notional", NAN), ("max_data_age_s", INF), ("daily_loss_limit", NAN), ("rolling_days", 0), ("max_full_equiv", {"NQ": NAN}), ("max_cluster_notional", {"equity_index": NAN})])
def test_invalid_config_cannot_admit_risk(field,value):
    d = RiskGovernor(RiskConfig(**{field:value})).evaluate(intent(), state(), NOW)
    assert not d.allowed and "INVALID_RISK_CONFIG" in d.codes

@pytest.mark.parametrize("age,mark", [(NAN, 20000.0), (1.0, NAN), (1.0, -1.0)])
def test_rejected_intent_never_reaches_simulated_venue(tmp_path, age, mark):
    from icarus_futures.engine import ExecutionEngine
    from icarus_futures.venue import SimVenue
    from icarus_futures.journal import Journal
    venue = SimVenue()
    venue.mark("MNQZ26", 20000.0)
    engine = ExecutionEngine(venue, RiskGovernor(), Journal(str(tmp_path / "journal.jsonl")), mode="SIM")
    engine.state.marks["MNQZ26"] = mark
    engine.state.data_age_s["MNQZ26"] = age
    result = engine.submit(intent(), NOW)
    assert result["status"] == "VETOED"
    assert len(venue._orders) == 0
    assert engine.book.positions == {}
    events = engine.journal.replay()
    assert events[-1]["kind"] == "intent"
    assert not events[-1]["payload"]["decision"]["allowed"]

def test_rejected_invalid_cross_contract_mark_never_uses_another_price():
    d = RiskGovernor().evaluate(intent(), state(positions={"ESZ26": 1}, marks={"MNQZ26": 20000.0, "ESZ26": NAN}), NOW)
    assert not d.allowed and "INVALID_MARK" in d.codes
