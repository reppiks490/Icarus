"""Bounded projection from the operator's local B10 JSON report for paired devices."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import stat

REPORT_LIMIT = 1024 * 1024
STALE_AFTER = timedelta(hours=24)
FOCUS = ("Icarus", "Icarus-engine", "icarus-owner-actions", "divine-providence",
         "icarus-oracle-blackbox", "icarus-context-ledger")


def _instant(value: str, now: datetime) -> datetime:
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("invalid observation time")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp > now:
        raise ValueError("invalid observation time")
    return stamp.astimezone(timezone.utc)


def read_summary(path: Path) -> dict:
    """Read on the optional report reader thread. Only public identifiers, counts and timestamps leave it."""
    try:
        def open_without_waiting(name, flags):
            return os.open(name, flags | getattr(os, "O_NONBLOCK", 0))

        with open(path, "rb", opener=open_without_waiting) as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > REPORT_LIMIT:
                raise ValueError("unsupported report file")
            raw = stream.read(REPORT_LIMIT + 1)
        if len(raw) > REPORT_LIMIT:
            raise ValueError("report exceeds size limit")
        report = json.loads(raw)
        artifact = report["artifact"]
        artifact_id = artifact["artifact_id"]
        if (artifact["repository"] != "reppiks490/divine-providence"
                or type(artifact_id) is not int or not 0 < artifact_id < 2**63):
            raise ValueError("unsupported artifact")
        now = datetime.now(timezone.utc)
        observed = _instant(report["observed_through"], now)
        observed_count = 0
        for repo in FOCUS:
            coverage = report["repositories"][f"reppiks490/{repo}"]["coverage"]
            if coverage not in ("observed", "unknown"):
                raise ValueError("unknown coverage state")
            observed_count += coverage == "observed"
        result = {"version": 1, "available": True, "artifact_id": artifact_id,
                  "observed_at": observed.isoformat(), "repositories_observed": observed_count,
                  "repositories_expected": len(FOCUS), "older_than_24h": now - observed > STALE_AFTER,
                  "federation": None}
        if artifact["federation_verified"] is True:
            federation = report["federation"]
            verdict = federation["verdict"]
            if verdict not in ("GREEN", "RED", "UNKNOWN"):
                raise ValueError("unsupported verdict")
            checked = _instant(federation["checkedAt"], now)
            result["federation"] = {"verdict": verdict, "checked_at": checked.isoformat(),
                                    "older_than_24h": now - checked > STALE_AFTER}
        return result
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return {"version": 1, "available": False}
