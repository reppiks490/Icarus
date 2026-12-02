"""Fail-closed regressions for the two remaining token boundaries.

The mobile gateway signs device sessions with HMAC-SHA256 and the intelligence
gateway accepts one bearer credential per request. Both must reject a malformed
or ambiguous credential as an authentication failure: never an unhandled
exception, never a silently accepted alternative encoding, never a guess between
two Authorization headers.
"""
from __future__ import annotations

import pytest

from icarus_engine.intelligence_gateway import _bearer_from_request
from icarus_mobile_gateway.auth import AuthError, SessionSigner


class _Headers:
    def __init__(self, values: list[str]) -> None:
        self._values = values

    def get(self, _name: str) -> str | None:
        return self._values[0] if self._values else None

    def getlist(self, _name: str) -> list[str]:
        return list(self._values)


class _Request:
    def __init__(self, values: list[str]) -> None:
        self.headers = _Headers(values)


class _PlainHeaders:
    """Request-like object without Starlette's getlist."""

    def __init__(self, value: str | None) -> None:
        self._value = value

    def get(self, _name: str) -> str | None:
        return self._value


class _PlainRequest:
    def __init__(self, value: str | None) -> None:
        self.headers = _PlainHeaders(value)


def _signer() -> SessionSigner:
    return SessionSigner(b"k" * 32, ttl=60)


def test_session_token_rejects_an_alternative_encoding_of_a_valid_signature():
    # base64 decoders discard characters outside the alphabet by default, so
    # inserting four of them keeps the decoded bytes (and the HMAC) identical
    # while producing a different credential string. Canonical credentials only.
    signer = _signer()
    token, _ = signer.issue("device-1")
    body, signature = token.split(".", 1)
    malleated = body + "." + signature[:2] + "!!!!" + signature[2:]
    assert malleated != token
    with pytest.raises(AuthError):
        signer.verify(malleated)
    assert signer.verify(token)["sub"] == "device-1"


def test_session_token_rejects_a_padding_bit_variant_of_a_valid_signature():
    # A 43-character base64 signature has four unused low bits in its last
    # character; decoders ignore them, so a modified tail still verifies against
    # the same HMAC. Only the canonical encoding is a valid credential.
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    signer = _signer()
    token, _ = signer.issue("device-1")
    body, signature = token.split(".", 1)
    assert len(signature) == 43
    variant = signature[:-1] + alphabet[alphabet.index(signature[-1]) ^ 1]
    assert variant != signature
    with pytest.raises(AuthError):
        signer.verify(body + "." + variant)


def test_session_token_rejects_padded_and_truncated_encodings():
    signer = _signer()
    token, _ = signer.issue("device-1")
    body, signature = token.split(".", 1)
    with pytest.raises(AuthError):
        signer.verify(body + "." + signature + "=")
    with pytest.raises(AuthError):
        signer.verify(body + "." + signature[:-1])


def test_session_token_rejects_non_ascii_material_as_auth_error():
    # A header can carry non-ASCII after latin-1 decoding; that must be a bad
    # credential, not an unhandled UnicodeEncodeError escaping the handler.
    signer = _signer()
    token, _ = signer.issue("device-1")
    _, signature = token.split(".", 1)
    with pytest.raises(AuthError):
        signer.verify("\xe9" + "." + signature)
    with pytest.raises(AuthError):
        signer.verify("\xe9.\xff")


def test_bearer_extraction_rejects_duplicate_authorization_headers():
    assert _bearer_from_request(_Request(["Bearer first", "Bearer second"])) is None
    assert _bearer_from_request(_Request(["Bearer only"])) == "only"


def test_bearer_extraction_accepts_case_insensitive_scheme_and_surrounding_space():
    assert _bearer_from_request(_Request(["bearer token-1"])) == "token-1"
    assert _bearer_from_request(_Request(["BEARER token-2"])) == "token-2"
    assert _bearer_from_request(_Request(["Bearer   token-3  "])) == "token-3"


@pytest.mark.parametrize("value", ["", "Bearer", "Bearer ", "Basic token", "bearer\t"])
def test_bearer_extraction_rejects_blank_or_other_schemes(value):
    assert _bearer_from_request(_Request([value])) is None


def test_bearer_extraction_works_without_getlist_and_rejects_missing_header():
    assert _bearer_from_request(_PlainRequest("Bearer token-4")) == "token-4"
    assert _bearer_from_request(_PlainRequest(None)) is None


class _MetricsPlane:
    """Minimal delivery plane so the real FastAPI app can start."""

    def __init__(self, _db_path: str) -> None:
        pass

    def metrics(self, subscription_id: str, revision: int, *, as_of: str):
        return {"subscription_id": subscription_id, "revision": revision, "as_of": as_of}

    def claim(self, *_args, **_kwargs):
        return []

    def ack(self, *_args, **_kwargs):
        return {"state": "ACKED"}

    def nack(self, *_args, **_kwargs):
        return {"state": "PENDING"}

    def recover_expired(self, *_args, **_kwargs):
        return []

    def close(self) -> None:
        pass


def test_intelligence_gateway_wiring_rejects_duplicate_headers_and_accepts_lowercase(tmp_path):
    testclient = pytest.importorskip("fastapi.testclient")
    from icarus_engine import intelligence_gateway as gateway

    app = gateway.create_intelligence_gateway_app(
        db_path=str(tmp_path / "gateway.db"),
        bearer_token="bearer-secret",
        plane_factory=_MetricsPlane,
    )
    url = "/v1/intelligence/metrics?subscription_id=sub-live&revision=1"
    with testclient.TestClient(app) as client:
        assert client.get(
            url, headers={"host": "localhost", "authorization": "Bearer bearer-secret"}
        ).status_code == 200
        assert client.get(
            url, headers={"host": "localhost", "authorization": "bearer bearer-secret"}
        ).status_code == 200
        duplicate = client.get(
            url,
            headers=[
                ("host", "localhost"),
                ("authorization", "Bearer bearer-secret"),
                ("authorization", "Bearer bearer-secret"),
            ],
        )
        assert duplicate.status_code == 401
        assert duplicate.json()["code"] == "AUTH_FAILED"
        assert client.get(
            url, headers={"host": "localhost", "authorization": "Bearer "}
        ).status_code == 401


def test_gateway_answers_503_instead_of_dropping_on_a_corrupt_device_store(tmp_path):
    # A corrupt devices.json used to raise ValueError out of _session_device and
    # surface as a dropped connection with a handler traceback. It must fail
    # closed with a clean, retryable 503.
    import json
    import threading
    import urllib.error
    import urllib.request

    from icarus_mobile_gateway.server import make_server

    server = make_server(
        "127.0.0.1", 0,
        data_dir=tmp_path,
        pairing_secret="pairing-secret-0123456789",
        start_background=False,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        store = tmp_path / "mobile_gateway" / "devices.json"
        token, _ = server.gateway_context.signer.issue("device-1")
        store.write_text("{truncated", encoding="utf-8")
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_address[1]}/v1/snapshot",
            headers={"Authorization": f"Bearer {token}"},
        )
        try:
            urllib.request.urlopen(request, timeout=5)
            raise AssertionError("a corrupt device store must not serve a snapshot")
        except urllib.error.HTTPError as exc:
            assert exc.code == 503
            assert json.loads(exc.read().decode("utf-8"))["detail"].endswith("unavailable")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
