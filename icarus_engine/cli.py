"""icarus-engine CLI.

  icarus-engine run          --assets NQ,ES,YM,GC,SI,PL,PA,BTCF,BTC [--tf 20] [--preset NQ-20m-ultracoded] [--fill-on real|chart]
  icarus-engine backtest     --assets NQ [--tf 20] [--preset ...] [--csv out.csv] [--verbose 20]
  icarus-engine parity       --asset NQ --tv-csv "List of Trades.csv" [--tf 20] [--preset ...] [--fill-on chart]
  icarus-engine import-tv    <TradingView strategy export .xlsx|.csv> --name NQ-20m-mine     -> presets/<name>.json
  icarus-engine ingest-bars  <TradingView chart export .csv> --symbol NQ [--tz America/New_York]   # Grok (xAI) 2026-09-20
  icarus-engine doctor       [--json]                                                             # Grok (xAI) 2026-09-20
  icarus-engine paper-export [--out paper-trades.csv] [--live-only]                               # Grok (xAI) 2026-09-20
  icarus-engine databento-corpus --start YYYY-MM-DD [--end ...] [--minutes 5] [--assets ALL|NQ,ES,...]
  icarus-engine evidence-record <payload.json> [--base-dir .]                  # validate + journal evidence
  icarus-engine corpus-manifest <root> --out manifest.jsonl [--lineage FILE] [--verify]
  icarus-engine fidelity    [--schema mbp-10] [--simulation book_pressure] | --feed file   # declared support
  icarus-engine inputs       [--profile nq|crypto] [--preset NAME]                            -> the effective inputs as JSON
  icarus-engine assets                                                                        -> the asset registry

Asset tokens: NQ, ES, YM, GC, SI, PL, PA, BTCF (CME bitcoin), MBT, BTC (Coinbase spot), ETH, SOL ...
  NQ@10                    chart timeframe per asset
  GC@20:NQ-10m-original    per-asset preset
Any ./inputs.json is a global override; ./inputs.<SYM>.json a per-asset override (the dashboard edits those).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Optional

from . import brand
from .assets import REGISTRY, parse_spec, pin_config
from .feeds.bars import file_feed_mode  # Grok (xAI) — 2026-09-20
from .runtime import AssetRunner, Journal, Portfolio, export_paper_book, resolve_inputs


def _base_dir() -> str:
    # Grok (xAI) — 2026-09-20: plant root is $ICARUS_HOME when the supervisor sets it.
    home = os.environ.get("ICARUS_HOME")
    return os.path.abspath(home) if home else os.getcwd()


def _journal_path(args: argparse.Namespace) -> str:
    """run writes under the plant root; backtest/parity stay in-memory unless --db is set.

    Grok (xAI) — 2026-09-20. ``Journal(None)`` used to TypeError when ``run`` omitted --db.
    """
    if getattr(args, "db", None):
        return args.db
    cmd = getattr(args, "cmd", None)
    if cmd in ("backtest", "parity"):
        return ":memory:"
    return os.path.join(_base_dir(), "icarus_engine.db")


def _portfolio(args: argparse.Namespace, journal: Journal) -> Portfolio:
    feed = getattr(args, "feed", None)
    if feed:
        os.environ["ICARUS_FEED"] = feed
    port = Portfolio(journal, _base_dir(), poll_sec=getattr(args, "poll", 5.0), profile=args.profile, preset=args.preset,
                     warmup_bars=args.warmup, pts_ref_symbol=args.pts_ref_symbol,
                     shadow_real_fills=getattr(args, "shadow_real_fills", False))
    for tok in [a for a in args.assets.split(",") if a.strip()]:
        spec = parse_spec(tok, getattr(args, "tf", None) or "20")
        if getattr(args, "tf", None) is not None and "@" not in tok:
            spec = pin_config(spec, "timeframe")
        if args.fill_on:
            spec.fill_on = args.fill_on
            spec = pin_config(spec, "fill_on")
        if args.chart_type:
            spec.chart_type = args.chart_type
            spec = pin_config(spec, "chart_type")
        if args.slippage is not None:
            spec.slippage_ticks = args.slippage
            spec = pin_config(spec, "slippage_ticks")
        if args.capital is not None:
            spec.capital = args.capital
            spec = pin_config(spec, "capital")
        if getattr(args, "session", None) and spec.calendar == "cme":
            spec.session = args.session
            spec = pin_config(spec, "session")
        if getattr(args, "security_source", None):
            spec.security_source = args.security_source
            spec = pin_config(spec, "security_source")
        port.add_asset(spec, start=False)
    return port


def _summary(r: AssetRunner) -> str:
    cl = r.em.closed
    n = len(cl); wins = sum(1 for t in cl if t.profit > 0)
    gp = sum(t.profit for t in cl if t.profit > 0); gl = -sum(t.profit for t in cl if t.profit <= 0)
    pf = (gp / gl) if gl > 0 else float("inf") if gp > 0 else 0.0
    eq = r.spec.capital; peak = eq; dd = 0.0
    for t in cl:
        eq += t.profit; peak = max(peak, eq); dd = max(dd, peak - eq)
    rate_n = sum(1 for t in cl if t.entry_id in ("Long", "Short")); tide_n = n - rate_n
    ents = len({(t.entry_id, t.entry_ts) for t in cl})
    return (f"{r.symbol:>5} {r.chart_minutes}m {r.spec.chart_type}/{r.spec.fill_on} slip={r.spec.slippage_ticks}  bars={r.bar_index + 1}  entries={ents} pieces={n} (RATE {rate_n} / TIDE {tide_n})  "
            f"win={wins / n * 100 if n else 0:.1f}%  net={r.em.netprofit:+,.0f}  PF={pf:.2f}  maxDD={dd:,.0f}  open={r.em.position_size:+d}")


def cmd_backtest(args: argparse.Namespace) -> int:
    journal = Journal(args.db or ":memory:")                  # never journal a backtest into the live engine's database
    port = _portfolio(args, journal)
    t0 = time.time()
    for r in port.runner_list():
        r.warmup()
        print(_summary(r))
        if args.csv:
            path = args.csv if len(port.order) == 1 else args.csv.replace(".csv", f"_{r.symbol}.csv")
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(r.export_csv())
            print(f"   trades -> {path}")
        if args.verbose:
            for t in r.em.closed[-args.verbose:]:
                print(f"   {time.strftime('%m-%d %H:%M', time.gmtime(t.entry_ts))} {t.entry_id:<9} x{t.qty} {t.entry_price:.6g} -> "
                      f"{time.strftime('%m-%d %H:%M', time.gmtime(t.exit_ts))} {t.exit_price:.6g} {t.exit_comment:<8} {t.profit:+.2f}")
    print(f"done in {time.time() - t0:.1f}s")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from .server import serve
    journal = Journal(_journal_path(args))
    port = _portfolio(args, journal)
    journal.log("INFO", f"ICARUS Engine starting: {port.order} tf={args.tf or 'preset/default'} preset={args.preset} profile={args.profile} fills={args.fill_on or 'preset/real'} real_price_shadow={bool(getattr(args, 'shadow_real_fills', False))}")
    port.start()
    print(f"\nICARUS ENGINE  assets={port.order}  tf={args.tf or 'preset/default'}  preset={args.preset}")
    print(f"  dashboard : http://127.0.0.1:{args.port}/     admin token: {args.token}")
    print(f"  data dir  : {_base_dir()}  db={journal.path}")
    if getattr(args, "shadow_real_fills", False):
        print("  research  : same-decision standard-real-bar shadow emulator enabled; no broker authority")
    if file_feed_mode():
        print("  feed      : HistoryHub (ICARUS_FEED=file) — Yahoo is not contacted; live bars arrive via history/drop/")
    elif os.environ.get("ICARUS_FEED", "").strip().lower() == "databento":
        print("  feed      : Databento GLBX.MDP3 — volume-front continuous futures; live 1s/trades available")
    print("  warming up each asset from history, then LIVE (futures wait for the CME open); Ctrl+C to stop\n")
    if args.open:
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{args.port}/")
    try:
        serve(port, args.port, args.token)
    except KeyboardInterrupt:
        pass
    finally:
        port.stop()
    return 0


def cmd_inputs(args: argparse.Namespace) -> int:
    spec = parse_spec(args.asset or "NQ", args.tf or "20")
    inputs, meta, sources = resolve_inputs(spec, _base_dir(), args.profile, args.preset)
    d = inputs.to_dict()
    d["_sources"] = sources
    if meta:
        d["_meta"] = meta
    print(json.dumps(d, indent=2, ensure_ascii=True))
    return 0


def cmd_assets(args: argparse.Namespace) -> int:
    for s in REGISTRY.values():
        ident = s.tv_symbol if s.kind == "futures" else s.symbol
        policy = "continuous-only" if s.kind == "futures" else s.kind
        print(
            f"  {ident:<20} key={s.symbol:<5} {s.name:<30} feed={s.feed:<8} provider={s.ticker:<10} "
            f"calendar={s.calendar:<10} tick={s.mintick:<6} $/pt={s.multiplier:<7} {policy}"
        )
    return 0


def _read_tv_properties(path: str) -> dict:
    props = {}
    if path.lower().endswith(".xlsx"):
        import zipfile
        from xml.etree import ElementTree as ET
        z = zipfile.ZipFile(path); ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        ss = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", ns):
                ss.append("".join(t.text or "" for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")))
        wb = ET.fromstring(z.read("xl/workbook.xml")); names = [s.get("name") for s in wb.find("m:sheets", ns)]
        if "Properties" not in names:
            raise SystemExit("no 'Properties' sheet in this workbook (export the full strategy report from the Strategy Tester)")
        root = ET.fromstring(z.read(f"xl/worksheets/sheet{names.index('Properties') + 1}.xml"))
        for row in root.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row"):
            vals = []
            for c in row:
                v = c.find("m:v", ns); t = c.get("t")
                vals.append("" if v is None else (ss[int(v.text)] if t == "s" else v.text))
            if len(vals) >= 2 and vals[0]:
                props[vals[0]] = vals[1]
    else:
        import csv
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.reader(fh):
                if len(row) >= 2:
                    props[row[0].strip()] = row[1].strip()
    return props


def cmd_import_tv(args: argparse.Namespace) -> int:
    """TradingView strategy export (.xlsx with a Properties sheet, or a label,value CSV) -> preset."""
    import re
    from .strategy.meta import inputs_from_tv_properties
    props = _read_tv_properties(args.file)
    ov = inputs_from_tv_properties(props)
    for k in ("htf_tf_1", "htf_tf_2", "htf_tf_3", "htf_tf_4", "htf_tf_5"):
        if k in ov:
            ov[k] = {"1D": "D", "1W": "W"}.get(str(ov[k]), ov[k])
    meta = {"source": os.path.basename(args.file), "script": props.get("name", ""), "symbol": props.get("Symbol", ""), "timeframe": props.get("Timeframe", ""),
            "chart_type": "heikin_ashi" if "heikin" in str(props.get("Chart type", "")).lower() else "real",
            "slippage_ticks": int(re.sub(r"[^0-9]", "", str(props.get("Slippage", "0"))) or 0),
            "commission": float(str(props.get("Commission", "2")).split()[0] or 2), "capital": float(str(props.get("Initial capital", "500000")).replace(",", "") or 500000),
            "tv_trading_range": props.get("Trading range", "")}
    os.makedirs(os.path.join(_base_dir(), "presets"), exist_ok=True)
    dest = os.path.join(_base_dir(), "presets", f"{args.name}.json")
    with open(dest, "w", encoding="utf-8") as fh:
        json.dump({"_meta": meta, **ov}, fh, indent=1, ensure_ascii=False)
    print(f"wrote {dest}: {len(ov)} inputs differ from the script defaults; chart={meta['chart_type']} slippage={meta['slippage_ticks']} tf={meta['timeframe']}")
    for k, v in ov.items():
        print(f"   {k} = {v!r}")
    return 0


def cmd_ingest_bars(args: argparse.Namespace) -> int:
    """TradingView Supercharts 'Export chart data' → history/{SYM}_{N}m.csv (no network).

    Grok (xAI) — 2026-09-20. Do not scrape TradingView; this only reads a file the owner exported.
    """
    from .assets import resolve
    from .feeds.bars import detect_granularity, history_path, merge_bars, parse_ohlcv_csv, read_text_csv, write_canonical

    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(args.tz)
    except Exception:
        raise SystemExit(f"unknown timezone {args.tz!r}")
    try:
        bars = parse_ohlcv_csv(read_text_csv(args.file), tz=tz)
    except (ValueError, OSError) as ex:
        print(f"source import blocked: {ex}", file=sys.stderr)
        return 2
    if not bars:
        print("no bars parsed (need open/high/low/close columns)", file=sys.stderr)
        return 1
    gsec = detect_granularity(bars)
    minutes = int(args.minutes) if args.minutes else max(1, gsec // 60)
    spec = resolve(args.symbol)
    dest = args.out or history_path(_base_dir(), spec.symbol, minutes)
    if os.path.isfile(dest) and not getattr(args, "replace", False):
        try:
            old = parse_ohlcv_csv(read_text_csv(dest))
        except (ValueError, OSError) as ex:
            print(f"existing history blocked: {ex}", file=sys.stderr)
            return 2
        before = len(old)
        bars = merge_bars(old, bars)
        n = write_canonical(dest, bars)
        print(f"merged {n - before} new bars into {n} total  {minutes}m  {spec.symbol} ({spec.tv_symbol or spec.ticker})")
    else:
        n = write_canonical(dest, bars)
        t0 = time.strftime("%Y-%m-%d %H:%M", time.gmtime(bars[0].ts))
        t1 = time.strftime("%Y-%m-%d %H:%M", time.gmtime(bars[-1].ts))
        print(f"wrote {n} bars  {minutes}m  {spec.symbol} ({spec.tv_symbol or spec.ticker})  {t0}Z → {t1}Z")
    print(f"  {dest}")
    if args.minutes and abs(gsec - minutes * 60) > 30:
        print(f"  note: detected median bar size is {gsec}s, filename uses --minutes {minutes}", file=sys.stderr)
    print(f"next: icarus-engine backtest --assets {spec.symbol}   # warm-up prefers this file over Yahoo")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    # Grok (xAI) — 2026-09-20. Offline health checks.
    from .doctor import inspect
    rep = inspect(_base_dir())
    if args.json:
        print(json.dumps(rep, indent=2))
        return 0 if rep["ok"] else 1
    print("\nICARUS Engine doctor\n" + "=" * 40)
    for i in rep["items"]:
        if i["ok"]:
            mark = "OK "
        elif i["level"] == "warn":
            mark = "!! "
        else:
            mark = "XX "
        print(f"  [{mark}] {i['name']} — {i['detail']}")
    print()
    for n in rep["notes"]:
        print(f"  · {n}")
    print()
    return 0 if rep["ok"] else 1


def cmd_paper_export(args: argparse.Namespace) -> int:
    """Dump the local paper book. Not a broker statement. Grok (xAI) — 2026-09-20."""
    db = args.db or os.path.join(_base_dir(), "icarus_engine.db")
    if not os.path.isfile(db):
        print(f"no journal at {db}", file=sys.stderr)
        return 1
    out = args.out or os.path.join(_base_dir(), "paper-trades.csv")
    n = export_paper_book(db, out, live_only=bool(args.live_only))
    kind = "live-only" if args.live_only else "warmup+live"
    print(f"{n} {kind} paper trades -> {out}")
    print("Icarus emulator book. Not a broker statement. live=0 is warmup replay.")
    return 0


def cmd_databento_corpus(args: argparse.Namespace) -> int:
    """Export local continuous-futures corpus rows through the existing Databento adapter."""
    from datetime import datetime, timezone
    from .corpus import build_databento_corpus, registered_futures

    assets = registered_futures() if str(args.assets).strip().upper() == "ALL" else [
        x.strip() for x in str(args.assets).split(",") if x.strip()
    ]
    end = args.end or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    out_dir = args.out or os.path.join(_base_dir(), "corpus", "databento")
    report = build_databento_corpus(
        out_dir,
        start=args.start,
        end=end,
        minutes=args.minutes,
        assets=assets,
        roll_rule=args.roll_rule,
    )
    print(f"Databento corpus -> {out_dir}")
    print(f"  {report['ok_count']} assets OK; {report['error_count']} blocked/error; dataset={report['dataset']} roll={report['roll_rule']}")
    for token, row in report["assets"].items():
        if row.get("status") == "OK":
            print(f"  OK {token:<6} {row['rows']:>8} rows  {row['first']} -> {row['last']}  {row['file']}")
        else:
            print(f"  XX {token:<6} {row.get('error', 'unknown error')}", file=sys.stderr)
    print("  manifest.json contains provenance/hashes only; DATABENTO_API_KEY is never persisted.")
    return 0 if report["ok_count"] else 2


def _feed_capability_declaration(feed: str) -> dict:
    """One adapter's declared capabilities; nothing here contacts a provider."""
    if feed == "file":
        from .feeds.bars import HistoryHub
        return HistoryHub(_base_dir()).capabilities()
    if feed == "yahoo":
        from .feeds.yahoo import Yahoo
        return Yahoo().capabilities()
    if feed == "coinbase":
        from .feeds import Coinbase
        return Coinbase().capabilities()
    if feed == "kraken":
        from .feeds import Kraken
        return Kraken().capabilities()
    if feed == "fmp":
        from .feeds.fmp import FmpHistory
        return FmpHistory.capabilities()
    if feed == "databento":
        from .feeds.databento import Databento
        return Databento.capabilities()
    raise ValueError(f"unknown feed {feed!r}")


