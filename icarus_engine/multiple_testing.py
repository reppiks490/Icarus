"""Conservative family-level multiple-testing controls for research evidence.

These functions are deliberately research-only. They do not create execution or
production-decision authority, and they do not turn an unrecorded search into a
controlled one: callers must supply the complete family being tested.
"""
from __future__ import annotations

import math
from typing import Sequence


def _validate(values: Sequence[float]) -> list[float]:
    out = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("p-values must be finite numbers")
        number = float(value)
        if not math.isfinite(number) or number < 0.0 or number > 1.0:
            raise ValueError("p-values must be finite and within [0, 1]")
        out.append(number)
    return out


def holm_adjusted(values: Sequence[float]) -> tuple[float, ...]:
    """Holm step-down adjusted p-values in the caller's original order.

    Holm controls the family-wise error rate under arbitrary dependence, which
    is the appropriate conservative default when research trials are correlated.
    """
    p_values = _validate(values)
    count = len(p_values)
    if count == 0:
        return ()
    order = sorted(range(count), key=lambda index: (p_values[index], index))
    adjusted = [1.0] * count
    running = 0.0
    for rank, index in enumerate(order):
        candidate = min(1.0, p_values[index] * (count - rank))
        running = max(running, candidate)
        adjusted[index] = running
    return tuple(adjusted)


def holm_decisions(values: Sequence[float], alpha: float = 0.05) -> tuple[bool, ...]:
    """Holm rejections at the requested family-wise error rate."""
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) or not math.isfinite(alpha):
        raise ValueError("alpha must be a finite number")
    if not 0.0 < float(alpha) < 1.0:
        raise ValueError("alpha must be within (0, 1)")
    return tuple(value <= float(alpha) for value in holm_adjusted(values))


def family_summary(values: Sequence[float], alpha: float = 0.05) -> dict:
    """Serializable research evidence for one complete hypothesis family."""
    p_values = _validate(values)
    adjusted = holm_adjusted(p_values)
    rejected = holm_decisions(p_values, alpha)
    return {
        "method": "holm_bonferroni",
        "family_size": len(p_values),
        "alpha": float(alpha),
        "p_values": p_values,
        "adjusted_p_values": list(adjusted),
        "rejected": list(rejected),
        "complete_family": True,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }