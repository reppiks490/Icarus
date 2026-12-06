import contextlib
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from icarus_mobile_gateway.audit import GatewayAuditLog
from icarus_mobile_gateway.auth import AuthError, SessionSigner
from icarus_mobile_gateway.proxy import UpstreamClient, UpstreamError
from icarus_mobile_gateway.push import ExpoPushClient, PushDeliveryStats, system_alerts, validate_push_token
from icarus_mobile_gateway.server import SnapshotCache, make_server
from icarus_mobile_gateway.store import DeviceStore


def test_gateway_audit_log_records_secret_free_receipts(tmp_path):
    log = GatewayAuditLog(tmp_path / "audit.jsonl", max_bytes=65536)
    log.record("backtest_start", device_id="device-1", metadata={"asset": "NQ", "session": "rth"})
    rows = log.tail()
    assert rows[-1]["event"] == "backtest_start"
    assert rows[-1]["device_id"] == "device-1"
    assert rows[-1]["metadata"]["asset"] == "NQ"


def test_session_signer_rejects_tamper_and_expiry():
    now = [1000.0]
    signer = SessionSigner(b"x" * 32, ttl=60, clock=lambda: now[0])
    token, exp = signer.issue("device-1")
    assert exp == 1060
    assert signer.verify(token)["sub"] == "device-1"
    body, sig = token.split(".", 1)
    with pytest.raises(AuthError):
        signer.verify(body + "." + ("A" if sig[0] != "A" else "B") + sig[1:])
    now[0] = 1061.0
    with pytest.raises(AuthError):
        signer.verify(token)


def test_device_store_rotates_refresh_and_revokes(tmp_path):
    store = DeviceStore(tmp_path / "devices.json")
    device_id, refresh = store.pair("My iPhone")
    assert store.active(device_id)
    rotated = store.rotate_refresh(device_id, refresh)
    assert rotated != refresh
    with pytest.raises(ValueError):
        store.rotate_refresh(device_id, refresh)
    assert store.rotate_refresh(device_id, rotated)
    assert store.revoke(device_id)
    assert not store.active(device_id)


def test_device_store_fails_closed_on_corruption_or_disappearance(tmp_path):
    path = tmp_path / "devices.json"
    store = DeviceStore(path)
    path.write_text("{truncated", encoding="utf-8")
    with pytest.raises(ValueError, match="device store is corrupt"):
        store.list_devices()

    path.unlink()
    with pytest.raises(ValueError, match="refusing to forget paired devices"):
        store.list_devices()


def test_system_alerts_are_transition_based():
    previous = {
        "status": {"paused": False, "all_warm": True, "assets": [{"symbol": "NQ", "last_error": None}]},
        "audit": {"status": "green"},
    }
    current = {
        "status": {"paused": True, "all_warm": False, "assets": [{"symbol": "NQ", "last_error": "feed stale"}]},
        "audit": {"status": "red"},
    }
    alerts = system_alerts(previous, current)
    kinds = {row["data"]["kind"] for row in alerts}
    assert {"system_audit", "engine_paused", "warm_state_lost", "asset_error"} <= kinds
    assert system_alerts(current, current) == []


def test_push_token_validation():
    assert validate_push_token("ExpoPushToken[abcDEF_123456789]")
    with pytest.raises(ValueError):
        validate_push_token("https://example.com/not-a-token")


def test_mobile_proxy_rejects_execution_mutations_and_unknown_backtest_fields():
    client = UpstreamClient("http://127.0.0.1:1", admin_token="secret")
    with pytest.raises(UpstreamError) as denied:
        client.mobile_post("/v1/pause", {"asset": "NQ"})
    assert denied.value.status == 404

    with pytest.raises(UpstreamError) as invalid:
        client.mobile_post("/v1/backtest", {"asset": "NQ", "confirm": True})
    assert invalid.value.status == 400


def test_mobile_upstream_requires_loopback_origin():
    for url in (
        "https://engine.example:8791",
        "http://127.0.0.1.example:8791",
        "http://user@127.0.0.1:8791",
        "http://127.0.0.1:8791/other-service",
        "http://127.0.0.1:8791?redirect=1",
        "http://127.0.0.1:8791#fragment",
    ):
        with pytest.raises(ValueError, match="loopback origin"):
            UpstreamClient(url, admin_token="secret")

    assert UpstreamClient("http://127.0.0.1:8791", admin_token="secret")
    assert UpstreamClient("http://[::1]:8791", admin_token="secret")
    assert UpstreamClient("http://localhost:8791", admin_token="secret")


