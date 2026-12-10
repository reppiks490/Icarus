"""Backtests on the live engine's cached bars - the dashboard's Strategy Tester.

A backtest builds a fresh, isolated `AssetRunner` (in-memory journal) from a live runner's cached deep
history and sub-bars, replays them with the requested preset / inputs / fill mode / costs (no network,
seconds), and reports TradingView's Strategy Tester numbers (`metrics.tv_summary`), the equity /
drawdown / buy-and-hold curves, the List of Trades in TradingView's columns and a CSV in TradingView's
export format. Jobs run in a thread; results are kept in memory (`JOBS`).

Fill modes are the engine's: `real` (default - real prices, the honest number) and `chart` (Heikin Ashi
bar prices, TradingView's "Heikin Ashi bars" mode, for parity only).
"""
from __future__ import annotations

import csv
import copy
import hashlib
import io
import json
import math
import threading
import time
import uuid
from dataclasses import asdict, replace
from datetime import datetime
from typing import Any, Dict, List, Optional
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from .assets import normalize_chart_timeframe
from .calendar import get_calendar
from .emulator import Emulator
from .metrics import PERFORMANCE_ROWS, RISK_ROWS, TRADES_ROWS, Piece, tv_summary
from .pine.timeframe import Aggregator, Bar, tf_minutes
from .runtime import AssetRunner, Journal, RunnerConfig, _session_mode, resolve_inputs, validate_values
from .strategy.inputs import Inputs

