"""HTTP server fronting the engine for the mobile app: pairing, limits, caching."""
from __future__ import annotations

import hashlib
import hmac
import os
import json
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .audit import GatewayAuditLog
from .auth import AuthError, SessionSigner, load_or_create_key
from .browser_observer import ASSETS as OBSERVER_ASSETS, CSP as OBSERVER_CSP
from .proxy import UpstreamClient, UpstreamError
from .push import ExpoPushClient, PushDeliveryStats, system_alerts, validate_push_token
from .report_summary import read_summary
from .store import DeviceStore


MAX_BODY = 64 * 1024
MOBILE_API_VERSION = 1
MOBILE_CAPABILITIES = [
    "pairing",
    "rotating_sessions",
    "long_poll",
    "charts",
    "trades",
    "intelligence",
    "backtest",
    "push",
]


class PairRateLimiter:
    """Per-key sliding window.

    Rows are keyed by the peer address, which is attacker-controlled in the sense that
    a botnet can present many of them, so the table is swept once it outgrows ``max_keys``.
    Without the sweep every distinct address left a row behind for the process lifetime.
    """

    def __init__(self, attempts: int = 6, window: int = 60, max_keys: int = 4096) -> None:
        self.attempts = attempts
        self.window = window
        self.max_keys = max(1, int(max_keys))
        self._lock = threading.Lock()
        self._rows: dict[str, list[float]] = {}

    def allow(self, key: str) -> bool:
        now = time.time()
        with self._lock:
            # Refuse new keys at capacity rather than evict active rate-limit history.
            if key not in self._rows and len(self._rows) >= self.max_keys:
                self._sweep(now)
                if len(self._rows) >= self.max_keys:
                    return False
            rows = [x for x in self._rows.get(key, []) if now - x < self.window]
            if len(rows) >= self.attempts:
                self._rows[key] = rows
                return False
            rows.append(now)
            self._rows[key] = rows
            if len(self._rows) > self.max_keys:
                self._sweep(now)
            return True

    def _sweep(self, now: float) -> None:
        """Forget keys whose window has passed; called while holding the lock."""
        stale = [key for key, rows in self._rows.items() if not any(now - x < self.window for x in rows)]
        for key in stale:
            del self._rows[key]


