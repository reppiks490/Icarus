import json
import threading
import urllib.error
import urllib.request

from icarus_mobile_gateway.server import make_server


class ObserverUpstream:
    def health(self):
        return {"ok": True}

    def snapshot(self):
        return {"cursor": "test", "generated_at": 123, "status": {"assets": [{"symbol": "NQ", "warm": True}]}}

    def mobile_get(self, path, query):
        raise AssertionError("static observer must not contact upstream")

    def mobile_post(self, path, body):
        raise AssertionError("observer must not forward actions")


def request(base, path, method="GET", body=None, token=None):
    headers = {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=3) as res:
            return res.status, res.headers, res.read()
    except urllib.error.HTTPError as ex:
        return ex.code, ex.headers, ex.read()


def test_observer_static_assets_and_existing_pairing_boundary(tmp_path):
    secret = "synthetic-observer-secret"
    srv = make_server("127.0.0.1", 0, data_dir=tmp_path, pairing_secret=secret,
                      upstream=ObserverUpstream(), start_background=False)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        code, headers, html = request(base, "/observe")
        assert code == 200 and headers["Content-Type"].startswith("text/html")
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        assert "connect-src 'self'" in headers["Content-Security-Policy"]
        assert headers["Cache-Control"] == "no-store"
        assert b"/observe.js" in html and b"/observe.css" in html
        assert secret.encode() not in html
        for path, mime in (("/observe.js", "application/javascript"), ("/observe.css", "text/css")):
            code, headers, body = request(base, path)
            assert code == 200 and headers["Content-Type"].startswith(mime)
            assert headers["Cache-Control"] == "no-store"
            assert secret.encode() not in body
        assert request(base, "/v1/snapshot")[0] == 401
        assert request(base, "/v1/events?cursor=starting&wait=1")[0] == 401
        assert request(base, "/observe/unknown")[0] == 401
        code, _, payload = request(base, "/v1/pair", "POST", {"device_name": "Browser test", "pairing_secret": secret})
        assert code == 201
        session = json.loads(payload)["session_token"]
        code, _, payload = request(base, "/v1/snapshot", token=session)
        assert code == 200 and json.loads(payload)["cursor"] == "starting"
        assert request(base, "/v1/pause", "POST", {}, session)[0] == 404
        assert request(base, "/v1/revoke", "POST", {}, session)[0] == 200
        assert request(base, "/v1/snapshot", token=session)[0] == 401
        assert request(base, "/v1/events?cursor=starting&wait=1", token=session)[0] == 401
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=3)

def test_observer_scope_is_server_enforced_after_refresh(tmp_path):
    secret = "synthetic-observer-secret"
    srv = make_server("127.0.0.1", 0, data_dir=tmp_path, pairing_secret=secret,
                      upstream=ObserverUpstream(), start_background=False)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        code, _, raw = request(base, "/v1/observe/pair", "POST",
                               {"device_name": "Observer", "pairing_secret": secret, "scope": "native"})
        assert code == 201
        p = json.loads(raw)
        token = p["session_token"]
        assert request(base, "/v1/snapshot", token=token)[0] == 200
        assert request(base, "/v1/events?cursor=other&wait=1", token=token)[0] in (200, 204)
        for route in ("/v1/status", "/v1/notifications", "/v1/chart/NQ"):
            assert request(base, route, token=token)[0] == 403
        for route in ("/v1/backtest", "/v1/notifications/register", "/v1/pause"):
            assert request(base, route, "POST", {}, token)[0] == 403
        code, _, raw = request(base, "/v1/session", "POST", {
            "device_id": p["device_id"], "refresh_token": p["refresh_token"], "scope": "native"})
        assert code == 200
        token = json.loads(raw)["session_token"]
        assert request(base, "/v1/snapshot", token=token)[0] == 200
        assert request(base, "/v1/backtest", "POST", {}, token)[0] == 403
        assert request(base, "/v1/revoke", "POST", {}, token)[0] == 200
        assert request(base, "/v1/snapshot", token=token)[0] == 401
        assert request(base, "/v1/events?cursor=starting&wait=1", token=token)[0] == 401
        # The legacy native pairing route and its existing API access remain intact.
        code, _, raw = request(base, "/v1/pair", "POST",
                               {"device_name": "Native", "pairing_secret": secret})
        assert code == 201
        native = json.loads(raw)["session_token"]
        assert request(base, "/v1/notifications", token=native)[0] == 200
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=3)


def test_device_scope_defaults_legacy_to_native_and_rejects_invalid(tmp_path):
    from icarus_mobile_gateway.store import DeviceStore
    store = DeviceStore(tmp_path / "devices.json")
    native, _ = store.pair("Native")
    observer, _ = store.pair("Browser", scope="observer")
    state = store._read()
    del state["devices"][native]["scope"]
    store._write(state)
    assert store.scope(native) == "native"
    assert store.scope(observer) == "observer"
    state["devices"][observer]["scope"] = "unknown"
    store._write(state)
    assert store.scope(observer) is None


def test_session_refresh_is_throttled_by_peer(tmp_path):
    """A token-minting route reachable without a session is brute-forceable at line speed."""
    srv = make_server("127.0.0.1", 0, data_dir=tmp_path, pairing_secret="synthetic-secret",
                      upstream=ObserverUpstream(), start_background=False)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        codes = [
            request(base, "/v1/session", "POST", {"device_id": "no-such", "refresh_token": "x"})[0]
            for _ in range(7)
        ]
        assert codes[:6] == [401] * 6, codes
        assert codes[6] == 429, codes
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=3)


def test_the_pairing_limiter_forgets_peers_once_their_window_passes():
    """Rows are keyed by peer address, so an unbounded table grows with every visitor."""
    import time

    from icarus_mobile_gateway.server import PairRateLimiter

    limiter = PairRateLimiter(attempts=1, window=0.01, max_keys=4)
    for index in range(50):
        limiter.allow(f"10.0.0.{index}")
        assert len(limiter._rows) <= limiter.max_keys
    time.sleep(0.02)
    assert limiter.allow("10.9.9.9")
    assert len(limiter._rows) <= 5, len(limiter._rows)


def test_unicode_pairing_rejects_wrong_secret_and_accepts_right_secret(tmp_path):
    secret = "p\u00e4ssword-\u043a\u043b\u044e\u0447-16"
    srv = make_server("127.0.0.1", 0, data_dir=tmp_path, pairing_secret=secret,
                      upstream=ObserverUpstream(), start_background=False)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        for route in ("/v1/pair", "/v1/observe/pair"):
            assert request(base, route, "POST", {"pairing_secret": "wrong-\u00eb"})[0] == 401
            assert request(base, route, "POST", {"pairing_secret": "\ud800"})[0] == 401
            assert request(base, route, "POST", {"device_name": "Fixture", "pairing_secret": secret})[0] == 201
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=3)


def test_pairing_limiter_hard_cap_preserves_active_peer_buckets(monkeypatch):
    from icarus_mobile_gateway import server
    clock = [100.0]
    monkeypatch.setattr(server.time, "time", lambda: clock[0])
    limiter = server.PairRateLimiter(attempts=1, window=60, max_keys=4)
    for i in range(4):
        assert limiter.allow(str(i))
    for i in range(4, 100):
        assert not limiter.allow(str(i))
    assert len(limiter._rows) == 4
    assert not limiter.allow("0")
    clock[0] += 60
    assert limiter.allow("new")
    assert len(limiter._rows) == 1
