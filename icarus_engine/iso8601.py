"""ISO-8601 compatibility parsing for the timestamp paths this module owns.

Python 3.11 expanded ``datetime.fromisoformat`` to accept short or long
fractions and offsets without a colon. The exercised timestamp paths still
support 3.10, so parse strictly first and normalize only the forms 3.10
rejects. This is not a repository-wide replacement for ``fromisoformat``.
"""
from __future__ import annotations

from datetime import datetime
import re

_ISO = re.compile(
    r"^(?P<head>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})"
    r"(?:\.(?P<fraction>\d+))?"
    r"(?P<offset>Z|[+-]\d{2}:?\d{2}(?::?\d{2})?)?$"
)


def parse_isoformat(value: str) -> datetime:
    """Parse an ISO-8601 timestamp under the narrower Python 3.10 grammar."""
    text = value
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    match = _ISO.match(text)
    if match is None:
        return datetime.fromisoformat(text)  # preserve the original error
    head = match.group("head")
    fraction = match.group("fraction")
    offset = match.group("offset") or ""
    if fraction is not None:
        head += "." + (fraction[:6] if len(fraction) > 6 else fraction.ljust(6, "0"))
    if offset == "Z":
        offset = "+00:00"
    elif offset and offset[0] in "+-" and ":" not in offset:
        offset = offset[:3] + ":" + offset[3:]
        if len(offset) == 8:
            offset = offset[:6] + ":" + offset[6:]
    return datetime.fromisoformat(head + offset)
