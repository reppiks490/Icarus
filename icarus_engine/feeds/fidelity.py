"""Simulation fidelity, tagged against the data that actually backs it.

A backtest may only claim what its input contains.  This module maps every data
schema to a small set of **orthogonal** capabilities, then checks a simulation
feature against the capabilities it needs:

    sub_bar_timing  the data resolves inside a bar
    trade_prints    individual (or aggregated) trade prints are present
    book_depth      resting bid/ask depth is present (L2)
    order_ids       per-order identity is present (L3/MBO)

Orthogonal flags matter: aggregated trade tapes contain trade prints but no book
depth, and a 1-second bar series has sub-bar timing but no trades.  A single
linear "resolution rank" would have to lie about one of them.  ``resolution_rank``
is retained only for display and ordering.

The tag is a statement about resolution, not a quality score, and grants no
authority.
"""
from __future__ import annotations

from typing import Iterable

__all__ = [
    "FidelityError",
    "SCHEMA_RESOLUTION",
    "RESOLUTIONS",
    "RESOLUTION_RANK",
    "CAPABILITIES",
    "SIMULATION_REQUIREMENTS",
    "bar_capabilities",
    "fidelity_tag",
    "replay_fidelity",
    "require_fidelity",
    "schema_fidelity",
]

_MINUTES_PER_DAY = 1440

RESOLUTIONS = {
    "bars_daily": {
        "rank": 0,
        "capabilities": {"sub_bar_timing": False, "trade_prints": False, "book_depth": False, "order_ids": False},
    },
    "bars_intraday": {
        "rank": 1,
        "capabilities": {"sub_bar_timing": False, "trade_prints": False, "book_depth": False, "order_ids": False},
    },
    "bars_1s": {
        "rank": 2,
        "capabilities": {"sub_bar_timing": True, "trade_prints": False, "book_depth": False, "order_ids": False},
    },
    "aggregate_trades": {
        "rank": 2,
        "capabilities": {"sub_bar_timing": True, "trade_prints": True, "book_depth": False, "order_ids": False},
    },
    "tick_trades": {
        "rank": 3,
        "capabilities": {"sub_bar_timing": True, "trade_prints": True, "book_depth": False, "order_ids": False},
    },
    "l2_book": {
        "rank": 4,
        "capabilities": {"sub_bar_timing": True, "trade_prints": False, "book_depth": True, "order_ids": False},
    },
    "l3_book": {
        "rank": 5,
        "capabilities": {"sub_bar_timing": True, "trade_prints": True, "book_depth": True, "order_ids": True},
    },
}

RESOLUTION_RANK = {name: spec["rank"] for name, spec in RESOLUTIONS.items()}
CAPABILITIES = {name: dict(spec["capabilities"]) for name, spec in RESOLUTIONS.items()}

SCHEMA_RESOLUTION = {
    "ohlcv-1d": "bars_daily",
    "ohlcv-1h": "bars_intraday",
    "ohlcv-1m": "bars_intraday",
    "ohlcv-1s": "bars_1s",
    "trades": "tick_trades",
    "aggregate_trades": "aggregate_trades",
    "mbp-10": "l2_book",
    "mbo": "l3_book",
}

# Every capability a simulation feature needs.  Empty means a close-only replay.
SIMULATION_REQUIREMENTS = {
    "close_only_backtest": {},
    "intrabar_stop_target": {"sub_bar_timing": True},
    "intrabar_path": {"sub_bar_timing": True},
    "trade_flow_slippage": {"trade_prints": True},
    "adverse_selection": {"trade_prints": True, "book_depth": True},
    "book_pressure": {"book_depth": True},
    "queue_position": {"order_ids": True},
}


class FidelityError(ValueError):
    """Raised when a schema or simulation feature cannot be tagged honestly."""


