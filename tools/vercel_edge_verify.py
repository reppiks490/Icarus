"""Read-only ICARUS cloud release smoke test; no engine or broker credentials."""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

SURFACE = "icarus-vercel-edge"
MAX_BYTES = 65536


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict
    body: dict


def validate_origin(value):
    p = urllib.parse.urlsplit(value)
    if (p.scheme != "https" or not p.hostname or p.username is not None
            or p.password is not None or p.path not in ("", "/") or p.query or p.fragment):
        raise ValueError("expected a bare HTTPS origin")
    p.port  # reject invalid ports
    return f"https://{p.netloc}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def make_fetch(origin):
    origin = validate_origin(origin)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    bypass = os.environ.get("VERCEL_AUTOMATION_BYPASS_SECRET", "")
    if bypass and validate_origin(os.environ.get("VERCEL_EXPECTED_ORIGIN", "")) != origin:
        raise ValueError("protection bypass must be bound to VERCEL_EXPECTED_ORIGIN")

    def fetch(path):
        headers = {"Accept": "application/json"}
        if bypass:
            headers["x-vercel-protection-bypass"] = bypass
        req = urllib.request.Request(origin + path, headers=headers, method="GET")
        try:
            response = opener.open(req, timeout=10)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("oversized response")
            body = json.loads(data)
            if not isinstance(body, dict):
                raise ValueError("expected JSON object")
            return Response(response.code, {k.lower(): v for k, v in response.headers.items()}, body)
    return fetch


def verify(fetch, expected_commit, environment):
    if not re.fullmatch(r"[0-9a-f]{12,40}", expected_commit):
        raise ValueError("expected 12-40 lowercase hexadecimal commit characters")
    results = []
    for path in ("/healthz", "/api/deployment", "/api/engine/status"):
        try:
            r = fetch(path)
            b = r.body
            checks = {
                "no_store": "no-store" in {x.strip().lower() for x in r.headers.get("cache-control", "").split(",")},
                "execution_disabled": b.get("execution_authorized") is False,
                "production_decisions_disabled": b.get("production_decision_authorized") is False,
            }
            if path == "/healthz":
                checks.update(http_ok=r.status == 200, healthy=b.get("ok") is True, surface=b.get("surface") == SURFACE)
            elif path == "/api/deployment":
                checks.update(http_ok=r.status == 200, surface=b.get("surface") == SURFACE,
                              environment=b.get("environment") == environment,
                              commit=b.get("commit") == expected_commit[:12])
            else:
                checks.update(denied=(r.status, b.get("status")) in {(401, "unauthorized"), (503, "access_not_configured"), (503, "access_misconfigured")},
                              no_engine_data="engine" not in b, not_ok=b.get("ok") is False)
            results.append({"route": path, "http_status": r.status, "ok": all(checks.values()), "failed": [k for k, v in checks.items() if not v]})
        except Exception as exc:
            results.append({"route": path, "ok": False, "error_type": type(exc).__name__})
    return {"ok": all(r["ok"] for r in results), "expected_commit": expected_commit[:12], "environment": environment, "checks": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--expect-commit", required=True)
    parser.add_argument("--environment", choices=("production", "preview"), default="production")
    args = parser.parse_args(argv)
    try:
        report = verify(make_fetch(args.origin), args.expect_commit, args.environment)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
