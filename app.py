"""Read-only Vercel edge surface for ICARUS.

This is deliberately not the stateful local engine. Vercel Functions have no
durable local disk, no long-lived broker process, and no WebSocket gateway, so
this app exposes only deployment/health metadata plus an optional read-only
relay to a separately hosted engine's public status endpoint.

The entrypoint is ``app`` because that is the name Vercel's Python runtime
loads. See docs/VERCEL.md for project and environment setup.
"""
from __future__ import annotations

import html
import hmac
import ipaddress
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from fastapi import FastAPI, Header
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

SURFACE = "icarus-vercel-edge"
MAX_ENGINE_BYTES = 1_000_000
DEFAULT_ENGINE_TIMEOUT = 4.0
MIN_EDGE_TOKEN_LENGTH = 32
AUTHORITY = {
    "execution_authorized": False,
    "production_decision_authorized": False,
}


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _deployment() -> dict[str, Any]:
    url = _env("VERCEL_URL")
    production_url = _env("VERCEL_PROJECT_PRODUCTION_URL")
    return {
        "surface": SURFACE,
        "environment": _env("VERCEL_ENV") or "local",
        "region": _env("VERCEL_REGION") or None,
        "commit": (_env("VERCEL_GIT_COMMIT_SHA") or "")[:12] or None,
        "deployment_url": f"https://{url}" if url and not url.startswith("http") else (url or None),
        "production_url": (
            f"https://{production_url}"
            if production_url and not production_url.startswith("http")
            else (production_url or None)
        ),
    }


def _relay_enabled() -> bool:
    return (_env("VERCEL_ENV") or "local") in {"production", "local", "development"}


def _engine_base_url() -> str:
    raw = _env("ICARUS_ENGINE_URL")
    if not raw:
        raise ValueError("ICARUS_ENGINE_URL is not configured")
    if any(ord(c) < 32 or ord(c) == 127 for c in raw):
        raise ValueError("ICARUS_ENGINE_URL contains invalid characters")
    try:
        parsed = urllib.parse.urlsplit(raw)
        host = (parsed.hostname or "").lower().rstrip(".")
        parsed.port
    except ValueError:
        raise ValueError("ICARUS_ENGINE_URL must be a valid origin") from None
    if parsed.scheme not in {"https", "http"} or not host:
        raise ValueError("ICARUS_ENGINE_URL must be an http(s) origin")
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError("ICARUS_ENGINE_URL must not contain credentials, a query, or a fragment")
    if parsed.path not in {"", "/"}:
        raise ValueError("ICARUS_ENGINE_URL must be an origin without a path")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    loopback = host == "localhost" or host.endswith(".localhost") or bool(address and address.is_loopback)
    cloud = bool(_env("VERCEL_ENV")) and _env("VERCEL_ENV") not in {"local", "development"}
    if cloud and (loopback or (address is not None and not address.is_global)):
        raise ValueError("cloud relay requires a reachable HTTPS origin")
    if parsed.scheme == "http" and (cloud or not loopback or _env("ICARUS_EDGE_ALLOW_HTTP") != "1"):
        raise ValueError("plain HTTP is permitted only for explicitly enabled local loopback")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so a bearer token is never replayed to a new URL."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_ENGINE_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def _open_engine(request: urllib.request.Request, timeout: float):
    return _ENGINE_OPENER.open(request, timeout=timeout)


def _edge_token() -> str:
    return _env("ICARUS_EDGE_TOKEN")


def _edge_access_ready() -> bool:
    return len(_edge_token()) >= MIN_EDGE_TOKEN_LENGTH


def _edge_authorized(authorization: str | None) -> bool:
    expected = _edge_token()
    if not expected or not authorization:
        return False
    scheme, _, provided = authorization.partition(" ")
    if scheme.lower() != "bearer" or not provided:
        return False
    return hmac.compare_digest(provided.strip().encode("utf-8"), expected.encode("utf-8"))


def _engine_timeout() -> float:
    try:
        value = float(_env("ICARUS_ENGINE_TIMEOUT") or DEFAULT_ENGINE_TIMEOUT)
    except ValueError:
        return DEFAULT_ENGINE_TIMEOUT
    return max(1.0, min(value, 15.0))


