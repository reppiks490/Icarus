"""Expo push notifications for gateway alerts, with strict token validation."""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any


EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
_TOKEN = re.compile(r"^(?:Expo|Exponent)PushToken\[[A-Za-z0-9_-]{8,256}\]$")

# Expo's push-ticket contract has exactly one token-permanent error:
# DeviceNotRegistered. Receipt-level codes (MessageTooBig, MessageRateExceeded,
# MismatchSenderId, InvalidCredentials) describe payload, rate, or project
# credential problems, not proof that this stored token is dead.
_PERMANENT_TICKET_ERRORS = frozenset({"devicenotregistered"})


def validate_push_token(token: str) -> str:
    value = str(token or "").strip()
    if not _TOKEN.fullmatch(value):
        raise ValueError("invalid Expo push token")
    return value


def _ticket_error_code(row: Any) -> str:
    """Expo ``details.error`` for one ticket, preserving its case."""
    if not isinstance(row, dict):
        return ""
    details = row.get("details") if isinstance(row.get("details"), dict) else {}
    return str(details.get("error") or "").strip()


def _ticket_errors(decoded: Any) -> list[str]:
    """Summarize Expo's per-ticket ``status == "error"`` rows.

    Expo answers HTTP 200 even when individual tickets are rejected, so the
    ``data`` list is the only delivery evidence for those sends.
    """
    rows = decoded.get("data") if isinstance(decoded, dict) else None
    if not isinstance(rows, list):
        return []
    errors: list[str] = []
    for row in rows:
        if not isinstance(row, dict) or str(row.get("status") or "").lower() != "error":
            continue
        code = _ticket_error_code(row)
        message = str(row.get("message") or "").strip()
        detail = code or message or "ticket error"
        if code and message and message != code:
            detail = f"{code}: {message}"
        if detail not in errors:
            errors.append(detail)
    return errors


def system_alerts(previous: dict[str, Any] | None, current: dict[str, Any]) -> list[dict[str, Any]]:
    if not previous:
        return []
    alerts: list[dict[str, Any]] = []
    if not previous.get("error") and current.get("error"):
        alerts.append({
            "title": "ICARUS gateway degraded",
            "body": "The mobile gateway cannot refresh the ICARUS snapshot.",
            "data": {"kind": "gateway_error"},
        })

    prev_audit = str((previous.get("audit") or {}).get("status") or "").lower()
    next_audit = str((current.get("audit") or {}).get("status") or "").lower()
    bad = {"red", "failed", "failure", "critical", "degraded"}
    if next_audit in bad and next_audit != prev_audit:
        alerts.append({
            "title": "ICARUS system alert",
            "body": f"System audit changed to {next_audit}.",
            "data": {"kind": "system_audit", "status": next_audit},
        })

    prev_status = previous.get("status") if isinstance(previous.get("status"), dict) else {}
    next_status = current.get("status") if isinstance(current.get("status"), dict) else {}
    if not prev_status.get("paused") and next_status.get("paused"):
        alerts.append({
            "title": "ICARUS paused",
            "body": "The engine reports a global pause state.",
            "data": {"kind": "engine_paused"},
        })
    if prev_status.get("all_warm") is True and next_status.get("all_warm") is False:
        alerts.append({
            "title": "ICARUS warm state changed",
            "body": "One or more running assets are no longer fully warm.",
            "data": {"kind": "warm_state_lost"},
        })

    prev_assets = {
        str(row.get("symbol") or ""): row
        for row in (prev_status.get("assets") or [])
        if isinstance(row, dict)
    }
    for row in next_status.get("assets") or []:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip().upper()
        err = str(row.get("last_error") or "").strip()
        before = prev_assets.get(symbol, {})
        old_err = str(before.get("last_error") or "").strip() if isinstance(before, dict) else ""
        if symbol and err and err != old_err:
            alerts.append({
                "title": f"{symbol} runtime alert",
                "body": err[:180],
                "data": {"kind": "asset_error", "asset": symbol},
            })
    return alerts[:8]