def test_mobile_upstream_does_not_follow_redirects_with_admin_token():
    received_local: list[str | None] = []
    received: list[str | None] = []

    class RedirectHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            received_local.append(self.headers.get("Authorization"))
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{sink.server_port}/capture")
            self.end_headers()

        def log_message(self, *_args):
            pass

    class SinkHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_args):
            pass

    sink = ThreadingHTTPServer(("127.0.0.1", 0), SinkHandler)
    redirect = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
    sink_thread = threading.Thread(target=sink.serve_forever, daemon=True)
    redirect_thread = threading.Thread(target=redirect.serve_forever, daemon=True)
    sink_thread.start()
    redirect_thread.start()
    try:
        client = UpstreamClient(f"http://127.0.0.1:{redirect.server_port}", admin_token="secret")
        with pytest.raises(UpstreamError) as denied:
            client.mobile_get("/v1/brain", {})
        assert denied.value.status == 302
        assert received_local == ["Bearer secret"]
        assert received == []
    finally:
        redirect.shutdown()
        sink.shutdown()
        redirect.server_close()
        sink.server_close()
        redirect_thread.join(timeout=3)
        sink_thread.join(timeout=3)


def test_mobile_upstream_bypasses_ambient_http_proxies(monkeypatch):
    engine_auth: list[str | None] = []
    proxy_requests: list[str] = []

    class EngineHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            engine_auth.append(self.headers.get("Authorization"))
            payload = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args):
            pass

    class ProxyHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            proxy_requests.append(self.path)
            self.send_error(502)

        def log_message(self, *_args):
            pass

    engine = ThreadingHTTPServer(("127.0.0.1", 0), EngineHandler)
    proxy = ThreadingHTTPServer(("127.0.0.1", 0), ProxyHandler)
    engine_thread = threading.Thread(target=engine.serve_forever, daemon=True)
    proxy_thread = threading.Thread(target=proxy.serve_forever, daemon=True)
    engine_thread.start()
    proxy_thread.start()
    for key in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(key, f"http://127.0.0.1:{proxy.server_port}")
    for key in ("no_proxy", "NO_PROXY"):
        monkeypatch.setenv(key, "")
    try:
        client = UpstreamClient(f"http://127.0.0.1:{engine.server_port}", admin_token="secret")
        assert client.mobile_get("/v1/brain", {}) == {"ok": True}
        assert engine_auth == ["Bearer secret"]
        assert proxy_requests == []
    finally:
        proxy.shutdown()
        engine.shutdown()
        proxy.server_close()
        engine.server_close()
        proxy_thread.join(timeout=3)
        engine_thread.join(timeout=3)


class FakeUpstream:
    def health(self):
        return {"ok": True}

    def snapshot(self):
        return {
            "cursor": "stable-cursor",
            "generated_at": time.time(),
            "status": {"assets": [{"symbol": "NQ", "warm": True}]},
            "audit": {"status": "green"},
            "briefing": {"summary": "ok"},
        }

    def mobile_get(self, path, query):
        if path == "/v1/status":
            return {"assets": [{"symbol": "NQ"}]}
        if path == "/v1/brain":
            return {"execution_authorized": False}
        if path.startswith("/v1/backtest/"):
            return {"id": path.rsplit("/", 1)[1], "status": "done", "result": {"asset": "NQ"}}
        raise RuntimeError(path)

    def mobile_post(self, path, body):
        if path == "/v1/backtest":
            return {"ok": True, "job": "job-123", "asset": body["asset"]}
        raise RuntimeError(path)


def _request(url, method="GET", body=None, token=None):
    raw = None if body is None else json.dumps(body).encode()
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=raw, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=3) as response:
            payload = response.read()
            return response.status, json.loads(payload) if payload else None
    except urllib.error.HTTPError as ex:
        payload = ex.read()
        return ex.code, json.loads(payload) if payload else None