JOBS: Dict[str, Dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()
_MAX_JOBS = 20
_CT = ZoneInfo("America/Chicago")


def _fmt_ct(ts: Optional[int]) -> str:
    return datetime.fromtimestamp(ts, _CT).strftime("%Y-%m-%d %H:%M") if ts else "Open"


def freeze_replay_port(port, symbol: str):
    """Capture one coherent source for a replay or a sequence of candidate trials.

    The returned shim owns copies of all configuration and immutable bar tuples.
    Reusing it never rereads the live runner or requests market/feed metadata.
    """
    symbol = symbol.upper()
    if getattr(port, "_replay_frozen", False):
        if symbol not in port.runners:
            raise ValueError(f"{symbol}: not present in the frozen replay source")
        return port
    src = port.runners[symbol]
    with src.lock:
        cfg = copy.deepcopy(src.cfg)
        spec = copy.deepcopy(src.spec)
        base = copy.deepcopy(getattr(src, "inputs_base", cfg.inputs))
        effective = copy.deepcopy(getattr(src, "inputs", base))
        preset = port.preset_for(src)
        htf = {tf_minutes(getattr(base, f"htf_tf_{n}")) for n in range(1, 6)}
        frozen = SimpleNamespace(
            spec=spec, cfg=cfg, inputs_base=base, inputs=effective,
            mintick=getattr(src, "mintick", spec.mintick), pts_scale=getattr(src, "pts_scale", 1.0),
            deep={m: tuple(rows) for m, rows in src.deep.items()}, subbars=tuple(src.subbars),
            T_w=getattr(src, "T_w", None), chains=tuple(getattr(src, "chains", htf | {2, 5})),
            lock=threading.RLock())
    return SimpleNamespace(runners={symbol: frozen}, base_dir=port.base_dir, profile=cfg.profile,
                           feeds={}, preset_for=lambda _: preset, _replay_frozen=True)


def _snapshot_hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _ensure_replay_timeframes(src, inputs: Inputs) -> None:
    """Require compatible source rows, not just allocated chain names.

    Keep the existing admission boundary for requested HTFs. Sub-bars are routed
    to every compatible chain by ``on_sub_bar``; deep rows only feed their own
    dictionary key. ``_push_deep`` does not check granularity, so every deep row
    routed to the new runner must pass here, even when other rows are sufficient.
    This checks source granularity, not session/window coverage or warmup depth.
    """
    requested = {tf_minutes(getattr(inputs, f"htf_tf_{n}")) for n in range(1, 6)}
    declared = set(src.chains) | {m for m, rows in src.deep.items() if rows}
    sub_minutes = set()
    for _, sub in src.subbars:
        if type(sub) is not int or sub <= 0:
            raise ValueError(f"{src.spec.symbol}: cached sub-bar source minutes must be positive integers; got {sub!r}")
        sub_minutes.add(sub)
    available = {m for m in requested & declared
                 if any(sub <= m and m % sub == 0 for sub in sub_minutes)}
    # AssetRunner always allocates the two LTF consumers too. Validate their deep
    # rows if present, without introducing a new requirement to populate them.
    for m, rows in src.deep.items():
        if m not in requested | {2, 5}:
            continue
        for _, sub in rows:
            if type(sub) is not int or sub <= 0 or sub > m or m % sub:
                raise ValueError(
                    f"{src.spec.symbol}: cached deep history for {m}m has incompatible source minutes {sub!r}; "
                    f"expected positive integer bars that divide {m}m"
                )
        if rows:
            available.add(m)
    missing = requested - available
    if missing:
        raise ValueError(f"{src.spec.symbol}: cached history unavailable for requested HTF minutes {sorted(missing)}; fetch compatible history first")


def _normalize_replay_policy(value: Any, symbol: str) -> dict:
    """Closed data policy. No callbacks, generated code, labels, or import names."""
    from .ascendancy.aura_worker import normalize_mechanism
    fields = {"schema_version", "role", "mechanism", "decision_rows", "score_to_position",
              "decision_start_at", "flatten_decision_at"}
    if type(value) is not dict or set(value) != fields:
        raise ValueError("replay policy requires exactly the closed policy fields")
    if value["schema_version"] != "icarus-native-weighted-sum-policy-v1" or value["role"] not in {"candidate", "baseline"}:
        raise ValueError("unsupported replay policy schema or role")
    policy = copy.deepcopy(value)
    policy["mechanism"] = normalize_mechanism(policy["mechanism"])
    rule = policy["score_to_position"]
    if type(rule) is not dict or set(rule) != {"deadband", "quantity"}:
        raise ValueError("score_to_position requires deadband and quantity")
    if type(rule["quantity"]) is not int or not 1 <= rule["quantity"] <= 1000:
        raise ValueError("replay quantity must be an integer from 1 to 1000")
    if type(rule["deadband"]) not in (int, float) or not math.isfinite(rule["deadband"]) or rule["deadband"] < 0:
        raise ValueError("replay deadband must be finite and nonnegative")
    for key in ("decision_start_at", "flatten_decision_at"):
        if type(policy[key]) is not int or not 0 <= policy[key] <= 253402300799:
            raise ValueError("replay policy clocks must be integer UTC seconds")
    if policy["decision_start_at"] >= policy["flatten_decision_at"]:
        raise ValueError("replay must declare a later liquidation decision")
    rows = policy["decision_rows"]
    if type(rows) is not list or not 1 <= len(rows) <= 512:
        raise ValueError("replay requires 1-512 label-free decisions")
    row_keys = {"sample_id", "instrument", "observed_at", "available_at", "local_received_at", "decision_at", "features"}
    ids, last = set(), -1
    for row in rows:
        if type(row) is not dict or set(row) != row_keys:
            raise ValueError("replay decisions require exact label-free fields")
        if (type(row["sample_id"]) is not str or not 1 <= len(row["sample_id"]) <= 128
                or not row["sample_id"].isprintable() or row["sample_id"] in ids or row["instrument"] != symbol):
            raise ValueError("replay decision identity is invalid or duplicated")
        ids.add(row["sample_id"])
        clocks = [row[k] for k in ("observed_at", "available_at", "local_received_at", "decision_at")]
        if any(type(t) is not int or not 0 <= t <= 253402300799 for t in clocks) or clocks != sorted(clocks):
            raise ValueError("replay features must be observed, available and received before decision")
        if not policy["decision_start_at"] <= row["decision_at"] < policy["flatten_decision_at"] or row["decision_at"] <= last:
            raise ValueError("replay decisions must be ordered, unique and precede liquidation")
        last = row["decision_at"]
        features = row["features"]
        if (type(features) is not dict or not 1 <= len(features) <= 8
                or not set(policy["mechanism"]["inputs"]) <= set(features)
                or any(type(k) is not str or not 1 <= len(k) <= 128 for k in features)
                or any(type(x) not in (int, float) or not math.isfinite(x) for x in features.values())):
            raise ValueError("replay features must bind finite declared mechanism inputs")
        try:
            score = math.fsum(policy["mechanism"]["weights"][name] * features[name]
                              for name in policy["mechanism"]["inputs"])
        except (OverflowError, ValueError) as error:
            raise ValueError("replay features produce a nonfinite weighted score") from error
        if not math.isfinite(score):
            raise ValueError("replay features produce a nonfinite weighted score")
    _snapshot_hash(policy)
    return policy


def _validate_policy_source(src, spec, policy, window_start, window_end) -> None:
    """Prove the complete one-minute source grid before any native invocation."""
    if (spec.calendar != "crypto" or spec.chart_type != "real" or spec.fill_on != "real"
            or spec.security_source != "standard" or src.deep):
        raise ValueError("closed replay requires real OHLC, the 24/7 calendar, standard prices and empty deep history")
    if (type(src.cfg.pts_ref_price) not in (int, float) or src.cfg.pts_ref_price != 0
            or type(src.pts_scale) not in (int, float) or src.pts_scale != 1
            or (src.cfg.fixed_pts_scale is not None
                and (type(src.cfg.fixed_pts_scale) not in (int, float) or src.cfg.fixed_pts_scale != 1))):
        raise ValueError("closed replay requires literal point scale 1")
    if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0
           for v in (src.mintick, spec.mintick, spec.multiplier, spec.capital)):
        raise ValueError("closed replay requires positive finite tick, multiplier and capital")
    if (type(spec.commission) not in (int, float) or not math.isfinite(spec.commission) or spec.commission < 0
            or type(spec.slippage_ticks) is not int or not 0 <= spec.slippage_ticks <= 1000000):
        raise ValueError("closed replay requires finite nonnegative costs and integer slippage ticks")
    span = tf_minutes(spec.chart_tf) * 60
    if span < 60 or span > 3600:
        raise ValueError("closed replay supports chart minutes from 1 to 60")
    if (type(window_start) is not int or type(window_end) is not int
            or window_start % span or window_end % span or window_start >= window_end):
        raise ValueError("closed replay window must use complete chart boundaries")
    rows = src.subbars
    if not 1 <= len(rows) <= 4096:
        raise ValueError("closed replay requires a bounded complete source grid")
    start = src.T_w if src.T_w is not None else rows[0][0].ts
    if type(start) is not int or start < 0 or start % span or start > window_start:
        raise ValueError("closed replay warmup must begin at a chart boundary")
    if (window_end - start) // 60 > 4096:
        raise ValueError("closed replay source grid exceeds 4096 bars")
    expected = list(range(start, window_end, 60))
    for b, sub in rows:
        if type(sub) is not int or sub != 1:
            raise ValueError("closed replay requires genuine one-minute source bars")
        if (type(b.ts) is not int or b.ts % 60
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in (b.o, b.h, b.l, b.c, b.v))
                or b.l <= 0 or not b.l <= b.o <= b.h or not b.l <= b.c <= b.h or b.v < 0):
            raise ValueError("closed replay source has invalid timestamp or OHLC geometry")
    if [b.ts for b, _ in rows] != expected:
        raise ValueError("closed replay source must match the complete ordered source grid, including liquidation")
    for clock in [policy["decision_start_at"], policy["flatten_decision_at"],
                  *(row["decision_at"] for row in policy["decision_rows"])]:
        if clock % span or not start + span <= clock <= window_end - span or clock < window_start:
            raise ValueError("every replay decision requires a complete chart boundary and next execution bar")


