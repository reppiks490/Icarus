"""Settings — read once from environment / .env (python-dotenv is optional)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List


DEFAULT_SECRETS = frozenset({"", "change-me", "change-me-too", "replace-me", "replace-me-too"})
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv  # type: ignore
    except Exception:  # plain environment variables still work
        return

    # The plant owns $ICARUS_HOME/.env (icarus-plant init writes it there).
    # Load that location first so a supervised bridge sees the same persisted
    # settings after restart even though its working directory is the repo.
    candidates = []
    home = os.environ.get("ICARUS_HOME")
    if home:
        candidates.append(Path(home).expanduser() / ".env")
    candidates.extend((Path.cwd() / ".env", Path.home() / ".icarus-bridge" / ".env"))

    seen = set()
    for p in candidates:
        key = str(p.resolve()) if p.exists() else str(p.absolute())
        if key in seen:
            continue
        seen.add(key)
        if p.exists():
            load_dotenv(p, override=False)


def _bool(v: str | None, default: bool) -> bool:
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on", "y")


def _float(v: str | None, default: float) -> float:
    try:
        return float(v) if v not in (None, "") else default
    except ValueError:
        return default


def _int(v: str | None, default: int) -> int:
    try:
        return int(v) if v not in (None, "") else default
    except ValueError:
        return default


def _list(v: str | None, default: List[str]) -> List[str]:
    if v is None or v.strip() == "":
        return default
    return [x.strip() for x in v.split(",") if x.strip()]


def _symbol_map(v: str | None) -> Dict[str, str]:
    """'NQ1!:QQQ,ES1!:SPY' -> {'NQ1!': 'QQQ', 'ES1!': 'SPY'} (keys upper-cased)."""
    default = {
        "NQ1!": "QQQ", "NQ": "QQQ", "MNQ1!": "QQQ", "MNQ": "QQQ", "NQ1": "QQQ",
        "ES1!": "SPY", "ES": "SPY", "MES1!": "SPY", "MES": "SPY",
        "RTY1!": "IWM", "YM1!": "DIA",
        "QQQ": "QQQ", "SPY": "SPY", "TQQQ": "TQQQ",
    }
    if not v:
        return default
    out = dict(default)
    for pair in v.split(","):
        if ":" in pair:
            k, s = pair.split(":", 1)
            out[k.strip().upper()] = s.strip().upper()
    return out


@dataclass
class Settings:
    # ── Alpaca ──
    alpaca_api_key: str = ""
    alpaca_secret_key: str = ""
    alpaca_paper: bool = True

    # ── HTTP ──
    host: str = "127.0.0.1"
    port: int = 8787
    webhook_secret: str = ""
    admin_token: str = ""
    allow_remote_bind: bool = False
    trusted_proxy_ips: List[str] = field(default_factory=list)
    enforce_ip_allowlist: bool = False
    allowed_ips: List[str] = field(default_factory=lambda: [
        # TradingView's published webhook source IPs
        "52.89.214.238", "34.212.75.30", "54.218.53.128", "52.32.178.7",
    ])

    # ── Execution ──
    execution_mode: str = "mirror"          # mirror | bracket | shadow
    symbol_map: Dict[str, str] = field(default_factory=lambda: _symbol_map(None))
    leverage_factor: float = 1.0            # 1.0 for QQQ, 3.0 for TQQQ (scales % levels)
    sizing_mode: str = "notional"           # notional | fixed_shares | risk
    notional_per_contract_usd: float = 20000.0
    fixed_shares_per_contract: float = 40.0
    risk_per_contract_usd: float = 300.0    # risk mode: shares = risk / (sl_pct * price)
    max_position_shares: int = 400
    daily_loss_limit_usd: float = 2000.0
    allow_extended_hours: bool = False
    protective_stop: bool = True
    default_tp1_pts: float = 15.0
    default_tp2_pts: float = 30.0
    default_sl_pts: float = 45.0
    dedup_window_sec: float = 90.0

    # ── Storage ──
    db_path: str = "icarus_bridge.db"
    log_path: str = "icarus_bridge.log"

    @classmethod
    def load(cls) -> "Settings":
        _load_dotenv()
        e = os.environ.get
        s = cls(
            alpaca_api_key=e("ALPACA_API_KEY", ""),
            alpaca_secret_key=e("ALPACA_SECRET_KEY", ""),
            alpaca_paper=_bool(e("ALPACA_PAPER"), True),
            host=e("HOST", "127.0.0.1"),
            port=_int(e("PORT"), 8787),
            webhook_secret=e("WEBHOOK_SECRET", ""),
            admin_token=e("ADMIN_TOKEN", ""),
            allow_remote_bind=_bool(e("ALLOW_REMOTE_BIND"), False),
            trusted_proxy_ips=_list(e("TRUSTED_PROXY_IPS"), []),
            enforce_ip_allowlist=_bool(e("ENFORCE_IP_ALLOWLIST"), False),
            allowed_ips=_list(e("ALLOWED_IPS"), cls().allowed_ips),
            execution_mode=e("EXECUTION_MODE", "mirror").strip().lower(),
            symbol_map=_symbol_map(e("SYMBOL_MAP")),
            leverage_factor=_float(e("LEVERAGE_FACTOR"), 1.0),
            sizing_mode=e("SIZING_MODE", "notional").strip().lower(),
            notional_per_contract_usd=_float(e("NOTIONAL_PER_CONTRACT_USD"), 20000.0),
            fixed_shares_per_contract=_float(e("FIXED_SHARES_PER_CONTRACT"), 40.0),
            risk_per_contract_usd=_float(e("RISK_PER_CONTRACT_USD"), 300.0),
            max_position_shares=_int(e("MAX_POSITION_SHARES"), 400),
            daily_loss_limit_usd=_float(e("DAILY_LOSS_LIMIT_USD"), 2000.0),
            allow_extended_hours=_bool(e("ALLOW_EXTENDED_HOURS"), False),
            protective_stop=_bool(e("PROTECTIVE_STOP"), True),
            default_tp1_pts=_float(e("DEFAULT_TP1_PTS"), 15.0),
            default_tp2_pts=_float(e("DEFAULT_TP2_PTS"), 30.0),
            default_sl_pts=_float(e("DEFAULT_SL_PTS"), 45.0),
            dedup_window_sec=_float(e("DEDUP_WINDOW_SEC"), 90.0),
            db_path=e("DB_PATH", "icarus_bridge.db"),
            log_path=e("LOG_PATH", "icarus_bridge.log"),
        )
        if s.execution_mode not in ("mirror", "bracket", "shadow"):
            s.execution_mode = "mirror"
        if s.sizing_mode not in ("notional", "fixed_shares", "risk"):
            s.sizing_mode = "notional"
        return s

    def validate_execution_authority(self) -> None:
        """Live broker authority is disabled; shadow mode never reaches Alpaca."""
        if self.execution_mode != "shadow" and not self.alpaca_paper:
            raise ValueError(
                "live Alpaca execution is disabled: ALPACA_PAPER must be true "
                "unless EXECUTION_MODE=shadow"
            )

    def validate_startup(self) -> None:
        """Fail closed before a network-facing listener or broker is created."""
        self.validate_execution_authority()
        if self.host not in LOOPBACK_HOSTS and not self.allow_remote_bind:
            raise ValueError(
                "non-loopback bridge binding requires ALLOW_REMOTE_BIND=true "
                "and a deliberately secured deployment"
            )
        if self.webhook_secret in DEFAULT_SECRETS:
            raise ValueError("WEBHOOK_SECRET must be set to a non-default value before serving")
        if self.admin_token in DEFAULT_SECRETS:
            raise ValueError("ADMIN_TOKEN must be set to a non-default value before serving")

    def public_dict(self) -> dict:
        """Config view safe to show in the dashboard / MCP (no secrets)."""
        d = self.__dict__.copy()
        d["alpaca_api_key"] = ("set" if self.alpaca_api_key else "MISSING")
        d["alpaca_secret_key"] = ("set" if self.alpaca_secret_key else "MISSING")
        d["webhook_secret"] = ("set" if self.webhook_secret not in DEFAULT_SECRETS else "DEFAULT — change it")
        d["admin_token"] = ("set" if self.admin_token not in DEFAULT_SECRETS else "DEFAULT — change it")
        return d
