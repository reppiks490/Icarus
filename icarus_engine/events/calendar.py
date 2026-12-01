# Grok (xAI) — 2026-09-22. Whole file.
from __future__ import annotations
import csv, os
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

# Fallback only if Inputs cannot import. Prefer Inputs().fomc_dates.
SEED_FOMC_FALLBACK = (
    "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17",
    "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-09",
    "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09",
    "2027-07-28", "2027-09-15", "2027-10-27", "2027-12-08",
    "2028-01-26",
)
KIND_HOUR_UTC = {
    "fomc": 18, "cpi": 12, "ppi": 12, "nfp": 12, "pce": 12,
    "gdp": 12, "ism": 14, "earnings": 20, "geopol": 12, "other": 12,
}

def _epoch(date_s: str, hour: int) -> int:
    y, m, d = (int(p) for p in date_s.split("-"))
    return int(datetime(y, m, d, hour, 0, tzinfo=timezone.utc).timestamp())

def fomc_days():
    try:
        from icarus_engine.strategy.inputs import Inputs
        return [s.strip() for s in Inputs().fomc_dates.replace("\n", ",").split(",") if s.strip()]
    except Exception:
        return list(SEED_FOMC_FALLBACK)

def seed_events():
    return [{"ts": _epoch(day, 18), "name": "FOMC decision", "kind": "fomc",
             "scope": "rates,equity,metals,dollar", "source": "inputs", "surprise": None}
            for day in fomc_days()]

def load_event_csv(path: Path):
    rows = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as fh:
        for raw in csv.DictReader(fh):
            keys = {k.lower().strip(): k for k in raw}
            def g(*names):
                for n in names:
                    if n in keys:
                        return (raw[keys[n]] or "").strip()
                return ""
            ts_s = g("ts", "time", "timestamp", "date", "ts_or_date")
            if not ts_s:
                continue
            kind = (g("kind", "type") or "other").lower()
            try:
                ts = float(ts_s)
                if ts > 10_000_000_000:
                    ts /= 1000.0
                ts = int(ts)
            except ValueError:
                ts = _epoch(ts_s[:10], KIND_HOUR_UTC.get(kind, 12))
            surprise = g("surprise", "actual_minus_consensus")
            rows.append({"ts": ts, "name": g("name", "event") or kind, "kind": kind,
                         "scope": g("scope", "assets") or "all",
                         "source": os.path.basename(path),
                         "surprise": float(surprise) if surprise else None})
    return rows

def load_events(root=None):
    events = seed_events()
    if root is None:
        return events
    folder = Path(root) / "history" / "events"
    if folder.is_dir():
        for p in sorted(folder.glob("*.csv")):
            if p.name.endswith(".example.csv"):
                continue
            events.extend(load_event_csv(p))
    events.sort(key=lambda e: e["ts"])
    return events

# Scope words are taxonomy aliases, not a second asset registry. The asset's
# own kind/asset_class comes from icarus_engine.assets; unknown assets match only
# an exact symbol token, never a category token.
_SCOPE_CLASSES = {
    "equity": {"equity_index"}, "equities": {"equity_index"},
    "index": {"equity_index"}, "indices": {"equity_index"},
    "metal": {"metal"}, "metals": {"metal"}, "energy": {"energy"},
    "fx": {"fx"}, "currencies": {"fx"}, "dollar": {"fx", "rates"},
    "rates": {"rates"}, "bonds": {"rates"},
    "crypto": {"crypto_spot", "crypto_futures"}, "commodities": {"metal", "energy"},
}


@lru_cache(maxsize=256)
def _asset_profile(asset):
    try:
        from icarus_engine.assets import resolve
        spec = resolve(str(asset))
    except (ImportError, ValueError, TypeError):
        return frozenset(), str(asset).strip().lower()
    return (frozenset({str(spec.kind).lower(), str(spec.asset_class).lower()} - {""}),
            str(spec.symbol).lower())


def _scope_applies(event, asset):
    """A scoped event belongs to its named asset or to that asset's market class. An empty asset asks for every
    event (feature discovery), while a specific asset must not inherit another symbol's earnings or company event."""
    scope = str(event.get("scope") or "all").strip().lower()
    if not asset or scope in ("", "all", "macro"):
        return True
    tokens = {part.strip() for part in scope.split(",") if part.strip()}
    classes, symbol = _asset_profile(asset)
    if str(asset).strip().lower() in tokens or symbol in tokens:
        return True
    return any(token == "all" or token in classes or bool(classes & _SCOPE_CLASSES.get(token, set()))
               for token in tokens)

def window_hits(ts, events, pre_sec=6*3600, post_sec=20*3600, *, asset=""):
    return [e for e in events if ts - pre_sec <= e["ts"] <= ts + post_sec and _scope_applies(e, asset)]

def asof_hits(ts, events, pre_sec=6*3600, *, asset=""):
    # SPEC.md: ts_event <= ts_bar only. Same look-back as window_hits, nothing after the bar.
    return [e for e in events if ts - pre_sec <= e["ts"] <= ts and _scope_applies(e, asset)]

def event_features(ts, events, asset=""):
    # Post-hoc only (candidate audit, loser notes): the window reaches 20h past ts. Trainers use event_features_asof.
    return _features(window_hits(ts, events, asset=asset))

def event_features_asof(ts, events, asset=""):
    return _features(asof_hits(ts, events, asset=asset))

def _features(hits):
    kinds = {e["kind"] for e in hits}
    return {
        "event_n": len(hits),
        "fomc": int("fomc" in kinds),
        "cpi": int("cpi" in kinds),
        "nfp": int("nfp" in kinds),
        "pce": int("pce" in kinds),
        "earnings": int("earnings" in kinds),
        "geopol": int("geopol" in kinds),
        "any_macro": int(bool(kinds & {"fomc","cpi","ppi","nfp","pce","gdp","ism"})),
        "surprise_abs": max((abs(e["surprise"]) for e in hits if e.get("surprise") is not None), default=0.0),
    }