def _consumed_source_record(symbol: str, bar: Bar, minutes: int, chart_minutes: int) -> dict:
    return {"route": "chart", "symbol": symbol, "source_row_id": f"{symbol}:{bar.ts}:{minutes}",
            "source_row_sha256": _snapshot_hash({"bar": asdict(bar), "source_minutes": minutes}),
            "bar_open_at": bar.ts, "bar_end_at": bar.ts + minutes * 60,
            "source_minutes": minutes, "chart_minutes": chart_minutes}


class _WeightedSumReplayRunner(AssetRunner):
    """Native market emulator/aggregator with a fixed data-only decision rule."""

    def __init__(self, cfg, journal, policy):
        self.replay_policy = policy
        self._decisions, self._intents, self._fills, self._consumed, self._equity = [], [], [], [], []
        self._active_decision = None
        self._pending_intent = None
        self._decision_rows = {row["decision_at"]: row for row in policy["decision_rows"]}
        super().__init__(cfg, journal)
        self.em._set_intent_observer(self._capture_replay_intent)

    def _build_engine(self):
        self.chart_mode, self.chart_minutes = "minutes", tf_minutes(self.spec.chart_tf)
        self.chart_value, self.chart_seconds = self.chart_minutes, self.chart_minutes * 60
        self.cal = get_calendar("crypto")
        self.em = Emulator(self.spec.capital, self.spec.commission, self.mintick,
                           self.spec.multiplier, pyramiding=1, slippage_ticks=self.spec.slippage_ticks)
        self.chart_agg = Aggregator(self.chart_minutes, self.cal.bucket_start, self.cal.bucket_end)
        self.chains, self.htf_tfs, self.strat, self.ha = {}, [], None, None

    def _capture_replay_intent(self, value):
        decision = self._active_decision
        if decision is None:
            raise RuntimeError("native replay intent without a decision")
        intent = {"sequence": len(self._intents) + 1, "decision_sequence": decision["sequence"],
                  "decision_at": decision["decision_at"], "method": value["method"],
                  "args": copy.deepcopy(value["args"]), "native_intent": copy.deepcopy(value)}
        self._intents.append(intent)
        decision["emitted_intent_sequences"].append(intent["sequence"])
        self._pending_intent = intent

    def on_sub_bar(self, b, sub_minutes, live, record=True):
        super().on_sub_bar(b, sub_minutes, live, record)
        self._consumed.append(_consumed_source_record(self.symbol, b, sub_minutes, self.chart_minutes))

    def _on_chart_bar(self, real, live, *, time_close=None):
        if live:
            raise ValueError("closed replay policy cannot enter a live runner")
        self.bar_index += 1
        before = len(self.em.fills)
        self.em.process_bar(real, self.bar_index)
        for fill in self.em.fills[before:]:
            if self._pending_intent is None:
                raise RuntimeError("native replay fill without its retained intent")
            self._fills.append({"sequence": len(self._fills) + 1, **asdict(fill),
                                "intent_sequence": self._pending_intent["sequence"],
                                "decision_sequence": self._pending_intent["decision_sequence"]})
        self._pending_intent = None
        close_at = self.cal.bucket_end(real.ts, self.chart_minutes)
        self._equity.append({"chart_bar_index": self.bar_index, "chart_open_at": real.ts,
                             "chart_close_at": close_at, "mark": real.c, "equity": self.em.equity(real.c)})
        row = self._decision_rows.get(close_at)
        terminal = close_at == self.replay_policy["flatten_decision_at"]
        if row is None and not terminal:
            return
        mechanism, rule = self.replay_policy["mechanism"], self.replay_policy["score_to_position"]
        features = {name: row["features"][name] for name in mechanism["inputs"]} if row else {}
        score = math.fsum(mechanism["weights"][name] * features[name] for name in mechanism["inputs"]) if row else None
        if score is not None and not math.isfinite(score):
            raise ValueError("native replay mechanism returned nonfinite score")
        target = (rule["quantity"] if score > rule["deadband"] else -rule["quantity"] if score < -rule["deadband"] else 0) if row else 0
        decision = {"sequence": len(self._decisions) + 1, "symbol": self.symbol,
                    "sample_id": row["sample_id"] if row else None,
                    "terminal_reason": "preregistered_liquidation" if terminal else None,
                    "chart_bar_index": self.bar_index, "chart_open_at": real.ts,
                    "chart_close_at": close_at, "decision_at": close_at,
                    **{k: row[k] if row else None for k in ("observed_at", "available_at", "local_received_at")},
                    "consumed_features": features, "feature_row_sha256": _snapshot_hash(row) if row else None,
                    "score": score, "prior_position": self.em.position_size, "target_position": target,
                    "emitted_intent_sequences": []}
        self._decisions.append(decision)
        self._active_decision = decision
        entry_id = f"aura:{self.replay_policy['role']}:{self.symbol}"
        try:
            if target != self.em.position_size:
                if target:
                    self.em.entry(entry_id, 1 if target > 0 else -1, abs(target), comment="weighted_sum")
                else:
                    self.em.close(entry_id, comment="preregistered_liquidation" if terminal else "deadband")
        finally:
            self._active_decision = None

    def replay_evidence(self):
        if (len(self._decisions) != len(self._decision_rows) + 1 or self.em.open
                or self.em._pending_entries or self.em._pending_closes or self.em._exits):
            raise ValueError("native replay did not consume every decision and complete terminal liquidation")
        arrays = {"decisions": self._decisions, "intents": self._intents, "fills": self._fills,
                  "consumed_bars": self._consumed, "closed_trades": [asdict(t) for t in self.em.closed],
                  "equity_path": self._equity}
        mark = self.em.last_bar.c if self.em.last_bar else None
        return {"engine_id": "icarus-native-weighted-sum-replay-v1", "role": self.replay_policy["role"],
                "policy": self.replay_policy, "policy_sha256": _snapshot_hash(self.replay_policy), **arrays,
                "counts": {k: len(v) for k, v in arrays.items()},
                "hashes": {k: _snapshot_hash(v) for k, v in arrays.items()},
                "terminal": {"open_lots": [], "pending_entries": [], "pending_closes": [], "pending_exits": [],
                             "net_profit": self.em.netprofit, "equity": self.em.equity(mark), "mark": mark,
                             "mark_basis": "last completed real chart close"},
                "assumptions": {"processing_latency_seconds": 0, "fill_timing": "next native chart bar open",
                                "fees": "cash per contract per fill", "slippage": "adverse ticks already in fill prices",
                                "ohlc_path": "native nearest-extreme-first path; market-only orders",
                                "pulse_or_htf_features_consumed": False}}


