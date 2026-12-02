"""Safe projections for the unauthenticated dashboard surface."""
from __future__ import annotations

from typing import Any


def safe_error(value: Any, label: str = "error") -> str | None:
    """Return a useful presence signal without exposing raw exception text.

    Broker and parser exceptions can embed credentials, URLs, or alert payloads.
    Authenticated ``/status`` keeps the full diagnostic; the public dashboard only
    needs to know whether an error is active.
    """
    if not value:
        return None
    return f"{label}: details require the admin token"