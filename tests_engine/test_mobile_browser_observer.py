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
        assert request(base, "/observe/unknown")[0] == 401
        code, _, payload = request(base, "/v1/pair", "POST", {"device_name": "Browser test", "pairing_secret": secret})
        assert code == 201
        session = json.loads(payload)["session_token"]
        code, _, payload = request(base, "/v1/snapshot", token=session)
        assert code == 200 and json.loads(payload)["cursor"] == "starting"
        assert request(base, "/v1/pause", "POST", {}, session)[0] == 404
        assert request(base, "/v1/revoke", "POST", {}, session)[0] == 200
        assert request(base, "/v1/snapshot", token=session)[0] == 401
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=3)
