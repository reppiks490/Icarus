"""Liquidity topology that keeps true depth distinct from proxies."""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from .contracts import authority_flags, parse_utc
from ..feeds.fidelity import fidelity_tag, require_fidelity


def _finite(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be numeric")
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(f"{field} must be finite")
    return out


def liquidity_topology(
    evidence: Sequence[Mapping[str, Any]],
    *,
    asset: str,
    as_of: str,
    price_grid: Sequence[float],
    simulation: str | None = None,
) -> dict[str, Any]:
    """Build liquidity topology, optionally enforcing a simulation's fidelity.

    Two or more observed depth levels are tagged L2 (MBP-10).  A single observed
    depth number is still reported as observed depth, but one level is not a
    two-sided book, so it is tagged at bar resolution and a book-depth or queue
    simulation raises instead of riding on it.  Proxy-only topology is bar-derived
    and refuses those simulations for the same reason.
    """
    asset = str(asset or "").strip().upper()
    boundary = parse_utc(as_of, "as_of").timestamp()
    rows: list[Mapping[str, Any]] = []
    proxy_fields: set[str] = set()
    any_depth = False
    for e in evidence:
        if not isinstance(e, Mapping):
            continue
        v = e.get("value")
        if not isinstance(v, Mapping) or str(v.get("asset") or "").upper() != asset:
            continue
        try:
            if parse_utc(str(e.get("observed_at") or ""), "observed_at").timestamp() > boundary:
                continue
            if parse_utc(str(e.get("received_at") or ""), "received_at").timestamp() > boundary:
                continue
        except ValueError:
            continue
        rows.append(e)
        # Depth is a property of the evidence, not of whether it happens to align
        # with the requested price grid; an off-grid depth row still disproves
        # the "proxy-only" tag.
        if str(e.get("kind") or "") == "observed" and v.get("proxy") is not True and "depth" in v:
            any_depth = True
        if v.get("proxy") is True or str(e.get("kind") or "") != "observed":
            for key in ("fragility", "resilience", "replenishment", "spread", "absorption"):
                if key in v:
                    proxy_fields.add(key)

    cells = []
    observed_depth_prices: set[float] = set()
    for e in rows:
        v = e["value"]
        if str(e.get("kind") or "") == "observed" and v.get("proxy") is not True and "depth" in v and "price" in v:
            try:
                price = _finite(v["price"], "price")
                _finite(v["depth"], "depth")
            except ValueError:
                continue
            observed_depth_prices.add(price)
    for raw in price_grid:
        p = _finite(raw, "price")
        depth = None
        spread = None
        proxies: dict[str, float] = {}
        for e in rows:
            v = e["value"]
            if "price" not in v or _finite(v["price"], "price") != p:
                continue
            if str(e.get("kind") or "") == "observed" and v.get("proxy") is not True and "depth" in v:
                depth = _finite(v["depth"], "depth")
                any_depth = True
            if "spread" in v:
                spread = _finite(v["spread"], "spread")
            if v.get("proxy") is True or str(e.get("kind") or "") != "observed":
                for key in proxy_fields:
                    if key in v:
                        proxies[key] = _finite(v[key], key)
        cells.append({"price": p, "depth": depth, "spread": spread, "proxies": proxies})
    depth_levels = len(observed_depth_prices)
    # Two observed price levels prove a book, not the ten-level MBP-10 schema.
    schema = "l2_book" if depth_levels >= 2 else "bars_intraday"
    fidelity = require_fidelity(schema, simulation) if simulation is not None else fidelity_tag(schema)
    return {
        "schema_version": "icarus-apex-liquidity-v1",
        "asset": asset,
        "as_of": as_of,
        "depth_status": "OBSERVED" if any_depth else "UNAVAILABLE",
        "book_status": "OBSERVED" if depth_levels >= 2 else ("SINGLE_LEVEL" if depth_levels == 1 else "UNAVAILABLE"),
        "depth_levels": depth_levels,
        "proxy_fields": sorted(proxy_fields),
        "fidelity": fidelity,
        "cells": cells,
        **authority_flags(),
    }