@contextlib.contextmanager
def _pair_gateway(tmp_path, pairing_secret):
    server = make_server(
        "127.0.0.1",
        0,
        data_dir=tmp_path,
        pairing_secret=pairing_secret,
        upstream=FakeUpstream(),
        start_background=False,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize("supplied", ["pässwörd", "\ud800", "wrong-secret"])
def test_pairing_rejects_malformed_secret_with_a_clean_401(tmp_path, supplied):
    with _pair_gateway(tmp_path, "ascii-secret-16chars") as base:
        code, body = _request(
            base + "/v1/pair",
            "POST",
            {"device_name": "test", "pairing_secret": supplied},
        )
        assert code == 401
        assert body == {"detail": "invalid pairing secret"}
        assert supplied not in json.dumps(body)


def test_pairing_accepts_and_rejects_a_non_ascii_configured_secret(tmp_path):
    secret = "påsswörd-" + "x" * 8
    with _pair_gateway(tmp_path, secret) as base:
        code, pair = _request(
            base + "/v1/pair",
            "POST",
            {"device_name": "test", "pairing_secret": secret},
        )
        assert code == 201
        assert pair["device_id"]

        wrong = secret[:-1] + "y"
        code, body = _request(
            base + "/v1/observe/pair",
            "POST",
            {"device_name": "observer", "pairing_secret": wrong},
        )
        assert code == 401
        assert body == {"detail": "invalid pairing secret"}
        assert secret not in json.dumps(body)
        assert wrong not in json.dumps(body)


def test_gateway_pair_refresh_read_and_revoke(tmp_path):
    server = make_server(
        "127.0.0.1",
        0,
        data_dir=tmp_path,
        pairing_secret="correct-horse-battery-staple",
        upstream=FakeUpstream(),
        start_background=True,
        snapshot_interval=0.05,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        code, health = _request(base + "/healthz")
        assert code == 200 and health["upstream_ok"] is True
        assert health["api_version"] == 1
        assert health["execution_mutations"] is False
        assert "backtest" in health["capabilities"]
        assert health["notifications"]["attempts"] == 0
        assert health["notifications"]["callback_failures"] == 0

        code, denied = _request(base + "/v1/status")
        assert code == 401

        code, pair = _request(
            base + "/v1/pair",
            "POST",
            {"device_name": "test", "pairing_secret": "correct-horse-battery-staple"},
        )
        assert code == 201
        assert pair["device_id"]
        session = pair["session_token"]

        code, status = _request(base + "/v1/status", token=session)
        assert code == 200
        assert status["assets"][0]["symbol"] == "NQ"

        code, brain = _request(base + "/v1/brain", token=session)
        assert code == 200
        assert brain["execution_authorized"] is False

        code, push = _request(
            base + "/v1/notifications/register",
            "POST",
            {"expo_push_token": "ExpoPushToken[abcDEF_123456789]", "platform": "ios", "topics": ["system"]},
            token=session,
        )
        assert code == 200 and push["enabled"] is True

        code, push_status = _request(base + "/v1/notifications", token=session)
        assert code == 200 and push_status["enabled"] is True

        code, disabled = _request(base + "/v1/notifications/unregister", "POST", {}, token=session)
        assert code == 200 and disabled["enabled"] is False

        code, forbidden = _request(base + "/v1/pause", "POST", {"asset": "NQ"}, token=session)
        assert code == 404

        code, started = _request(
            base + "/v1/backtest",
            "POST",
            {"asset": "NQ", "chart_type": "heikin_ashi", "session": "rth", "timeframe": "20"},
            token=session,
        )
        assert code == 200
        assert started["job"] == "job-123"

        code, job = _request(base + "/v1/backtest/job-123", token=session)
        assert code == 200
        assert job["status"] == "done"

        code, refreshed = _request(
            base + "/v1/session",
            "POST",
            {"device_id": pair["device_id"], "refresh_token": pair["refresh_token"]},
        )
        assert code == 200
        assert refreshed["refresh_token"] != pair["refresh_token"]

        code, old_refresh = _request(
            base + "/v1/session",
            "POST",
            {"device_id": pair["device_id"], "refresh_token": pair["refresh_token"]},
        )
        assert code == 401

        code, revoked = _request(base + "/v1/revoke", "POST", {}, token=refreshed["session_token"])
        assert code == 200 and revoked["revoked"] is True

        code, denied = _request(base + "/v1/status", token=refreshed["session_token"])
        assert code == 401
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_gateway_response_swallows_client_disconnect(tmp_path):
    server = make_server(
        "127.0.0.1",
        0,
        data_dir=tmp_path,
        pairing_secret="correct-horse-battery-staple",
        upstream=FakeUpstream(),
        start_background=False,
    )
    handler_type = server.RequestHandlerClass
    handler = handler_type.__new__(handler_type)
    handler.close_connection = False
    handler.send_response = lambda code: None
    handler.send_header = lambda key, value: None
    handler.end_headers = lambda: None

    class DisconnectedWriter:
        def write(self, body):
            raise ConnectionAbortedError(10053, "client disconnected")

    handler.wfile = DisconnectedWriter()
    try:
        handler_type._send(handler, 200, b"response")
        assert handler.close_connection is True
    finally:
        server.server_close()


def test_push_delivery_stats_count_failures_without_raising():
    stats = PushDeliveryStats()
    stats.record_success(3)
    stats.record_failure(urllib.error.URLError("network down"))

    snapshot = stats.snapshot()
    assert snapshot["attempts"] == 2
    assert snapshot["sent"] == 3
    assert snapshot["failed"] == 1
    assert "network down" in str(snapshot["last_error"])
    assert snapshot["last_error_at"] is not None


def test_push_delivery_stats_record_a_partly_rejected_batch_once():
    stats = PushDeliveryStats()
    stats.record_result(
        {"ok": False, "sent": 2, "failed": 1, "error": "Expo ticket rejected: DeviceNotRegistered"}
    )

    snapshot = stats.snapshot()
    assert snapshot["attempts"] == 1
    assert snapshot["sent"] == 2
    assert snapshot["failed"] == 1
    assert "DeviceNotRegistered" in str(snapshot["last_error"])


def _expo_response(payload):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def read(self, _limit):
            return json.dumps(payload).encode("utf-8")

    return Response()


@pytest.mark.parametrize(
    ("payload", "ok", "sent", "failed"),
    [
        (
            {"data": [{"status": "ok", "id": "ticket-a"}, {"status": "ok", "id": "ticket-b"}]},
            True,
            2,
            0,
        ),
        (
            {
                "data": [
                    {"status": "ok", "id": "ticket-a"},
                    {
                        "status": "error",
                        "message": "DeviceNotRegistered",
                        "details": {"error": "DeviceNotRegistered"},
                    },
                ]
            },
            False,
            1,
            1,
        ),
    ],
)
def test_expo_ticket_statuses_decide_delivery_counts(monkeypatch, payload, ok, sent, failed):
    from icarus_mobile_gateway import push as push_module

    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request, timeout))
        return _expo_response(payload)

    monkeypatch.setattr(push_module.urllib.request, "urlopen", fake_urlopen)
    result = ExpoPushClient("").send(
        ["ExpoPushToken[abcdefgh]", "ExpoPushToken[ijklmnop]"],
        title="test",
        body="body",
    )

    assert len(calls) == 1
    assert result["ok"] is ok
    assert result["sent"] == sent
    assert result["failed"] == failed


