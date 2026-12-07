"""FastAPI app: TradingView webhook receiver + admin API + live dashboard.

  POST /webhook            TradingView posts here (secret inside the JSON body)
  GET  /                   live dashboard (auto-refresh)
  GET  /healthz            liveness (no auth)
  GET  /status             full status JSON        (admin token)
  GET  /admin/alerts       recent alerts            (admin token)
  GET  /admin/orders       recent orders            (admin token)
  GET  /admin/report       TV-vs-paper reality gap  (admin token)
  GET  /admin/log          recent log               (admin token)
  GET  /admin/config       config (secrets masked)  (admin token)
  POST /admin/pause        {"reason": "..."}        (admin token)
  POST /admin/resume                                (admin token)
  POST /admin/flatten      {"confirm": true}        (admin token)
  POST /admin/simulate     alert JSON to inject     (admin token)
  POST /admin/state        {"key":..,"value":..}    (admin token)

The admin token travels as `Authorization: Bearer <ADMIN_TOKEN>`; bind the
server to localhost or put it behind the tunnel with the token kept private.

The IP allowlist compares the TCP peer address. X-Forwarded-For / CF-Connecting-IP
are honoured only when the immediate peer appears in TRUSTED_PROXY_IPS; otherwise a
remote caller could name an allowlisted address in a header and bypass the list.
"""
from __future__ import annotations

import hmac
import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from icarus_engine import brand
from .config import Settings
from .executor import ExecutionEngine
from .journal import Journal
from .models import AlertParseError, parse_alert

log = logging.getLogger("icarus_bridge")

_SECRET_JSON = re.compile(r'("secret"\s*:\s*")[^"]*(")', re.IGNORECASE)
_SECRET_ASSIGNED = re.compile(r"\b(secret\s*[=:]\s*)[^\s,;&}]+", re.IGNORECASE)
_BODY_EXCERPT = re.compile(r"\s*\|\s*body=.*$", re.DOTALL)
_DEFAULT_SECRETS = ("", "change-me", "change-me-too")


def _redact_secrets(text: str) -> str:
    """Mask the shared secret in a payload excerpt before it is journaled (#540)."""
    text = _SECRET_JSON.sub(r"\1[REDACTED]\2", text)
    return _SECRET_ASSIGNED.sub(r"\1[REDACTED]", text)


def _public_text(text: str, secrets: tuple[str, ...]) -> str:
    """Redact credential patterns and configured values on public egress (#542)."""
    text = _SECRET_JSON.sub(r"\1[REDACTED]\2", text)
    text = _SECRET_ASSIGNED.sub(r"\1[REDACTED]", text)
    for value in secrets:
        if value and value not in _DEFAULT_SECRETS:
            text = text.replace(value, "[REDACTED]")
    return text


def _public_scrub(value: Any, secrets: tuple[str, ...]) -> Any:
    """Recursively scrub the tokenless dashboard payload before it leaves the app."""
    if isinstance(value, dict):
        return {k: _public_scrub(v, secrets) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_public_scrub(v, secrets) for v in value]
    if isinstance(value, str):
        return _public_text(value, secrets)
    return value


def _public_alert_row(row: dict) -> dict:
    """Exclude arbitrary alert payloads and comments from anonymous responses."""
    public = {k: v for k, v in row.items() if k not in ("raw", "meta")}
    if public.get("comment"):
        public["comment"] = "[REDACTED]"
    if "raw" in row or "meta" in row:
        public["private_payload"] = "[REDACTED]"
    return public


def build_broker(cfg: Settings):
    if cfg.execution_mode == "shadow":
        from .brokers.shadow import ShadowBroker
        return ShadowBroker(market_open=True)
    from .brokers.alpaca_broker import AlpacaBroker
    return AlpacaBroker(cfg.alpaca_api_key, cfg.alpaca_secret_key, paper=cfg.alpaca_paper)