def validate_backtest_params(params: Dict[str, Any]) -> Dict[str, Any]:
    """Validate before scheduling or replay; retain optional/default semantics."""
    out = copy.deepcopy(params)
    modes = {"fill_on": ("real", "chart"), "chart_type": ("real", "heikin_ashi"),
             "security_source": ("chart", "standard"), "session": ("rth", "eth")}
    if out.get("timeframe") in (None, ""):
        out.pop("timeframe", None)
    else:
        out["timeframe"] = normalize_chart_timeframe(out["timeframe"])
    numbers = ("slippage_ticks", "commission", "capital", "leverage", "window_start", "window_end")
    for key in ("preset", *modes, *numbers):
        value = out.get(key)
        if value is None or value == "":
            out.pop(key, None)
            continue
        if key == "preset":
            if not isinstance(value, str):
                raise ValueError("preset must be a string")
        elif key in modes:
            if not isinstance(value, str) or value not in modes[key]:
                raise ValueError(f"{key}: must be one of {modes[key]}")
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float, str)):
                raise ValueError(f"{key}: expected a finite number")
            try:
                number = float(value)
            except (ValueError, OverflowError):
                raise ValueError(f"{key}: expected a finite number") from None
            if not math.isfinite(number):
                raise ValueError(f"{key}: expected a finite number")
            if number < 0 or (key in ("capital", "leverage") and number == 0):
                raise ValueError(f"{key}: must be {'positive' if key in ('capital', 'leverage') else 'nonnegative'}")
            if key in ("slippage_ticks", "window_start", "window_end"):
                if not number.is_integer():
                    raise ValueError(f"{key}: expected a whole number")
                if key.startswith("window_") and number > 253402300799:
                    raise ValueError(f"{key}: timestamp is outside the supported calendar range")
                out[key] = int(number)
            else:
                out[key] = number
    if out.get("window_start") is not None and out.get("window_end") is not None and out["window_start"] > out["window_end"]:
        raise ValueError("window_start must not exceed window_end")
    if out.get("inputs") is None:
        out.pop("inputs", None)
    else:
        vals = out["inputs"]
        if not isinstance(vals, dict):
            raise ValueError("inputs must be an object")
        bad = set(vals) - set(Inputs.__dataclass_fields__)
        if bad:
            raise ValueError(f"unknown input names {sorted(map(str, bad))}")
        try:
            validate_values(vals)
        except OverflowError:
            raise ValueError("inputs must contain finite numbers") from None
    return out


