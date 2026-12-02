"""Safe projections for the unauthenticated dashboard surface."""
from __future__ import annotations

import time
from typing import Any


def safe_error(value: Any, label: str = "error") -> str | None:
    """Return a useful presence signal without exposing raw exception text.

    Broker and parser exceptions can embed credentials, URLs, or alert payloads.
    Authenticated ``/status`` keeps the full diagnostic; the public dashboard only
    needs to know whether an error is active.
    """
    if not value:
        return None
    return f"{label}: details require the admin token"


def public_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strip operator-only free text from rows shown on the public dashboard.

    Notes/comments/raw payloads can carry exception text, broker URLs, or
    credentials. The authenticated admin views keep the complete rows.
    """
    return [{key: value for key, value in row.items()
             if key not in ("raw", "note", "comment")} for row in rows]


def build_public_status(st: dict[str, Any], journal: Any, cfg: Any,
                        public_url: Any = None) -> dict[str, Any]:
    """Build the one dashboard payload shared by the bridge and demo server.

    Every value here is either ordinary market/account state or an explicit
    safe-presence summary. Do not add raw logs, exception strings, or free-text
    alert/order fields without routing them through this projection.
    """
    acct = st.get("account") or {}
    day = journal.get_state("day_start", {}) or {}
    gap = journal.tv_vs_paper(60)
    lat = sorted(r["latency_sec"] for r in gap if r.get("latency_sec") is not None)
    slip = sorted(r["slippage_bps"] for r in gap if r.get("slippage_bps") is not None)
    now = time.time()
    return {
        "now": now, "mode": st["mode"], "broker": st["broker"], "paused": st["paused"],
        "pause_reason": st["pause_reason"], "uptime_sec": st["uptime_sec"],
        "last_alert_age_sec": st["last_alert_age_sec"],
        "last_error": safe_error(st.get("last_error")),
        "market": st.get("market"), "quotes": st.get("quotes", {}),
        "account": {k: acct.get(k) for k in
                    ("equity", "cash", "buying_power", "status", "paper")},
        "day_start_equity": day.get("equity"), "day_start_date": day.get("date"),
        "positions": st.get("positions", []), "open_orders": st.get("open_orders", []),
        "symbol_state": st.get("symbol_state", {}),
        "alerts": public_rows(journal.recent_alerts(25)),
        "orders": public_rows(journal.recent_orders(25)),
        # Operational logs can contain historical or rotated credentials. Only
        # the authenticated /admin/log route may expose them.
        "log": [{"ts": now, "level": "INFO",
                 "msg": "Logs require the admin token; open /admin/log."}],
        "equity_series": journal.equity_series(86400.0), "counts_today": journal.counts_today(),
        "gap": {"n": len(gap), "latency": lat[-40:], "slippage_bps": slip[-40:],
                "median_latency_sec": (lat[len(lat) // 2] if lat else None),
                "median_slippage_bps": (slip[len(slip) // 2] if slip else None),
                "rows": public_rows(gap[:12])},
        "limits": {"max_position_shares": cfg.max_position_shares,
                   "daily_loss_limit_usd": cfg.daily_loss_limit_usd,
                   "sizing_mode": cfg.sizing_mode,
                   "notional_per_contract_usd": cfg.notional_per_contract_usd,
                   "leverage_factor": cfg.leverage_factor, "symbol_map": cfg.symbol_map},
        "public_url": public_url, "broker_error": safe_error(st.get("broker_error"), "broker error"),
    }