def create_app(cfg: Optional[Settings] = None, broker=None, journal: Optional[Journal] = None) -> FastAPI:
    cfg = cfg or Settings.load()
    journal = journal or Journal(cfg.db_path)
    broker = broker or build_broker(cfg)
    engine = ExecutionEngine(cfg, broker, journal)
    public_secrets = (cfg.webhook_secret, cfg.admin_token, cfg.alpaca_api_key, cfg.alpaca_secret_key)

    app = FastAPI(title="ICARUS Bridge", version="0.1.0", docs_url=None, redoc_url=None)
    app.state.cfg = cfg
    app.state.engine = engine
    app.state.journal = journal
    app.state.broker = broker
    app.state.public_url = None
    journal.log("INFO", f"bridge started: mode={cfg.execution_mode} broker={getattr(broker, 'name', '?')}")

    # ── equity sampler: one row every 20 s while the broker answers (feeds the equity chart + day P&L) ──
    def _sampler() -> None:
        while True:
            try:
                acct = broker.account()
                eq = float(acct.get("equity") or 0.0)
                try:
                    unreal = sum(float(p.get("unrealized_pl") or 0.0) for p in broker.positions())
                except Exception:
                    # An unreadable positions call is not zero P&L: keep the
                    # equity point and record the field as unknown.
                    unreal = None
                if eq > 0:
                    journal.add_equity(eq, float(acct.get("cash") or 0.0), unreal)
                    today = time.strftime("%Y-%m-%d")
                    day = journal.get_state("day_start", {}) or {}
                    if day.get("date") != today:
                        journal.set_state("day_start", {"date": today, "equity": eq})
            except Exception:
                pass
            time.sleep(20)
    threading.Thread(target=_sampler, daemon=True, name="equity-sampler").start()

    # ── auth ──
    def admin(authorization: str = Header(default="")) -> None:
        scheme, _, tok = authorization.partition(" ")
        tok = tok.strip()
        if scheme.lower() != "bearer" or not tok:
            raise HTTPException(status_code=401, detail="bad admin token")
        if not cfg.admin_token.strip() or cfg.admin_token.strip() in _DEFAULT_SECRETS:
            raise HTTPException(status_code=401, detail="bad admin token")
        expected = cfg.admin_token.encode("utf-8")
        if not expected or not hmac.compare_digest(tok.encode("utf-8"), expected):
            raise HTTPException(status_code=401, detail="bad admin token")

    # ── webhook ──
    def _source_ip(request: Request) -> str:
        """Resolve the webhook source without trusting caller-supplied headers.

        A forwarding header is only meaningful behind a proxy that overwrites it,
        so it is read only when the immediate TCP peer is an explicitly configured
        trusted proxy. Every other caller is identified by its peer address.
        """
        peer = request.client.host if request.client else ""
        if peer and peer in cfg.trusted_proxy_ips:
            forwarded = (request.headers.get("x-forwarded-for", "")
                         or request.headers.get("cf-connecting-ip", ""))
            if forwarded:
                return forwarded.split(",")[0].strip()
        return peer

    @app.post("/webhook")
    async def webhook(request: Request):
        if not cfg.webhook_secret.strip() or cfg.webhook_secret.strip() in _DEFAULT_SECRETS:
            # Never parse or dispatch an alert when the deployment has no private credential.
            raise HTTPException(status_code=503, detail="webhook authentication is not configured")
        body = await request.body()
        src_ip = _source_ip(request)
        if cfg.enforce_ip_allowlist and src_ip not in cfg.allowed_ips:
            journal.log("WARN", f"webhook rejected: ip {src_ip} not in allowlist")
            raise HTTPException(status_code=403, detail="source ip not allowed")
        try:
            alert = parse_alert(body, expected_secret=cfg.webhook_secret)
        except AlertParseError as ex:
            # A malformed payload cannot be safely redacted. Never persist its bytes.
            journal.log("WARN", f"webhook parse error from {src_ip}: {ex}")
            # 200 so TradingView doesn't disable the alert after repeated failures; the reason is journaled
            return JSONResponse({"ok": False, "error": str(ex)}, status_code=200)
        res = engine.handle_alert(alert)
        return {"ok": res.status in ("executed", "partial", "journaled", "duplicate"), "status": res.status,
                "note": res.note, "symbol": res.symbol, "target_shares": res.target_shares}

    # ── health / status ──
    @app.get("/healthz")
    def healthz():
        return {"ok": True, "mode": cfg.execution_mode, "paused": engine.paused(), "ts": time.time()}

    @app.get("/status", dependencies=[Depends(admin)])
    def status():
        st = engine.status()
        st["public_url"] = app.state.public_url
        st["config"] = cfg.public_dict()
        st["recent_alerts"] = journal.recent_alerts(15)
        st["recent_orders"] = journal.recent_orders(15)
        return st

    @app.get("/status/public")
    def status_public():
        """Dashboard feed — tokenless, so credentials must never cross this boundary.

        Bind to localhost or accept that the trading view is readable. Journal
        request-body excerpts and configured secrets are scrubbed before return.
        """
        st = engine.status()
        acct = st.get("account") or {}
        day = journal.get_state("day_start", {}) or {}
        gap = journal.tv_vs_paper(60)
        lat = sorted(r["latency_sec"] for r in gap if r.get("latency_sec") is not None)
        slip = sorted(r["slippage_bps"] for r in gap if r.get("slippage_bps") is not None)
        log_rows = []
        for row in journal.recent_log(40):
            msg = _BODY_EXCERPT.sub("", str(row.get("msg", "")))
            log_rows.append({**row, "msg": _public_text(msg, public_secrets)})
        payload = {
            "now": time.time(), "mode": st["mode"], "broker": st["broker"], "paused": st["paused"],
            "pause_reason": st["pause_reason"], "uptime_sec": st["uptime_sec"],
            "last_alert_age_sec": st["last_alert_age_sec"], "last_error": st["last_error"],
            "market": st.get("market"), "quotes": st.get("quotes", {}),
            "account": {k: acct.get(k) for k in ("equity", "cash", "buying_power", "status", "paper")},
            "day_start_equity": day.get("equity"), "day_start_date": day.get("date"),
            "positions": st.get("positions", []), "open_orders": st.get("open_orders", []),
            "symbol_state": st.get("symbol_state", {}),
            "alerts": [_public_alert_row(row) for row in journal.recent_alerts(25)], "orders": journal.recent_orders(25), "log": log_rows,
            "equity_series": journal.equity_series(86400.0), "counts_today": journal.counts_today(),
            "gap": {"n": len(gap), "latency": lat[-40:], "slippage_bps": slip[-40:],
                    "median_latency_sec": (lat[len(lat) // 2] if lat else None),
                    "median_slippage_bps": (slip[len(slip) // 2] if slip else None),
                    "rows": [_public_alert_row(row) for row in gap[:12]]},
            "limits": {"max_position_shares": cfg.max_position_shares, "daily_loss_limit_usd": cfg.daily_loss_limit_usd,
                       "sizing_mode": cfg.sizing_mode, "notional_per_contract_usd": cfg.notional_per_contract_usd,
                       "leverage_factor": cfg.leverage_factor, "symbol_map": cfg.symbol_map},
            "public_url": app.state.public_url or journal.get_state("public_url"), "broker_error": st.get("broker_error"),
        }
        return _public_scrub(payload, public_secrets)

    # ── admin ──
    @app.get("/admin/alerts", dependencies=[Depends(admin)])
    def alerts(limit: int = 50):
        return journal.recent_alerts(limit)

    @app.get("/admin/orders", dependencies=[Depends(admin)])
    def orders(limit: int = 50):
        return journal.recent_orders(limit)

    @app.get("/admin/report", dependencies=[Depends(admin)])
    def report(limit: int = 200):
        return journal.tv_vs_paper(limit)

    @app.get("/admin/log", dependencies=[Depends(admin)])
    def logs(limit: int = 100):
        return journal.recent_log(limit)

    @app.get("/admin/config", dependencies=[Depends(admin)])
    def config():
        return cfg.public_dict()

    @app.post("/admin/pause", dependencies=[Depends(admin)])
    async def pause(request: Request):
        body = await _json(request)
        engine.pause(str(body.get("reason", "manual")))
        return {"ok": True, "paused": True}

    @app.post("/admin/resume", dependencies=[Depends(admin)])
    def resume():
        engine.resume()
        return {"ok": True, "paused": False}

    @app.post("/admin/flatten", dependencies=[Depends(admin)])
    async def flatten(request: Request):
        body = await _json(request)
        if not body.get("confirm"):
            raise HTTPException(status_code=400, detail="pass {\"confirm\": true}")
        return engine.flatten_all(str(body.get("reason", "manual")))

    @app.post("/admin/simulate", dependencies=[Depends(admin)])
    async def simulate(request: Request):
        body = await request.body()
        try:
            alert = parse_alert(body)   # secret not required on the admin path
        except AlertParseError as ex:
            raise HTTPException(status_code=400, detail=str(ex))
        res = engine.handle_alert(alert, simulated=True)
        return {"status": res.status, "note": res.note, "symbol": res.symbol, "target_shares": res.target_shares,
                "orders": res.orders}

    @app.post("/admin/state", dependencies=[Depends(admin)])
    async def set_state(request: Request):
        body = await _json(request)
        key = str(body.get("key", "")).strip()
        if not key or key in ("paused",):
            raise HTTPException(status_code=400, detail="bad key")
        journal.set_state(key, body.get("value"))
        return {"ok": True, "key": key, "value": body.get("value")}

    # ── dashboard ──
    @app.get("/", response_class=HTMLResponse)
    def dashboard():
        return brand.render((Path(__file__).parent / "dashboard.html").read_bytes()).decode("utf-8")

    return app


async def _json(request: Request) -> Dict[str, Any]:
    try:
        raw = await request.body()
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="invalid JSON")