def run_backtest(port, symbol: str, *, preset: Optional[str] = None, inputs: Optional[Dict[str, Any]] = None,
                 fill_on: Optional[str] = None, chart_type: Optional[str] = None, timeframe: Optional[str] = None,
                 security_source: Optional[str] = None, slippage_ticks: Optional[int] = None,
                 commission: Optional[float] = None, capital: Optional[float] = None, session: Optional[str] = None,
                 window_start: Optional[int] = None, window_end: Optional[int] = None, leverage: float = 50.0,
                 progress=None, replay_policy=None, capture_evidence: bool = False) -> Dict[str, Any]:
    """Report entries from start onward using only bars completed by end.

    Earlier bars retain strategy/position warmup state but their trades do not
    contribute to the reported equity. Open trades are marked at the last
    completed chart close; a partial final chart bar is not simulated.
    """
    if type(capture_evidence) is not bool or (capture_evidence and replay_policy is None):
        raise ValueError("native evidence requires an explicit closed replay policy")
    if replay_policy is not None and preset is not None:
        raise ValueError("closed replay uses frozen inputs, not a reread preset")
    policy = _normalize_replay_policy(replay_policy, symbol.upper()) if replay_policy is not None else None
    params = validate_backtest_params({"preset": preset, "inputs": inputs, "fill_on": fill_on, "chart_type": chart_type,
                                      "timeframe": timeframe, "security_source": security_source,
                                      "slippage_ticks": slippage_ticks, "commission": commission, "capital": capital,
                                      "session": session, "window_start": window_start, "window_end": window_end, "leverage": leverage})
    preset, inputs = params.get("preset"), params.get("inputs", {})
    fill_on, chart_type, session = params.get("fill_on"), params.get("chart_type"), params.get("session")
    timeframe, security_source = params.get("timeframe"), params.get("security_source")
    slippage_ticks, commission, capital = params.get("slippage_ticks"), params.get("commission"), params.get("capital")
    window_start, window_end, leverage = params.get("window_start"), params.get("window_end"), params.get("leverage", 50.0)
    port = freeze_replay_port(port, symbol)
    src: AssetRunner = port.runners[symbol.upper()]
    spec = replace(src.spec)
    preset_name = preset if preset is not None else port.preset_for(src)
    spec.preset = preset_name or None
    if preset is not None:
        inp, meta, sources = resolve_inputs(spec, port.base_dir, port.profile, preset_name or None, inputs or None)
    else:
        vals = copy.deepcopy(inputs or {})
        bad = set(vals) - set(src.inputs_base.to_dict())
        if bad:
            raise ValueError(f"unknown input names {sorted(bad)}")
        validate_values(vals)
        inp = replace(src.inputs_base, **vals)
        meta = {}
        sources = list(src.cfg.sources or []) + ["frozen source inputs"] + (["override"] if vals else [])
    if policy is None:
        _ensure_replay_timeframes(src, inp)
    if meta.get("chart_type") in ("real", "heikin_ashi"):
        spec.chart_type = meta["chart_type"]
    if meta.get("timeframe") not in (None, ""):
        spec.chart_tf = normalize_chart_timeframe(meta["timeframe"])
    if meta.get("security_source") in ("chart", "standard"):
        spec.security_source = meta["security_source"]
    if meta.get("fill_on") in ("real", "chart"):
        spec.fill_on = meta["fill_on"]
    if meta.get("slippage_ticks") is not None:
        spec.slippage_ticks = int(meta["slippage_ticks"])
    if meta.get("commission") is not None:
        spec.commission = float(meta["commission"])
    if meta.get("capital") is not None:
        spec.capital = float(meta["capital"])
    if meta.get("session") in ("rth", "eth") and spec.calendar == "cme":
        spec.session = meta["session"]
    if fill_on in ("real", "chart"):
        spec.fill_on = fill_on
    if chart_type in ("real", "heikin_ashi"):
        spec.chart_type = chart_type
    if timeframe:
        spec.chart_tf = timeframe
    if security_source in ("chart", "standard"):
        spec.security_source = security_source
    if slippage_ticks is not None:
        spec.slippage_ticks = int(slippage_ticks)
    if commission is not None:
        spec.commission = float(commission)
    if capital is not None:
        spec.capital = float(capital)
    if session in ("rth", "eth") and spec.calendar == "cme":
        spec.session = session
    requested_chart_minutes = tf_minutes(spec.chart_tf)
    source_chart_minutes = tf_minutes(src.spec.chart_tf)
    if requested_chart_minutes != source_chart_minutes:
        if not src.subbars:
            raise ValueError(f"{src.spec.symbol}: no cached sub-bars are available to rebuild a {spec.chart_tf} chart")
        compatible = [(b, int(sub)) for b, sub in src.subbars
                      if int(sub) <= requested_chart_minutes and requested_chart_minutes % int(sub) == 0]
        if not compatible:
            have = sorted({int(sub) for _, sub in src.subbars})
            raise ValueError(
                f"{src.spec.symbol}: cached source bars {have}m cannot be losslessly rebuilt as "
                f"{spec.chart_tf}; load 1-minute history first"
            )

    if policy is not None:
        _validate_policy_source(src, spec, policy, window_start, window_end)
    cfg = RunnerConfig(spec=spec, inputs=inp, warmup_bars=src.cfg.warmup_bars, sources=sources, profile=port.profile,
                       preset=preset_name or None, pts_ref_price=src.cfg.pts_ref_price,
                       fixed_pts_scale=src.pts_scale, mintick=src.mintick, scale_known_at=src.cfg.scale_known_at)
    journal = Journal(":memory:")
    try:
        r = _WeightedSumReplayRunner(cfg, journal, policy) if policy is not None else AssetRunner(cfg, journal)
        path: List[List[float]] = []
        real_closes: List[float] = []
        orig = r._on_chart_bar
        closed_seen = 0
        realized = 0.0
        replayed = 0
        boundary_state = None
        chart_bar_times = []

        def included(ts: int) -> bool:
            return (window_start is None or ts >= window_start) and (window_end is None or ts <= window_end)

        def hooked(real: Bar, live: bool) -> None:
            nonlocal closed_seen, realized, replayed, boundary_state
            if window_end is not None and r.cal.bucket_end(real.ts, r.chart_minutes) > window_end:
                return
            if window_start is not None and boundary_state is None and real.ts >= window_start:
                boundary_state = {"open_lots": len(r.em.open),
                                  "pending_entries": len(r.em._pending_entries),
                                  "pending_closes": len(r.em._pending_closes),
                                  "pending_exits": len(r.em._exits)}
            orig(real, live)
            chart_bar_times.append([r.bar_index, real.ts])
            for t in r.em.closed[closed_seen:]:
                if included(t.entry_ts):
                    realized += t.profit
            closed_seen = len(r.em.closed)
            if included(real.ts):
                upl = sum(t.direction * (real.c - t.entry_price) * t.qty * r.em.contract_size - r.em.commission * t.qty
                          for t in r.em.open if included(t.entry_ts))
                path.append([real.ts, r.em.equity(real.c) if policy is not None else spec.capital + realized + upl])
                real_closes.append(real.c)
            replayed += 1
            if progress and replayed % 100 == 0:
                progress(replayed)
        r._on_chart_bar = hooked                                   # type: ignore[assignment]
        # replay the live runner's cached history: deep native bars, then every sub-bar since T_w
        deep, subs = src.deep, src.subbars
        for m, rows in deep.items():
            ch = r.chains.get(m)
            if ch:
                for b, sub in rows:
                    if window_end is not None and r.cal.bucket_end(b.ts, sub) > window_end:
                        continue
                    r._push_deep(ch, b, sub)
        for b, sub in subs:
            if window_end is not None and r.cal.bucket_end(b.ts, sub) > window_end:
                continue
            r.on_sub_bar(b, sub, live=False, record=False)
        r.warm = True

        # trades -> TradingView pieces
        closed_all = list(r.em.closed)
        pieces: List[Piece] = []
        for k, t in enumerate(closed_all, 1):
            if not included(t.entry_ts):
                continue
            pieces.append(Piece(no=k, direction=t.direction, qty=t.qty, entry_ts=t.entry_ts, entry_px=t.entry_price, exit_ts=t.exit_ts, exit_px=t.exit_price,
                                exit_signal=t.exit_comment, pnl=t.profit, commission=r.em.commission * t.qty * 2.0, runup=t.runup, drawdown=t.drawdown,
                                bars=t.bars, entry_id=t.entry_id, lot_id=t.lot_id, entry_qty=t.entry_qty,
                                entry_bar=t.entry_bar, exit_bar=t.exit_bar))
        mark = real_closes[-1] if real_closes else None
        open_pieces: List[Piece] = []
        for k, t in enumerate(r.em.open, len(closed_all) + 1):
            if not included(t.entry_ts):
                continue
            upl = (t.direction * (mark - t.entry_price) * t.qty * r.em.contract_size - r.em.commission * t.qty) if mark is not None else 0.0
            open_pieces.append(Piece(no=k, direction=t.direction, qty=t.qty, entry_ts=t.entry_ts, entry_px=t.entry_price, exit_ts=None, exit_px=None,
                                     exit_signal="Open", pnl=upl, commission=r.em.commission * t.qty,
                                     runup=max(0.0, t.direction * (t.best - t.entry_price) * t.qty * r.em.contract_size - r.em.commission * t.qty),
                                     drawdown=min(0.0, t.direction * (t.worst - t.entry_price)) * t.qty * r.em.contract_size - r.em.commission * t.qty,
                                     bars=(r.bar_index - t.entry_bar), entry_id=t.entry_id, lot_id=t.seq, entry_qty=t.qty_orig,
                                     entry_bar=t.entry_bar, exit_bar=-1))
        bars_n = len(path)
        bt_start = path[0][0] if path else None
        bt_end = r.cal.bucket_end(int(path[-1][0]), r.chart_minutes) if path else None
        path_w = path
        summary = tv_summary(pieces, open_pieces, initial_capital=spec.capital, point_value=r.em.contract_size,
                             backtest_start=bt_start, backtest_end=bt_end,
                             first_close=(real_closes[0] if real_closes else None), last_close=mark, leverage=leverage,
                             equity_path=[(int(t), e) for t, e in path_w] or None)
        # curves
        eq_curve = [[int(t), round(e, 2)] for t, e in path_w]
        peak = spec.capital; dd_curve = []
        for t, e in path_w:
            peak = max(peak, e); dd_curve.append([int(t), round(e - peak, 2)])
        bh_curve = []
        if real_closes and path_w:
            first_close = real_closes[0]
            qty = int(spec.capital // (first_close * r.em.contract_size)) if first_close * r.em.contract_size > 0 else 0
            for (t, _), c in zip(path_w, real_closes):
                bh_curve.append([int(t), round(spec.capital + (c - first_close) * r.em.contract_size * qty, 2)])
        rows = {
            "performance": [_row(summary, k, label, kind) for k, label, kind in PERFORMANCE_ROWS],
            "trades": [_row(summary, k, label, kind) for k, label, kind in TRADES_ROWS],
            "risk": [_row(summary, k, label, kind) for k, label, kind in RISK_ROWS],
        }
        trades = _trade_rows(pieces, open_pieces, r.em.contract_size)
        source_config = {"spec": asdict(src.spec), "runner_config": asdict(src.cfg),
                         "base_inputs": src.inputs_base.to_dict(), "effective_inputs": src.inputs.to_dict(),
                         "mintick": src.mintick, "pts_scale": src.pts_scale, "T_w": src.T_w}
        effective_config = {"spec": asdict(spec), "base_inputs": inp.to_dict(), "effective_inputs": r.inputs.to_dict(),
                            "mintick": r.mintick, "pts_scale": r.pts_scale, "window_start": window_start,
                            "window_end": window_end, "leverage": leverage}
        literal_scale = src.cfg.pts_ref_price == 0 and src.pts_scale == 1.0
        scale_known_at = src.cfg.scale_known_at
        historical_scale_asof_valid = literal_scale or (
            type(scale_known_at) is int and scale_known_at > 0
            and window_start is not None and scale_known_at <= window_start)
        reproducibility = {
            "source_config": source_config, "effective_config": effective_config,
            "source_config_sha256": _snapshot_hash(source_config), "effective_config_sha256": _snapshot_hash(effective_config),
            "subbars_sha256": _snapshot_hash([(asdict(b), sub) for b, sub in subs]),
            "deep_sha256": _snapshot_hash({m: [(asdict(b), sub) for b, sub in rows] for m, rows in deep.items()}),
            "subbars_count": len(subs), "deep_counts": {str(m): len(rows) for m, rows in deep.items()},
            "scale_source": "literal points (no reference scaling)" if literal_scale else "frozen source scale",
            "scale_known_at": scale_known_at,
            "chart_bar_times": chart_bar_times,
            "chart_bar_times_sha256": _snapshot_hash(chart_bar_times),
            "historical_scale_asof_valid": historical_scale_asof_valid,
            "scale_caveat": (None if historical_scale_asof_valid else
                             "The frozen source scale was not recorded before the scored window. Collect forward history after scale initialization; reproducibility alone is not historical validity."),
        }
        result = {
            "asset": r.symbol, "bars": bars_n, "config": {
                "preset": preset_name, "fill_on": spec.fill_on, "chart_type": spec.chart_type,
                "security_source": spec.security_source, "slippage_ticks": spec.slippage_ticks,
                "commission": spec.commission, "capital": spec.capital, "session": _session_mode(r.cal), "tf": r.chart_minutes,
                "point_value": r.em.contract_size,
                "continuous_symbol": spec.tv_symbol if spec.kind == "futures" else None,
                "provider_symbol": spec.ticker,
                "contract_policy": "continuous_only" if spec.kind == "futures" else "not_applicable",
                "overrides": inputs or {}, "sources": sources, "leverage": leverage,
                "window_start": window_start, "window_end": window_end, "pts_scale": r.pts_scale,
                "window_boundary": boundary_state,
                "window_boundary_clean": (boundary_state is not None and not any(boundary_state.values())) if window_start is not None else None,
                "historical_scale_asof_valid": historical_scale_asof_valid, "reproducibility": reproducibility,
            },
            "range": {"start": bt_start, "end": bt_end, "first_trade": (pieces[0].entry_ts if pieces else None), "last_trade": (pieces[-1].exit_ts if pieces else None)},
            "summary": summary, "rows": rows, "trades": trades, "equity": eq_curve, "drawdown": dd_curve, "buy_hold": bh_curve,
            "csv": trades_csv(trades), "sources": sources,
        }

        native_replay = r.replay_evidence() if policy is not None else None
        if policy is not None:
            _snapshot_hash(result["summary"])  # A nonfinite native metric is an operational error.
        if capture_evidence:
            result["native_replay"] = native_replay
        return result
    finally:
        journal.con.close()


def _row(summary, key, label, kind):
    v = summary.get(key, {"all": None, "long": None, "short": None})
    pct = summary.get(key + "_pct") if kind == "$%" else None
    return {"key": key, "label": label, "kind": kind, "all": v.get("all"), "long": v.get("long"), "short": v.get("short"),
            "all_pct": (pct or {}).get("all"), "long_pct": (pct or {}).get("long"), "short_pct": (pct or {}).get("short")}


def _trade_rows(pieces: List[Piece], open_pieces: List[Piece], point_value: float) -> List[Dict[str, Any]]:
    out = []
    cum = 0.0
    for p in sorted(pieces, key=lambda p: (p.exit_ts, p.no)):
        cum += p.pnl
        notional = p.entry_px * p.qty * point_value
        out.append({"no": p.no, "lot_id": p.lot_id, "entry_qty": p.entry_qty, "entry_bar": p.entry_bar, "exit_bar": p.exit_bar, "type": ("long" if p.direction > 0 else "short"), "entry_ts": p.entry_ts, "entry_px": p.entry_px, "entry_signal": p.entry_id or ("Long" if p.direction > 0 else "Short"),
                    "exit_ts": p.exit_ts, "exit_px": p.exit_px, "exit_signal": p.exit_signal, "qty": p.qty, "value": notional, "pnl": p.pnl,
                    "return_pct": (p.pnl / notional * 100.0) if notional else None, "commission": p.commission,
                    "runup": p.runup, "runup_pct": (p.runup / notional * 100.0) if notional and p.runup is not None else None,
                    "drawdown": p.drawdown, "drawdown_pct": (p.drawdown / notional * 100.0) if notional and p.drawdown is not None else None,
                    "cum_pnl": cum, "bars": p.bars, "open": False})
    for p in open_pieces:
        notional = p.entry_px * p.qty * point_value
        out.append({"no": p.no, "lot_id": p.lot_id, "entry_qty": p.entry_qty, "entry_bar": p.entry_bar, "exit_bar": p.exit_bar, "type": ("long" if p.direction > 0 else "short"), "entry_ts": p.entry_ts, "entry_px": p.entry_px, "entry_signal": p.entry_id or ("Long" if p.direction > 0 else "Short"),
                    "exit_ts": None, "exit_px": None, "exit_signal": "Open", "qty": p.qty, "value": notional, "pnl": p.pnl,
                    "return_pct": (p.pnl / notional * 100.0) if notional else None, "commission": p.commission,
                    "runup": p.runup, "runup_pct": (p.runup / notional * 100.0) if notional and p.runup is not None else None,
                    "drawdown": p.drawdown, "drawdown_pct": (p.drawdown / notional * 100.0) if notional and p.drawdown is not None else None,
                    "cum_pnl": cum + p.pnl, "bars": p.bars, "open": True})
    return out


def _px(v: float) -> str:
    return f"{v:.6f}".rstrip("0").rstrip(".")


def trades_csv(rows: List[Dict[str, Any]]) -> str:
    """TradingView's List-of-Trades export layout (exit row then entry row per trade, Chicago time)."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["Trade number", "Type", "Date and time", "Signal", "Price USD", "Size (qty)", "Size (value)", "Net PnL USD", "Return %", "Commission USD",
                "Favorable excursion USD", "Favorable excursion %", "Adverse excursion USD", "Adverse excursion %", "Cumulative PnL USD", "Cumulative PnL %", "Duration (bars)"])
    for r in rows:
        common = [r["qty"], f"{r['value']:.0f}", f"{r['pnl']:.0f}", f"{(r['return_pct'] or 0):.2f}", f"{r['commission']:.0f}",
                  f"{(r['runup'] or 0):.0f}", f"{(r['runup_pct'] or 0):.2f}", f"{(r['drawdown'] or 0):.0f}", f"{(r['drawdown_pct'] or 0):.2f}",
                  f"{r['cum_pnl']:.0f}", "", r["bars"]]
        w.writerow([r["no"], f"Exit {r['type']}", _fmt_ct(r["exit_ts"]), r["exit_signal"], (_px(r["exit_px"]) if r["exit_px"] is not None else "—")] + common)
        w.writerow([r["no"], f"Entry {r['type']}", _fmt_ct(r["entry_ts"]), r["entry_signal"], _px(r["entry_px"])] + common)
    return buf.getvalue()


def start_job(port, params: Dict[str, Any]) -> str:
    params = validate_backtest_params(params)
    job_id = uuid.uuid4().hex[:12]
    job = {"id": job_id, "status": "running", "progress": 0, "started": time.time(), "params": params, "result": None, "error": None}
    with _JOBS_LOCK:
        JOBS[job_id] = job
        if len(JOBS) > _MAX_JOBS:
            for old in sorted(JOBS.values(), key=lambda j: j["started"])[: len(JOBS) - _MAX_JOBS]:
                JOBS.pop(old["id"], None)

    def run():
        try:
            res = run_backtest(port, params["asset"], preset=params.get("preset"), inputs=params.get("inputs"), fill_on=params.get("fill_on"),
                               chart_type=params.get("chart_type"), timeframe=params.get("timeframe"),
                               security_source=params.get("security_source"), slippage_ticks=params.get("slippage_ticks"), commission=params.get("commission"),
                               capital=params.get("capital"), session=params.get("session"), window_start=params.get("window_start"),
                               window_end=params.get("window_end"), leverage=float(params.get("leverage") or 50.0),
                               progress=lambda n: job.__setitem__("progress", n))
            job["result"] = res
            job["status"] = "done"
        except Exception as ex:                                # reported to the caller, never raised in the thread
            job["error"] = f"{type(ex).__name__}: {ex}"
            job["status"] = "error"
        job["finished"] = time.time()
    threading.Thread(target=run, daemon=True, name=f"backtest-{job_id}").start()
    return job_id