def cmd_fidelity(args: argparse.Namespace) -> int:
    """Declare what a schema or feed can support. Advisory; grants no authority."""
    from .feeds.fidelity import FidelityError, SIMULATION_REQUIREMENTS, fidelity_tag, schema_fidelity

    if args.feed:
        try:
            caps = _feed_capability_declaration(args.feed)
        except (FidelityError, ValueError, RuntimeError, OSError, ImportError) as exc:
            print(json.dumps({"ok": False, "feed": args.feed, "error": str(exc)}, sort_keys=True))
            return 2
        print(json.dumps(caps, indent=2, sort_keys=True))
        declared = caps.get("status") in ("ACTIVE", "DECLARED") or caps.get("kind") == "schema"
        return 0 if declared else 1
    try:
        tags = schema_fidelity(args.schema)
    except FidelityError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2
    if args.simulation:
        feature = str(args.simulation).strip().lower()
        if feature not in SIMULATION_REQUIREMENTS:
            print(json.dumps({"ok": False, "error": f"unknown simulation feature {args.simulation!r}"}, sort_keys=True))
            return 2
        supported = {name: fidelity_tag(name, feature)["supported"] for name in tags}
        print(json.dumps({
            "ok": True,
            "simulation": feature,
            "requirements": dict(SIMULATION_REQUIREMENTS[feature]),
            "supported_by_schema": supported,
            "unsupported": sorted(name for name, ok in supported.items() if not ok),
            "authority": "fidelity_tag_only",
        }, indent=2, sort_keys=True))
        return 0 if all(supported.values()) else 1
    print(json.dumps({
        "ok": True,
        "schemas": tags,
        "simulation_features": sorted(SIMULATION_REQUIREMENTS),
    }, indent=2, sort_keys=True))
    return 0