def bar_capabilities(
    provider: str,
    granularities_seconds: Iterable[int],
    *,
    transport: str,
    status: str,
    network: bool = True,
    delay: str = "not_attested",
    requires_configuration: Iterable[str] = (),
    attests: str | None = None,
    notes: str | None = None,
) -> dict:
    """Describe a bar-only feed from the bar lengths its adapter can request.

    Bars are bars: they resolve at their own boundary and carry no trade prints,
    resting depth or order identity, so every capability is False and no schema
    is invented.  Resolution is ``bars_daily`` when the finest declared bar is a
    day or coarser, else ``bars_intraday``.  The dict describes the adapter's own
    interval table; it does not attest provider entitlement, freshness, bar
    finality, or that a request will succeed, which is why a network adapter is
    ``DECLARED`` rather than ``ACTIVE``.  Only a locally verified corpus (the
    file history hub) may report ``ACTIVE``.
    """
    minutes: set[int] = set()
    for value in granularities_seconds:
        seconds = int(value)
        if seconds != value or seconds <= 0 or seconds % 60:
            raise FidelityError(f"bar granularity {value!r} is not a positive whole minute")
        minutes.add(seconds // 60)
    ordered = sorted(minutes)
    requires = sorted({str(name) for name in requires_configuration})
    out = {
        "provider": str(provider),
        "kind": "bar_only",
        "transport": str(transport),
        "network": bool(network),
        "interpolated_ticks": False,
        "bar_only": True,
        "granularities_minutes": ordered,
        "status": str(status),
        "resolution": None,
        "capabilities": {},
        "attests": str(attests) if attests else "declared bar lengths only; no entitlement, freshness, or bar finality",
        "delay": str(delay),
    }
    if requires:
        out["requires_configuration"] = requires
    if notes:
        out["notes"] = str(notes)
    if not ordered:
        return out
    finest = ordered[0]
    resolution = "bars_daily" if finest >= _MINUTES_PER_DAY else "bars_intraday"
    out.update(
        {
            "resolution": resolution,
            "finest_granularity_minutes": finest,
            "capabilities": dict(CAPABILITIES[resolution]),
        }
    )
    return out


def schema_fidelity(schemas=None) -> dict[str, dict]:
    """Fidelity tags for all known schemas, or for one schema / explicit list."""
    if isinstance(schemas, str):
        schemas = [schemas]
    keys = SCHEMA_RESOLUTION if schemas is None else schemas
    return {str(schema).strip().lower(): fidelity_tag(schema) for schema in keys}


def fidelity_tag(schema: str, simulation: str | None = None) -> dict:
    """Describe the fidelity of ``schema`` and whether ``simulation`` fits it.

    Unknown schemas and unknown simulation features fail closed: silently treating
    them as bars would understate what the data supports, and silently treating
    them as tick data would overstate it.
    """
    key = str(schema or "").strip().lower()
    if key in RESOLUTIONS:
        # A caller that only knows the data's resolution (an arbitrary price grid,
        # for example) may name it directly instead of inventing a finer schema.
        resolution = key
    elif key in SCHEMA_RESOLUTION:
        resolution = SCHEMA_RESOLUTION[key]
    else:
        raise FidelityError(f"unknown data schema {schema!r}")
    tag = {
        "schema": key,
        "resolution": resolution,
        "resolution_rank": RESOLUTION_RANK[resolution],
        "capabilities": dict(CAPABILITIES[resolution]),
        "authority": "fidelity_tag_only",
    }
    if simulation is None:
        return tag

    feature = str(simulation).strip().lower()
    if feature not in SIMULATION_REQUIREMENTS:
        raise FidelityError(f"unknown simulation feature {simulation!r}")
    requirements = dict(SIMULATION_REQUIREMENTS[feature])
    supported = all(tag["capabilities"].get(capability) is True for capability in requirements)
    tag.update(
        {
            "simulation": feature,
            "requirements": requirements,
            "supported": supported,
            "exceeds_resolution": not supported,
        }
    )
    return tag


def replay_fidelity(chart_minutes: int, source_minutes: Iterable[int]) -> dict:
    """Tag a bar replay from the chart bar and the source granularities it consumes.

    A backtest fills stops and limits along an **assumed** OHLC leg path between
    bars; that path is a model, not evidence.  The tag therefore never claims
    sub-bar timing for bar data.  It records the finest series the replay was
    offered, whether that series is finer than the simulated chart bar, and the
    fill-path assumption separately, so a reader can tell an intraday replay
    stepped by 1-minute bars from one that only ever saw its own chart bars.
    """
    if isinstance(chart_minutes, bool) or not isinstance(chart_minutes, (int, float)):
        raise FidelityError("chart minutes must be a positive whole number")
    try:
        chart = int(chart_minutes)
    except (TypeError, ValueError, OverflowError):
        raise FidelityError("chart minutes must be a positive whole number") from None
    if chart != chart_minutes or chart <= 0:
        raise FidelityError("chart minutes must be a positive whole number")
    raw = list(source_minutes)
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in raw):
        raise FidelityError("source granularities must be positive whole minutes")
    try:
        values = [int(value) for value in raw]
    except (TypeError, ValueError, OverflowError):
        raise FidelityError("source granularities must be positive whole minutes") from None
    if any(float(value) != whole or whole <= 0 for value, whole in zip(raw, values)):
        raise FidelityError("source granularities must be positive whole minutes")
    minutes = sorted(set(values))
    if not minutes:
        raise FidelityError("a replay needs at least one positive source granularity")
    if minutes[-1] > chart:
        raise FidelityError(f"source granularity {minutes[-1]}m is coarser than the {chart}m chart bar")
    if any(chart % minute for minute in minutes):
        bad = next(minute for minute in minutes if chart % minute)
        raise FidelityError(f"source granularity {bad}m does not divide the {chart}m chart bar")
    finest = minutes[0]
    resolution = "bars_daily" if finest >= _MINUTES_PER_DAY else "bars_intraday"
    return {
        "schema": resolution,
        "resolution": resolution,
        "finest_source_minutes": finest,
        "chart_minutes": chart,
        "source_minutes": minutes,
        "sub_bar_steps": any(minute < chart for minute in minutes),
        "intrabar_path": "assumed_ohlc_legs",
        "assumption": "fills between source bars follow an assumed OHLC leg path; the data does not attest that path",
        "capabilities": dict(CAPABILITIES[resolution]),
        "supported_simulations": {
            name: fidelity_tag(resolution, name)["supported"] for name in SIMULATION_REQUIREMENTS
        },
        "authority": "fidelity_tag_only",
    }


def require_fidelity(schema: str, simulation: str) -> dict:
    """Return a tag or raise when the simulation exceeds the data's capabilities."""
    tag = fidelity_tag(schema, simulation)
    if not tag["supported"]:
        missing = sorted(
            capability for capability, needed in tag["requirements"].items()
            if needed and not tag["capabilities"].get(capability)
        )
        raise FidelityError(
            f"simulation {simulation!r} requires {', '.join(missing)} data, "
            f"but {schema!r} provides {tag['resolution']}"
        )
    return tag
