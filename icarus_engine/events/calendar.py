# Grok (xAI) — 2026-09-22. Whole file.
from __future__ import annotations
import csv, math, os, re
from datetime import datetime, timezone
from pathlib import Path

from ..evidence.timestamps import normalize_timestamp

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

_ASSET_SECTOR = {
    "NQ": "equity", "MNQ": "equity", "ES": "equity", "MES": "equity", "YM": "equity",
    "RTY": "equity", "QQQ": "equity", "SPY": "equity", "TQQQ": "equity", "DIA": "equity", "IWM": "equity",
    "GC": "metals", "MGC": "metals", "SI": "metals", "SIL": "metals", "PL": "metals", "PA": "metals",
    "BTC": "crypto", "MBT": "crypto", "ETH": "crypto", "CL": "energy", "NG": "energy",
    "ZN": "rates", "ZB": "rates", "ZF": "rates", "DXY": "dollar",
}
_ASSET_CLASS_SECTOR = {
    "equity_index": "equity", "equity": "equity",
    "metal": "metals", "metals": "metals",
    "energy": "energy", "rates": "rates",
    "fx": "dollar", "currency": "dollar", "dollar": "dollar",
    "crypto_spot": "crypto", "crypto_futures": "crypto", "crypto": "crypto",
}

def _epoch(date_s: str, hour: int) -> int:
    y, m, d = (int(p) for p in date_s.split("-"))
    return int(datetime(y, m, d, hour, 0, tzinfo=timezone.utc).timestamp())


def _date_end_of_day(ts_s: str):
    """Parse common calendar-only forms without treating YYYYMMDD as a 1970 epoch."""
    for fmt, size in (("%Y-%m-%d", 10), ("%Y%m%d", 8), ("%m/%d/%Y", 10),
                      ("%d.%m.%Y", 10), ("%Y/%m/%d", 10)):
        if len(ts_s) != size:
            continue
        try:
            return _epoch(datetime.strptime(ts_s, fmt).strftime("%Y-%m-%d"), 23)
        except (TypeError, ValueError):
            continue
    return None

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

def load_event_csv(path: Path, *, strict: bool = False):
    rows = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as fh:
        for line_no, raw in enumerate(csv.DictReader(fh), start=2):
            keys = {k.lower().strip(): k for k in raw}
            def g(*names):
                for n in names:
                    if n in keys:
                        return (raw[keys[n]] or "").strip()
                return ""
            ts_s = g("ts", "time", "timestamp", "date", "ts_or_date")
            if not ts_s:
                if strict:
                    raise ValueError(f"row {line_no} has no event timestamp")
                continue
            kind = (g("kind", "type") or "other").lower()
            # A wall clock without an offset is still a clock. Treat it as UTC
            # instead of dropping the time and guessing an end-of-day release.
            has_clock = bool(re.search(r"[T ]\d{1,2}:\d{2}", ts_s))
            compact_date = bool(re.fullmatch(r"\d{8}", ts_s))
            record = (None if compact_date else
                      normalize_timestamp(ts_s, naive_timezone=timezone.utc if has_clock else None))
            if record is not None:
                ts, time_precision = int(record.epoch_seconds), "timestamp"
            elif has_clock:
                # Malformed clock values must not silently become date-only events.
                if strict:
                    raise ValueError(f"row {line_no} has an invalid event clock {ts_s!r}")
                continue
            else:
                # A date without a clock cannot establish a release minute. Do
                # not guess 12:00 UTC and admit the event before CPI/NFP print;
                # make it available at the end of the UTC date instead.
                end_of_day = _date_end_of_day(ts_s)
                if end_of_day is None:
                    if strict:
                        raise ValueError(f"row {line_no} has an invalid event date {ts_s!r}")
                    continue
                ts, time_precision = end_of_day, "date"
            surprise_raw = g("surprise", "actual_minus_consensus")
            surprise = None
            if surprise_raw:
                try:
                    surprise = float(surprise_raw)
                    if not math.isfinite(surprise):
                        raise ValueError("non-finite surprise")
                except (TypeError, ValueError, OverflowError) as ex:
                    if strict:
                        raise ValueError(f"row {line_no} has an invalid event surprise {surprise_raw!r}") from ex
                    surprise = None
            rows.append({"ts": ts, "name": g("name", "event") or kind, "kind": kind,
                         "scope": g("scope", "assets") or "all",
                         "source": os.path.basename(path),
                         "time_precision": time_precision,
                         "surprise": surprise})
    return rows

def load_events(root=None, *, strict=False):
    events = seed_events()
    if root is None:
        return events
    folder = Path(root) / "history" / "events"
    if folder.is_dir():
        for p in sorted(folder.glob("*.csv")):
            if p.name.endswith(".example.csv"):
                continue
            try:
                events.extend(load_event_csv(p, strict=strict))
            except (OSError, UnicodeError, csv.Error, ValueError) as ex:
                if strict:
                    raise ValueError(f"event file {p.name} refused: {ex}") from ex
    events.sort(key=lambda e: e["ts"])
    return events

def _scope_matches(scope, asset: str) -> bool:
    if not asset:
        return True
    tokens = {t.strip().lower() for t in re.split(r"[,;|]", scope or "") if t.strip()}
    if not tokens or "all" in tokens:
        return True
    name = asset.strip().upper().split(":")[-1]
    if name.endswith("=F"):
        name = name[:-2]
    if name.endswith("1!"):
        name = name[:-2]
    if name.lower() in tokens:
        return True
    # Registry metadata is authoritative. Unknown symbols must not inherit an
    # equity sector by default: that would admit unrelated macro events.
    try:
        from ..assets import REGISTRY
        spec = REGISTRY.get(name)
        sector = (_ASSET_CLASS_SECTOR.get(getattr(spec, "asset_class", ""), "")
                  if spec is not None else _ASSET_SECTOR.get(name, ""))
    except Exception:
        sector = _ASSET_SECTOR.get(name, "")
    return bool(sector) and sector in tokens


def window_hits(ts, events, pre_sec=6*3600, post_sec=20*3600, asset=""):
    return [e for e in events if ts - pre_sec <= e["ts"] <= ts + post_sec
            and _scope_matches(e.get("scope", "all"), asset)]

def asof_hits(ts, events, pre_sec=6*3600, asset=""):
    # SPEC.md: ts_event <= ts_bar only. Same look-back as window_hits, nothing after the bar.
    return [e for e in events if ts - pre_sec <= e["ts"] <= ts
            and _scope_matches(e.get("scope", "all"), asset)]

def event_features(ts, events, asset=""):
    # Post-hoc only (candidate audit, loser notes): the window reaches 20h past ts. Trainers use event_features_asof.
    return _features(window_hits(ts, events, asset=asset))

def event_features_asof(ts, events, asset=""):
    return _features(asof_hits(ts, events, asset=asset))

def _features(hits):
    kinds = {e["kind"] for e in hits}
    surprises = []
    for e in hits:
        value = e.get("surprise")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        value = float(value)
        if math.isfinite(value):
            surprises.append(abs(value))
    return {
        "event_n": len(hits),
        "fomc": int("fomc" in kinds),
        "cpi": int("cpi" in kinds),
        "nfp": int("nfp" in kinds),
        "pce": int("pce" in kinds),
        "earnings": int("earnings" in kinds),
        "geopol": int("geopol" in kinds),
        "any_macro": int(bool(kinds & {"fomc","cpi","ppi","nfp","pce","gdp","ism"})),
        "surprise_abs": max(surprises, default=0.0),
    }
