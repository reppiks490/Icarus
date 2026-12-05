"""One authority contract for research and audit payloads.

ICARUS research may describe execution, but it may never grant it. The two
reserved flags are valid only as literal ``False`` and are checked recursively
so a nested object cannot smuggle authority past a top-level guard. This module
is deliberately dependency-free so both the APEX layer and the execution trace
can use the same rule.

Ordering at an ingress with domain-specific rejections: run those structural
checks *first* and let this rule be the backstop. A pipeline that asserts a
canonical reason code (``AUTHORITY_EXPANSION``, ``KIND_CONFUSION``, ...) must
not have that code shadowed by the generic message produced here.

An ingress that must raise its own error type or reason code calls
``authority_guard`` instead of repeating the same ``try``/``except`` frame.
"""
from __future__ import annotations

from typing import Any, Mapping

AUTHORITY_FLAGS = ("execution_authorized", "production_decision_authorized")


def authority_flags() -> dict[str, bool]:
    return {flag: False for flag in AUTHORITY_FLAGS}


def _authority_walk(value: Any, path: str, seen: set[int]) -> list[str]:
    found: list[str] = []
    if isinstance(value, Mapping):
        marker = id(value)
        if marker in seen:
            return [f"{path} contains a cycle"]
        seen.add(marker)
        for key, item in value.items():
            here = f"{path}.{key}"
            if key in AUTHORITY_FLAGS and item is not False:
                found.append(f"{here} must be false")
            found.extend(_authority_walk(item, here, seen))
        seen.discard(marker)
    elif isinstance(value, (list, tuple, set, frozenset)):
        marker = id(value)
        if marker in seen:
            return [f"{path} contains a cycle"]
        seen.add(marker)
        for index, item in enumerate(value):
            found.extend(_authority_walk(item, f"{path}[{index}]", seen))
        seen.discard(marker)
    return found


def authority_violations(value: Any, path: str = "payload") -> list[str]:
    """Return every nested authority assertion, rejecting cyclic payloads."""
    return _authority_walk(value, path, set())


def validate_authority_invariants(
    payload: Any,
    *,
    context: str = "APEX research state",
    require_mapping: bool = True,
) -> None:
    """Reject execution/production authority anywhere in ``payload``."""
    if require_mapping and not isinstance(payload, Mapping):
        raise ValueError(f"{context} must be an object")
    violations = authority_violations(payload)
    if violations:
        raise ValueError(
            f"execution and production authority are forbidden in {context}: "
            + "; ".join(violations)
        )


def authority_guard(
    payload: Any,
    *,
    context: str = "APEX research state",
    prefix: str | None = None,
    detail: bool = True,
    error: type[Exception] = ValueError,
    require_mapping: bool = True,
) -> None:
    """Validate ``payload`` and re-raise a violation as the ingress's own error.

    ``validate_authority_invariants`` speaks one generic message. A stored
    record, a collaboration event and a research state each need their own
    error type or canonical reason code, and that re-framing was copied around
    every ingress. Keep the one rule and the one frame here.

    ``prefix`` replaces the generic framing. With ``detail`` the original
    violation paths are appended, so the rejection stays diagnosable; without
    it the message is exactly ``prefix``, which is how a canonical reason code
    avoids echoing payload structure.
    """
    try:
        validate_authority_invariants(payload, context=context, require_mapping=require_mapping)
    except ValueError as ex:
        if prefix is None:
            raise error(str(ex)) from ex
        raise error(f"{prefix}: {ex}" if detail else prefix) from ex