class SnapshotCache:
    def __init__(self, upstream: UpstreamClient, interval: float = 2.0, on_change=None, *,
                 operator_report: Path | None = None) -> None:
        self.upstream = upstream
        self.on_change = on_change
        self.operator_report = operator_report
        self.interval = max(0.5, min(float(interval), 10.0))
        self._stop = threading.Event()
        self._cond = threading.Condition()
        self._payload: dict[str, Any] | None = None
        self._thread: threading.Thread | None = None
        self._report_thread: threading.Thread | None = None
        self._report_sample: tuple[float, dict[str, Any]] | None = None
        self.callback_failures = 0
        self.last_callback_error: str | None = None

    def start(self) -> None:
        if self._stop.is_set() or (self._thread and self._thread.is_alive()):
            return
        if self.operator_report is not None and self._report_thread is None:
            self._report_thread = threading.Thread(
                target=self._run_report, name="icarus-mobile-report", daemon=True)
            self._report_thread.start()
        self._thread = threading.Thread(target=self._run, name="icarus-mobile-snapshot", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)

    def _run_report(self) -> None:
        path = self.operator_report
        if path is None:
            return
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                summary = read_summary(path)
            except Exception:
                summary = {"version": 1, "available": False}
            with self._cond:
                if self._stop.is_set():
                    return
                self._report_sample = (started, summary)
                self._cond.notify_all()
            # Only this thread reads the file. A blocked read is never replaced
            # or waited on by the engine sampler or shutdown.
            self._stop.wait(self.interval)

    def _current_report(self) -> dict[str, Any]:
        with self._cond:
            sample = self._report_sample
        if sample is None or time.monotonic() - sample[0] >= 3 * self.interval:
            return {"version": 1, "available": False}
        return sample[1]

    @staticmethod
    def _with_report(payload: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
        state = json.dumps([payload["cursor"], summary], sort_keys=True).encode("utf-8")
        return {**payload, "operator_report": summary,
                "cursor": hashlib.sha256(state).hexdigest()}

    def _wait_failed_retry(self, outage: dict[str, Any], delay: float) -> None:
        # Report-only updates must not shorten, extend, or restart engine backoff.
        deadline = time.monotonic() + delay
        with self._cond:
            while not self._stop.is_set():
                now = time.monotonic()
                remaining = deadline - now
                if remaining <= 0:
                    return
                sample = self._report_sample
                expiry = sample[0] + 3 * self.interval if sample else now
                summary = sample[1] if sample and now < expiry else {
                    "version": 1, "available": False}
                payload = self._with_report(outage, summary)
                if self._payload is None or payload["cursor"] != self._payload["cursor"]:
                    self._payload = payload
                    # Wake clients, not the engine-transition notification callback.
                    self._cond.notify_all()
                if now < expiry:
                    remaining = min(remaining, expiry - now)
                self._cond.wait(timeout=remaining)

    def _run(self) -> None:
        failures = 0
        error_payload = None
        outages = 0
        while not self._stop.is_set():
            try:
                payload = self.upstream.snapshot()
                if not isinstance(payload, dict) or not isinstance(payload.get("cursor"), str) or not payload["cursor"]:
                    raise ValueError("invalid snapshot")
                failures = 0
                error_payload = None
            except Exception:
                failures = min(failures + 1, 8)
                if error_payload is None:
                    # The clock alone is not unique: on Windows monotonic_ns()
                    # is millisecond-granular, so two outages in one tick would
                    # share a cursor and a long-polling client would miss the
                    # second. The outage ordinal makes every new outage distinct.
                    outages += 1
                    error_payload = {
                        "cursor": f"error-{time.monotonic_ns()}-{outages}",
                        "generated_at": time.time(),
                        "error": "engine snapshot unavailable",
                    }
                payload = error_payload
            if self.operator_report is not None:
                # Long polls must wake on a report change even if engine telemetry is unchanged.
                payload = self._with_report(payload, self._current_report())
            prior_payload = None
            changed = False
            with self._cond:
                prior_payload = dict(self._payload) if self._payload else None
                previous = self._payload.get("cursor") if self._payload else None
                self._payload = payload
                changed = payload.get("cursor") != previous
                if changed:
                    self._cond.notify_all()
            if changed and prior_payload is not None and self.on_change:
                try:
                    self.on_change(prior_payload, payload)
                except Exception as exc:
                    # A notification sink must never stop snapshot sampling.
                    # Keep the failure for the health payload instead of
                    # dropping it; the sampler retries on the next tick.
                    with self._cond:
                        self.callback_failures += 1
                        self.last_callback_error = f"{type(exc).__name__}: {exc}"[:500]
            delay = min(60.0, self.interval * (2 ** failures))
            if self.operator_report is not None and error_payload is not None:
                self._wait_failed_retry(error_payload, delay)
            else:
                self._stop.wait(delay)

    def current(self) -> dict[str, Any]:
        with self._cond:
            return dict(self._payload or {
                "cursor": "starting",
                "generated_at": time.time(),
                "status": {"assets": []},
                "audit": {"status": "unknown"},
                "briefing": {},
            })

    def wait_after(self, cursor: str, timeout: float) -> dict[str, Any] | None:
        deadline = time.monotonic() + max(0.0, timeout)
        with self._cond:
            while not self._stop.is_set():
                current = self._payload
                if current and str(current.get("cursor") or "") != cursor:
                    return dict(current)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._cond.wait(timeout=min(remaining, 2.0))
        return None


@dataclass
class GatewayContext:
    pairing_secret: str
    signer: SessionSigner
    devices: DeviceStore
    upstream: UpstreamClient
    cache: SnapshotCache
    limiter: PairRateLimiter
    actions: PairRateLimiter
    audit: GatewayAuditLog
    push: PushDeliveryStats


def make_server(
    host: str,
    port: int,
    *,
    data_dir: str | Path,
    engine_url: str = "http://127.0.0.1:8791",
    admin_token: str = "",
    pairing_secret: str,
    session_ttl: int = 900,
    snapshot_interval: float = 2.0,
    operator_report: str | Path | None = None,
    upstream: UpstreamClient | None = None,
    start_background: bool = True,
) -> ThreadingHTTPServer:
    if len(str(pairing_secret or "")) < 16:
        raise ValueError("ICARUS mobile pairing secret must be at least 16 characters")
    root = Path(data_dir)
    gateway_dir = root / "mobile_gateway"
    devices = DeviceStore(gateway_dir / "devices.json")
    audit = GatewayAuditLog(gateway_dir / "audit.jsonl")
    signer = SessionSigner(load_or_create_key(gateway_dir / "session.key"), ttl=session_ttl)
    upstream_client = upstream or UpstreamClient(engine_url, admin_token=admin_token)
    push_client = ExpoPushClient(access_token=os.environ.get("EXPO_ACCESS_TOKEN", ""))
    push = PushDeliveryStats()

    def _snapshot_notifications(previous, current):
        tokens = devices.push_targets("system")
        if not tokens:
            return
        for alert in system_alerts(previous, current):
            try:
                result = push_client.send(
                    tokens,
                    title=alert["title"],
                    body=alert["body"],
                    data=alert.get("data") or {},
                )
            except Exception as exc:
                # One failed alert must not abort the rest, and must not
                # disappear: /healthz publishes the counters.
                push.record_failure(exc)
                continue
            if result.get("ok"):
                push.record_success(int(result.get("sent") or 0))
            else:
                push.record_failure(
                    result.get("error") or "push send failed", sent=int(result.get("sent") or 0),
                )

    cache = SnapshotCache(upstream_client, interval=snapshot_interval, on_change=_snapshot_notifications,
                          operator_report=Path(operator_report) if operator_report is not None else None)
    context = GatewayContext(
        pairing_secret=str(pairing_secret),
        signer=signer,
        devices=devices,
        upstream=upstream_client,
        cache=cache,
        limiter=PairRateLimiter(),
        actions=PairRateLimiter(attempts=8, window=60),
        audit=audit,
        push=push,
    )

    class H(BaseHTTPRequestHandler):
        server_version = "icarus-mobile-gateway"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, *args: Any) -> None:
            pass

        @property
        def ctx(self) -> GatewayContext:
            return self.server.gateway_context  # type: ignore[attr-defined]

        def _send(
            self,
            code: int,
            body: bytes = b"",
            ctype: str = "application/json",
            extra: dict[str, str] | None = None,
        ) -> None:
            self.send_response(code)
            if body:
                self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            try:
                self.end_headers()
                if body:
                    self.wfile.write(body)
            except ConnectionError:
                # A mobile client can navigate away while a long-poll or chart
                # response is being written. Treat that as a normal disconnect
                # instead of letting socketserver print a request traceback.
                self.close_connection = True

        def _json(self, code: int, value: Any, extra: dict[str, str] | None = None) -> None:
            raw = json.dumps(value, separators=(",", ":"), allow_nan=False, default=str).encode("utf-8")
            self._send(code, raw, "application/json", extra)

        def _body(self) -> dict[str, Any]:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as ex:
                raise ValueError("invalid content length") from ex
            if length <= 0 or length > MAX_BODY:
                raise ValueError("invalid request body length")
            raw = self.rfile.read(length)
            try:
                value = json.loads(raw.decode("utf-8"))
            except Exception as ex:
                raise ValueError("invalid JSON body") from ex
            if not isinstance(value, dict):
                raise ValueError("JSON body must be an object")
            return value

        def _session_device(self) -> str:
            scheme, _, token = self.headers.get("Authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not token:
                raise AuthError("session required")
            payload = self.ctx.signer.verify(token)
            device_id = str(payload["sub"])
            scope = self.ctx.devices.scope(device_id)
            if scope is None:
                raise AuthError("device revoked or invalid scope")
            if scope == "observer":
                route = (self.command, urlparse(self.path).path)
                if route not in {("GET", "/v1/snapshot"), ("GET", "/v1/events"), ("POST", "/v1/revoke")}:
                    raise PermissionError("observer session is restricted to cached telemetry")
            return device_id

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            if parsed.path in OBSERVER_ASSETS:
                mime, body = OBSERVER_ASSETS[parsed.path]
                return self._send(200, body, mime, {"Content-Security-Policy": OBSERVER_CSP, "X-Robots-Tag": "noindex, nofollow"})
            if parsed.path == "/healthz":
                upstream_ok = False
                try:
                    health = self.ctx.upstream.health()
                    upstream_ok = bool(isinstance(health, dict) and health.get("ok"))
                except Exception:
                    pass
                return self._json(200, {
                    "ok": True,
                    "gateway": "icarus-mobile",
                    "api_version": MOBILE_API_VERSION,
                    "capabilities": MOBILE_CAPABILITIES,
                    "execution_mutations": False,
                    "upstream_ok": upstream_ok,
                    "notifications": {
                        **self.ctx.push.snapshot(),
                        "callback_failures": self.ctx.cache.callback_failures,
                        "last_callback_error": self.ctx.cache.last_callback_error,
                    },
                })

            try:
                self._session_device()
            except AuthError as ex:
                return self._json(401, {"detail": str(ex)})
            except PermissionError as ex:
                return self._json(403, {"detail": str(ex)})

            if parsed.path == "/v1/snapshot":
                return self._json(200, self.ctx.cache.current())

            if parsed.path == "/v1/notifications":
                device_id = self._session_device()
                return self._json(200, self.ctx.devices.push_status(device_id))

            if parsed.path == "/v1/events":
                cursor = str((query.get("cursor") or [""])[0])[:128]
                try:
                    wait = max(1, min(30, int((query.get("wait") or ["25"])[0])))
                except (TypeError, ValueError):
                    wait = 25
                payload = self.ctx.cache.wait_after(cursor, wait)
                if payload is None:
                    return self._send(204)
                return self._json(200, payload)

            try:
                return self._json(200, self.ctx.upstream.mobile_get(parsed.path, query))
            except UpstreamError as ex:
                return self._json(ex.status, {"detail": ex.detail})
            except Exception as ex:
                return self._json(502, {"detail": f"gateway upstream error: {type(ex).__name__}"})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            try:
                body = self._body()
            except ValueError as ex:
                return self._json(400, {"detail": str(ex)})

            if parsed.path in {"/v1/pair", "/v1/observe/pair"}:
                peer = str(self.client_address[0])
                if not self.ctx.limiter.allow(peer):
                    self.ctx.audit.record("pair", status="rate_limited")
                    return self._json(429, {"detail": "too many pairing attempts"})
                supplied = str(body.get("pairing_secret") or "")
                try:
                    matched = hmac.compare_digest(supplied.encode("utf-8"), self.ctx.pairing_secret.encode("utf-8"))
                except UnicodeEncodeError:
                    matched = False
                if not matched:
                    self.ctx.audit.record("pair", status="denied")
                    return self._json(401, {"detail": "invalid pairing secret"})
                try:
                    scope = "observer" if parsed.path == "/v1/observe/pair" else "native"
                    device_id, refresh = self.ctx.devices.pair(str(body.get("device_name") or "ICARUS Mobile"), scope=scope)
                    session, exp = self.ctx.signer.issue(device_id)
                    self.ctx.audit.record("pair", device_id=device_id)
                    return self._json(201, {
                        "device_id": device_id,
                        "refresh_token": refresh,
                        "session_token": session,
                        "session_expires_at": exp,
                    })
                except ValueError as ex:
                    return self._json(400, {"detail": str(ex)})

            if parsed.path == "/v1/session":
                # Reachable without a session and it mints one, so it is a credential
                # endpoint: throttle it per peer exactly like pairing.  The device-scoped
                # limiter on /v1/backtest is the right axis there (the action belongs to a
                # device); here the caller is anonymous, so only the peer is known.
                peer = str(self.client_address[0])
                if not self.ctx.limiter.allow(peer):
                    self.ctx.audit.record("session_refresh", status="rate_limited")
                    return self._json(429, {"detail": "too many session attempts"})
                device_id = str(body.get("device_id") or "")
                refresh = str(body.get("refresh_token") or "")
                try:
                    rotated = self.ctx.devices.rotate_refresh(device_id, refresh)
                    session, exp = self.ctx.signer.issue(device_id)
                    self.ctx.audit.record("session_refresh", device_id=device_id)
                    return self._json(200, {
                        "device_id": device_id,
                        "refresh_token": rotated,
                        "session_token": session,
                        "session_expires_at": exp,
                    })
                except ValueError:
                    self.ctx.audit.record("session_refresh", status="denied", device_id=device_id)
                    return self._json(401, {"detail": "invalid device credential"})

            try:
                device_id = self._session_device()
            except AuthError as ex:
                return self._json(401, {"detail": str(ex)})
            except PermissionError as ex:
                return self._json(403, {"detail": str(ex)})

            if parsed.path == "/v1/revoke":
                self.ctx.devices.revoke(device_id)
                self.ctx.audit.record("revoke", device_id=device_id)
                return self._json(200, {"ok": True, "device_id": device_id, "revoked": True})

            if parsed.path == "/v1/notifications/register":
                try:
                    token = validate_push_token(str(body.get("expo_push_token") or ""))
                    platform = str(body.get("platform") or "").strip().lower()
                    if platform not in {"ios", "android"}:
                        raise ValueError("platform must be ios or android")
                    topics = body.get("topics", ["system"])
                    if not isinstance(topics, list) or not all(isinstance(x, str) for x in topics):
                        raise ValueError("topics must be a string array")
                    result = self.ctx.devices.set_push(device_id, token, platform, topics)
                    self.ctx.audit.record("push_register", device_id=device_id, metadata={"platform": platform, "topics": topics})
                    return self._json(200, result)
                except ValueError as ex:
                    return self._json(400, {"detail": str(ex)})

            if parsed.path == "/v1/notifications/unregister":
                self.ctx.devices.clear_push(device_id)
                self.ctx.audit.record("push_unregister", device_id=device_id)
                return self._json(200, {"enabled": False, "topics": []})

            if parsed.path == "/v1/backtest":
                if not self.ctx.actions.allow("backtest:" + device_id):
                    return self._json(429, {"detail": "backtest launch rate limit reached"})
                try:
                    result = self.ctx.upstream.mobile_post(parsed.path, body)
                    self.ctx.audit.record(
                        "backtest_start",
                        device_id=device_id,
                        metadata={
                            "asset": body.get("asset"),
                            "chart_type": body.get("chart_type"),
                            "session": body.get("session"),
                            "timeframe": body.get("timeframe"),
                            "job": result.get("job") if isinstance(result, dict) else None,
                        },
                    )
                    return self._json(200, result)
                except UpstreamError as ex:
                    self.ctx.audit.record("backtest_start", status="upstream_error", device_id=device_id, detail=ex.detail)
                    return self._json(ex.status, {"detail": ex.detail})
                except Exception as ex:
                    return self._json(502, {"detail": f"gateway upstream error: {type(ex).__name__}"})

            return self._json(404, {"detail": "unknown mobile resource"})

    class GatewayHTTPServer(ThreadingHTTPServer):
        daemon_threads = True

        def server_close(self) -> None:
            self.gateway_context.cache.close()  # type: ignore[attr-defined]
            return super().server_close()

    srv = GatewayHTTPServer((host, int(port)), H)
    srv.gateway_context = context  # type: ignore[attr-defined]
    if start_background:
        cache.start()
    return srv