def test_rejected_expo_ticket_is_counted_and_surfaced_in_push_stats(monkeypatch):
    from icarus_mobile_gateway import push as push_module

    payload = {
        "data": [
            {"status": "error", "message": "DeviceNotRegistered", "details": {"error": "DeviceNotRegistered"}}
        ]
    }
    monkeypatch.setattr(
        push_module.urllib.request,
        "urlopen",
        lambda _request, timeout: _expo_response(payload),
    )
    result = ExpoPushClient("").send(["ExpoPushToken[abcdefgh]"], title="test", body="body")

    stats = PushDeliveryStats()
    stats.record_result(result)

    assert result["ok"] is False
    assert result["sent"] == 0
    assert result["failed"] == 1
    assert "DeviceNotRegistered" in result["error"]
    snapshot = stats.snapshot()
    assert snapshot["attempts"] == 1
    assert snapshot["sent"] == 0
    assert snapshot["failed"] == 1
    assert "DeviceNotRegistered" in str(snapshot["last_error"])
    assert snapshot["last_error_at"] is not None


def test_expo_permanent_ticket_retires_only_the_dead_token(monkeypatch):
    from icarus_mobile_gateway import push as push_module

    live = "ExpoPushToken[liveLIVE_123456]"
    dead = "ExpoPushToken[deadDEAD_123456]"
    rate = "ExpoPushToken[rateRATE_123456]"
    unknown = "ExpoPushToken[unknownUNK_12345]"
    payload = {
        "data": [
            {"status": "ok", "id": "ticket-live"},
            {"status": "error", "message": "not registered", "details": {"error": "DeviceNotRegistered"}},
            {"status": "error", "message": "too fast", "details": {"error": "MessageRateExceeded"}},
            {"status": "error", "message": "mystery", "details": {"error": "SomethingNew"}},
        ]
    }
    monkeypatch.setattr(
        push_module.urllib.request,
        "urlopen",
        lambda _request, timeout: _expo_response(payload),
    )

    result = ExpoPushClient("").send([live, dead, rate, unknown], title="test", body="body")

    assert result["retire"] == [dead]
    assert result["sent"] == 1
    assert result["failed"] == 3
    assert rate not in result["retire"]
    assert unknown not in result["retire"]