def _read_engine_status() -> dict[str, Any]:
    base = _engine_base_url()
    request = urllib.request.Request(
        f"{base}/status/public",
        headers={
            "Accept": "application/json",
            "User-Agent": f"{SURFACE}/1",
        },
        method="GET",
    )
    token = _env("ICARUS_ENGINE_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with _open_engine(request, timeout=_engine_timeout()) as response:
            body = response.read(MAX_ENGINE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        reason = "engine_auth_failed" if exc.code in {401, 403} else "engine_http_error"
        return {"ok": False, "reason": reason, "status": exc.code}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"ok": False, "reason": "engine_unreachable", "detail": type(exc).__name__}
    if len(body) > MAX_ENGINE_BYTES:
        return {"ok": False, "reason": "engine_response_too_large"}
    try:
        payload = json.loads(body.decode("utf-8"))
        json.dumps(payload, allow_nan=False)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return {"ok": False, "reason": "engine_invalid_json"}
    if not isinstance(payload, dict):
        return {"ok": False, "reason": "engine_invalid_payload"}
    return {"ok": True, "engine": {**payload, "permissions": {"can_write": False}, **AUTHORITY}}


app = FastAPI(
    title="ICARUS Vercel Edge",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.middleware("http")
async def edge_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-store")
    response.headers.setdefault("X-ICARUS-Surface", SURFACE)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    return response


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    deployment = _deployment()
    lines = "".join(
        f"<li><strong>{html.escape(str(key))}</strong>: {html.escape(str(value))}</li>"
        for key, value in deployment.items()
        if value is not None
    )
    return HTMLResponse(
        f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ICARUS edge</title>
<style>
:root{{color-scheme:dark}}body{{margin:0;background:#080b12;color:#dce6f5;font:16px/1.5 system-ui,sans-serif}}
main{{max-width:760px;margin:8vh auto;padding:0 24px}}h1{{font-size:clamp(2rem,6vw,4rem);margin:0 0 .5rem}}
code{{background:#121a28;padding:.15rem .35rem;border-radius:4px}}li{{margin:.35rem 0}}
.pill{{display:inline-block;border:1px solid #2d4a6b;border-radius:999px;padding:.2rem .6rem;color:#8fb8df}}
</style></head>
<body><main>
<p class="pill">read-only edge surface</p>
<h1>ICARUS</h1>
<p>This Vercel deployment exposes only health, deployment metadata, and an optional
read-only relay to a separately hosted engine. It never arms a broker or makes a
production decision.</p>
<ul>{lines}</ul>
<p><a href="/healthz">/healthz</a> · <a href="/api/deployment">/api/deployment</a> ·
<a href="/api/health">/api/health</a></p>
<p>The engine status relay requires a bearer token and is documented in
<code>docs/VERCEL.md</code>.</p>
</main></body></html>"""
    )


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots() -> str:
    return "User-agent: *\nDisallow: /\n"


@app.get("/healthz")
def healthz() -> dict[str, Any]:
    return {
        "ok": True,
        "surface": SURFACE,
        "time": int(time.time()),
        "engine_configured": _relay_enabled() and bool(_env("ICARUS_ENGINE_URL")),
        "engine_status_access_configured": _relay_enabled() and _edge_access_ready(),
        **AUTHORITY,
    }


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return healthz()


@app.get("/health")
def health() -> dict[str, Any]:
    return healthz()


@app.get("/api/deployment")
def deployment() -> dict[str, Any]:
    return {**_deployment(), **AUTHORITY}


@app.get("/api/engine/status")
def engine_status(authorization: str | None = Header(default=None)):
    if not _relay_enabled():
        return JSONResponse(status_code=503, content={"ok": False, "status": "access_not_configured", "detail": "Engine relay disabled in preview", **AUTHORITY})
    if not _edge_token():
        return JSONResponse(
            status_code=503,
            content={
                "ok": False,
                "status": "access_not_configured",
                "detail": "ICARUS_EDGE_TOKEN is required before this route can relay engine status",
                **AUTHORITY,
            },
        )
    if not _edge_access_ready():
        return JSONResponse(
            status_code=503,
            content={
                "ok": False,
                "status": "access_misconfigured",
                "detail": f"ICARUS_EDGE_TOKEN must be at least {MIN_EDGE_TOKEN_LENGTH} characters",
                **AUTHORITY,
            },
        )
    if not _edge_authorized(authorization):
        return JSONResponse(
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
            content={"ok": False, "status": "unauthorized", **AUTHORITY},
        )
    try:
        _engine_base_url()
    except ValueError as exc:
        return JSONResponse(
            status_code=503,
            content={
                "ok": False,
                "status": "not_configured",
                "detail": str(exc),
                **AUTHORITY,
            },
        )
    result = _read_engine_status()
    if not result.get("ok"):
        return JSONResponse(status_code=502, content={**result, **AUTHORITY})
    return {**result, **AUTHORITY}
