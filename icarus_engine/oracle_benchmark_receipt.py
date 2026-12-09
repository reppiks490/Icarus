"""Read the aggregate-only Oracle Phase XXII dashboard export pinned at release."""

import hashlib
import json
from pathlib import Path


PRODUCER = "cb897e02072a94ff6a847f1d84d229b33d190585"
DIGEST = "af388e65de28dbc02b7f68dde5d8e46b493f44bd20315345cb304ae4d05acc34"
PACKAGED = Path(__file__).with_name("oracle-phase22-summary.json")


def oracle_benchmark_snapshot(path=PACKAGED):
    unavailable = {"status": "UNAVAILABLE", "receipt": None}
    try:
        if path.is_symlink() or not path.is_file():
            return unavailable
        with path.open("rb") as source:
            raw = source.read(16_385)
        if len(raw) > 16_384:
            return unavailable
        # Git checkouts may convert this text artifact to CRLF on Windows.
        if hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != DIGEST:
            return unavailable
        return {"status": "AVAILABLE", "receipt": json.loads(raw),
                "source_commit": PRODUCER, "sha256": DIGEST}
    except (OSError, ValueError):
        return unavailable
