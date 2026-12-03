# Grok (xAI) — 2026-09-20. Whole file. Offline doctor. No network, no broker, no paid feed.
"""Offline health checks. No network, no broker, no paid feed."""
from __future__ import annotations

import importlib.util
import os
from datetime import date
from typing import Any, Dict, List

from .assets import REGISTRY
from .calendar import holiday_coverage
from .feeds.bars import find_history
from .feeds.vintage import ledger_path, verify_vintage_ledger
from .strategy.inputs import Inputs


def fomc_coverage(dates: str | None = None):
    """Latest FOMC *decision* day in the default (or given) list. Grok (xAI) — 2026-09-20."""
    raw = dates if dates is not None else Inputs().fomc_dates
    parsed = []
    for s in str(raw).replace(" ", "").split(","):
        if not s:
            continue
        try:
            parsed.append(date.fromisoformat(s))
        except ValueError:
            continue
    return max(parsed) if parsed else None


def _check(items: List[Dict[str, Any]], name: str, ok: bool, detail: str, *, level: str = "ok") -> None:
    if ok:
        sev = "ok"
    elif level == "warn":
        sev = "warn"
    else:
        sev = "fail"
    items.append({"name": name, "ok": bool(ok), "level": sev, "detail": detail})


def inspect(base_dir: str | None = None, *, today: date | None = None) -> Dict[str, Any]:
    root = os.path.abspath(base_dir or os.getcwd())
    today = today or date.today()
    items: List[Dict[str, Any]] = []

    cov = holiday_coverage("equity")
    days_left = (cov - today).days if cov else None
    if cov is None:
        hol_detail = "holiday table empty"
    else:
        hol_detail = (
            f"last dated entry {cov.isoformat()} ({days_left} days ahead) — "
            "verify on cmegroup.com ~2 weeks before each holiday"
        )
    _check(items, "CME equity holiday table",
           days_left is not None and days_left >= 90,
           hol_detail,
           level="warn")
    _check(items, "CME metals holiday table",
           holiday_coverage("metals") == cov,
           f"metals coverage {holiday_coverage('metals')}",
           level="warn")

    fomc = fomc_coverage()
    fomc_left = (fomc - today).days if fomc else None
    if fomc is None:
        fomc_detail = "FOMC decision-day list empty"
    else:
        fomc_detail = (
            f"last dated entry {fomc.isoformat()} ({fomc_left} days ahead) — "
            "verify on federalreserve.gov; dates are the *decision* (2nd) day of each meeting"
        )
    _check(items, "FOMC decision-day list",
           fomc_left is not None and fomc_left >= 90,
           fomc_detail,
           level="warn")

    futures = [spec for spec in REGISTRY.values() if spec.kind == "futures"]
    invalid_futures = [
        spec.symbol for spec in futures
        if spec.roll != "continuous" or not spec.ticker.endswith("=F") or not spec.tv_symbol.endswith("1!")
    ]
    _check(
        items,
        "continuous-only futures registry",
        bool(futures) and not invalid_futures,
        (
            f"{len(futures)} futures use provider-native =F data + TradingView 1! identities; "
            "no expiry/month-contract routing is active"
        ) if not invalid_futures else
        "invalid futures: " + ", ".join(invalid_futures) + " — expiring/month-coded contracts are forbidden",
        level="fail",
    )

    vintage_path = ledger_path(root)
    if os.path.isfile(vintage_path):
        vintage = verify_vintage_ledger(root)
        status = vintage.get("status")
        if status in {"VALID", "EMPTY"}:
            ok, level = True, "ok"
        elif status == "UNVERIFIED_LEGACY":
            ok, level = False, "warn"
        else:
            ok, level = False, "fail"
        _check(
            items,
            "market-data vintage chain",
            ok,
            (
                f"{status}: {vintage.get('chain_entries', 0)} chained entries, "
                f"{vintage.get('legacy_unchained', 0)} legacy rows; "
                f"{'; '.join(vintage.get('errors', [])) or 'no chain errors'}"
            ),
            level=level,
        )

    found = []
    for spec in REGISTRY.values():
        path, minutes = find_history(root, spec.symbol, 20)
        if path:
            found.append(f"{spec.symbol}_{minutes}m")
    _check(items, "TradingView chart dumps in history/",
           bool(found),
           (", ".join(found) + " — engine will warm from these instead of delayed Yahoo") if found
           else "none yet. Supercharts CSV export needs TradingView Plus (not Essential). Yahoo path: `icarus-plant start --assets NQ`. Plus path: drop CSV in history/drop/ then ingest.",
           level="warn")

    drop = os.path.join(root, "history", "drop")
    _check(items, "plant drop folder", os.path.isdir(drop),
           drop if os.path.isdir(drop) else "run `icarus-plant init` — Supercharts CSVs dropped here are ingested into history/{SYM}_{N}m.csv",
           level="warn")

    feed = os.environ.get("ICARUS_FEED", "yahoo").strip() or "yahoo"
    home = os.environ.get("ICARUS_HOME")
    _check(items, "ICARUS_FEED / ICARUS_HOME", True,
           f"ICARUS_FEED={feed}  ICARUS_HOME={home or '(cwd)'} — file = HistoryHub; yahoo = delayed continuous; databento = live GLBX.MDP3",
           level="ok")
    env_path = os.path.join(root, ".env")
    _check(items, ".env present", os.path.isfile(env_path),
           env_path if os.path.isfile(env_path) else "copy icarus_bridge/.env.example — used for bridge secrets and optional DATABENTO_API_KEY",
           level="warn")

    secrets: Dict[str, str] = {}
    if os.path.isfile(env_path):
        with open(env_path, encoding="utf-8") as fh:
            for line in fh:
                if "=" in line and not line.strip().startswith("#"):
                    k, _, v = line.partition("=")
                    secrets[k.strip()] = v.strip().strip('"')
        _check(items, "WEBHOOK_SECRET", secrets.get("WEBHOOK_SECRET", "change-me") not in ("", "change-me", "replace-me"),
               "still the default — anyone who hits /webhook can place paper orders",
               level="fail")
        _check(items, "ADMIN_TOKEN", secrets.get("ADMIN_TOKEN", "change-me-too") not in ("", "change-me-too", "replace-me-too", "replace-me"),
               "still the default",
               level="fail")

    if feed == "databento":
        sdk_ok = importlib.util.find_spec("databento") is not None
        key = (os.environ.get("DATABENTO_API_KEY") or secrets.get("DATABENTO_API_KEY") or "").strip()
        dataset = (os.environ.get("DATABENTO_DATASET") or secrets.get("DATABENTO_DATASET") or "GLBX.MDP3").strip()
        rule = (os.environ.get("DATABENTO_ROLL_RULE") or secrets.get("DATABENTO_ROLL_RULE") or "v").strip().lower()
        ok = sdk_ok and bool(key) and dataset == "GLBX.MDP3" and rule in ("v", "n", "c")
        rule_name = {"v": "volume", "n": "open-interest", "c": "calendar"}.get(rule, "invalid")
        detail = (
            f"SDK={'installed' if sdk_ok else 'missing'}  "
            f"DATABENTO_API_KEY={'set' if key else 'missing'}  "
            f"dataset={dataset or '(blank)'}  roll_rule={rule or '(blank)'}  "
            f"continuous={rule_name} .{rule}.0 — no network request made"
        )
        _check(items, "Databento adapter prerequisites", ok, detail, level="fail")

    bak = [n for n in ("icarus_engine/runtime_v1.py.bak", "icarus_engine/cli_v1.py.bak") if os.path.isfile(os.path.join(root, n))]
    _check(items, "editor leftovers (.bak)", not bak,
           "none in tree" if not bak else ", ".join(bak) + " — local copies only, do not commit",
           level="warn")

    pine = os.path.join(root, "pine", "ALERT_TEMPLATE.json")
    _check(items, "TradingView alert template", os.path.isfile(pine),
           pine if os.path.isfile(pine) else "missing pine/ALERT_TEMPLATE.json",
           level="warn")

    fails = sum(1 for i in items if not i["ok"] and i["level"] == "fail")
    warns = sum(1 for i in items if not i["ok"] and i["level"] == "warn")
    return {
        "root": root,
        "today": today.isoformat(),
        "holiday_coverage": cov.isoformat() if cov else None,
        "holiday_days_left": days_left,
        "fomc_coverage": fomc.isoformat() if fomc else None,
        "fomc_days_left": fomc_left,
        "history_dir": os.path.join(root, "history"),
        "items": items,
        "fails": fails,
        "warns": warns,
        "ok": fails == 0,
        "notes": [
            "Yahoo continuous futures (=F) are delayed. Set ICARUS_FEED=databento with DATABENTO_API_KEY for real-time GLBX.MDP3 continuous futures.",
            "Export the matching TradingView 1! chart (for example NQ1!, MNQ1!, GC1!) and ingest it for parity warm-up.",
            "Live NQ fills require a futures broker; the bridge maps NQ1! → QQQ on Alpaca.",
            "icarus-plant start --offline supervises the engine on FileFeed; drop Supercharts CSVs in history/drop/.",
        ],
    }