def test_snapshot_cache_keeps_sampling_after_a_failing_sink():
    class ChangingUpstream:
        def __init__(self):
            self.count = 0

        def snapshot(self):
            self.count += 1
            return {"cursor": f"cursor-{self.count}", "status": {"assets": []}}

    def exploding_sink(_previous, _current):
        raise RuntimeError("push exploded")

    cache = SnapshotCache(ChangingUpstream(), interval=0.01, on_change=exploding_sink)
    cache.start()
    try:
        deadline = time.monotonic() + 5
        while cache.callback_failures < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert cache.callback_failures >= 2
        assert "push exploded" in str(cache.last_callback_error)
        # The sampler kept running after the sink raised.
        assert str(cache.current()["cursor"]).startswith("cursor-")
    finally:
        cache.close()


def test_gateway_counts_push_failures_and_keeps_alerting(tmp_path, monkeypatch):
    from icarus_mobile_gateway import server as server_module

    class FlakyPush:
        def __init__(self, **_kwargs):
            self.calls = 0

        def send(self, tokens, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("expo down")
            return {"ok": True, "sent": len(tokens)}

    monkeypatch.setattr(server_module, "ExpoPushClient", FlakyPush)

    class DegradingUpstream(FakeUpstream):
        def __init__(self):
            self.phase = 0
            self.lock = threading.Lock()

        def snapshot(self):
            with self.lock:
                self.phase += 1
                phase = self.phase
            if phase == 1:
                status = {"assets": [], "paused": False, "all_warm": True}
                audit = "green"
            else:
                status = {"assets": [{"symbol": "NQ", "last_error": "feed stale"}],
                          "paused": True, "all_warm": False}
                audit = "red"
            return {
                "cursor": f"cursor-{phase}",
                "generated_at": time.time(),
                "status": status,
                "audit": {"status": audit},
            }

    server = make_server(
        "127.0.0.1",
        0,
        data_dir=tmp_path,
        pairing_secret="correct-horse-battery-staple",
        upstream=DegradingUpstream(),
        start_background=False,
        snapshot_interval=0.02,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        code, pair = _request(
            base + "/v1/pair",
            "POST",
            {"device_name": "test", "pairing_secret": "correct-horse-battery-staple"},
        )
        assert code == 201
        code, registered = _request(
            base + "/v1/notifications/register",
            "POST",
            {"expo_push_token": "ExpoPushToken[abcDEF_123456789]", "platform": "ios", "topics": ["system"]},
            token=pair["session_token"],
        )
        assert code == 200 and registered["enabled"] is True

        server.gateway_context.cache.start()  # type: ignore[attr-defined]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            _, health = _request(base + "/healthz")
            # Wait for the whole alert batch: the first send raises, the three
            # that follow it complete microseconds later on the sampler thread.
            if health["notifications"]["attempts"] >= 4:
                break
            time.sleep(0.02)

        assert health["notifications"]["attempts"] == 4
        assert health["notifications"]["failed"] == 1
        assert health["notifications"]["sent"] == 3
        assert "RuntimeError: expo down" in health["notifications"]["last_error"]
        assert health["notifications"]["callback_failures"] == 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_store_retires_only_permanently_dead_push_tokens(tmp_path):
    path = tmp_path / "devices.json"
    store = DeviceStore(path)
    dead_id, _ = store.pair("dead")
    live_id, _ = store.pair("live")
    dead = "ExpoPushToken[deadDEAD_123456]"
    live = "ExpoPushToken[liveLIVE_123456]"
    store.set_push(dead_id, dead, "ios", ["system"])
    store.set_push(live_id, live, "android", ["system"])

    assert store.retire_push_tokens([dead]) == [dead_id]
    assert store.push_targets("system") == [live]
    assert store.push_status(dead_id) == {"enabled": False, "topics": []}
    assert store.push_status(live_id)["enabled"] is True

    reloaded = DeviceStore(path)
    assert reloaded.push_targets("system") == [live]
    assert reloaded.retire_push_tokens(["ExpoPushToken[unknownUNK_12345]"]) == []


def test_gateway_retires_device_not_registered_tokens(tmp_path, monkeypatch):
    from icarus_mobile_gateway import push as push_module
    from icarus_mobile_gateway.store import DeviceStore

    dead = "ExpoPushToken[deadDEAD_123456]"
    live = "ExpoPushToken[liveLIVE_123456]"
    sends: list[list[str]] = []
    real_urlopen = push_module.urllib.request.urlopen

    def fake_urlopen(request, timeout):
        if request.full_url != push_module.EXPO_PUSH_URL:
            return real_urlopen(request, timeout=timeout)
        recipients = [str(message["to"]) for message in json.loads(request.data.decode("utf-8"))]
        sends.append(recipients)
        tickets = [
            (
                {"status": "error", "message": "not registered", "details": {"error": "DeviceNotRegistered"}}
                if recipient == dead
                else {"status": "ok", "id": "ticket"}
            )
            for recipient in recipients
        ]
        return _expo_response({"data": tickets})

    monkeypatch.setattr(push_module.urllib.request, "urlopen", fake_urlopen)

    class PhaseUpstream(FakeUpstream):
        def __init__(self):
            self.phase = 0

        def snapshot(self):
            self.phase += 1
            if self.phase == 1:
                status = {"assets": [], "paused": False, "all_warm": True}
            else:
                status = {"assets": [], "paused": True, "all_warm": False}
            return {
                "cursor": f"cursor-{self.phase}",
                "generated_at": time.time(),
                "status": status,
                "audit": {"status": "green"},
            }

    server = make_server(
        "127.0.0.1",
        0,
        data_dir=tmp_path,
        pairing_secret="correct-horse-battery-staple",
        upstream=PhaseUpstream(),
        start_background=False,
        snapshot_interval=0.02,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        sessions = {}
        for name, token in (("dead", dead), ("live", live)):
            code, pair = _request(
                base + "/v1/pair",
                "POST",
                {"device_name": name, "pairing_secret": "correct-horse-battery-staple"},
            )
            assert code == 201
            sessions[name] = pair["session_token"]
            code, registered = _request(
                base + "/v1/notifications/register",
                "POST",
                {"expo_push_token": token, "platform": "ios", "topics": ["system"]},
                token=pair["session_token"],
            )
            assert code == 200 and registered["enabled"] is True

        server.gateway_context.cache.start()  # type: ignore[attr-defined]
        health = {}
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            _, health = _request(base + "/healthz")
            if health["notifications"]["attempts"] >= 2:
                break
            time.sleep(0.02)

        assert health["notifications"]["attempts"] == 2
        assert health["notifications"]["sent"] == 2
        assert health["notifications"]["failed"] == 1
        assert "DeviceNotRegistered" in health["notifications"]["last_error"]
        assert dead not in json.dumps(health)
        assert set(sends[0]) == {dead, live}
        assert sends[1] == [live]

        code, dead_status = _request(base + "/v1/notifications", token=sessions["dead"])
        assert code == 200 and dead_status == {"enabled": False, "topics": []}
        code, live_status = _request(base + "/v1/notifications", token=sessions["live"])
        assert code == 200 and live_status["enabled"] is True

        persisted = DeviceStore(tmp_path / "mobile_gateway" / "devices.json")
        assert persisted.push_targets("system") == [live]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