def _json_file(path: str, name: str):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except OSError as exc:
        raise ValueError(f"cannot read {name}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{name} is not JSON") from exc


def cmd_research_gate(args: argparse.Namespace) -> int:
    """Record a research attempt and print search-adjusted evidence. Advisory only."""
    from .qualification.attempts import AttemptLedgerError, multiple_testing_gate

    allowed = {"market", "sample_horizon", "data_revision", "estimator", "outcome",
               "failure_reason", "oos_status", "cost_model", "links", "recorded_at"}
    try:
        returns = _json_file(args.returns, "returns")
        if not isinstance(returns, list):
            raise ValueError("returns must be a JSON list of numbers")
        trial_returns = None
        if args.trial_returns:
            trial_returns = _json_file(args.trial_returns, "trial_returns")
            if not isinstance(trial_returns, list) or not all(isinstance(row, list) for row in trial_returns):
                raise ValueError("trial_returns must be a JSON list of number lists")
        metadata = _json_file(args.meta, "meta") if args.meta else {}
        if not isinstance(metadata, dict):
            raise ValueError("meta must be a JSON object")
        unknown = set(metadata) - allowed
        if unknown:
            raise ValueError(f"meta has unknown fields {sorted(unknown)}")
        result = multiple_testing_gate(
            args.base_dir,
            hypothesis_id=args.hypothesis_id,
            family=args.family,
            returns=returns,
            trial_returns=trial_returns,
            min_dsr=args.min_dsr,
            max_pbo=args.max_pbo,
            partitions=args.partitions,
            n_boot=args.n_boot,
            seed=args.seed,
            candidate_id=args.candidate_id,
            candidate_source_repo=args.candidate_source_repo,
            candidate_source_commit=args.candidate_source_commit,
            **metadata,
        )
    except (AttemptLedgerError, ValueError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["eligible_for_research_influence"] else 1


def cmd_parity(args: argparse.Namespace) -> int:
    from .parity import compare
    journal = Journal(args.db or ":memory:")
    args.assets = args.asset
    port = _portfolio(args, journal)
    r = port.runner_list()[0]
    r.warmup()
    print(_summary(r))
    rep = compare(r, args.tv_csv, tol_bars=args.tol)
    print(json.dumps(rep["summary"], indent=2))
    for line in rep["lines"][: args.lines]:
        print("  " + line)
    return 0


def cmd_evidence_record(args) -> int:
    """Validate one evidence payload and append an idempotent decision event."""
    from .brain_evidence_ingest import ingest_decision_evidence

    try:
        with open(args.file, encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": f"cannot read payload: {exc}"}, sort_keys=True))
        return 2
    try:
        result = ingest_decision_evidence(args.base_dir, payload)
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


def cmd_corpus_manifest(args) -> int:
    """Append or verify a corpus-level SHA-256 snapshot chain."""
    from .corpus_manifest import append_snapshot, verify_manifest

    try:
        if args.verify:
            report = verify_manifest(args.out, root=args.root)
        else:
            lineage = None
            if args.lineage:
                with open(args.lineage, encoding="utf-8") as fh:
                    lineage = json.load(fh)
            report = append_snapshot(
                args.root,
                args.out,
                patterns=tuple(args.pattern or ("*.csv",)),
                source_repo=args.source_repo,
                lineage=lineage,
            )
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if (report.get("ok", True)) else 1


def main(argv: Optional[list] = None) -> int:
    p = argparse.ArgumentParser(prog="icarus-engine", description=f"{brand.NAME} - paper-trading engine for {brand.STRATEGY}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(s: argparse.ArgumentParser, multi: bool = True) -> None:
        if multi:
            s.add_argument("--assets", default="NQ,ES,YM,GC,SI,PL,PA,BTCF,BTC", help="comma list of asset tokens (see `assets`)")
        s.add_argument("--tf", default=None, help="explicit chart timeframe (otherwise preset/default 20; per-asset with NQ@10)")
        s.add_argument("--preset", default="NQ-20m-ultracoded-0914", help="presets/<name>.json applied to every asset (per-asset with GC:NAME); '' for none")
        s.add_argument("--profile", default="nq", choices=["nq", "crypto"], help="base defaults before presets/overrides")
        s.add_argument("--fill-on", default=None, choices=["real", "chart"], help="fill orders on real bars (default) or on the chart's Heikin Ashi bars (TradingView 'Heikin Ashi bars')")
        s.add_argument("--shadow-real-fills", action="store_true", help="also mirror ICARUS order intents into a standard-real-bar paper emulator; evidence only, no broker access")
        s.add_argument("--chart-type", default=None, choices=["real", "heikin_ashi"], help="override the preset's chart type")
        s.add_argument("--slippage", type=int, default=None, help="override the preset's slippage (ticks)")
        s.add_argument("--session", default=None, choices=["rth", "eth"], help="CME chart session: rth = TradingView 'Regular trading hours' 09:30-16:15 ET (default, your charts), eth = full Globex session")
        s.add_argument("--security-source", default=None, choices=["chart", "standard"], help="what the HTF/LTF request.security chains see on a Heikin Ashi chart: chart = HA bars (TradingView, default), standard = real bars")
        s.add_argument("--feed", default=None, choices=["yahoo", "file", "databento"], help="yahoo (default), file = HistoryHub, or databento = real-time/historical CME GLBX.MDP3 continuous futures (requires DATABENTO_API_KEY)")
        s.add_argument("--capital", type=float, default=None, help="override initial capital per asset")
        s.add_argument("--warmup", type=int, default=1200, help="minimum chart bars to replay; configured Yahoo/Databento sources may extend history")
        s.add_argument("--pts-ref-symbol", default="NQ", help="asset whose price anchors the *_pts inputs (they are NQ points)")
        s.add_argument("--db", default=None, help="journal database (run: icarus_engine.db; backtest/parity: in memory unless given)")

    s = sub.add_parser("run", help="live paper trading + dashboard")
    common(s)
    s.add_argument("--port", type=int, default=8791)
    s.add_argument("--token", default="icarus")
    s.add_argument("--poll", type=float, default=5.0)
    s.add_argument("--open", action="store_true")
    s.set_defaults(fn=cmd_run)

    b = sub.add_parser("backtest", help="replay history only and print the strategy's results")
    common(b)
    b.add_argument("--csv", default=None)
    b.add_argument("--verbose", type=int, default=0)
    b.set_defaults(fn=cmd_backtest)

    q = sub.add_parser("parity", help="compare with a TradingView 'List of Trades' CSV export")
    common(q, multi=False)
    q.add_argument("--asset", required=True)
    q.add_argument("--tv-csv", required=True)
    q.add_argument("--tol", type=int, default=1)
    q.add_argument("--lines", type=int, default=80)
    q.set_defaults(fn=cmd_parity)

    n = sub.add_parser("inputs", help="print the effective inputs for an asset")
    n.add_argument("--asset", default="NQ")
    n.add_argument("--tf", default="20")
    n.add_argument("--profile", default="nq", choices=["nq", "crypto"])
    n.add_argument("--preset", default="NQ-20m-ultracoded")
    n.set_defaults(fn=cmd_inputs)

    a = sub.add_parser("assets", help="list the asset registry")
    a.set_defaults(fn=cmd_assets)

    i = sub.add_parser("import-tv", help="TradingView strategy export -> presets/<name>.json")
    i.add_argument("file")
    i.add_argument("--name", required=True)
    i.set_defaults(fn=cmd_import_tv)

    g = sub.add_parser("ingest-bars", help="TradingView Supercharts export -> history/{SYM}_{N}m.csv")  # Grok (xAI) — 2026-09-20
    g.add_argument("file", help="CSV from Supercharts ⋯ → Export chart data")
    g.add_argument("--symbol", required=True, help="NQ / NQ1! / CME_MINI:NQ1! / ES / BTC ...")
    g.add_argument("--tz", default="America/New_York", help="timezone for naive timestamps (unix epochs are UTC)")
    g.add_argument("--minutes", type=int, default=None, help="override detected bar size (1, 20, ...)")
    g.add_argument("--out", default=None, help="destination path (default history/{SYM}_{N}m.csv)")
    g.add_argument("--replace", action="store_true", help="overwrite history file instead of merging by timestamp")
    g.set_defaults(fn=cmd_ingest_bars)

    d = sub.add_parser("doctor", help="offline health checks (no network, no broker)")  # Grok (xAI) — 2026-09-20
    d.add_argument("--json", action="store_true")
    d.set_defaults(fn=cmd_doctor)

    x = sub.add_parser("paper-export", help="CSV of the local paper book (not a broker statement)")  # Grok (xAI)
    x.add_argument("--db", default=None, help="journal database (default icarus_engine.db under plant root)")
    x.add_argument("--out", default=None, help="destination CSV (default paper-trades.csv under plant root)")
    x.add_argument("--live-only", action="store_true", help="omit warmup-replay rows (live=0)")
    x.set_defaults(fn=cmd_paper_export)

    c = sub.add_parser("databento-corpus", help="export local continuous-futures OHLCV corpus via Databento")
    c.add_argument("--start", required=True, help="UTC ISO/date start (inclusive), e.g. 2024-09-01")
    c.add_argument("--end", default=None, help="UTC ISO/date end (exclusive); default now")
    c.add_argument("--minutes", type=int, default=5, help="bar size in minutes (default 5)")
    c.add_argument("--assets", default="ALL", help="ALL registered futures or comma list such as NQ,MNQ,ES,MES,GC,MGC")
    c.add_argument("--roll-rule", default="v", choices=["v", "n", "c"], help="Databento continuous roll: volume/open-interest/calendar")
    c.add_argument("--out", default=None, help="output directory (default $ICARUS_HOME/corpus/databento)")
    c.set_defaults(fn=cmd_databento_corpus)

    e = sub.add_parser("evidence-record", help="validate provenance-bearing Brain evidence and record a decision event")
    e.add_argument("file", help="JSON payload with sources, regime and decision_time")
    e.add_argument("--base-dir", default=".", help="root containing audit/brain_events.jsonl")
    e.set_defaults(fn=cmd_evidence_record)

    m = sub.add_parser("corpus-manifest", help="append/verify a corpus-level SHA-256 snapshot chain")
    m.add_argument("root", help="corpus directory to hash")
    m.add_argument("--out", required=True, help="append-only JSONL manifest path")
    m.add_argument("--pattern", action="append", default=None, help="glob to include (repeatable; default *.csv)")
    m.add_argument("--source-repo", default=None, help="provenance owner/repository")
    m.add_argument("--lineage", default=None, help="JSON mapping of file path to source/licence/revision metadata")
    m.add_argument("--verify", action="store_true", help="verify the existing chain and files instead of appending")
    m.set_defaults(fn=cmd_corpus_manifest)

    fi = sub.add_parser("fidelity", help="declare what a data schema or feed supports (bars vs ticks/depth); advisory only")
    fi.add_argument("--schema", default=None, help="one schema (ohlcv-1m, trades, mbp-10, mbo, ...); default every known schema")
    fi.add_argument("--simulation", default=None, help="check one simulation feature (book_pressure, queue_position, ...) against the schema(s)")
    fi.add_argument("--feed", default=None, choices=["file", "databento", "yahoo", "coinbase", "kraken", "fmp"], help="print one adapter's declared capabilities instead")
    fi.set_defaults(fn=cmd_fidelity)

    rg = sub.add_parser("research-gate", help="record a research attempt and print search-adjusted evidence (DSR/PBO/bootstrap; advisory only)")
    rg.add_argument("--hypothesis-id", required=True, help="stable attempt identity, e.g. S3-XLAG-002")
    rg.add_argument("--family", required=True, help="trial universe the correction counts, e.g. S3-XLAG")
    rg.add_argument("--returns", required=True, help="JSON file with the candidate's per-period returns")
    rg.add_argument("--trial-returns", default=None, help="JSON file with every family track record in ledger order; enables PBO")
    rg.add_argument("--meta", default=None, help="JSON object of optional ledger fields (market, estimator, data_revision, ...)")
    rg.add_argument("--min-dsr", type=float, default=0.95, help="caller policy floor for the deflated Sharpe ratio (default 0.95)")
    rg.add_argument("--max-pbo", type=float, default=0.5, help="caller policy ceiling for CSCV overfitting probability (default 0.5)")
    rg.add_argument("--partitions", type=int, default=None, help="CSCV blocks; even and smaller than the track record (default: largest even divisor <= 16)")
    rg.add_argument("--n-boot", type=int, default=2000, help="bootstrap resamples (>=100)")
    rg.add_argument("--seed", type=int, default=0, help="deterministic bootstrap seed")
    rg.add_argument("--candidate-id", default=None, help="bind the receipt to a qualification candidate (needs all three candidate flags)")
    rg.add_argument("--candidate-source-repo", default=None, help="candidate source repository, owner/repository")
    rg.add_argument("--candidate-source-commit", default=None, help="candidate exact 40-character Git SHA")
    rg.add_argument("--base-dir", default=".", help="root holding audit/research_attempts.jsonl")
    rg.set_defaults(fn=cmd_research_gate)

    args = p.parse_args(argv)
    if getattr(args, "preset", None) == "":
        args.preset = None
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