class PushDeliveryStats:
    """Counters for push delivery so a dropped send leaves a record.

    The snapshot sampler must never stop because a notification sink raised, so
    failures are counted here instead of propagating. ``snapshot()`` is what the
    gateway publishes from ``/healthz``.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.attempts = 0
        self.sent = 0
        self.failed = 0
        self.last_error: str | None = None
        self.last_error_at: float | None = None

    def record_success(self, sent: int) -> None:
        with self._lock:
            self.attempts += 1
            self.sent += max(0, int(sent))

    def record_failure(self, error: object, *, sent: int = 0, failed: int = 1) -> None:
        # Keep the class name for exceptions: a TimeoutError and a rejected
        # ticket are different operator problems with the same message.
        # ``sent``/``failed`` cover a batch Expo partly accepted: the accepted
        # tickets still count as delivered, and the batch is one attempt.
        detail = f"{type(error).__name__}: {error}" if isinstance(error, BaseException) else str(error)
        with self._lock:
            self.attempts += 1
            self.sent += max(0, int(sent))
            self.failed += max(1, int(failed))
            self.last_error = detail[:500]
            self.last_error_at = time.time()

    def record_result(self, result: dict[str, Any]) -> None:
        """Record one send result, including a batch Expo partly rejected."""
        sent = max(0, int(result.get("sent") or 0))
        if result.get("ok"):
            self.record_success(sent)
            return
        self.record_failure(
            result.get("error") or "push send failed",
            sent=sent,
            failed=int(result.get("failed") or 1),
        )

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "attempts": self.attempts,
                "sent": self.sent,
                "failed": self.failed,
                "last_error": self.last_error,
                "last_error_at": self.last_error_at,
            }


class ExpoPushClient:
    def __init__(self, access_token: str = "", timeout: float = 5.0) -> None:
        self.access_token = str(access_token or "").strip()
        self.timeout = max(1.0, min(float(timeout), 15.0))

    def send(self, tokens: list[str], *, title: str, body: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        clean: list[str] = []
        seen: set[str] = set()
        for token in tokens:
            try:
                value = validate_push_token(token)
            except ValueError:
                continue
            if value not in seen:
                seen.add(value)
                clean.append(value)
        if not clean:
            return {"ok": True, "sent": 0}
        targets = clean[:100]
        messages = [{
            "to": token,
            "title": str(title)[:100],
            "body": str(body)[:500],
            "data": data or {},
            "sound": "default",
            "channelId": "system",
        } for token in targets]
        raw = json.dumps(messages, separators=(",", ":"), allow_nan=False).encode("utf-8")
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "icarus-mobile-gateway/0.1",
        }
        if self.access_token:
            headers["Authorization"] = "Bearer " + self.access_token
        req = urllib.request.Request(EXPO_PUSH_URL, data=raw, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                payload = response.read(1024 * 1024)
                decoded = json.loads(payload.decode("utf-8")) if payload else {}
                tickets = decoded.get("data") if isinstance(decoded, dict) else None
                if isinstance(tickets, list):
                    # Only an explicitly ok ticket is a delivery; a rejected
                    # ticket must not inflate ``sent`` or leave ``failed`` at 0.
                    sent = sum(
                        1
                        for ticket in tickets
                        if isinstance(ticket, dict) and str(ticket.get("status") or "").lower() == "ok"
                    )
                    failed = max(0, len(tickets) - sent)
                    # Expo returns one ticket per message, in order. Only map
                    # tokens back when that alignment is certain; a short or
                    # malformed ticket list must not retire an innocent token.
                    retire: list[str] = []
                    if len(tickets) == len(targets):
                        retire = [
                            token
                            for token, ticket in zip(targets, tickets)
                            if isinstance(ticket, dict)
                            and str(ticket.get("status") or "").lower() == "error"
                            and _ticket_error_code(ticket).lower() in _PERMANENT_TICKET_ERRORS
                        ]
                    if failed:
                        issues = _ticket_errors(decoded)
                        summary = "; ".join(issues) if issues else "ticket rejected"
                        return {
                            "ok": False,
                            "sent": sent,
                            "failed": failed,
                            "retire": retire,
                            "error": ("Expo ticket rejected: " + summary)[:500],
                            "response": decoded,
                        }
                    return {"ok": True, "sent": sent, "failed": 0, "retire": retire, "response": decoded}
                return {"ok": True, "sent": len(messages), "response": decoded}
        except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError) as ex:
            return {"ok": False, "sent": 0, "error": f"{type(ex).__name__}: {ex}"[:500]}
