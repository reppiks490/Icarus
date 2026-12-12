"""Dashboard + JSON API for the engine (standard library only).

  GET  /                          dashboard (open /?asset=NQ for a single-asset tab)
  GET  /status/public             portfolio + every asset's strategy state
  GET  /api/chart/<SYM>?n=240&offset=0     paged bars, overlays, fills, retained-history metadata
  GET  /api/market-history/<ID>  bounded catalog-source history page + full bar receipt
  GET  /api/trades/<SYM>          closed trades (this run: history + live)
  GET  /api/inputs/<SYM>          effective inputs, their sources, and per-input metadata
  GET  /api/input-meta            every input: label, group, kind, default, range, options, tooltip
  GET  /api/presets               presets/*.json (name + _meta)
  GET  /api/assets                asset registry (what can be added)
  GET  /api/commands              the command list the dashboard palette renders
  GET  /api/export/<SYM>.csv      the asset's trade list as CSV
  GET  /api/golive                paper≠live integrity (Grok). Never arms a broker.
  GET  /api/agent                 Field Agent recipes + paste-packs (Grok). Never executes. Never arms a broker.
  GET  /api/system/audit          latest local GitHub/MCP repository + CI audit snapshot
  GET  /api/access                registered users, authenticated activity, security events
  GET  /api/integrity             export checklist, corpus, repairs, and MCP change receipts
  GET  /api/engine-control        authenticated registered engine/subsystem control snapshot
  GET  /api/brain                 adaptive multi-agent brain, subsystem fabric, regimes, learning and shadow candidates
  GET  /api/possibility           ICARUS Psi latent pressure, counterfactual price, future-space diagnostics
  GET  /api/possibility/evidence  durable Psi external-evidence ledger and causal as-of selection
  GET  /api/chronofold            ICARUS Xi causal spacetime, multiverse, geometry, GNC and uncertainty
  GET  /api/omnigenesis           authenticated research-only scientific ledger snapshot
  GET  /api/commissioning         append-only Chronofold prediction ledger, calibration, ablation and promotion gate
  POST /admin/execution-cost/estimate  current Databento MBP-10 book sweep + supplied fee schedule; read-only estimate
  POST /admin/pause | /admin/resume        {"asset": "NQ"} or all          (Bearer token)
  POST /admin/flatten                      {"confirm": true, "asset"?: "NQ"}
  POST /admin/inputs                       {"asset": "NQ"|"*", "values": {...}, "chart": {...}, "persist": true}  → synchronous re-warm
  POST /admin/inputs/async                 same payload → immediate job id; re-warm continues in background
  POST /admin/inputs/reset                 {"asset": "NQ"}  (deletes inputs.<SYM>.json, re-warm)
  POST /admin/preset                       {"asset": "NQ", "preset": "NQ-10m-original"|null}
  POST /admin/assets/add                   {"symbol": "GC", "tf": "20", "preset"?: ...}
  POST /admin/assets/remove                {"symbol": "GC"}
  POST /admin/system/audit                 {"audit": {...}}  local diagnostic state only; never changes trading
  POST /admin/system/event                 {"event": {...}}  append important MCP repair/audit/evolution event
  POST /admin/system/loop                  {"loop": {...}}   upsert one loop durability receipt/status
  POST /admin/integrity/event              fully-provenanced, idempotent MCP audit receipt; never changes trading
  POST /admin/brain/event                  append evidence-backed learning/agent/subsystem/candidate event; shadow only
  POST /admin/possibility/evidence          provenance-labelled gamma/basis/CTA/liquidation/rebalance research inputs
  POST /admin/parallax/decision/current      atomically capture current Psi vote and PARALLAX decision
  POST /admin/rewarm                       {"asset": "NQ"}
  POST /admin/engine-control               typed registered operator command with audit receipt
  POST /admin/execution-cost/estimate      counterfactual book sweep; never submits an order
  POST /admin/access/add                   {"label":"..."} → one-time viewer bearer token
  POST /admin/access/kick                  {"id":"..."} revoke a viewer token immediately
"""
from __future__ import annotations

import json
import copy
import ipaddress
import logging
import math
import os
import re
import sqlite3
import sys
import time
import threading
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict
from urllib.parse import parse_qs, urlparse
import urllib.error
import urllib.request

from . import brand
from .assets import REGISTRY, apply_chart_config, chart_capabilities, parse_spec, pin_config, resolve, validate_chart_config
from .backtest import JOBS, start_job
from .parity import compare_lists, engine_trades_from_rows, read_tv_trades_text
from .golive import report as golive_report
from .agent import report as agent_report
from .briefing import report as briefing_report
from .runtime import FlattenUnavailableError, Portfolio, _clean, _read_json, apply_spec_meta, preset_path
from .subsystem_connections import NativeSubsystemConnections, capture_portfolio
from .workspace_context import WorkspaceContextError, guard_workspace_request
from .strategy.meta import load_meta
from .advisory import MAX_BODY_BYTES, strict_json
from .research_service import ResearchWorkspace
from .system_audit import (
    LoopIntelligenceSync,
    append_system_event,
    load_repository_audit,
    save_repository_audit,
    upsert_loop_status,
)
from .integrity import integrity_snapshot, record_integrity_event
from .brain import REQUIRED_CANDIDATE_GATES, SUBSYSTEMS, brain_snapshot, record_brain_event
from .brain_sync import BrainRemoteSync
from .research_brain_sync import BrainResearchSync
from .evolution_sync import EvolutionRemoteSync
from .evidence_lab_sync import EvidenceLabRemoteSync
from .code_provenance import local_code_provenance
from .parallax import ParallaxStore
from .dreamstate import DreamstateLab
from .possibility import PossibilityEngine
from .performance_proof import PerformanceProofStore
from .access_control import AccessRegistry, AccessUnavailable
from .latency_telemetry import LatencyTelemetry
from .source_reliability import SourceReliabilityStore
from .qualification_receipts import (
    QualificationReceiptStore,
    build_shadow_promotion_event,
    build_shadow_revocation_event,
)
from .overview_command_center import command_center_snapshot, research_fabric_snapshot
from .autopilot import TacticalAutopilot
from .engine_control import ControlAction, EngineControlPlane
from .mcp_control import MCPControlPlane
from .chronofold import ChronofoldEngine
from .commissioning import CommissioningEngine
from .pantheon import PantheonKernel, subsystem_context
from .sibyl import SibylEngine
from .apex import ApexKernel
from .omnigenesis.ledger import ResearchLedger
from .ascendancy.capabilities import capability_snapshot
from .ascendancy.archive import GenomeArchive
from .ascendancy.frontier import build_frontier
from .ascendancy.genome import compile_genome, normalize_genome
from .ascendancy.foundry import CandidateFoundry
from .ascendancy.unknowns import UnknownUnknownLab
from .ascendancy.mechanisms import MechanismLab
from .ascendancy.invention import InventionLab, to_foundry_candidate
from .ascendancy.contribution import ContributionLab
from .ascendancy.evaluator import EvaluatorCascade
from .ascendancy.native_validation import NativeContractValidator
from .ascendancy.governor import EvolutionGovernor
from .ascendancy.executor import GovernorExecutor
from .ascendancy.autopilot import GovernorAutopilot
from .ascendancy.work_orders import ResearchWorkOrderBoard


def _no_json_constants(name: str):
    raise ValueError(f"{name} is not allowed")


def _json_default(obj: Any) -> Any:
    item = getattr(obj, "item", None)
    if callable(item):
        try:
            obj = item()
        except Exception:
            return str(obj)
    if isinstance(obj, float):
        return None if obj != obj or obj in (float("inf"), float("-inf")) else obj
    return str(obj)


def dumps_safe(obj: Any) -> bytes:
    """Never raise. Empty reply is what made the dashboard say ENGINE UNREACHABLE."""
    try:
        return json.dumps(_clean(obj), allow_nan=False, default=_json_default).encode("utf-8")
    except Exception as ex:
        sys.stderr.write(f"icarus json dump failed: {type(ex).__name__}: {ex}\n")
        return json.dumps({"ok": False, "detail": f"json: {type(ex).__name__}: {ex}"}).encode("utf-8")


def _current_parallax_payload(possibility: Any, body: Dict[str, Any]) -> tuple[Dict[str, Any], Dict[str, Any]]:
    """Capture a Psi vote before stamping a new PARALLAX decision.

    Present-time only. Historical decisions must carry their already-captured
    subsystem votes and use /admin/parallax/decision.
    """
    payload = dict(body)
    allowed = {
        "schema_version", "decision_id", "asset", "action", "regime",
        "source_commit", "context", "subsystem_votes", "branches", "observed_at",
    }
    unknown = set(payload) - allowed
    if unknown:
        raise ValueError("unsupported current PARALLAX fields: " + ", ".join(sorted(unknown)))
    if payload.get("observed_at") not in (None, ""):
        raise ValueError("current decision capture owns observed_at; use /admin/parallax/decision for historical records")
    votes = payload.get("subsystem_votes", {})
    if not isinstance(votes, dict):
        raise ValueError("subsystem_votes must be an object")
    if "psi" in votes:
        raise ValueError("current decision capture owns the psi vote")
    asset = str(payload.get("asset") or "").strip().upper()
    if not asset:
        raise ValueError("asset is required")

    psi_vote = possibility.parallax_vote(asset)
    if not isinstance(psi_vote, dict):
        raise ValueError("Psi vote must be an object")
    captured = datetime.now(timezone.utc)
    generated_at = str(psi_vote.get("generated_at") or "").strip()
    if generated_at:
        try:
            generated = datetime.fromisoformat(generated_at.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError as ex:
            raise ValueError("Psi vote generated_at is invalid") from ex
        if generated > captured:
            raise ValueError("Psi vote generated_at cannot follow PARALLAX decision capture")

    merged_votes = dict(votes)
    merged_votes["psi"] = psi_vote
    payload["subsystem_votes"] = merged_votes
    payload["asset"] = asset
    payload["observed_at"] = captured.isoformat().replace("+00:00", "Z")
    return payload, psi_vote


def _reason(body: Dict[str, Any], default: str = "manual") -> str:
    """Free text that ends up in the journal: printable, short."""
    return re.sub(r"[^\w .:()/-]", "", str(body.get("reason", default)))[:40] or default

COMMANDS = [
    {"id": "backtest", "label": "Backtest (Strategy Tester)", "desc": "Run the strategy on the cached bars with any preset / inputs / fill mode and read TradingView's Strategy Tester numbers.", "scope": "asset", "danger": False},
    {"id": "pause", "label": "Pause entries", "desc": "No new entries on the selected asset (or all). Exits keep running.", "scope": "asset|all", "danger": False},
    {"id": "resume", "label": "Resume entries", "desc": "Lift a pause.", "scope": "asset|all", "danger": False},
    {"id": "flatten", "label": "Flatten", "desc": "Close every open paper position now, at the last price.", "scope": "asset|all", "danger": True},
    {"id": "rewarm", "label": "Re-warm", "desc": "Rebuild the asset's engine from the cached history (after editing inputs).", "scope": "asset", "danger": False},
    {"id": "inputs", "label": "Edit inputs", "desc": "Open the Inputs tab for the asset.", "scope": "asset", "danger": False},
    {"id": "preset", "label": "Apply preset", "desc": "Load one of the presets/ configurations onto the asset and re-warm.", "scope": "asset", "danger": False},
    {"id": "reset-inputs", "label": "Reset asset overrides", "desc": "Delete inputs.<SYM>.json so the asset falls back to the preset.", "scope": "asset", "danger": True},
    {"id": "add-asset", "label": "Add asset", "desc": "Start a new asset (NQ ES YM GC SI PL PA BTCF MBT BTC ETH SOL …).", "scope": "all", "danger": False},
    {"id": "remove-asset", "label": "Remove asset", "desc": "Stop and drop an asset from the engine.", "scope": "asset", "danger": True},
    {"id": "export", "label": "Export trades CSV", "desc": "Download the asset's trade list (TradingView-like columns).", "scope": "asset", "danger": False},
    {"id": "open-tab", "label": "Open in its own tab", "desc": "Full-screen view of one asset in a new browser tab.", "scope": "asset", "danger": False},
    {"id": "golive", "label": "Go-live integrity", "desc": "Paper ≠ live. Tape identity, warmup P&L, RTH, QQQ≠NQ. Never arms a broker.", "scope": "all", "danger": False},
    {"id": "agent", "label": "Field Agent", "desc": "Copy plant recipes and Claude/ChatGPT paste-packs. Does not execute. Never arms a broker.", "scope": "all", "danger": False},
]


def serve(port: Portfolio, http_port: int = 8791, token: str = "icarus", start: bool = True,
          shared_dashboard: bool = True):
    if type(shared_dashboard) is not bool:
        raise ValueError("shared_dashboard must be a boolean")
    html_path = Path(__file__).parent / "dashboard.html"
    operator_report = os.environ.get("ICARUS_II_OPERATOR_REPORT")
    blackbox_assets = {
        "/blackbox": ("blackbox.html", "text/html"),
        "/blackbox-ui.js": ("blackbox-ui.js", "text/javascript"),
        "/blackbox-atlas.js": ("blackbox-atlas.js", "text/javascript"),
        "/blackbox-atlas.css": ("blackbox-atlas.css", "text/css"),
    }

    def workspace_bootstrap(workspace_id):
        if workspace_id not in {"main", "cc1", "cc2", "cc3", "cc4"}:
            raise ValueError("unknown dashboard context")
        capabilities = {"paper_only": workspace_id != "main", "execution_authorized": False,
                        "scoped_trading": workspace_id != "main",
                        "parent_runtime_panels": workspace_id == "main"}
        # Identity/capabilities are server constants, never query/body/token data.
        encoded = json.dumps({"id": workspace_id, "capabilities": capabilities}).replace("<", "\\u003c")
        bootstrap = ('<script id="icarus-workspace-bootstrap">'
                     f'const icContext={encoded};Object.freeze(icContext.capabilities);Object.freeze(icContext);'
                     'Object.defineProperty(window,"IcarusWorkspace",{value:icContext,writable:false,configurable:false});'
                     '</script>')
        return bootstrap.encode("utf-8")

    def dashboard_html(workspace_id):
        html = html_path.read_bytes()
        marker = b"<!-- ICARUS_WORKSPACE_BOOTSTRAP -->"
        if html.count(marker) != 1:
            raise RuntimeError("dashboard context bootstrap marker is unavailable")
        return brand.render(html.replace(marker, workspace_bootstrap(workspace_id)))

    def legacy_dashboard_html(workspace_id="main"):
        html = (html_path.parent / "workspace-dashboard.html").read_bytes()
        return html.replace(b"<head>", b"<head>" + workspace_bootstrap(workspace_id), 1)

    # Other audit stores use mkdir with the process defaults. Prepare the
    # shared directory first, without changing permissions on existing data.
    audit_root = Path(port.base_dir or os.getcwd()).absolute() / "audit"
    try:
        from .mffu_command_journal import MffuCommandJournal
        MffuCommandJournal.prepare_parent(audit_root)
        mffu_storage_ready = True
    except (ImportError, OSError, ValueError):
        mffu_storage_ready = False

    access_registry = AccessRegistry(port.base_dir or os.getcwd(), token)
    meta = load_meta()
    research = ResearchWorkspace(port)
    loop_intelligence_sync = LoopIntelligenceSync(port.base_dir)
    brain_remote_sync = BrainRemoteSync(port.base_dir)
    brain_research_sync = BrainResearchSync(port.base_dir)
    evolution_remote_sync = EvolutionRemoteSync(port.base_dir)
    evidence_lab_sync = EvidenceLabRemoteSync(port.base_dir)
    possibility = PossibilityEngine(port)
    performance_proof = PerformanceProofStore(port.base_dir)
    latency_telemetry = LatencyTelemetry()
    source_reliability = SourceReliabilityStore(port.base_dir)
    subsystem_connections = NativeSubsystemConnections(
        port.base_dir, workspace_id="main", snapshot_supplier=lambda: capture_portfolio(port))
    qualification_receipts = QualificationReceiptStore(port.base_dir, REQUIRED_CANDIDATE_GATES)
    # Bind one collector to the existing live runners; Portfolio.make_runner
    # propagates the same sink to assets added later.
    port.latency_telemetry = latency_telemetry
    for runner in port.runner_list():
        runner.latency_telemetry = latency_telemetry
    from .paper_workspaces import PaperWorkspaceManager
    command_centers = PaperWorkspaceManager(port)
    from .workspace_api import WorkspaceAPI, WorkspaceAPIError
    workspace_api = WorkspaceAPI(command_centers)
    from .workspace_panels import WorkspacePanels
    workspace_panels = WorkspacePanels(command_centers, workspace_api)
    from .intuition_omega.workspace_adapter import IntuitionWorkspaceAdapter
    main_intuition = IntuitionWorkspaceAdapter(port.base_dir or os.getcwd(), workspace_id="main")
    from .workspace_jobs import ScopedWorkspaceJobs, WorkspaceJobError
    workspace_jobs = ScopedWorkspaceJobs(command_centers)
    from .workspace_power import WorkspacePowerControls, WorkspacePowerError
    workspace_power = WorkspacePowerControls(command_centers, on_disabled=workspace_panels.suspend, on_enabled=workspace_panels.activate,
                                            busy=workspace_jobs.has_active)
    command_centers.runtime_power = workspace_power

    try:
        from .account_connections import ConnectionManager
        account_connections = ConnectionManager(port.base_dir or os.getcwd())
    except (ImportError, OSError, ValueError):
        account_connections = None
    try:
        from .mffu_ninjatrader_bridge import MffuBridge
        from .mffu_readback_journal import ReadbackStorageError
        if not mffu_storage_ready:
            raise ValueError("private MFFU journal directory unavailable")
        mffu_bridge = MffuBridge(
            journal_path=audit_root / "mffu_bridge.sqlite3",
            readback_root=port.base_dir or os.getcwd(),
            profile_binding_key_provider=(None if account_connections is None else account_connections.mffu_profile_binding_key),
            profile_binding_endpoint=f"http://127.0.0.1:{http_port}",
        )
    except sqlite3.Error as exc:
        mffu_bridge = None
        try:
            port.journal.log("WARN", f"MFFU bridge disabled: SQLite receipt journal unavailable ({type(exc).__name__})")
        except Exception as log_exc:
            logging.getLogger(__name__).debug("MFFU journal initialization diagnostic unavailable (%s)", type(log_exc).__name__)
    except (ImportError, OSError, ValueError) as exc:
        mffu_bridge = None
        try:
            port.journal.log("WARN", f"MFFU bridge unavailable during initialization ({type(exc).__name__})")
        except Exception as log_exc:
            logging.getLogger(__name__).debug("MFFU bridge diagnostic unavailable (%s)", type(log_exc).__name__)
    if mffu_bridge is not None:
        try:
            observer_status = port.set_strategy_intent_sink(mffu_bridge.observe_intent)
            mffu_bridge.mark_strategy_intent_observer_attached(observer_status.get("status") == "ATTACHED")
        except Exception as exc:
            mffu_bridge.mark_strategy_intent_observer_attached(False)
            try:
                port.journal.log("WARN", f"MFFU strategy proposal observer unavailable ({type(exc).__name__}); order route remains blocked")
            except Exception as log_exc:
                logging.getLogger(__name__).debug("MFFU observer diagnostic unavailable (%s)", type(log_exc).__name__)

    workspace_ids = frozenset(("cc1", "cc2", "cc3", "cc4"))

    def workspace_snapshot(profile_id, *, include_propfirm=False):
        """Filter runner state while retaining the existing all-ledger accounting."""
        state = copy.deepcopy(command_centers.snapshot(nonblocking=True))
        rows = state.get("profiles", [])
        profile = next((row for row in rows if row.get("id") == profile_id), None)
        if profile is None:
            return None
        accounting = state.get("paper_pnl", {})
        valid = (accounting.get("schema_version") == "icarus.paper-pnl.v1"
                 and accounting.get("paper_only") is True and accounting.get("execution_authorized") is False
                 and len(rows) == 4 and {row.get("id") for row in rows} == workspace_ids)
        amounts = accounting.get("aggregate", {}) if valid else {}
        complete = valid and amounts.get("accounting_complete") is True
        aggregate = state.get("aggregate", {})
        for field in ("realized_pnl", "open_pnl", "total_pnl"):
            aggregate[field] = amounts.get(field)
        aggregate["paper_pnl"] = aggregate.get("realized_pnl")
        aggregate["accounting_complete"] = complete
        aggregate["currency"] = amounts.get("currency")
        if not complete:
            for field in ("net", "capital", "equity"):
                aggregate[field] = None
        own = next((row for row in accounting.get("profiles", []) if row.get("id") == profile_id), {}) if valid else {}
        for field in ("realized_pnl", "open_pnl", "total_pnl"):
            profile.setdefault("pnl", {})[field] = own.get(field)
        profile["pnl"]["paper_pnl"] = own.get("realized_pnl")
        profile["runtime_available"] = profile_id in command_centers.portfolios
        return {"mode": "concurrent_paper", "paper_only": True, "profile": profile,
                "aggregate": aggregate, "paper_pnl": accounting if valid else None,
                "connections": state.get("connections", {}), "input_meta": meta,
                "available_assets": state.get("available_assets", []),
                "requested_futures": state.get("requested_futures", {}),
                "runtime_feed_mode": state.get("runtime_feed_mode", "unknown"),
                "propfirm_connection": mffu_bridge.status() if include_propfirm and mffu_bridge is not None else None,
                "accounting": {"complete": bool(complete), "basis": "isolated persisted paper journals and current open marks",
                               "fees_verified": False, "broker_reconciled": False, "reconciled_broker_pnl": None,
                               "limitations": ["Paper simulation; open marks may include warmup-origin positions",
                                               "Fees and slippage are not externally reconciled", "No verified broker balance"]},
                "execution_authorized": False}
    autopilot = TacticalAutopilot(
        port,
        possibility_snapshot=possibility.snapshot,
        public_events=lambda asset: research.market_sources.records(asset=asset, limit=8),
    )
    parallax = ParallaxStore(port.base_dir)
    dreamstate = DreamstateLab(port.base_dir, parallax=parallax)
    ascendancy_archive = GenomeArchive(port.base_dir)
    ascendancy_foundry = CandidateFoundry(port.base_dir)
    ascendancy_unknowns = UnknownUnknownLab(port.base_dir)
    ascendancy_mechanisms = MechanismLab(port.base_dir)
    ascendancy_inventions = InventionLab(port.base_dir)
    ascendancy_contribution = ContributionLab(port.base_dir)
    ascendancy_evaluator = EvaluatorCascade(port.base_dir)
    ascendancy_native_validation = NativeContractValidator(
        port.base_dir, evaluator=ascendancy_evaluator,
        enabled=os.environ.get("ICARUS_ASCENDANCY_NATIVE_VALIDATION", "1") == "1",
    )
    ascendancy_governor = EvolutionGovernor(port.base_dir)
    ascendancy_executor = GovernorExecutor(port.base_dir)
    ascendancy_work_orders = ResearchWorkOrderBoard(port.base_dir, evaluator=ascendancy_evaluator)
    mcp_control = MCPControlPlane(port.base_dir)
    chronofold = ChronofoldEngine(port, possibility=possibility)
    commissioning = CommissioningEngine(port.base_dir, port, chronofold)
    pantheon = PantheonKernel(port.base_dir)
    sibyl = SibylEngine(port.base_dir)
    learning = research.learning
    apex = ApexKernel(
        port.base_dir,
        possibility=possibility.status,
        chronofold=chronofold.status,
        pantheon=pantheon.snapshot,
        parallax=parallax.snapshot,
        dreamstate=dreamstate.snapshot,
        sibyl=sibyl.snapshot,
        learning=learning.snapshot,
    )
    learning.bind_native(
        sibyl=sibyl,
        commissioning=commissioning,
        parallax=parallax,
        dreamstate=dreamstate,
        pantheon=pantheon,
        apex=apex,
        possibility=possibility,
        chronofold=chronofold,
        performance_proof=performance_proof,
        source_reliability=source_reliability,
    )

    def _qualification_sync(candidate_id: str, source_repo: str, source_commit: str) -> dict[str, Any]:
        status = qualification_receipts.candidate_status(candidate_id, source_repo, source_commit)
        snapshot = brain_snapshot(port.base_dir)
        candidate = next(
            (
                row for row in snapshot.get("candidates", [])
                if row.get("candidate_id") == candidate_id
                and row.get("source_repo") == source_repo
                and row.get("source_commit") == source_commit
            ),
            None,
        )
        transition = None
        if candidate is not None:
            if status.get("qualification_ready") is True and candidate.get("stage") in {"validated", "qualified_shadow"}:
                transition = record_brain_event(port.base_dir, build_shadow_promotion_event(candidate, status))
            elif status.get("qualification_ready") is not True and candidate.get("stage") == "qualified_shadow":
                transition = record_brain_event(port.base_dir, build_shadow_revocation_event(candidate, status))
        return {
            "qualification": status,
            "candidate_found": candidate is not None,
            "transition": transition,
            "execution_authorized": False,
            "production_decision_authorized": False,
        }

    def _ascendancy_snapshot() -> Dict[str, Any]:
        archive = ascendancy_archive.snapshot()
        return {
            "archive": archive,
            "frontier": build_frontier(archive),
            "execution_authorized": False,
            "production_decision_authorized": False,
        }

    def _ascendancy_governor_state() -> Dict[str, Any]:
        archive = ascendancy_archive.snapshot()
        remote = brain_remote_sync.status()
        historical_sources = []
        for row in remote.get("historical_context_sources", []):
            if not isinstance(row, dict):
                continue
            historical_sources.append({
                "id": row.get("id"),
                "research_context_eligible": row.get("research_context_eligible") is True,
                "candidate_evidence_eligible": row.get("candidate_evidence_eligible") is True,
                "evidence_status": row.get("evidence_status"),
                "blob_sha": row.get("remote_blob_sha"),
            })
        historical_sources.sort(key=lambda row: str(row.get("id") or ""))
        federation = {
            "status": remote.get("status"),
            "peer_packet_status": remote.get("peer_packet_status"),
            "peer_packet_id": remote.get("peer_packet_id"),
            "historical_context_status": remote.get("historical_context_status"),
            "historical_candidate_evidence_count": int(
                remote.get("historical_candidate_evidence_count") or 0
            ),
            "historical_context_sources": historical_sources,
            "execution_authorized": False,
            "production_decision_authorized": False,
        }
        return {
            "foundry": ascendancy_foundry.snapshot(),
            "evaluator": ascendancy_evaluator.snapshot(),
            "archive": archive,
            "frontier": build_frontier(archive),
            "unknowns": ascendancy_unknowns.snapshot(),
            "inventions": ascendancy_inventions.snapshot(),
            "federation": federation,
            "execution_authorized": False,
            "production_decision_authorized": False,
        }

    def _ascendancy_trading_control_fingerprint():
        # Deliberately excludes prices/P&L/warmup counters because those may
        # evolve concurrently. This boundary watches state ASCENDANCY must
        # never mutate: global pause intent, runner membership/order, and
        # per-runner entry-pause controls.
        return (
            bool(port.paused),
            tuple(port.order),
            tuple(
                (
                    str(getattr(r, "symbol", "")),
                    bool(getattr(r, "paused", False)),
                )
                for r in port.runner_list()
            ),
        )

    def _ascendancy_research_mutation(call):
        before = _ascendancy_trading_control_fingerprint()
        result = call()
        after = _ascendancy_trading_control_fingerprint()
        if after != before:
            raise RuntimeError(
                "ASCENDANCY research boundary changed trading-control state; refusing success"
            )
        out = dict(result) if isinstance(result, dict) else {"result": result}
        out["trading_state_unchanged"] = True
        out["execution_authorized"] = False
        out["production_decision_authorized"] = False
        return out

    def _ascendancy_register_genome(body: Dict[str, Any]) -> Dict[str, Any]:
        # Compile first. Invalid/unknown topology must not leave a persisted
        # genome behind.
        normalized = normalize_genome(body)
        available = {
            str(row.get("id") or "").strip()
            for row in SUBSYSTEMS
            if isinstance(row, dict) and str(row.get("id") or "").strip()
        }
        # The Adaptive Brain registry is intentionally not the complete
        # runtime-service registry. Keep server-native research engines explicit
        # so a genome can compose them without falsely treating them as foreign.
        available.update({
            "chronofold",
            "commissioning",
            "research",
            "autopilot",
            "performance-proof",
            "source-reliability",
            "latency-telemetry",
            "mcp-control",
        })
        compiled = compile_genome(
            normalized,
            available_native_subsystems=available,
        )
        registered = ascendancy_archive.register(normalized)
        compile_receipt = ascendancy_archive.record_compile(compiled)
        return {
            "genome": registered["genome"],
            "compile_receipt": compile_receipt["compile_receipt"],
            "idempotent": bool(registered["idempotent"] and compile_receipt["idempotent"]),
            "execution_authorized": False,
            "production_decision_authorized": False,
        }

    def _ascendancy_record_mechanism(body: Dict[str, Any]) -> Dict[str, Any]:
        candidate_id = str(body.get("candidate_id") or "").strip()
        foundry = ascendancy_foundry.snapshot()
        candidate = next(
            (
                row for row in foundry.get("candidates", [])
                if isinstance(row, dict) and str(row.get("candidate_id") or "") == candidate_id
            ),
            None,
        )
        if candidate is None:
            raise ValueError("unknown candidate_id in ASCENDANCY Candidate Foundry")
        expected_contract = str(
            (candidate.get("evaluation_contract") or {}).get("contract_hash") or ""
        )
        if str(body.get("evaluation_contract_hash") or "") != expected_contract:
            raise ValueError("mechanism experiment evaluation contract does not match candidate")
        if str(body.get("source_repo") or "") != str(candidate.get("source_repo") or ""):
            raise ValueError("mechanism experiment source_repo does not match candidate")
        if str(body.get("source_commit") or "") != str(candidate.get("source_commit") or ""):
            raise ValueError("mechanism experiment source_commit does not match candidate")
        return ascendancy_mechanisms.record(body)

    def _ascendancy_record_contribution(body: Dict[str, Any]) -> Dict[str, Any]:
        contributor_kind = str(body.get("contributor_kind") or "").strip().lower()
        contributor_id = str(body.get("contributor_id") or "").strip()
        if contributor_kind == "candidate":
            foundry = ascendancy_foundry.snapshot()
            candidate = next(
                (
                    row for row in foundry.get("candidates", [])
                    if isinstance(row, dict)
                    and str(row.get("candidate_id") or "") == contributor_id
                ),
                None,
            )
            if candidate is None:
                raise ValueError("unknown candidate_id in ASCENDANCY Candidate Foundry")
            expected_contract = str(
                (candidate.get("evaluation_contract") or {}).get("contract_hash") or ""
            )
            if str(body.get("evaluation_contract_hash") or "") != expected_contract:
                raise ValueError(
                    "contribution observation evaluation contract does not match candidate"
                )
            if str(body.get("source_repo") or "") != str(candidate.get("source_repo") or ""):
                raise ValueError("contribution observation source_repo does not match candidate")
            if str(body.get("source_commit") or "") != str(candidate.get("source_commit") or ""):
                raise ValueError("contribution observation source_commit does not match candidate")
        return ascendancy_contribution.record(body)

    def _ascendancy_register_evaluator_candidate(body: Dict[str, Any]) -> Dict[str, Any]:
        candidate_id = str(body.get("candidate_id") or "").strip()
        foundry = ascendancy_foundry.snapshot()
        candidate = next(
            (
                row for row in foundry.get("candidates", [])
                if isinstance(row, dict)
                and str(row.get("candidate_id") or "") == candidate_id
            ),
            None,
        )
        if candidate is None:
            raise ValueError("unknown candidate_id in ASCENDANCY Candidate Foundry")
        return ascendancy_evaluator.register_candidate(candidate)

    def _ascendancy_invention_to_candidate(body: Dict[str, Any]) -> Dict[str, Any]:
        blueprint_id = str(body.get("blueprint_id") or "").strip()
        if not blueprint_id:
            raise ValueError("blueprint_id is required")
        invention_state = ascendancy_inventions.snapshot()
        blueprint = next(
            (
                row for row in invention_state.get("blueprints", [])
                if isinstance(row, dict) and str(row.get("blueprint_id") or "") == blueprint_id
            ),
            None,
        )
        if blueprint is None:
            raise ValueError("unknown invention blueprint_id")
        payload = to_foundry_candidate(blueprint)
        return ascendancy_foundry.register(payload)

    def _ascendancy_governor_plan(plan_id: str) -> Dict[str, Any]:
        pid = str(plan_id or "").strip().lower()
        if not pid:
            raise ValueError("plan_id is required")
        snapshot = ascendancy_governor.snapshot()
        plan = next(
            (
                row for row in snapshot.get("plans", [])
                if isinstance(row, dict) and str(row.get("plan_id") or "") == pid
            ),
            None,
        )
        if plan is None:
            raise ValueError("unknown ASCENDANCY governor plan_id")
        plan = dict(plan)
        plan.pop("recorded_at", None)
        return plan

    def _ascendancy_reject_failed_candidate(action: Dict[str, Any]) -> Dict[str, Any]:
        candidate_id = str(action.get("subject_id") or "").strip()
        evaluator_state = ascendancy_evaluator.candidate(candidate_id)
        if str(evaluator_state.get("state") or "") != "HALTED_FAILED":
            raise ValueError(
                "safe rejection requires an evaluator candidate already in HALTED_FAILED"
            )
        return ascendancy_foundry.reject(
            candidate_id,
            "Evaluator cascade already recorded HALTED_FAILED; governor mirrored terminal research state.",
        )

    def _ascendancy_execute_plan_object(plan: Dict[str, Any]) -> Dict[str, Any]:
        handlers = {
            "REGISTER_WITH_EVALUATOR": lambda action: _ascendancy_register_evaluator_candidate({
                "candidate_id": action.get("subject_id"),
            }),
            "PROMOTE_BLUEPRINT_TO_FOUNDRY": lambda action: _ascendancy_invention_to_candidate({
                "blueprint_id": action.get("subject_id"),
            }),
            "REJECT_FAILED_CANDIDATE": _ascendancy_reject_failed_candidate,
        }
        executed = ascendancy_executor.execute(plan, handlers)
        dispatched = ascendancy_work_orders.dispatch(plan, executed)
        out = dict(executed)
        out["work_orders"] = dispatched
        return out

    def _ascendancy_execute_safe_plan(body: Dict[str, Any]) -> Dict[str, Any]:
        return _ascendancy_execute_plan_object(
            _ascendancy_governor_plan(body.get("plan_id"))
        )

    _ascendancy_autopilot_policy = {
        "max_actions_per_cycle": 8,
        "max_estimated_cost_units": 20.0,
        "exploration_fraction": 0.35,
        "max_actions_per_niche": 1,
        "allow_protected_holdout_request": True,
        "allow_federated_context_mining": True,
    }
    _ascendancy_autopilot_enabled = str(
        os.environ.get("ICARUS_ASCENDANCY_AUTOPILOT", "1")
    ).strip().lower() not in {"0", "false", "no", "off"}
    try:
        _ascendancy_autopilot_interval = max(
            30,
            min(
                3600,
                int(os.environ.get("ICARUS_ASCENDANCY_AUTOPILOT_INTERVAL", "300")),
            ),
        )
    except (TypeError, ValueError):
        _ascendancy_autopilot_interval = 300

    def _ascendancy_autopilot_plan() -> Dict[str, Any]:
        return ascendancy_governor.plan(
            _ascendancy_governor_state(),
            _ascendancy_autopilot_policy,
        )

    ascendancy_autopilot = GovernorAutopilot(
        port.base_dir,
        plan_callback=_ascendancy_autopilot_plan,
        execute_callback=_ascendancy_execute_plan_object,
        interval_seconds=_ascendancy_autopilot_interval,
        max_internal_iterations=4,
        enabled=_ascendancy_autopilot_enabled,
    )

    def _control_runner(target: str):
        try:
            raw = str(target or "").strip().upper()
            key = raw if raw in port.runners else resolve(target or "").symbol
        except ValueError as ex:
            raise ValueError(f"unknown asset {target}") from ex
        runner = port.runners.get(key)
        if runner is None:
            raise ValueError(f"unknown running asset {target}")
        return runner

    def _run_all_assets(operation: str, fn):
        results = {}
        errors = {}
        for runner in list(port.runner_list()):
            try:
                results[runner.symbol] = fn(runner)
            except Exception as ex:
                errors[runner.symbol] = f"{type(ex).__name__}: {ex}"[:800]
        if errors:
            raise RuntimeError(
                f"{operation} partial failure; completed={sorted(results)} errors={errors}"
            )
        return results

    def _pause_all(payload):
        # Global pause is desired/default state. Set it before touching runners so
        # a concurrently added asset cannot start accepting entries.
        port.paused = True
        port.journal.log("WARN", f"PAUSE ALL requested: {payload['reason']}")
        results = _run_all_assets("pause_all", lambda runner: runner.set_paused(True))
        return {"paused": sorted(results), "global_pause_intent": True}

    def _resume_all(payload):
        # Resume is likewise a global intent. Individual runners may still fail
        # closed (for example activation quarantine); those failures are reported.
        port.paused = False
        port.journal.log("INFO", f"RESUME ALL requested: {payload['reason']}")
        results = _run_all_assets("resume_all", lambda runner: runner.set_paused(False))
        return {"resumed": sorted(results), "global_pause_intent": False}

    def _flatten_all(payload):
        closed = _run_all_assets(
            "flatten_all",
            lambda runner: runner.flatten(payload["reason"]),
        )
        return {"closed": closed, "total": sum(closed.values())}

    def _asset_pause(payload):
        runner = _control_runner(payload["target"])
        runner.set_paused(True)
        return {"asset": runner.symbol, "paused": True}

    def _asset_resume(payload):
        runner = _control_runner(payload["target"])
        runner.set_paused(False)
        return {"asset": runner.symbol, "paused": False}

    def _asset_flatten(payload):
        runner = _control_runner(payload["target"])
        return {"asset": runner.symbol, "closed": runner.flatten(payload["reason"])}

    def _asset_rewarm(payload):
        runner = _control_runner(payload["target"])
        port.rewarm_asset(runner.symbol)
        return {"asset": runner.symbol, "rewarmed": True}

    def _asset_remove(payload):
        runner = _control_runner(payload["target"])
        ok = port.remove_asset(runner.symbol)
        if not ok:
            raise ValueError(f"asset {runner.symbol} could not be removed")
        return {"asset": runner.symbol, "removed": True}

    def _asset_apply_config(payload):
        runner = _control_runner(payload["target"])
        args = payload["args"]
        allowed = {"values", "chart", "persist", "preset"}
        extra = set(args) - allowed
        if extra:
            raise ValueError(f"unknown asset configuration fields: {sorted(extra)}")
        values = args.get("values")
        if values is not None and not isinstance(values, dict):
            raise ValueError("values must be an object")
        chart = validate_chart_config(args.get("chart"))
        persist = args.get("persist", True)
        if type(persist) is not bool:
            raise ValueError("persist must be boolean")
        kwargs = {}
        if "preset" in args:
            raw_preset = args.get("preset")
            if raw_preset is not None and not isinstance(raw_preset, str):
                raise ValueError("preset must be a string or null")
            preset = (raw_preset or "").strip() or None
            if preset and not os.path.exists(preset_path(port.base_dir, preset)):
                raise ValueError(f"preset {preset} not found")
            kwargs["preset"] = preset
        rebuilt = port.rewarm_asset(
            runner.symbol,
            values,
            persist,
            chart=chart,
            **kwargs,
        )
        return {
            "asset": rebuilt.symbol,
            "rewarmed": True,
            "persisted": persist,
            "chart": chart or None,
            "preset": port.preset_for(rebuilt),
        }

    def _asset_reset_config(payload):
        runner = _control_runner(payload["target"])
        rebuilt = port.rewarm_asset(runner.symbol, reset=True)
        return {
            "asset": rebuilt.symbol,
            "rewarmed": True,
            "asset_overrides_reset": True,
        }

    def _asset_add(payload):
        target = payload["target"]
        args = payload["args"]
        allowed = {"tf", "preset", "chart_type", "fill_on", "security_source"}
        extra = set(args) - allowed
        if extra:
            raise ValueError(f"unknown asset-add fields: {sorted(extra)}")
        running = port.runner_list()
        default_tf = str(args.get("tf") or (running[0].spec.chart_tf if running else "20"))
        spec = parse_spec(target, default_tf)
        if args.get("tf") not in (None, "") and "@" not in target:
            spec = pin_config(spec, "timeframe")
        chart = {
            k: args[k]
            for k in ("chart_type", "fill_on", "security_source")
            if args.get(k) not in (None, "")
        }
        if chart:
            spec = apply_chart_config(spec, validate_chart_config(chart), pin=True)
        if args.get("preset"):
            name = str(args["preset"])
            if not os.path.exists(preset_path(port.base_dir, name)):
                raise ValueError(f"preset {name} not found")
            spec.preset = name
        runner = port.add_asset(spec)
        return {"asset": runner.symbol, "added": True, "timeframe": spec.chart_tf}

    def _syncers():
        return {
            "loop_intelligence": loop_intelligence_sync,
            "brain_remote": brain_remote_sync,
            "brain_research": brain_research_sync,
            "evolution": evolution_remote_sync,
            "evidence_lab": evidence_lab_sync,
        }

    def _sync_all(_payload):
        results = {}
        errors = {}
        for name, syncer in _syncers().items():
            try:
                results[name] = syncer.sync_once()
            except Exception as ex:
                errors[name] = f"{type(ex).__name__}: {ex}"[:800]
        if errors:
            raise RuntimeError(
                f"sync_all partial failure; completed={sorted(results)} errors={errors}"
            )
        return results

    def _run_sync_lifecycle(operation: str, method: str):
        results = {}
        errors = {}
        for name, syncer in _syncers().items():
            try:
                getattr(syncer, method)()
                results[name] = operation
            except Exception as ex:
                errors[name] = f"{type(ex).__name__}: {ex}"[:800]
        if errors:
            raise RuntimeError(
                f"{operation} sync partial failure; completed={sorted(results)} errors={errors}"
            )
        return results

    def _start_all_syncs(_payload):
        return _run_sync_lifecycle("started", "start")

    def _stop_all_syncs(_payload):
        return _run_sync_lifecycle("stopped", "close")

    def _control_args(payload, *, allowed=None, required=()):
        args = payload.get("args") or {}
        if not isinstance(args, dict):
            raise ValueError("args must be an object")
        if allowed is not None:
            extra = set(args) - set(allowed)
            if extra:
                raise ValueError(f"unknown action args: {sorted(extra)}")
        missing = [key for key in required if key not in args]
        if missing:
            raise ValueError(f"missing required action args: {missing}")
        return dict(args)

    def _backtests_snapshot():
        rows = []
        for job_id, job in list(JOBS.items())[-200:]:
            params = job.get("params") or {}
            rows.append({
                "id": job_id,
                "status": job.get("status"),
                "progress": job.get("progress"),
                "started": job.get("started"),
                "finished": job.get("finished"),
                "error": job.get("error"),
                "asset": params.get("asset"),
            })
        return {"count": len(rows), "jobs": rows}

    def _backtest_start_control(payload):
        from .backtest import validate_backtest_params
        runner = _control_runner(payload["target"])
        if not runner.warm:
            raise ValueError(f"{runner.symbol} is still warming up")
        allowed = {
            "preset", "fill_on", "chart_type", "timeframe", "security_source",
            "session", "slippage_ticks", "commission", "capital", "leverage",
            "window_start", "window_end", "inputs",
        }
        args = _control_args(payload, allowed=allowed)
        params = validate_backtest_params(args)
        params["asset"] = runner.symbol
        if "preset" in params and not os.path.exists(preset_path(port.base_dir, params["preset"])):
            raise ValueError(f"preset {params['preset']} not found")
        job_id = start_job(port, params)
        return {"job": job_id, "asset": runner.symbol, "started": True}

    def _backtest_compare_control(payload):
        job_id = payload["target"]
        job = JOBS.get(job_id)
        if not job or job.get("status") != "done":
            raise ValueError("unknown or unfinished backtest job")
        args = _control_args(payload, allowed={"csv", "tol"}, required=("csv",))
        text = str(args["csv"])
        if not text.strip():
            raise ValueError("csv text required")
        tol = args.get("tol", 1)
        if isinstance(tol, bool) or not isinstance(tol, (int, float, str)):
            raise ValueError("tol must be a positive integer")
        try:
            tol = int(tol)
        except (ValueError, OverflowError):
            raise ValueError("tol must be a positive integer") from None
        if tol < 1:
            raise ValueError("tol must be a positive integer")
        tv = read_tv_trades_text(text)
        eng = engine_trades_from_rows(job["result"]["trades"])
        report = compare_lists(
            eng,
            tv,
            int(job["result"]["config"]["tf"]) * 60,
            tol,
        )
        return {"job": job_id, "report": report}

    def _market_mbo_snapshot_control(payload):
        runner = _control_runner(payload["target"])
        args = _control_args(payload, allowed={"timeout"})
        if not hasattr(runner.feed, "mbo_snapshot"):
            raise ValueError(f"{type(runner.feed).__name__} does not expose MBO snapshots")
        timeout = max(0.1, min(30.0, float(args.get("timeout", 5.0))))
        rows = runner.feed.mbo_snapshot(runner.spec.ticker, timeout=timeout)
        return {
            "asset": runner.symbol,
            "provider": type(runner.feed).__name__.lower(),
            "schema": "mbo",
            "snapshot": rows,
        }

    def _research_start_control(payload):
        args = _control_args(payload, allowed={"grid", "windows", "policy"}, required=("grid", "windows"))
        return research.start({"asset": payload["target"], **args})

    def _research_propose_control(payload):
        args = _control_args(payload, allowed={"evidence_ids", "rationale"}, required=("evidence_ids", "rationale"))
        return research.propose_study({"job": payload["target"], **args})

    def _research_analysis_control(payload):
        args = _control_args(payload, allowed={"evidence_ids", "rationale", "apply"}, required=("evidence_ids", "rationale"))
        return research.analysis.start({"job": payload["target"], **args})

    def _research_activate_control(payload):
        args = _control_args(payload, allowed={"operation_id"}, required=("operation_id",))
        return research.activate({"proposal_id": payload["target"], "operation_id": args["operation_id"]})

    def _research_rollback_control(payload):
        args = _control_args(payload, allowed={"operation_id"}, required=("operation_id",))
        return research.rollback({"asset": payload["target"], "operation_id": args["operation_id"]})

    def _research_collect_control(payload):
        args = _control_args(payload, allowed={"options"})
        return research.market_sources.collect(payload["target"], args.get("options"))

    def _parallax_decision_control(payload):
        args = _control_args(payload)
        if not args.get("source_commit"):
            provenance = local_code_provenance()
            if not provenance.get("candidate_revision_eligible") or not provenance.get("commit"):
                raise ValueError("exact clean ICARUS code provenance is required when source_commit is omitted")
            args["source_commit"] = provenance["commit"]
        return parallax.record_decision(args)

    def _parallax_outcome_control(payload):
        args = _control_args(payload)
        result = parallax.record_outcome(args)
        try:
            result["dreamstate_refresh"] = dreamstate.refresh().get("refresh", {})
        except Exception as ex:
            port.journal.log("WARN", f"DREAMSTATE rescreen after PARALLAX outcome: {type(ex).__name__}: {ex}")
            result["dreamstate_refresh"] = {
                "status": "degraded",
                "error": f"{type(ex).__name__}: {ex}",
                "outcome_committed": True,
            }
        return result

    def _dreamstate_evaluate_control(payload):
        args = _control_args(payload, allowed={"validation", "evidence"}, required=("validation",))
        return dreamstate.evaluate(payload["target"], args)

    def _dreamstate_retire_control(payload):
        args = _control_args(payload, allowed={"reason"}, required=("reason",))
        return dreamstate.retire(payload["target"], args["reason"])

    def _possibility_evidence_control(payload):
        args = _control_args(
            payload,
            allowed={"values", "source", "observed_at", "ttl_seconds"},
            required=("values", "source"),
        )
        if not isinstance(args["values"], dict):
            raise ValueError("values must be an object")
        return possibility.ingest_external(
            payload["target"],
            args["values"],
            source=args["source"],
            observed_at=args.get("observed_at"),
            ttl_seconds=args.get("ttl_seconds", 300.0),
        )

    def _system_audit_control(payload):
        args = _control_args(payload)
        current = load_repository_audit(port.base_dir)
        merged = dict(args)
        # Root Control may update the repository/CI snapshot, but it must never
        # erase the durable command/event/loop receipts that prove prior actions.
        for key in ("events", "loops"):
            incoming = merged.get(key, [])
            if incoming is None:
                incoming = []
            if not isinstance(incoming, list):
                raise ValueError(f"{key} must be an array")
            existing = current.get(key, [])
            combined = []
            seen = set()
            for row in [*incoming, *existing]:
                if not isinstance(row, dict):
                    raise ValueError(f"{key} entries must be objects")
                ident = str(row.get("id") or "")
                fingerprint = ident or json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False)
                if fingerprint in seen:
                    continue
                seen.add(fingerprint)
                combined.append(row)
            merged[key] = combined[:200 if key == "events" else 32]
        if "loop_sync" not in merged and isinstance(current.get("loop_sync"), dict):
            merged["loop_sync"] = current["loop_sync"]
        return save_repository_audit(port.base_dir, merged)

    def _system_event_control(payload):
        args = _control_args(payload)
        return append_system_event(port.base_dir, args)

    def _system_loop_control(payload):
        args = _control_args(payload)
        return upsert_loop_status(port.base_dir, args)

    def _integrity_event_control(payload):
        args = _control_args(payload)
        provenance_keys = ("source_repo", "source_branch", "source_commit")
        supplied = [key in args for key in provenance_keys]
        if any(supplied) and not all(supplied):
            raise ValueError("source_repo, source_branch and source_commit must be supplied together")
        if not any(supplied):
            provenance = local_code_provenance()
            if not provenance.get("candidate_revision_eligible") or not provenance.get("commit"):
                raise ValueError(
                    "exact clean ICARUS code provenance is required when integrity provenance is omitted"
                )
            args["source_repo"] = provenance["repository"]
            args["source_branch"] = "local-clean-checkout"
            args["source_commit"] = provenance["commit"]
        return record_integrity_event(port.base_dir, args)

    def _brain_event_control(payload):
        args = _control_args(payload)
        return record_brain_event(port.base_dir, args)

    def _commissioning_capture_control(payload):
        return commissioning.capture(payload["target"], force=True)

    def _commissioning_settle_asset_control(payload):
        return commissioning.settle_ready(payload["target"])

    control = EngineControlPlane(
        port.base_dir,
        snapshotters={
            "portfolio": port.status,
            "research": research.operator_status,
            "repository_audit": lambda: load_repository_audit(port.base_dir),
            "integrity": lambda: integrity_snapshot(port.base_dir),
            "mcp_repository": lambda: mcp_control.status(200),
            "brain_remote_sync": brain_remote_sync.status,
            "brain_research_sync": brain_research_sync.status,
            "evolution_sync": evolution_remote_sync.status,
            "autopilot": autopilot.status,
            "parallax": parallax.status,
            "dreamstate": dreamstate.status,
            "possibility": possibility.status,
            "pantheon": pantheon.snapshot,
            "sibyl": sibyl.snapshot,
            "chronofold": chronofold.status,
            "commissioning": commissioning.status,
            "backtests": _backtests_snapshot,
            "code_provenance": local_code_provenance,
            "go_live": lambda: golive_report(port),
        },
        actions={
            action.action_id: action
            for action in (
                ControlAction("engine.pause_all", "Pause all entries", "Engine", "Pause new entries on every running asset; exits remain active.", _pause_all),
                ControlAction("engine.resume_all", "Resume all entries", "Engine", "Resume new entries on every running asset.", _resume_all),
                ControlAction("engine.flatten_all", "Flatten all paper positions", "Engine", "Immediately close every open local paper position.", _flatten_all, danger=True, confirmation="FLATTEN ALL PAPER POSITIONS"),

                ControlAction("asset.add", "Add asset", "Assets", "Add and warm a registered asset.", _asset_add, target="asset",
                              args_example={"tf": "20", "chart_type": "Candles"}),
                ControlAction("asset.pause", "Pause asset", "Assets", "Pause new entries for one running asset.", _asset_pause, target="asset"),
                ControlAction("asset.resume", "Resume asset", "Assets", "Resume new entries for one running asset.", _asset_resume, target="asset"),
                ControlAction("asset.rewarm", "Re-warm asset", "Assets", "Rebuild one asset from cached history.", _asset_rewarm, target="asset"),
                ControlAction("asset.apply_config", "Apply asset configuration", "Assets", "Apply input/chart/preset configuration through ICARUS's atomic re-warm path.", _asset_apply_config, target="asset",
                              args_example={"values": {}, "chart": {"chart_type": "Candles"}, "persist": True}),
                ControlAction("asset.reset_config", "Reset asset overrides", "Assets", "Remove per-asset configuration overrides and atomically re-warm the asset.", _asset_reset_config, danger=True, confirmation="RESET ASSET CONFIG", target="asset"),
                ControlAction("asset.flatten", "Flatten asset", "Assets", "Close the selected asset's open paper position.", _asset_flatten, danger=True, confirmation="FLATTEN PAPER POSITION", target="asset"),
                ControlAction("asset.remove", "Remove asset", "Assets", "Stop and remove one running asset.", _asset_remove, danger=True, confirmation="REMOVE ASSET", target="asset"),

                ControlAction("market.mbo_snapshot", "Capture MBO snapshot", "Market Data", "Request one bounded market-by-order snapshot from the selected running asset's provider.", _market_mbo_snapshot_control, target="asset",
                              args_example={"timeout": 5.0}),
                ControlAction("backtest.start", "Start backtest", "Backtest", "Start a Strategy Tester-compatible backtest against the selected asset's cached tape.", _backtest_start_control, target="asset",
                              args_example={"timeframe": "20", "session": "rth"}),
                ControlAction("backtest.compare", "Compare backtest to TradingView CSV", "Backtest", "Compare a completed ICARUS backtest job against pasted TradingView List-of-Trades CSV.", _backtest_compare_control, target="job",
                              args_example={"csv": "Trade #,Type,Date/Time,Signal,Price,Contracts\n", "tol": 1}),

                ControlAction("sync.loop_intelligence", "Sync loop intelligence", "Intelligence", "Refresh verified automation-loop receipts now.", lambda _: loop_intelligence_sync.sync_once()),
                ControlAction("sync.brain_remote", "Sync Adaptive Brain remote evidence", "Intelligence", "Pull the latest verified Adaptive Brain repository evidence.", lambda _: brain_remote_sync.sync_once()),
                ControlAction("sync.brain_research", "Sync research into Adaptive Brain", "Intelligence", "Refresh research-to-brain evidence now.", lambda _: brain_research_sync.sync_once()),
                ControlAction("sync.evolution", "Sync MCP evolution evidence", "Intelligence", "Refresh repository-native MCP repair/audit/evolution evidence.", lambda _: evolution_remote_sync.sync_once()),
                ControlAction("sync.evidence_lab", "Sync CSV Evidence Lab", "Intelligence", "Refresh verified Advanced CSV durability/evidence receipts from the active CSV Evidence Lab repository.", lambda _: evidence_lab_sync.sync_once()),
                ControlAction("sync.all", "Sync all intelligence planes", "Intelligence", "Run all registered intelligence synchronizers once.", _sync_all),
                ControlAction("sync.start_all", "Start all intelligence sync loops", "Intelligence", "Start all registered background intelligence synchronizers.", _start_all_syncs),
                ControlAction("sync.stop_all", "Stop all intelligence sync loops", "Intelligence", "Stop all registered background intelligence synchronizers.", _stop_all_syncs, danger=True, confirmation="STOP ALL INTELLIGENCE SYNCS"),

                ControlAction("autopilot.configure", "Configure Tactical Autopilot", "Autopilot", "Update bounded Autopilot configuration.", lambda p: autopilot.configure(p["args"]),
                              args_example={"enabled": True, "assets": ["NQ"], "cadence_seconds": 15, "robustness_windows": 3}),
                ControlAction("autopilot.start", "Start Tactical Autopilot", "Autopilot", "Enable and start the Tactical Autopilot background loop.", lambda _: autopilot.start()),
                ControlAction("autopilot.stop", "Stop Tactical Autopilot", "Autopilot", "Disable the Tactical Autopilot background loop.", lambda _: autopilot.stop()),
                ControlAction("autopilot.step", "Run one Tactical Autopilot cycle", "Autopilot", "Run exactly one Tactical Autopilot research cycle.", lambda _: autopilot.cycle_once()),
                ControlAction("autopilot.reset", "Reset Tactical Autopilot", "Autopilot", "Clear Tactical Autopilot runtime state and leave it disabled.", lambda _: autopilot.reset(), danger=True, confirmation="RESET AUTOPILOT"),

                ControlAction("research.start", "Start research study", "Research", "Launch one bounded study on the selected asset.", _research_start_control, target="asset",
                              args_example={"grid": {}, "windows": {"train_start": 0, "train_end": 1, "validation_start": 2, "validation_end": 3, "holdout_start": 4, "holdout_end": 5}}),
                ControlAction("research.cancel", "Cancel research job", "Research", "Request cancellation of the active research study by job id.", lambda p: research.cancel(p["target"]), target="job"),
                ControlAction("research.propose", "Create research proposal", "Research", "Create a proposal from a qualified study and bound evidence.", _research_propose_control, target="job",
                              args_example={"evidence_ids": ["current-evidence-id"], "rationale": "operator review"}),
                ControlAction("research.export", "Export qualified proposal", "Research", "Export one qualified proposal artifact for further paper evaluation.", lambda p: research.export(p["target"]), target="proposal"),
                ControlAction("research.analysis", "Start specialist analysis", "Research", "Start specialist analysis bound to one qualified study and evidence set.", _research_analysis_control, target="job",
                              args_example={"evidence_ids": ["current-evidence-id"], "rationale": "operator review", "apply": False}),
                ControlAction("research.analysis_cancel", "Cancel specialist analysis", "Research", "Cancel a running specialist analysis job.", lambda p: research.analysis.journal.cancel(p["target"]), target="job"),
                ControlAction("research.activate", "Activate research candidate", "Research", "Apply a fully qualified research proposal to the paper engine through the activation boundary.", _research_activate_control, target="proposal",
                              danger=True, confirmation="ACTIVATE RESEARCH CANDIDATE", args_example={"operation_id": "operator-operation-id"}),
                ControlAction("research.rollback", "Roll back research activation", "Research", "Roll back the selected asset's current research activation.", _research_rollback_control, target="asset",
                              danger=True, confirmation="ROLL BACK RESEARCH ACTIVATION", args_example={"operation_id": "operator-operation-id"}),
                ControlAction("research.recover", "Recover asset research activation", "Research", "Recover the selected asset's research activation state.", lambda p: research.recover({"asset": p["target"]}), target="asset"),
                ControlAction("research.collect", "Collect research source", "Research", "Run one registered research-source collection operation.", _research_collect_control, target="source",
                              args_example={"options": {}}),
                ControlAction("research.configure_adaptation", "Configure adaptation scheduler", "Research", "Update bounded automatic research-adaptation settings.", lambda p: research.configure_adaptation(p["args"]),
                              args_example={"enabled": False}),
                ControlAction("research.configure_source_watch", "Configure source watch", "Research", "Update bounded research source-watch settings.", lambda p: research.configure_source_watch(p["args"]),
                              args_example={"enabled": False}),

                ControlAction("parallax.record_decision", "Record PARALLAX decision", "PARALLAX", "Record a causally timestamped PARALLAX decision and counterfactual branches.", _parallax_decision_control,
                              args_example={"asset": "NQ", "action": "abstain", "observed_at": "2026-10-01T00:00:00Z", "regime": "unknown", "context": {}, "subsystem_votes": {}}),
                ControlAction("parallax.record_outcome", "Record PARALLAX outcome", "PARALLAX", "Record an observed branch outcome and trigger DREAMSTATE re-screening.", _parallax_outcome_control,
                              args_example={"decision_id": "decision-id", "label": "actual", "utility": 0.0, "metrics": {}, "evidence": []}),
                ControlAction("dreamstate.refresh", "Refresh DREAMSTATE", "DREAMSTATE", "Re-screen PARALLAX counterfactual evidence into DREAMSTATE candidates.", lambda p: dreamstate.refresh((p["args"] or {}).get("min_samples", 5)),
                              args_example={"min_samples": 5}),
                ControlAction("dreamstate.evaluate", "Evaluate DREAMSTATE candidate", "DREAMSTATE", "Apply explicit validation-gate evidence to one candidate.", _dreamstate_evaluate_control, target="candidate",
                              args_example={"validation": {"causal_time": True}, "evidence": ["operator-reviewed evidence"]}),
                ControlAction("dreamstate.retire", "Retire DREAMSTATE candidate", "DREAMSTATE", "Retire one candidate with a durable reason.", _dreamstate_retire_control, target="candidate",
                              danger=True, confirmation="RETIRE DREAMSTATE CANDIDATE", args_example={"reason": "operator decision"}),

                ControlAction("possibility.ingest_evidence", "Ingest ICARUS Psi evidence", "Possibility", "Inject provenance-labelled bounded external possibility-force evidence for research only.", _possibility_evidence_control, target="asset",
                              args_example={"values": {"gamma_pressure": {"value": 0.0, "confidence": 1.0}}, "source": "operator", "ttl_seconds": 300.0}),

                ControlAction("commissioning.capture", "Freeze Chronofold forecast", "Commissioning", "Append one immutable pre-outcome Chronofold forecast receipt for the selected asset.", _commissioning_capture_control, target="asset"),
                ControlAction("commissioning.settle_asset", "Settle ready forecasts for asset", "Commissioning", "Append outcomes for selected-asset forecasts whose target Chronon has been reached.", _commissioning_settle_asset_control, target="asset"),
                ControlAction("commissioning.settle_all", "Settle all ready forecasts", "Commissioning", "Append outcomes for every forecast whose target Chronon has been reached.", lambda _: commissioning.settle_ready()),
                ControlAction("commissioning.tick", "Run scientific commissioning cycle", "Commissioning", "Capture eligible shadow forecasts and settle ready outcomes once.", lambda _: commissioning.tick()),
                ControlAction("commissioning.start", "Start scientific commissioning loop", "Commissioning", "Start the append-only shadow commissioning sampler.", lambda _: (commissioning.start_background() or commissioning.status())),
                ControlAction("commissioning.stop", "Stop scientific commissioning loop", "Commissioning", "Stop only the shadow commissioning sampler; trading authority is unaffected.", lambda _: (commissioning.close() or commissioning.status())),

                ControlAction("system.record_audit", "Update repository audit snapshot", "Observability", "Update the System Intelligence repository/CI snapshot while preserving durable event and loop receipts.", _system_audit_control,
                              danger=True, confirmation="UPDATE SYSTEM AUDIT SNAPSHOT", args_example={"status": "unknown", "source": "operator-root-control"}),
                ControlAction("system.record_event", "Record System Intelligence event", "Observability", "Append one durable system repair/audit/integration event.", _system_event_control,
                              args_example={"id": "event-id", "kind": "audit", "severity": "info", "title": "Operator event", "detail": "details", "recorded_at": "2026-10-01T00:00:00Z", "repository": "reppiks490/Icarus", "ref": "manual"}),
                ControlAction("system.upsert_loop", "Upsert automation-loop status", "Observability", "Write one durable automation-loop status receipt into System Intelligence.", _system_loop_control,
                              args_example={"id": "loop-id", "title": "Loop", "status": "active"}),
                ControlAction("integrity.record_event", "Record Data Integrity event", "Observability", "Append one provenance-labelled integrity/MCP receipt.", _integrity_event_control,
                              args_example={"kind": "audit", "area": "operator-control", "summary": "operator integrity event", "status": "observed", "severity": "info", "verification": "operator observation", "interface_effect": "visible in Data Integrity and Root Control", "evidence": []}),
                ControlAction("brain.record_event", "Record Adaptive Brain event", "Observability", "Append one evidence-backed brain/subsystem/candidate event.", _brain_event_control,
                              args_example={"kind": "learning", "subject": "operator-control", "summary": "operator brain event", "status": "observed", "evidence": []}),
            )
        },
    )

    config_jobs: Dict[str, Dict[str, Any]] = {}
    config_job_requests: Dict[str, str] = {}
    config_jobs_lock = threading.Lock()

    def _config_scope(payload: Dict[str, Any]) -> str:
        raw = str(payload.get("asset") or payload.get("symbol") or "*").strip().upper() or "*"
        if raw == "*":
            return raw
        try:
            return resolve(raw).symbol
        except Exception:
            return raw

    def _config_scopes_overlap(left: str, right: str) -> bool:
        return left == "*" or right == "*" or left == right

    def _start_config_job(target_path: str, payload: Dict[str, Any]) -> tuple[Dict[str, Any], bool, bool]:
        scope = _config_scope(payload)
        request_payload = dict(payload)
        request_payload.pop("symbol", None)
        request_payload["asset"] = scope
        request_identity = json.dumps([target_path, request_payload], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        now = time.time()
        with config_jobs_lock:
            # Retry only the same request. A different edit must remain visible
            # to the caller instead of being acknowledged and silently discarded.
            for existing in config_jobs.values():
                if existing.get("status") in ("queued", "running") and _config_scopes_overlap(scope, str(existing.get("scope") or "*")):
                    conflict = config_job_requests[existing["id"]] != request_identity
                    return dict(existing), False, conflict
            # Keep the in-memory journal bounded across long desktop sessions.
            stale = [jid for jid, row in config_jobs.items()
                     if row.get("status") in ("done", "error") and now - float(row.get("finished") or row.get("created") or now) > 3600]
            for jid in stale:
                config_jobs.pop(jid, None)
                config_job_requests.pop(jid, None)
            job_id = f"cfg-{time.time_ns():x}"
            row = {
                "id": job_id,
                "status": "queued",
                "scope": scope,
                "target": target_path,
                "created": now,
                "started": None,
                "finished": None,
                "result": None,
                "error": None,
            }
            config_jobs[job_id] = row
            config_job_requests[job_id] = request_identity

        def worker() -> None:
            with config_jobs_lock:
                current = config_jobs.get(job_id)
                if current is None:
                    return
                current["status"] = "running"
                current["started"] = time.time()
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{srv.server_address[1]}{target_path}",
                    data=json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"),
                    method="POST",
                    headers={
                        "Authorization": "Bearer " + token,
                        "Content-Type": "application/json",
                        "Connection": "close",
                    },
                )
                with urllib.request.urlopen(req, timeout=3600) as response:
                    raw = response.read()
                    result = json.loads(raw.decode("utf-8")) if raw else {}
                with config_jobs_lock:
                    current = config_jobs.get(job_id)
                    if current is not None:
                        current["status"] = "done"
                        current["result"] = result
                        current["finished"] = time.time()
            except urllib.error.HTTPError as ex:
                try:
                    raw = ex.read()
                    detail = json.loads(raw.decode("utf-8")) if raw else {}
                    message = detail.get("detail") or detail.get("error") or f"HTTP {ex.code}"
                except Exception:
                    message = f"HTTP {ex.code}"
                with config_jobs_lock:
                    current = config_jobs.get(job_id)
                    if current is not None:
                        current["status"] = "error"
                        current["error"] = str(message)
                        current["finished"] = time.time()
            except Exception as ex:
                with config_jobs_lock:
                    current = config_jobs.get(job_id)
                    if current is not None:
                        current["status"] = "error"
                        current["error"] = f"{type(ex).__name__}: {ex}"
                        current["finished"] = time.time()

        threading.Thread(target=worker, daemon=True, name=f"config-rewarm-{scope}").start()
        with config_jobs_lock:
            return dict(row), True, False

    class ClientRequestDisconnected(Exception):
        """Private signal emitted only by the owned client request stream."""

    class RequestInput:
        """Identify disconnected client line reads without catching route errors."""
        def __init__(self, stream):
            self.stream = stream
            self.disconnected = False

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def readline(self, *args):
            try:
                return self.stream.readline(*args)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.disconnected = True
                raise ClientRequestDisconnected() from None

    class H(BaseHTTPRequestHandler):
        server_version = "icarus"
        sys_version = ""
        protocol_version = "HTTP/1.1"
        timeout = 30                                              # idle connections must not hold a thread forever

        def setup(self):
            super().setup()
            self.rfile = RequestInput(self.rfile)

        def handle(self):
            try:
                return super().handle()
            except ClientRequestDisconnected:
                # Stop before partial headers can dispatch or send 100 Continue.
                # Only our input stream emits this; upstream errors stay visible.
                self.close_connection = True
            except AccessUnavailable:
                # A locked/corrupt authority is not a bad credential. Return a
                # bounded unavailable receipt without a second auth attempt.
                self.close_connection = True
                self._json(503, {"detail": "Access registry is temporarily unavailable",
                                 "error": "ACCESS_AUTHORITY_UNAVAILABLE"})

        def log_message(self, *a: Any) -> None:  # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str = "application/json", extra: Dict[str, str] | None = None) -> None:
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-src https://www.youtube-nocookie.com; frame-ancestors 'none'")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                # The response consumer is gone. A second HTTP error response
                # cannot reach it; close this connection, not the runtime.
                self.close_connection = True

        def _json(self, code: int, obj: Any) -> None:
            self._send(code, dumps_safe(obj))

        def _host_ok(self) -> bool:
            """Loopback only: a DNS-rebinding page carries its own hostname in Host."""
            host = self.headers.get("Host", "").rsplit(":", 1)[0].strip("[]").lower()
            return host in ("127.0.0.1", "localhost", "::1")

        def _auth(self) -> bool:
            scheme, _, tok = self.headers.get("Authorization", "").partition(" ")
            self.identity = access_registry.authenticate(tok) if scheme.lower() == "bearer" else None
            if self.identity:
                return True
            if scheme.lower() == "bearer" and tok:
                access_registry.failed_auth()
            return False

        def _owner(self) -> bool:
            return bool(getattr(self, "identity", None) and self.identity.get("role") == "owner")

        def _workspace_context_ok(self, path, method):
            try:
                guard_workspace_request(self.headers, self.path, method, self.server.server_port)
            except WorkspaceContextError as ex:
                if method != "GET":
                    self._drain_body()
                self._json(ex.status, {"detail": ex.detail, "workspace_id": ex.workspace_id,
                                      "available": False, "reason": "WORKSPACE_CONTEXT_REQUIRED",
                                      "execution_authorized": False})
                return False
            return True

        def _int(self, q: Dict[str, Any], key: str, default: int, lo: int, hi: int) -> int:
            try:
                return max(lo, min(hi, int(q.get(key, [default])[0])))
            except (TypeError, ValueError):
                return default

        def _runner(self, sym: str):
            raw = str(sym or "").strip().upper()
            if raw in port.runners:
                return port.runners.get(raw)
            try:
                key = resolve(sym or "").symbol
            except ValueError:
                return None
            return port.runners.get(key)

        def do_GET(self) -> None:  # noqa: N802
            if not self._host_ok():
                return self._json(403, {"detail": "bad host"})
            p = urlparse(self.path)
            q = parse_qs(p.query)
            if p.path == "/api/mffu-bridge/commands":
                try:
                    if p.query or not ipaddress.ip_address(self.client_address[0]).is_loopback:
                        return self._json(403, {"detail": "MFFU bridge is loopback-only", "execution_authorized": False})
                    token = self.headers.get("Authorization", "").removeprefix("Bearer ")
                    return self._json(200, mffu_bridge.commands(token) if mffu_bridge is not None else {"commands": [], "execution_authorized": False})
                except (ValueError, PermissionError):
                    return self._json(401, {"detail": "invalid MFFU bridge session", "execution_authorized": False})
            if not self._workspace_context_ok(p.path, "GET"):
                return
            if p.path == "/icarus-ii":
                from .icarus_ii import load_catalog, render_workbench

                try:
                    page = render_workbench(load_catalog()).encode("utf-8")
                except (OSError, ValueError):
                    return self._json(503, {"detail": "Icarus II workbench unavailable"})
                return self._send(200, page, "text/html")
            if p.path == "/icarus-ii/operator-checks":
                if not self._auth():
                    return self._json(401, {"detail": "authentication required"})
                if not self._owner():
                    return self._json(403, {"detail": "archived checks require owner access"})
                if p.query:
                    return self._json(400, {"detail": "archived checks accept no selectors"})
                if not operator_report or not Path(operator_report).is_absolute():
                    return self._json(404, {"detail": "no operator report configured"})
                from .icarus_ii import load_operator_checks

                try:
                    return self._json(200, load_operator_checks(Path(operator_report)))
                except (OSError, ValueError, RecursionError):
                    return self._json(503, {"detail": "archived checks unavailable"})
            if p.path == "/api/workspace-runtime":
                if p.query:
                    return self._json(400, {"detail": "runtime power metadata accepts no selectors"})
                if not self._auth():
                    return self._json(401, {"detail": "authentication required"})
                return self._json(200, workspace_power.snapshot())
            if p.path == "/workspace_power_ui.js":
                return self._send(200, (html_path.parent / "workspace_power_ui.js").read_bytes(), "text/javascript")
            if p.path == "/subsystem-connections-ui.js":
                return self._send(200, (html_path.parent / "subsystem-connections-ui.js").read_bytes(), "text/javascript")
            if p.path == "/api/subsystem-connections":
                if not self._auth():
                    return self._json(401, {"detail": "authentication required"})
                if p.query:
                    return self._json(400, {"detail": "subsystem connections accept no selectors"})
                return self._json(200, subsystem_connections.snapshot())
            if p.path == "/api/market-universe":
                from .market_universe import snapshot as market_universe_snapshot
                try:
                    return self._json(200, market_universe_snapshot())
                except (ValueError, OSError) as ex:
                    return self._json(500, {"detail": f"market universe catalog unavailable: {ex}"})
            if p.path.startswith("/api/market-history/"):
                if not self._auth():
                    return self._json(401, {"error": "authentication required"})
                if not self._owner():
                    return self._json(403, {"error": "owner access required to request provider research history"})
                # Catalog history is deliberately separate from runtime charts:
                # a returned bar batch carries its full source receipt and can
                # never silently become Pulse input.
                from .calendar import get_calendar
                from .market_universe import catalog_evidence_digest, snapshot as market_universe_snapshot
                from .market_universe_adapter import MarketUniverseAdapter

                instrument_id = p.path[len("/api/market-history/"):].strip("/")
                try:
                    catalog = market_universe_snapshot()
                    instrument = next((row for row in catalog["instruments"]
                                       if row.get("instrument_id") == instrument_id), None)
                    if instrument is None:
                        return self._json(404, {"error": "unknown catalog instrument ID"})
                    def required_int(name: str, low: int, high: int) -> int:
                        values = q.get(name, [])
                        if len(values) != 1:
                            raise ValueError(f"{name} must be supplied exactly once")
                        try:
                            value = int(values[0])
                        except (TypeError, ValueError):
                            raise ValueError(f"{name} must be an integer") from None
                        if not low <= value <= high:
                            raise ValueError(f"{name} must be between {low} and {high}")
                        return value

                    start_ts = required_int("start_ts", 0, 4_294_967_295)
                    end_ts = required_int("end_ts", 1, 4_294_967_295)
                    interval = required_int("interval_seconds", 60, 86_400)
                    if end_ts <= start_ts:
                        return self._json(400, {"error": "end_ts must be after start_ts"})
                    limit = self._int(q, "limit", 500, 1, 1000)
                    provider_values = q.get("provider", ["yahoo"])
                    if len(provider_values) != 1:
                        return self._json(400, {"error": "provider must be supplied at most once"})
                    provider = str(provider_values[0]).strip().lower()
                    if provider not in {m.get("provider") for m in instrument.get("provider_symbol_candidates", [])}:
                        return self._json(400, {"error": "provider is not declared for this catalog instrument"})
                    calendar = get_calendar(instrument["calendar"])
                    schedule = calendar.expected_bar_timestamps(
                        start_ts, end_ts, interval, max_bars=limit + 1,
                    )
                    if not schedule:
                        return self._json(422, {"error": "request window has no bars in the verified exchange schedule"})
                    next_start_ts = None
                    page_end_ts = end_ts
                    if len(schedule) > limit:
                        page_end_ts = schedule[limit]
                        next_start_ts = page_end_ts
                    try:
                        bars, receipt = MarketUniverseAdapter(providers=(provider,)).fetch_history(
                            instrument_id, interval, start_ts, page_end_ts, provider=provider,
                        )
                    except RuntimeError as ex:
                        status = 503 if str(ex).endswith("history source is not configured") else 502
                        return self._json(status, {"error": "catalog history source unavailable"})
                    except Exception:
                        # Provider exceptions may embed credential-bearing URLs or
                        # request details. Keep the public response stable and safe.
                        return self._json(502, {"error": "catalog history source unavailable"})
                    return self._json(200, {
                        "instrument": {
                            "instrument_id": instrument["instrument_id"],
                            "display_symbol": instrument["display_symbol"],
                            "venue": instrument["venue"],
                            "catalog_id": catalog["catalog_id"],
                            "catalog_snapshot_sha256": catalog_evidence_digest(catalog),
                        },
                        "provider": provider,
                        "qualification": "QUALIFIED" if receipt.historical_bars_qualified else "UNQUALIFIED",
                        "pulse_enabled": bool(instrument.get("pulse_enabled", False)),
                        "execution_authorized": False,
                        "receipt": receipt.to_dict(),
                        "page": {
                            "start_ts": start_ts,
                            "end_ts": page_end_ts,
                            "next_start_ts": next_start_ts,
                            "limit": limit,
                            "returned_count": len(bars),
                        },
                        "bars": [{"ts": row.ts, "o": row.o, "h": row.h, "l": row.l, "c": row.c, "v": row.v}
                                 for row in bars],
                    })
                except ValueError as ex:
                    return self._json(400, {"error": str(ex)})
                except (KeyError, OSError):
                    return self._json(503, {"error": "catalog history unavailable"})
            if p.path == "/api/prop-firm-catalog":
                try:
                    catalog = json.loads((html_path.parent / "propfirm-rules.json").read_text())
                    return self._json(200, {"firms": catalog.get("firms", []),
                        "topstep_configuration_phase": "LATER", "execution_authorized": False,
                        "scope": "Public official-source metadata only; no private account state"})
                except (OSError, ValueError, TypeError):
                    return self._json(503, {"detail": "firm catalog unavailable", "execution_authorized": False})
            if p.path == "/api/account-connections":
                if not self._auth():
                    return self._json(401, {"detail": "authentication required"})
                if account_connections is None:
                    return self._json(503, {"detail": "account connections module unavailable", "execution_authorized": False})
                try:
                    return self._json(200, account_connections.snapshot())
                except (OSError, ValueError, TypeError):
                    return self._json(503, {"detail": "account connection unavailable", "execution_authorized": False})
            if p.path == "/connections":
                return self._send(200, legacy_dashboard_html(), "text/html")
            if p.path == "/connections-ui.js":
                script = html_path.parent / "connections-ui.js"
                if not script.is_file():
                    return self._json(503, {"detail": "connections interface unavailable"})
                return self._send(200, script.read_bytes(), "text/javascript")
            if p.path == "/api/mffu-bridge":
                if p.query or not self._auth():
                    return self._json(401, {"detail": "authenticated local owner required", "execution_authorized": False})
                if not self._owner():
                    return self._json(403, {"detail": "MFFU account readback requires owner access", "execution_authorized": False})
                if mffu_bridge is None:
                    return self._json(503, {"detail": "MFFU bridge unavailable", "execution_authorized": False})
                return self._json(200, mffu_bridge.status())
            if p.path == "/api/provider-corpus":
                try:
                    from .provider_corpus import snapshot as provider_snapshot
                    return self._json(200, provider_snapshot())
                except (ImportError, OSError, ValueError, TypeError):
                    return self._json(503, {"status": "UNAVAILABLE", "reason": "PROVIDER_CONTEXT_UNAVAILABLE",
                                            "execution_authorized": False})
            if p.path == "/api/corpus-expansion":
                try:
                    from .corpus_expansion import snapshot as expansion_snapshot
                    return self._json(200, expansion_snapshot())
                except ImportError:
                    return self._json(503, {"status": "UNAVAILABLE", "execution_authorized": False})
            if p.path == "/api/corpus-consumption":
                try:
                    from .corpus_evidence import snapshot as corpus_snapshot
                    return self._json(200, corpus_snapshot())
                except (ImportError, OSError, ValueError):
                    return self._json(503, {"status": "UNAVAILABLE", "reason": "INVALID_CORPUS_EVIDENCE",
                                            "execution_authorized": False})
            if p.path in blackbox_assets:
                if p.query:
                    return self._json(400, {"detail": "research resource accepts no selectors"})
                asset, kind = blackbox_assets[p.path]
                return self._send(200, (html_path.parent / asset).read_bytes(), kind)
            if p.path == "/api/blackbox-research":
                if not self._auth():
                    return self._json(401, {"detail": "authentication required"})
                if not self._owner():
                    return self._json(403, {"detail": "research receipt requires owner access"})
                if p.query:
                    return self._json(400, {"detail": "research receipt accepts no selectors"})
                from .blackbox import snapshot as blackbox_snapshot
                from .oracle_benchmark_receipt import oracle_benchmark_snapshot
                result = blackbox_snapshot()
                if result["status"] == "AVAILABLE":
                    result["oracle_benchmark"] = oracle_benchmark_snapshot()
                return self._json(200 if result["status"] == "AVAILABLE" else 503, result)
            if p.path == "/api/discovery-registry":
                try:
                    from .discovery_registry.receipts import snapshot as discovery_snapshot
                    return self._json(200, discovery_snapshot(html_path.parent.parent))
                except (ImportError, OSError, ValueError, TypeError):
                    return self._json(503, {"status": "UNAVAILABLE", "reason": "DISCOVERY_RECEIPTS_UNAVAILABLE",
                                            "source_probes_performed": False, "execution_authorized": False,
                                            "production_decision_authorized": False})
            if p.path.startswith("/api/command-centers/"):
                parts = p.path.split("/")
                if len(parts) < 4 or parts[3] not in workspace_ids:
                    return self._json(404, {"detail": "unknown command center resource"})
                profile_id = parts[3]
                resource = parts[4] if len(parts) > 4 else None
                if resource == "panels":
                    if len(parts) < 6 or any(not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,100}", part) for part in parts[5:]):
                        return self._json(404, {"detail": "unknown workspace panel"})
                    if not self._auth():
                        return self._json(401, {"detail": "authentication required"})
                    if parts[5] == "market-data":
                        if len(parts) != 6:
                            return self._json(404, {"detail": "unknown cached market-data resource"})
                        query = parse_qs(p.query, keep_blank_values=True)
                        if (set(query) - {"asset", "resource", "schema", "limit"}
                                or any(len(values) != 1 for values in query.values())
                                or not query.get("asset", [""])[0]
                                or query.get("resource", [""])[0] not in {"capabilities", "ticks", "depth"}):
                            return self._json(400, {"workspace_id": profile_id, "detail": "explicit asset and cached resource required; unknown or repeated selectors are unavailable"})
                        try:
                            return self._json(200, workspace_api.market_data(
                                profile_id, query["asset"][0], query["resource"][0],
                                schema=query.get("schema", ["mbp-10"])[0],
                                limit=int(query.get("limit", ["200"])[0])))
                        except WorkspaceAPIError as ex:
                            return self._json(ex.status, ex.as_dict(profile_id))
                        except ValueError as ex:
                            return self._json(400, {"workspace_id": profile_id, "detail": str(ex)})
                    try:
                        return self._json(200, workspace_panels.read(profile_id, "/".join(parts[5:]),
                            parse_qs(p.query, keep_blank_values=True)))
                    except WorkspaceAPIError as ex:
                        return self._json(ex.status, ex.as_dict(profile_id))
                if resource == "jobs":
                    if len(parts) not in (6, 7) or (len(parts) == 7 and parts[6] != "trades.csv"):
                        return self._json(404, {"detail": "unknown workspace job resource"})
                    if not self._auth():
                        return self._json(401, {"detail": "authentication required"})
                    if set(parse_qs(p.query, keep_blank_values=True)) & {"workspace", "profile", "asset", "symbol"}:
                        return self._json(400, {"detail": "scope is selected by the canonical workspace route"})
                    try:
                        row = workspace_jobs.get(profile_id, parts[5], full=q.get("full", ["1"])[0] != "0")
                        if len(parts) == 7:
                            csv_text = workspace_jobs.export_csv(profile_id, parts[5])
                            return self._send(200, csv_text.encode("utf-8"), "text/csv", {
                                "Content-Disposition": f'attachment; filename="{profile_id}_{row["asset"]}_{row["id"]}_trades.csv"',
                                "X-Icarus-Workspace": profile_id,
                                "X-Icarus-Config-Revision": str(row["config_revision"]),
                            })
                        return self._json(200, row)
                    except WorkspaceJobError as ex:
                        return self._json(ex.status, {"detail": ex.detail, "workspace_id": profile_id,
                                                      "paper_only": True, "execution_authorized": False})
                if resource in {"status", "assets", "performance", "inputs", "trades", "export"}:
                    expected_parts = 5 if resource in {"status", "assets", "performance"} else 6
                    if len(parts) != expected_parts:
                        return self._json(404, {"detail": "unknown command center resource"})
                    if resource == "status" and not self._auth():
                        return self._json(401, {"detail": "authentication required"})
                    if resource != "performance" and set(q) & {"workspace", "profile", "asset", "symbol"}:
                        return self._json(400, {"detail": "scope is selected by the canonical workspace route"})
                    symbol = parts[5] if len(parts) == 6 else None
                    try:
                        if resource == "export":
                            if not symbol.endswith(".csv"):
                                return self._json(404, {"detail": "unknown workspace export"})
                            symbol = symbol[:-4]
                            csv, identity = workspace_api.export(profile_id, symbol)
                            return self._send(200, csv.encode("utf-8"), "text/csv", {
                                "Content-Disposition": f'attachment; filename="{profile_id}_{symbol}_trades.csv"',
                                "X-Icarus-Workspace": profile_id,
                                "X-Icarus-Config-Revision": str(identity["config_revision"]),
                            })
                        result = workspace_api.read(profile_id, resource, symbol,
                                                    limit=self._int(q, "limit", 100, 1, 2000))
                        if resource == "status":
                            result = {**result, "permissions": {"can_write": self._owner()}}
                        return self._json(200, result)
                    except WorkspaceAPIError as ex:
                        return self._json(ex.status, ex.as_dict(profile_id))
                if len(parts) == 4:
                    result = workspace_snapshot(profile_id, include_propfirm=self._auth() and self._owner())
                    return self._json(200 if result is not None else 404, result or {"detail": "unknown command center"})
                if len(parts) != 6 or parts[4] != "chart":
                    return self._json(404, {"detail": "unknown command center resource"})
                if set(q) & {"workspace", "profile", "asset", "symbol"}:
                    return self._json(400, {"detail": "scope is selected by the canonical workspace route"})
                try:
                    return self._json(200, workspace_api.chart(profile_id, parts[5],
                                      n=self._int(q, "n", 240, 20, 5000), offset=self._int(q, "offset", 0, 0, 50000)))
                except WorkspaceAPIError as ex:
                    return self._json(ex.status, ex.as_dict(profile_id))
            if p.path.startswith("/dashboards/"):
                target = p.path[len("/dashboards/"):]
                if target not in workspace_ids and target != "connections":
                    return self._json(404, {"detail": "unknown dashboard"})
                if shared_dashboard and target in workspace_ids:
                    return self._send(200, dashboard_html(target), "text/html")
                return self._send(200, legacy_dashboard_html(target if target in workspace_ids else "main"), "text/html")
            if p.path == "/paper-pnl-ui.js":
                return self._send(200, (html_path.parent / "paper-pnl-ui.js").read_bytes(), "text/javascript")
            if p.path == "/workspace-performance-ui.js":
                return self._send(200, (html_path.parent / "workspace-performance-ui.js").read_bytes(), "text/javascript")
            if p.path == "/workspace-dashboard.js":
                return self._send(200, (html_path.parent / "workspace-dashboard.js").read_bytes(), "text/javascript")
            if p.path == "/api/command-centers":
                snapshot = command_centers.snapshot(nonblocking=True)
                snapshot["input_meta"] = meta
                return self._json(200, snapshot)
            if p.path == "/":
                return self._send(200, dashboard_html("main"), "text/html")
            if p.path == "/workspace-client.js":
                return self._send(200, (html_path.parent / "workspace-client.js").read_bytes(), "text/javascript")
            if p.path == "/workspace-ui.js":
                return self._send(200, (html_path.parent / "workspace-ui.js").read_bytes(), "text/javascript")
            if p.path == "/propfirm-status-ui.js":
                return self._send(200, (html_path.parent / "propfirm-status-ui.js").read_bytes(), "text/javascript")
            if p.path == "/workspace-evidence-ui.js":
                return self._send(200, (html_path.parent / "workspace-evidence-ui.js").read_bytes(), "text/javascript")
            if p.path == "/research-ui.js":
                return self._send(200, (html_path.parent / "research-ui.js").read_bytes(), "text/javascript")
            if p.path == "/shadow-twin-ui.js":
                return self._send(200, (html_path.parent / "shadow-twin-ui.js").read_bytes(), "text/javascript")
            if p.path == "/sources-ui.js":
                return self._send(200, (html_path.parent / "sources-ui.js").read_bytes(), "text/javascript")
            if p.path == "/market-data-ui.js":
                return self._send(200, (html_path.parent / "market-data-ui.js").read_bytes(), "text/javascript")
            if p.path == "/integrity-ui.js":
                return self._send(200, (html_path.parent / "integrity-ui.js").read_bytes(), "text/javascript")
            if p.path == "/engine-control-ui.js":
                return self._send(200, (html_path.parent / "engine-control-ui.js").read_bytes(), "text/javascript")
            if p.path == "/autopilot-ui.js":
                return self._send(200, (html_path.parent / "autopilot-ui.js").read_bytes(), "text/javascript")
            if p.path == "/command-centers-ui.js":
                return self._send(200, (html_path.parent / "command-centers-ui.js").read_bytes(), "text/javascript")
            if p.path == "/brain-ui.js":
                return self._send(200, (html_path.parent / "brain-ui.js").read_bytes(), "text/javascript")
            if p.path == "/evolution-ui.js":
                return self._send(200, (html_path.parent / "evolution-ui.js").read_bytes(), "text/javascript")
            if p.path == "/parallax-ui.js":
                return self._send(200, (html_path.parent / "parallax-ui.js").read_bytes(), "text/javascript")
            if p.path == "/possibility-ui.js":
                return self._send(200, (html_path.parent / "possibility-ui.js").read_bytes(), "text/javascript")
            if p.path == "/pantheon-ui.js":
                return self._send(200, (html_path.parent / "pantheon-ui.js").read_bytes(), "text/javascript")
            if p.path == "/sibyl-ui.js":
                return self._send(200, (html_path.parent / "sibyl-ui.js").read_bytes(), "text/javascript")
            if p.path == "/apex-ui.js":
                return self._send(200, (html_path.parent / "apex-ui.js").read_bytes(), "text/javascript")
            if p.path == "/omnigenesis-ui.js":
                return self._send(200, (html_path.parent / "omnigenesis-ui.js").read_bytes(), "text/javascript")
            if p.path == "/omnigenesis-ui.css":
                return self._send(200, (html_path.parent / "omnigenesis-ui.css").read_bytes(), "text/css")
            if p.path == "/ascendancy-ui.js":
                return self._send(200, (html_path.parent / "ascendancy-ui.js").read_bytes(), "text/javascript")
            if p.path == "/learning-ui.js":
                return self._send(200, (html_path.parent / "learning-ui.js").read_bytes(), "text/javascript")
            if p.path == "/chronofold-ui.js":
                return self._send(200, (html_path.parent / "chronofold-ui.js").read_bytes(), "text/javascript")
            if p.path == "/commissioning-ui.js":
                return self._send(200, (html_path.parent / "commissioning-ui.js").read_bytes(), "text/javascript")
            if p.path in ("/worlds/divine.webp", "/worlds/void.webp", "/worlds/astral.webp"):
                return self._send(200, (html_path.parent / p.path[1:]).read_bytes(), "image/webp")
            if p.path in ("/experience-ui.js", "/experience-ui.css", "/world-motion.js", "/world-cinema.js", "/world-aura.js", "/reference-choreography.js", "/reference-choreography.css", "/world-immersion.js"):
                ctype = "text/javascript" if p.path.endswith(".js") else "text/css"
                return self._send(200, (html_path.parent / p.path[1:]).read_bytes(), ctype)
            if p.path.startswith("/api/config-jobs/"):
                job_id = p.path.rsplit("/", 1)[-1]
                with config_jobs_lock:
                    row = config_jobs.get(job_id)
                    snapshot = dict(row) if row is not None else None
                if snapshot is None:
                    return self._json(404, {"detail": "unknown configuration job"})
                return self._json(200, snapshot)
            if p.path == "/healthz":
                return self._json(200, {"ok": True, "assets": list(port.order), "warm": all(r.warm for r in port.runners.values()) if port.runners else False})
            if p.path == "/_internal/access/validate":
                # The loopback phone relay needs an authorization decision before
                # forwarding. Do not count this preflight as a dashboard access or
                # record invalid credentials as failed attempts; the routed API
                # request below remains responsible for normal activity accounting.
                scheme, _, token_value = self.headers.get("Authorization", "").partition(" ")
                if scheme.lower() != "bearer" or not access_registry.is_active_token(token_value):
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, {"valid": True})
            if p.path == "/api/access":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                snapshot = access_registry.snapshot()
                snapshot["me"] = self.identity
                return self._json(200, snapshot)
            if p.path == "/status/public":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, {**port.status(nonblocking=True),
                                            "permissions": {"can_write": self._owner()}})
                except Exception as ex:
                    sys.stderr.write(f"status/public failed: {type(ex).__name__}: {ex}\n")
                    return self._json(500, {"ok": False, "detail": f"{type(ex).__name__}: {ex}", "assets": []})
            if p.path == "/api/performance":
                if not self._auth():
                    return self._json(401, {"detail": "authentication required"})
                from .workspace_performance import snapshot as performance_snapshot
                capitals = [getattr(runner.spec, "capital", None) for runner in port.runner_list()]
                capital = sum(capitals) if capitals and all(type(value) in (int, float)
                    and math.isfinite(value) and value > 0 for value in capitals) else None
                if capital is not None and not math.isfinite(capital):
                    capital = None
                return self._json(200, {**performance_snapshot(port.journal, capital=capital),
                                        "workspace_id": "main"})
            if p.path == "/api/omnigenesis":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                if p.query:
                    return self._json(400, {"detail": "OMNIGENESIS snapshot accepts no selectors"})
                try:
                    return self._json(200, ResearchLedger(port.base_dir or os.getcwd()).snapshot(limit=100))
                except Exception as ex:
                    port.journal.log("WARN", f"OMNIGENESIS snapshot unavailable: {type(ex).__name__}: {ex}")
                    return self._json(503, {"detail": "OMNIGENESIS research ledger unavailable"})
            if p.path == "/api/ascendancy/capabilities":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, capability_snapshot())
            if p.path == "/api/ascendancy/genomes":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, _ascendancy_snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY genome snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/ascendancy/candidates":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, ascendancy_foundry.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY foundry snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/ascendancy/unknowns":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, ascendancy_unknowns.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY unknown snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/ascendancy/mechanisms":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, ascendancy_mechanisms.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY mechanism snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/ascendancy/inventions":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, ascendancy_inventions.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY invention snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/ascendancy/contributions":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, ascendancy_contribution.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY contribution snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/ascendancy/evaluator":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, ascendancy_evaluator.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY evaluator snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/ascendancy/native-validation":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, ascendancy_native_validation.snapshot())
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY native validation snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/ascendancy/governor":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, ascendancy_governor.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY governor snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/ascendancy/executor":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, ascendancy_executor.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY executor snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/ascendancy/autopilot":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, ascendancy_autopilot.status())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY autopilot snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/ascendancy/work-orders":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, ascendancy_work_orders.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"ASCENDANCY work-order snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/overview/command-center":
                try:
                    market = port.status(nonblocking=True)
                except Exception:
                    market = {}
                try:
                    brain_state = brain_snapshot(
                        port.base_dir,
                        market_status=market,
                        proof_status=performance_proof.snapshot(),
                        qualification_receipts=qualification_receipts.snapshot(),
                    )
                except Exception as ex:
                    port.journal.log("WARN", f"overview brain snapshot: {type(ex).__name__}: {ex}")
                    brain_state = {}
                try:
                    fabric_state = research_fabric_snapshot()
                except Exception as ex:
                    port.journal.log("WARN", f"overview research fabric: {type(ex).__name__}: {ex}")
                    fabric_state = {
                        "errors": {"research_fabric": f"{type(ex).__name__}: {ex}"},
                        "providers": [],
                        "databento_accounts": [],
                        "execution_authorized": False,
                        "production_decision_authorized": False,
                    }
                return self._json(200, command_center_snapshot(
                    market,
                    load_repository_audit(port.base_dir),
                    brain_state,
                    fabric_state,
                ))
            if p.path == "/api/golive":
                return self._json(200, golive_report(port))
            if p.path == "/api/agent":
                return self._json(200, agent_report())
            if p.path == "/api/briefing":
                return self._json(200, briefing_report())
            if p.path == "/api/system/audit":
                return self._json(200, load_repository_audit(port.base_dir))
            if p.path == "/api/integrity":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, integrity_snapshot(port.base_dir))
            if p.path == "/api/evolution":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, evolution_remote_sync.status())
            if p.path == "/api/evidence-lab":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, evidence_lab_sync.status())
            if p.path == "/api/engine-control":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, control.status())
            if p.path == "/api/autopilot":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, autopilot.status())
            if p.path == "/api/parallax":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, parallax.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/api/dreamstate":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, dreamstate.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/api/possibility/evidence":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    include_expired = str(q.get("include_expired", ["false"])[0]).strip().lower() in {"1", "true", "yes", "on"}
                    return self._json(200, possibility.evidence_snapshot(
                        q.get("asset", [""])[0],
                        limit=int(q.get("limit", ["100"])[0]),
                        include_expired=include_expired,
                        as_of=q.get("as_of", [None])[0],
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/api/possibility":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, possibility.snapshot(q.get("asset", [""])[0]))
                except Exception as ex:
                    port.journal.log("WARN", f"possibility snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/pantheon":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, pantheon.snapshot())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/api/ascendancy/intelligence":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, learning.intelligence_snapshot(
                        as_of=q.get("as_of", [None])[0],
                        limit=int(q.get("limit", ["200"])[0]),
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except RuntimeError as ex:
                    return self._json(500, {"detail": str(ex)})
            if p.path == "/api/learning":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, learning.snapshot())
            if p.path == "/api/intuition-omega":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, main_intuition.snapshot())
            if p.path == "/api/learning/health":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, learning.health())
            if p.path == "/api/learning/experience":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, learning.experience_state())
            if p.path == "/api/learning/scorecards":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, {"scorecards": learning.scorecards(), "execution_authorized": False, "production_decision_authorized": False})
            if p.path == "/api/learning/datasets":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, {"datasets": learning.datasets(), "training_runs": learning.training_runs(), "execution_authorized": False, "production_decision_authorized": False})
            apex_read_routes = {
                "/api/apex": None,
                "/api/apex/participants": "participants",
                "/api/apex/crowdhunt": "crowdhunt",
                "/api/apex/forces": "forces",
                "/api/apex/cascades": "cascades",
                "/api/apex/causality": "causality",
                "/api/apex/worlds": "worlds",
                "/api/apex/epistemics": "epistemics",
                "/api/apex/self": "self",
                "/api/apex/conscience": "conscience",
            }
            if p.path in apex_read_routes:
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    state = apex.snapshot(
                        as_of=q.get("as_of", [None])[0],
                        asset=q.get("asset", [None])[0],
                    )
                    key = apex_read_routes[p.path]
                    return self._json(200, state if key is None else state[key])
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("WARN", f"APEX snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/sibyl":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    try:
                        market_state = port.status()
                    except Exception:
                        market_state = {}
                    try:
                        parallax_state = parallax.snapshot()
                    except Exception:
                        parallax_state = {}
                    try:
                        dreamstate_state = dreamstate.snapshot()
                    except Exception:
                        dreamstate_state = {}
                    try:
                        brain_state = brain_snapshot(
                            port.base_dir,
                            proof_status=performance_proof.snapshot(),
                            latency_status=latency_telemetry.snapshot(),
                        )
                    except Exception:
                        brain_state = {}
                    return self._json(200, sibyl.snapshot(
                        q.get("asset", [None])[0],
                        market_status=market_state,
                        parallax_state=parallax_state,
                        dreamstate_state=dreamstate_state,
                        brain_state=brain_state,
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/api/chronofold":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, chronofold.snapshot(q.get("asset", [""])[0]))
                except Exception as ex:
                    port.journal.log("WARN", f"chronofold snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/commissioning":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, commissioning.status(q.get("asset", [""])[0]))
                except Exception as ex:
                    port.journal.log("WARN", f"commissioning snapshot: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/api/performance-proof":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, performance_proof.snapshot())
            if p.path == "/api/performance-proof/pending":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    return self._json(200, performance_proof.pending_settlements(
                        as_of=q.get("as_of", [None])[0],
                        limit=int(q.get("limit", ["100"])[0]),
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/api/latency":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, latency_telemetry.snapshot())
            if p.path == "/api/source-reliability":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, source_reliability.snapshot())
            if p.path == "/api/qualification-receipts":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                return self._json(200, qualification_receipts.snapshot())
            if p.path == "/api/brain":
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    market = port.status()
                except Exception:
                    market = {}
                try:
                    research_state = research.status()
                except Exception:
                    research_state = {}
                return self._json(200, brain_snapshot(
                    port.base_dir,
                    market_status=market,
                    research_status=research_state,
                    system_audit=load_repository_audit(port.base_dir),
                    integrity=integrity_snapshot(port.base_dir),
                    remote_sync=brain_remote_sync.status(),
                    research_sync=brain_research_sync.status(),
                    evidence_lab_sync=evidence_lab_sync.status(),
                    proof_status=performance_proof.snapshot(),
                    latency_status=latency_telemetry.snapshot(),
                    source_reliability=source_reliability.snapshot(),
                    qualification_receipts=qualification_receipts.snapshot(),
                ))
            if p.path == "/api/input-meta":
                return self._json(200, meta)
            if p.path.startswith("/api/research"):
                if not self._auth():
                    return self._json(401, {"detail": "bad admin token"})
                try:
                    if p.path == "/api/research":
                        return self._json(200, research.status())
                    if p.path == "/api/research/adaptation":
                        return self._json(200, research.adaptation.status())
                    if p.path == "/api/research/source-watch":
                        return self._json(200, research.source_watch.status())
                    if p.path == "/api/research/events":
                        return self._json(200, research.events(q.get("asset", [""])[0]))
                    if p.path == "/api/research/analysis":
                        return self._json(200, research.analysis.status())
                    if p.path.startswith("/api/research/analysis/"):
                        return self._json(200, research.analysis.job(p.path.rsplit("/", 1)[1]))
                    if p.path == "/api/research/activation":
                        return self._json(200, research.activation.status())
                    if p.path == "/api/research/sources":
                        return self._json(200, research.market_sources.status())
                    if p.path == "/api/research/records":
                        return self._json(200, research.market_sources.records(kind=q.get("kind", ["asset"])[0],
                            asset=q.get("asset", [None])[0], cik=q.get("cik", [None])[0],
                            limit=int(q.get("limit", ["100"])[0])))
                    if p.path.startswith("/api/research/jobs/"):
                        return self._json(200, research.job(p.path.rsplit("/", 1)[1]))
                    if p.path.startswith("/api/research/proposals/"):
                        return self._json(200, research.ledger.get_proposal(p.path.rsplit("/", 1)[1]))
                except (ValueError, TypeError, KeyError) as ex:
                    return self._json(400, {"detail": str(ex)})
                return self._json(404, {"detail": "unknown research resource"})
            if p.path == "/api/presets":
                out = []
                pdir = os.path.join(port.base_dir, "presets")
                if os.path.isdir(pdir):
                    for f in sorted(os.listdir(pdir)):
                        if f.endswith(".json"):
                            d = _read_json(os.path.join(pdir, f))
                            out.append({"name": f[:-5], "meta": d.get("_meta", {}), "count": len([k for k in d if not k.startswith("_")])})
                return self._json(200, out)
            if p.path == "/api/assets":
                return self._json(200, {"registry": [{
                                            "symbol": s.symbol, "name": s.name, "feed": s.feed, "calendar": s.calendar,
                                            "mintick": s.mintick, "multiplier": s.multiplier, "kind": s.kind,
                                            "continuous_symbol": s.tv_symbol if s.kind == "futures" else None,
                                            "provider_symbol": s.ticker,
                                            "contract_policy": "continuous_only" if s.kind == "futures" else "not_applicable",
                                        } for s in REGISTRY.values()],
                                        "running": list(port.order), "chart_capabilities": chart_capabilities()})
            if p.path == "/api/commands":
                return self._json(200, COMMANDS)
            if p.path.startswith("/api/export/"):
                r = self._runner(p.path.rsplit("/", 1)[1].replace(".csv", ""))
                if not r:
                    return self._json(404, {"error": "unknown asset"})
                return self._send(200, r.export_csv().encode("utf-8"), "text/csv", {"Content-Disposition": f'attachment; filename="{r.symbol}_trades.csv"'})
            if p.path.startswith("/api/chart/"):
                r = self._runner(p.path.rsplit("/", 1)[1])
                if not r:
                    return self._json(404, {"error": "unknown asset"})
                return self._json(200, r.chart(self._int(q, "n", 240, 20, 5000), offset=self._int(q, "offset", 0, 0, 50000), nonblocking=True))
            if p.path.startswith("/api/trades/"):
                r = self._runner(p.path.rsplit("/", 1)[1])
                if not r:
                    return self._json(404, {"error": "unknown asset"})
                return self._json(200, r.trades(self._int(q, "limit", 100, 1, 2000)))
            if p.path.startswith("/api/market-data/"):
                rest = p.path[len("/api/market-data/"):]
                parts = [x for x in rest.split("/") if x]
                if len(parts) != 2:
                    return self._json(404, {"error": "market-data route is /api/market-data/<asset>/<capabilities|ticks|depth>"})
                r = self._runner(parts[0])
                if not r:
                    return self._json(404, {"error": "unknown asset"})
                kind = parts[1]
                feed = r.feed
                if kind == "capabilities":
                    caps = feed.capabilities() if hasattr(feed, "capabilities") else {}
                    metadata = feed.meta(r.spec.ticker) if hasattr(feed, "meta") else {}
                    return self._json(200, {"asset": r.symbol, "provider": type(feed).__name__.lower(),
                                            "capabilities": caps, "metadata": metadata})
                if kind == "ticks":
                    if not hasattr(feed, "trades"):
                        return self._json(409, {"error": f"{type(feed).__name__} does not expose trade ticks"})
                    limit = self._int(q, "limit", 1000, 1, 10000)
                    since = self._int(q, "since_ts", 0, 0, 4_294_967_295)
                    try:
                        rows = feed.trades(r.spec.ticker, since_ts=(since or None), limit=limit)
                    except ValueError as ex:
                        return self._json(400, {"error": str(ex)})
                    except Exception as ex:
                        port.journal.log("WARN", f"market-data ticks {r.symbol}: {type(ex).__name__}: {ex}")
                        return self._json(502, {"error": f"{type(ex).__name__}: {ex}"})
                    return self._json(200, {"asset": r.symbol, "provider": type(feed).__name__.lower(),
                                            "ticks": [vars(x) if hasattr(x, "__dict__") else x for x in rows]})
                if kind == "depth":
                    if not hasattr(feed, "depth_events"):
                        return self._json(409, {"error": f"{type(feed).__name__} does not expose order-book depth"})
                    schema = str(q.get("schema", ["mbp-10"])[0]).strip().lower()
                    if schema not in ("mbp-10", "mbo"):
                        return self._json(400, {"error": "schema must be mbp-10 or mbo"})
                    limit = self._int(q, "limit", 1000, 1, 10000)
                    try:
                        rows = feed.depth_events(r.spec.ticker, schema=schema, limit=limit)
                    except ValueError as ex:
                        return self._json(400, {"error": str(ex)})
                    except Exception as ex:
                        port.journal.log("WARN", f"market-data depth {r.symbol}: {type(ex).__name__}: {ex}")
                        return self._json(502, {"error": f"{type(ex).__name__}: {ex}"})
                    return self._json(200, {"asset": r.symbol, "provider": type(feed).__name__.lower(),
                                            "schema": schema, "events": rows})
                return self._json(404, {"error": "unknown market-data resource"})
            if p.path.startswith("/api/backtest/"):
                rest = p.path[len("/api/backtest/"):]
                job_id, _, tail = rest.partition("/")
                job = JOBS.get(job_id)
                if not job:
                    return self._json(404, {"error": "unknown backtest job"})
                if tail == "trades.csv":
                    if job["status"] != "done":
                        return self._json(409, {"error": "not finished"})
                    return self._send(200, job["result"]["csv"].encode("utf-8"), "text/csv",
                                      {"Content-Disposition": f'attachment; filename="backtest_{job["result"]["asset"]}_{job_id}.csv"'})
                out = {k: job[k] for k in ("id", "status", "progress", "started", "params", "error")}
                out["finished"] = job.get("finished")
                if job["status"] == "done" and q.get("full", ["1"])[0] != "0":
                    out["result"] = {k: v for k, v in job["result"].items() if k != "csv"}
                return self._json(200, out)
            if p.path.startswith("/api/inputs/"):
                r = self._runner(p.path.rsplit("/", 1)[1])
                if not r:
                    return self._json(404, {"error": "unknown asset"})
                over = _read_json(os.path.join(port.base_dir, f"inputs.{r.symbol}.json"))
                return self._json(200, {"asset": r.symbol, "effective": r.inputs.to_dict(), "base": r.inputs_base.to_dict(), "sources": r.cfg.sources,
                                        "overrides": {k: v for k, v in over.items() if not k.startswith("_")}, "preset": r.cfg.preset, "pts_scale": r.pts_scale,
                                        "session": r.spec.session,
                                        "instrument": {
                                            "kind": r.spec.kind,
                                            "continuous_symbol": r.spec.tv_symbol if r.spec.kind == "futures" else None,
                                            "provider_symbol": r.spec.ticker,
                                            "contract_policy": "continuous_only" if r.spec.kind == "futures" else "not_applicable",
                                        },
                                        "chart": {"timeframe": r.spec.chart_tf, "chart_type": r.spec.chart_type,
                                                  "fill_on": r.spec.fill_on, "security_source": r.spec.security_source},
                                        "chart_capabilities": r.chart_capability_view()})
            self._json(404, {"error": "not found"})

        def _drain_body(self) -> None:
            # Claude (Opus 5.5) 2026-09-27. Answering before the body is read and then closing makes the OS reset
            # the connection, and the client can lose the answer (WinError 10053, 3 in 500 requests). Every early
            # POST rejection discards the body unparsed; never more than MAX_BODY_BYTES, bounded by the timeout.
            try:
                n = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                return
            if 0 < n <= MAX_BODY_BYTES and not self.headers.get("Transfer-Encoding"):
                self.rfile.read(n)

        def do_POST(self) -> None:  # noqa: N802
            if not self._host_ok():
                self._drain_body()
                return self._json(403, {"detail": "bad host"})
            p = urlparse(self.path)
            q = parse_qs(p.query, keep_blank_values=True)
            if p.path == "/api/blackbox-research":
                self._drain_body()
                return self._json(405, {"detail": "read-only research observatory", "execution_authorized": False})
            if p.path == "/research/events":
                if not self._workspace_context_ok(p.path, "POST"):
                    return
                secret = os.environ.get("ICARUS_INGEST_SECRET", "")
                if not secret:
                    self._drain_body()
                    return self._json(503, {"detail": "event receiver is not configured"})
                if not self.headers.get("X-Icarus-Signature") or not self.headers.get("X-Icarus-Timestamp"):
                    self._drain_body()
                    return self._json(401, {"detail": "signed event required"})
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                    if not 0 < n <= MAX_BODY_BYTES or self.headers.get("Transfer-Encoding"):
                        return self._json(413, {"detail": "invalid event body length"})
                    event = research.ledger.ingest_signed_event(self.rfile.read(n), self.headers["X-Icarus-Timestamp"],
                                                                self.headers["X-Icarus-Signature"], secret)
                    return self._json(200, {"ok": True, "event_id": event["event_id"], "execution_authorized": False})
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path in {"/api/mffu-bridge/pair", "/api/mffu-bridge/snapshot", "/api/mffu-bridge/event"}:
                try:
                    if p.query or not ipaddress.ip_address(self.client_address[0]).is_loopback:
                        self._drain_body()
                        return self._json(403, {"detail": "MFFU bridge is loopback-only", "execution_authorized": False})
                    n = int(self.headers.get("Content-Length", "0") or 0)
                    if not 0 < n <= 65536 or self.headers.get("Transfer-Encoding"):
                        self._drain_body()
                        return self._json(413, {"detail": "invalid MFFU bridge body length", "execution_authorized": False})
                    bridge_body = json.loads(self.rfile.read(n), parse_constant=_no_json_constants)
                    if not isinstance(bridge_body, dict):
                        raise ValueError("MFFU bridge body must be an object")
                    if mffu_bridge is None:
                        return self._json(503, {"detail": "MFFU bridge unavailable", "execution_authorized": False})
                    if p.path.endswith("/pair"):
                        result = mffu_bridge.exchange(bridge_body.get("pairing_code"))
                    else:
                        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
                        if p.path.endswith("/snapshot"):
                            result = mffu_bridge.ingest(token, bridge_body)
                        else:
                            result = mffu_bridge.ingest_event(token, bridge_body)
                    return self._json(200, result)
                except ReadbackStorageError:
                    return self._json(503, {"detail": "MFFU lifecycle receipt storage unavailable", "execution_authorized": False})
                except PermissionError:
                    return self._json(401, {"detail": "invalid MFFU bridge session", "execution_authorized": False})
                except (ValueError, TypeError, OverflowError):
                    if mffu_bridge is not None and p.path in {"/api/mffu-bridge/snapshot", "/api/mffu-bridge/event"}:
                        mffu_bridge.invalidate_authenticated_observation(self.headers.get("Authorization", "").removeprefix("Bearer "))
                    return self._json(400, {"detail": "invalid MFFU bridge request", "execution_authorized": False})
            if not p.path.startswith("/admin/"):
                self._drain_body()
                return self._json(404, {"error": "not found"})
            if not self._auth():                                  # authenticate BEFORE parsing any body
                self._drain_body()                                # discard it unread, or the 401 can be lost
                return self._json(401, {"detail": "bad admin token"})
            if not self._owner():
                self._drain_body()
                return self._json(403, {"detail": "viewer access cannot change engine state"})
            if not self._workspace_context_ok(p.path, "POST"):
                return
            try:
                n = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                return self._json(400, {"detail": "bad Content-Length"})
            if n < 0 or n > (1 << 20):
                return self._json(413, {"detail": "body too large"})
            raw = self.rfile.read(n) if n else b""
            try:
                panel_action = p.path.startswith("/admin/command-centers/") and "/panels/" in p.path
                runtime_power_action = bool(re.fullmatch(r"/admin/command-centers/cc[1-4]/runtime", p.path))
                body = strict_json(raw) if panel_action or runtime_power_action or p.path.startswith(("/admin/research/", "/admin/integrity/", "/admin/parallax/", "/admin/dreamstate/", "/admin/possibility/", "/admin/autopilot/", "/admin/engine-control", "/admin/pantheon/", "/admin/sibyl/", "/admin/apex/", "/admin/learning/", "/admin/intuition-omega/", "/admin/qualification-receipts/", "/admin/ascendancy/", "/admin/execution-cost/")) else (json.loads(raw, parse_constant=_no_json_constants) if raw else {})
            except ValueError as ex:
                return self._json(400, {"detail": f"bad JSON body: {ex}"})
            if not isinstance(body, dict):
                return self._json(400, {"detail": "JSON body must be an object"})
            if runtime_power_action:
                if p.query:
                    return self._json(400, {"detail": "runtime power uses only its canonical workspace route"})
                try:
                    return self._json(202, workspace_power.request(p.path.split('/')[3], body))
                except WorkspacePowerError as ex:
                    return self._json(ex.status, {"detail": str(ex), "execution_authorized": False})
            if p.path == "/admin/mffu-bridge/pair":
                if p.query:
                    return self._json(400, {"detail": "MFFU pairing accepts no query selectors", "execution_authorized": False})
                if mffu_bridge is None:
                    return self._json(503, {"detail": "MFFU bridge unavailable", "execution_authorized": False})
                try:
                    return self._json(200, mffu_bridge.pair(body))
                except ReadbackStorageError:
                    return self._json(503, {"detail": "MFFU profile identity key state unavailable", "execution_authorized": False})
                except (ValueError, TypeError):
                    return self._json(400, {"detail": "MFFU pair configuration requires the exact program, stage, size, variant and account-owner attestation", "execution_authorized": False})
            if p.path == "/admin/account-connections" or p.path.startswith("/admin/account-connections/"):
                if account_connections is None:
                    return self._json(503, {"detail": "account connections module unavailable", "execution_authorized": False})
                try:
                    if p.path == "/admin/account-connections":
                        return self._json(200, account_connections.upsert(body))
                    parts = p.path.split("/")
                    if len(parts) == 5 and parts[4] == "connect" and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", parts[3]):
                        return self._json(200, account_connections.connect(parts[3]))
                    return self._json(404, {"detail": "unknown account connection resource"})
                except KeyError:
                    return self._json(404, {"detail": "unknown account connection"})
                except (ValueError, TypeError):
                    return self._json(400, {"detail": "invalid account connection request"})
                except (OSError, RuntimeError):
                    return self._json(503, {"detail": "account connection unavailable"})
            if p.path == "/admin/intuition-omega/import-learning":
                if p.query or body:
                    return self._json(400, {"detail": "Learning Fabric import accepts an empty request body and no selectors"})
                try:
                    result = main_intuition.start_import()
                    return self._json(202, {**result, "workspace_id": "main"})
                except ValueError as ex:
                    return self._json(503, {"detail": str(ex), "workspace_id": "main",
                                            "execution_authorized": False})
            if p.path.startswith("/admin/command-centers/"):
                if set(q) & {"workspace", "profile", "asset", "symbol"}:
                    return self._json(400, {"detail": "scope is selected by the canonical workspace route"})
                # Preserve empty segments: malformed paths must never become a
                # valid whole-workspace command through slash normalization.
                parts = p.path.split("/")[1:]
                profile_id = parts[2] if len(parts) > 2 else None
                symbol = None
                action = None
                if profile_id in workspace_ids:
                    if len(parts) == 3:
                        action = "config"
                    elif len(parts) == 4 and parts[3] in {"pause", "flatten"}:
                        action = parts[3]
                    elif (len(parts) == 6 and parts[3] == "assets"
                          and parts[5] in {"config", "pause", "flatten"}):
                        symbol, action = parts[4], parts[5]
                if action is None:
                    try:
                        if profile_id in workspace_ids:
                            if len(parts) >= 5 and parts[3] == "panels":
                                if p.query:
                                    return self._json(400, {"detail": "panel actions do not accept query selectors"})
                                return self._json(200, workspace_panels.mutate(profile_id, "/".join(parts[4:]), body,
                                    self.headers.get("X-Icarus-Config-Revision")))
                            if len(parts) == 4 and parts[3] == "unavailable":
                                if (set(body) != {"operation"} or not isinstance(body["operation"], str)
                                        or not 0 < len(body["operation"]) <= 256):
                                    return self._json(400, {"detail": "unavailable action requires one operation name"})
                                return self._json(501, {"detail": "this action has no selected-workspace adapter",
                                                       "workspace_id": profile_id, "available": False,
                                                       "reason": "WORKSPACE_ACTION_UNAVAILABLE", "paper_only": True,
                                                       "execution_authorized": False})
                            if len(parts) == 5 and parts[3:] == ["config", "async"]:
                                return self._json(202, workspace_jobs.submit_config(profile_id, "*", body))
                            if len(parts) == 7 and parts[3] == "assets" and parts[5:] == ["config", "async"]:
                                return self._json(202, workspace_jobs.submit_config(profile_id, parts[4], body))
                            if len(parts) == 5 and parts[3:] == ["rewarm", "async"]:
                                return self._json(202, workspace_jobs.submit_rewarm(profile_id, "*", body))
                            if len(parts) == 7 and parts[3] == "assets" and parts[5:] == ["rewarm", "async"]:
                                return self._json(202, workspace_jobs.submit_rewarm(profile_id, parts[4], body))
                            if len(parts) == 6 and parts[3] == "assets" and parts[5] == "backtest":
                                return self._json(202, workspace_jobs.submit_backtest(profile_id, parts[4], body))
                            if len(parts) == 6 and parts[3] == "jobs" and parts[5] == "compare":
                                if not isinstance(body, dict) or set(body) - {"csv", "tol"}:
                                    return self._json(400, {"detail": "comparison accepts csv and optional tol only"})
                                return self._json(200, workspace_jobs.compare(profile_id, parts[4],
                                                          body.get("csv"), body.get("tol", 1)))
                        return self._json(404, {"detail": "unknown command center control"})
                    except WorkspaceAPIError as ex:
                        return self._json(ex.status, ex.as_dict(profile_id))
                    except WorkspaceJobError as ex:
                        return self._json(ex.status, {"detail": ex.detail, "workspace_id": profile_id,
                                                      "paper_only": True, "execution_authorized": False})
                try:
                    return self._json(200, workspace_api.control(profile_id, symbol, action, body))
                except WorkspaceAPIError as ex:
                    return self._json(ex.status, ex.as_dict(profile_id))
                except Exception:
                    return self._json(500, {"detail": "workspace control failed", "workspace_id": profile_id,
                                            "execution_authorized": False})
            if p.path == "/admin/access/add":
                try:
                    if set(body) - {"label"}:
                        raise ValueError("access creation accepts only a label")
                    user = access_registry.add(body.get("label", ""))
                    return self._json(201, {"ok": True, "user": user, "note": "Copy this access token now; it is shown only once."})
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    return self._json(409, {"detail": f"could not add user: {type(ex).__name__}"})
            if p.path == "/admin/access/kick":
                try:
                    if set(body) - {"id"}:
                        raise ValueError("access revocation accepts only an id")
                    kicked = access_registry.kick(str(body.get("id", "")))
                    return self._json(200 if kicked else 404, {"ok": kicked, "detail": "access revoked" if kicked else "user not found"})
                except ValueError as ex:
                    return self._json(400, {"detail": str(ex)})
            async_config_routes = {
                "/admin/inputs/async": "/admin/inputs",
                "/admin/inputs/reset/async": "/admin/inputs/reset",
                "/admin/preset/async": "/admin/preset",
                "/admin/rewarm/async": "/admin/rewarm",
            }
            async_target = async_config_routes.get(p.path)
            if async_target is not None:
                job, created, conflict = _start_config_job(async_target, body)
                if conflict:
                    return self._json(409, {
                        "ok": False,
                        "job": job["id"],
                        "status": job["status"],
                        "scope": job["scope"],
                        "detail": "Another configuration request is already running for this asset; wait for it to finish, then apply your edits again.",
                    })
                note = (
                    f"configuration re-warm queued for {job.get('scope')}"
                    if created else
                    f"configuration re-warm already running for {job.get('scope')}"
                )
                return self._json(202, {
                    "ok": True,
                    "job": job["id"],
                    "status": job["status"],
                    "scope": job["scope"],
                    "note": note,
                })
            if p.path == "/admin/learning/config":
                try:
                    return self._json(200, research.configure_learning(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/learning/tick":
                try:
                    return self._json(200, learning.run_cycle())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/learning/prediction":
                try:
                    return self._json(200, learning.record_prediction(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/learning/outcome":
                try:
                    return self._json(200, learning.record_outcome(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/learning/scan":
                try:
                    return self._json(200, learning.scan_history())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/learning/backfill":
                try:
                    dataset_id = body.get("dataset_id")
                    slots = body.get("slots")
                    if slots is not None and not isinstance(slots, list):
                        raise ValueError("slots must be a list")
                    return self._json(200, learning.backfill_dataset(dataset_id, slots=slots))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/apex/evidence":
                try:
                    return self._json(200, apex.ingest_evidence(body, enforce_local_receipt=True))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/apex/outcome":
                try:
                    return self._json(200, apex.record_outcome(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/apex/model-observation":
                try:
                    return self._json(200, apex.record_model_observation(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/apex/experiment":
                try:
                    return self._json(200, apex.propose_experiment(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/engine-control":
                try:
                    return self._json(200, control.run(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log(
                        "ERROR",
                        f"Engine Control request failed: {type(ex).__name__}: {ex}",
                    )
                    return self._json(
                        500,
                        {"detail": f"{type(ex).__name__}: {ex}"},
                    )
            if p.path == "/admin/ascendancy/genome":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: _ascendancy_register_genome(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY genome register: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/genome-evaluation":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_archive.record_evaluation(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY genome evaluation: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/genome-retire":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_archive.retire(
                            body.get("genome_id"), body.get("reason")
                        )
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY genome retire: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/candidate":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_foundry.register(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY candidate register: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/candidate-stage":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_foundry.advance(
                            body.get("candidate_id"), body.get("stage"), body.get("reason")
                        )
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY candidate stage: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/candidate-reject":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_foundry.reject(
                            body.get("candidate_id"), body.get("reason")
                        )
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY candidate reject: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/candidate-retire":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_foundry.retire(
                            body.get("candidate_id"), body.get("reason")
                        )
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY candidate retire: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/unknown-event":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_unknowns.record_event(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY unknown event: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/unknown-explanation":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_unknowns.record_explanation_test(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY unknown explanation: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/unknown-link-candidate":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_unknowns.link_candidate(
                            body.get("phenomenon_signature"),
                            body.get("candidate_id"),
                            body.get("rationale"),
                        )
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY unknown candidate link: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/mechanism-experiment":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: _ascendancy_record_mechanism(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY mechanism experiment: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/contribution-observation":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: _ascendancy_record_contribution(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY contribution observation: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/evaluator-register":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: _ascendancy_register_evaluator_candidate(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY evaluator register: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/evaluator-receipt":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_evaluator.record(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY evaluator receipt: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/native-validation":
                try:
                    if body != {}:
                        raise ValueError("native validation accepts only an empty cycle request")
                    return self._json(200, _ascendancy_research_mutation(
                        ascendancy_native_validation.run_once
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY native validation: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/governor-plan":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_governor.plan(
                            _ascendancy_governor_state(),
                            body,
                        )
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY governor plan: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/governor-execute-safe":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: _ascendancy_execute_safe_plan(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY safe executor: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/autopilot-cycle":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        ascendancy_autopilot.run_cycle
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY autopilot cycle: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/work-order-claim":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_work_orders.claim(
                            body.get("order_id"),
                            worker_id=body.get("worker_id"),
                            owner_subsystem=body.get("owner_subsystem"),
                        )
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY work-order claim: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/invention-generate":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: ascendancy_inventions.generate(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY invention generate: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/ascendancy/invention-to-candidate":
                try:
                    return self._json(200, _ascendancy_research_mutation(
                        lambda: _ascendancy_invention_to_candidate(body)
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log("ERROR", f"ASCENDANCY invention handoff: {type(ex).__name__}: {ex}")
                    return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            if p.path == "/admin/learning/config":
                try:
                    return self._json(200, research.configure_learning(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/learning/tick":
                try:
                    return self._json(200, learning.run_cycle())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/learning/prediction":
                try:
                    return self._json(200, learning.record_prediction(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/learning/outcome":
                try:
                    return self._json(200, learning.record_outcome(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/learning/scan":
                try:
                    return self._json(200, learning.scan_history())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/learning/backfill":
                try:
                    dataset_id = body.get("dataset_id")
                    slots = body.get("slots")
                    if slots is not None and not isinstance(slots, list):
                        raise ValueError("slots must be a list")
                    return self._json(200, learning.backfill_dataset(dataset_id, slots=slots))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/apex/evidence":
                try:
                    return self._json(200, apex.ingest_evidence(body, enforce_local_receipt=True))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/apex/outcome":
                try:
                    return self._json(200, apex.record_outcome(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/apex/model-observation":
                try:
                    return self._json(200, apex.record_model_observation(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/apex/experiment":
                try:
                    return self._json(200, apex.propose_experiment(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/engine-control":
                try:
                    return self._json(200, control.run(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                except Exception as ex:
                    port.journal.log(
                        "ERROR",
                        f"Engine Control request failed: {type(ex).__name__}: {ex}",
                    )
                    return self._json(
                        500,
                        {"detail": f"{type(ex).__name__}: {ex}"},
                    )
            if p.path == "/admin/system/audit":
                try:
                    audit = save_repository_audit(port.base_dir, body.get("audit", body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                return self._json(200, {"ok": True, "audit": audit, "note": "system intelligence snapshot recorded"})
            if p.path == "/admin/system/event":
                try:
                    audit = append_system_event(port.base_dir, body.get("event", body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                return self._json(200, {"ok": True, "audit": audit, "note": "system intelligence event recorded"})
            if p.path == "/admin/system/loop":
                try:
                    audit = upsert_loop_status(port.base_dir, body.get("loop", body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                return self._json(200, {"ok": True, "audit": audit, "note": "loop status recorded"})
            if p.path == "/admin/integrity/event":
                try:
                    return self._json(200, record_integrity_event(port.base_dir, body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/brain/event":
                try:
                    return self._json(200, record_brain_event(port.base_dir, body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/qualification-receipts/record":
                try:
                    result = qualification_receipts.record(body)
                    sync = _qualification_sync(
                        str(body.get("candidate_id") or ""),
                        str(body.get("candidate_source_repo") or ""),
                        str(body.get("candidate_source_commit") or ""),
                    )
                    return self._json(200, {"ok": True, "receipt": result, **sync})
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/qualification-receipts/sync":
                try:
                    allowed = {"candidate_id", "candidate_source_repo", "candidate_source_commit"}
                    if set(body) != allowed:
                        raise ValueError("qualification sync requires exactly candidate_id, candidate_source_repo, candidate_source_commit")
                    result = _qualification_sync(
                        str(body["candidate_id"]),
                        str(body["candidate_source_repo"]),
                        str(body["candidate_source_commit"]),
                    )
                    if result["candidate_found"] is not True:
                        return self._json(404, {
                            "detail": "candidate revision is not present in the Adaptive Brain journal",
                            **result,
                        })
                    return self._json(200, {"ok": True, **result})
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/source-reliability/observation":
                try:
                    return self._json(200, source_reliability.record_observation(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/performance-proof/forecast":
                try:
                    return self._json(200, performance_proof.register_forecast(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/performance-proof/outcome":
                try:
                    return self._json(200, performance_proof.record_outcome(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/performance-proof/replay":
                try:
                    return self._json(200, performance_proof.record_replay(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/autopilot/config":
                try:
                    return self._json(200, autopilot.configure(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/autopilot/start":
                return self._json(200, autopilot.start())
            if p.path == "/admin/autopilot/stop":
                return self._json(200, autopilot.stop())
            if p.path == "/admin/autopilot/step":
                try:
                    return self._json(200, autopilot.cycle_once())
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/autopilot/reset":
                if body.get("confirm") is not True:
                    return self._json(400, {"detail": "pass {\"confirm\": true}"})
                return self._json(200, autopilot.reset())
            if p.path == "/admin/possibility/evidence":
                try:
                    allowed = {"asset", "values", "source", "observed_at", "ttl_seconds"}
                    if set(body) - allowed or not {"asset", "values", "source"} <= set(body):
                        raise ValueError("possibility evidence requires asset, values, source and optional observed_at/ttl_seconds")
                    if not isinstance(body.get("values"), dict):
                        raise ValueError("values must be an object")
                    return self._json(200, possibility.ingest_external(
                        body["asset"], body["values"], source=body["source"],
                        observed_at=body.get("observed_at"), ttl_seconds=body.get("ttl_seconds", 300.0),
                    ))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/parallax/decision/current":
                try:
                    payload, psi_vote = _current_parallax_payload(possibility, body)
                    if not payload.get("source_commit"):
                        provenance = local_code_provenance()
                        if not provenance.get("candidate_revision_eligible") or not provenance.get("commit"):
                            raise ValueError("exact clean ICARUS code provenance is required when source_commit is omitted")
                        payload["source_commit"] = provenance["commit"]
                    result = parallax.record_decision(payload)
                    result["capture_mode"] = "atomic_current"
                    result["captured_psi_vote"] = psi_vote
                    return self._json(200, result)
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/sibyl/evidence":
                try:
                    payload = dict(body)
                    if not payload.get("source_commit"):
                        provenance = local_code_provenance()
                        if not provenance.get("candidate_revision_eligible") or not provenance.get("commit"):
                            raise ValueError("exact clean ICARUS code provenance is required when source_commit is omitted")
                        payload["source_commit"] = provenance["commit"]
                    return self._json(200, sibyl.record_evidence(payload))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/sibyl/forecast":
                try:
                    payload = dict(body)
                    if not payload.get("source_commit"):
                        provenance = local_code_provenance()
                        if not provenance.get("candidate_revision_eligible") or not provenance.get("commit"):
                            raise ValueError("exact clean ICARUS code provenance is required when source_commit is omitted")
                        payload["source_commit"] = provenance["commit"]
                    try:
                        market_state = port.status()
                    except Exception:
                        market_state = {}
                    return self._json(200, sibyl.record_forecast(payload, market_status=market_state))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/sibyl/outcome":
                try:
                    return self._json(200, sibyl.record_outcome(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/sibyl/scenario":
                try:
                    try:
                        market_state = port.status()
                    except Exception:
                        market_state = {}
                    return self._json(200, sibyl.scenario(body, market_status=market_state))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/pantheon/veritas":
                try:
                    return self._json(200, pantheon.record_veritas_reconciliation(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/pantheon/claim":
                try:
                    return self._json(200, pantheon.record_agent_claim(body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/pantheon/observe":
                try:
                    payload = dict(body)
                    if not payload.get("source_commit"):
                        provenance = local_code_provenance()
                        if not provenance.get("candidate_revision_eligible") or not provenance.get("commit"):
                            raise ValueError("exact clean ICARUS code provenance is required when source_commit is omitted")
                        payload["source_commit"] = provenance["commit"]
                    existing_outputs = payload.get("subsystem_outputs", {})
                    if existing_outputs is None:
                        existing_outputs = {}
                    if not isinstance(existing_outputs, dict):
                        raise ValueError("subsystem_outputs must be an object")
                    signals = payload.get("signals", {})
                    if not isinstance(signals, dict):
                        raise ValueError("signals must be an object")
                    signals = dict(signals)
                    claimed_lineage = signals.pop("engine_evidence_lineage", None)
                    apex_lineage = {
                        "schema_version": "icarus-apex-engine-lineage-v1",
                        "status": "UNAVAILABLE",
                        "reason": "engine_evidence_ids not supplied",
                        "engine_evidence_lineage": {},
                        "engine_support": {},
                        "claimed_lineage_present": claimed_lineage is not None,
                        "lineage_owner": "APEX_EVIDENCE_ANCESTRY",
                        "execution_authorized": False,
                        "production_decision_authorized": False,
                    }
                    if "engine_evidence_ids" in signals:
                        apex_lineage = apex.resolve_engine_evidence_lineage(
                            signals["engine_evidence_ids"],
                            as_of=payload.get("observed_at"),
                        )
                        apex_lineage["claimed_lineage_present"] = claimed_lineage is not None
                        # Only APEX-verified roots may drive ECHO on the network path.
                        # Caller-provided lineage labels are audit-only and never
                        # become evidence-independence input.
                        signals["engine_evidence_lineage"] = apex_lineage["engine_evidence_lineage"]
                    payload["signals"] = signals
                    psi_state = None
                    try:
                        psi_state = possibility.snapshot(payload.get("asset", ""))
                    except Exception as ex:
                        port.journal.log("WARN", f"PANTHEON Psi adapter: {type(ex).__name__}: {ex}")
                    payload["subsystem_outputs"] = subsystem_context(
                        parallax.snapshot(limit=12),
                        dreamstate.snapshot(limit=20),
                        psi_snapshot=psi_state,
                        existing=existing_outputs,
                    )
                    # Reserved, server-owned provenance slot. Always overwrite caller data.
                    payload["subsystem_outputs"]["apex_lineage"] = apex_lineage
                    result = pantheon.record_observation(payload)
                    result["apex_lineage_bridge"] = apex_lineage
                    bridge = {"attempted": 0, "accepted": [], "errors": []}
                    try:
                        analysis = result.get("analysis") if isinstance(result, dict) else {}
                        exports = analysis.get("exports") if isinstance(analysis, dict) else {}
                        candidates = exports.get("sibyl_evidence") if isinstance(exports, dict) else []
                        if not isinstance(candidates, list):
                            raise ValueError("PANTHEON sibyl_evidence export must be a list")
                        for candidate in candidates:
                            bridge["attempted"] += 1
                            try:
                                saved = sibyl.record_pantheon_export(candidate)
                                bridge["accepted"].append(saved["evidence_id"])
                            except Exception as ex:
                                detail = f"{type(ex).__name__}: {ex}"[:800]
                                bridge["errors"].append(detail)
                                port.journal.log("WARN", f"PANTHEON→SIBYL bridge: {detail}")
                    except Exception as ex:
                        detail = f"{type(ex).__name__}: {ex}"[:800]
                        bridge["errors"].append(detail)
                        port.journal.log("WARN", f"PANTHEON→SIBYL bridge: {detail}")
                    result["sibyl_bridge"] = bridge
                    return self._json(200, result)
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/parallax/decision":
                try:
                    payload = dict(body)
                    # Do not inject a fresh Psi snapshot into a decision after the
                    # caller's observed_at. Any Psi vote must be captured causally
                    # at that decision instant and supplied explicitly.
                    if not payload.get("source_commit"):
                        provenance = local_code_provenance()
                        if not provenance.get("candidate_revision_eligible") or not provenance.get("commit"):
                            raise ValueError("exact clean ICARUS code provenance is required when source_commit is omitted")
                        payload["source_commit"] = provenance["commit"]
                    return self._json(200, parallax.record_decision(payload))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/parallax/outcome":
                try:
                    result = parallax.record_outcome(body)
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
                try:
                    result["dreamstate_refresh"] = dreamstate.refresh().get("refresh", {})
                except Exception as ex:
                    port.journal.log("WARN", f"DREAMSTATE rescreen after PARALLAX outcome: {type(ex).__name__}: {ex}")
                    result["dreamstate_refresh"] = {
                        "status": "degraded",
                        "error": f"{type(ex).__name__}: {ex}",
                        "outcome_committed": True,
                    }
                return self._json(200, result)
            if p.path == "/admin/dreamstate/refresh":
                try:
                    return self._json(200, dreamstate.refresh(body.get("min_samples", 5)))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/dreamstate/evaluate":
                try:
                    return self._json(200, dreamstate.evaluate(body.get("candidate_id"), body))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            if p.path == "/admin/dreamstate/retire":
                try:
                    return self._json(200, dreamstate.retire(body.get("candidate_id"), body.get("reason")))
                except (ValueError, TypeError) as ex:
                    return self._json(400, {"detail": str(ex)})
            asset = str(body.get("asset") or body.get("symbol") or "").strip().upper()
            # Add is the one admin route whose subject is intentionally not already
            # running. Do not reject it through the generic runner lookup.
            adding_asset = p.path == "/admin/assets/add"
            targets = [] if adding_asset else (
                [self._runner(asset)] if asset and asset != "*" else list(port.runner_list())
            )
            if not adding_asset and asset and asset != "*" and targets == [None]:
                return self._json(404, {"detail": f"unknown asset {asset}"})
            try:
                if p.path == "/admin/execution-cost/estimate":
                    from .execution_costs import (
                        FeeSchedule,
                        estimate_book_sweep,
                        reconcile_fills,
                        summarize_book_sweep_window,
                    )
                    if not asset or asset == "*":
                        raise ValueError("one running asset is required")
                    runner = self._runner(asset)
                    if not runner:
                        return self._json(404, {"detail": f"unknown asset {asset}"})
                    required = {"asset", "side", "quantity", "fee_schedule"}
                    extra = set(body) - required - {"fills"}
                    missing = required - set(body)
                    if missing or extra:
                        raise ValueError(f"request requires {sorted(required)}; missing={sorted(missing)}; unknown={sorted(extra)}")
                    if not hasattr(runner.feed, "depth_events"):
                        return self._json(409, {"detail": f"{type(runner.feed).__name__} does not expose Databento MBP-10 depth"})
                    if not isinstance(body["fee_schedule"], dict):
                        raise ValueError("fee_schedule must be an object")
                    if "fills" in body and not isinstance(body["fills"], list):
                        raise ValueError("fills must be an array of timestamped fill records")
                    schedule = FeeSchedule.from_mapping(body["fee_schedule"])
                    try:
                        events = runner.feed.depth_events(runner.spec.ticker, schema="mbp-10", limit=1000)
                    except Exception as ex:
                        # Provider exceptions can include request URLs or credentials.
                        # Keep the operator response and journal free of raw exception text.
                        port.journal.log("WARN", f"execution-cost depth unavailable for {runner.symbol}: {type(ex).__name__}")
                        return self._json(502, {"detail": "Databento depth is temporarily unavailable"})
                    result = estimate_book_sweep(events, side=body["side"], quantity=body["quantity"],
                                                 tick_size=runner.spec.mintick,
                                                 point_value=runner.spec.multiplier, fee_schedule=schedule)
                    result["recent_snapshot_distribution"] = summarize_book_sweep_window(
                        events, side=body["side"], quantity=body["quantity"],
                        tick_size=runner.spec.mintick, point_value=runner.spec.multiplier,
                        fee_schedule=schedule)
                    if "fills" in body:
                        result["fill_reconciliation"] = reconcile_fills(
                            events, body["fills"], tick_size=runner.spec.mintick,
                            point_value=runner.spec.multiplier, fee_schedule=schedule)
                    result["asset"] = runner.symbol
                    result["provider"] = type(runner.feed).__name__.lower()
                    return self._json(200, result)
                if p.path == "/admin/research/studies":
                    return self._json(200, research.start(body))
                if p.path == "/admin/research/champion-study":
                    if type(body) is not dict or set(body) != {"asset", "champion_id"}:
                        raise ValueError("champion study requires asset and champion_id only")
                    asset_name = str(body["asset"]).upper()
                    autopilot_state = autopilot.status()
                    scoped = (autopilot_state.get("regime_champions") or {}).values()
                    champion = next((item for item in scoped
                                     if item.get("asset") == asset_name and item.get("id") == body["champion_id"]), None)
                    if champion is None:
                        fallback = (autopilot_state.get("champions") or {}).get(asset_name)
                        champion = fallback if (fallback or {}).get("id") == body["champion_id"] else None
                    return self._json(200, research.start_champion_study(
                        {"asset": asset_name, "champion_id": body["champion_id"]}, champion))
                if p.path == "/admin/research/adaptation":
                    return self._json(200, research.configure_adaptation(body))
                if p.path == "/admin/research/source-watch":
                    return self._json(200, research.configure_source_watch(body))
                if p.path == "/admin/research/cancel":
                    return self._json(200, research.cancel(body.get("job")))
                if p.path == "/admin/research/proposals":
                    return self._json(200, research.propose_study(body))
                if p.path == "/admin/research/export":
                    candidate = research.export(body.get("proposal_id"))
                    return self._json(200, candidate)
                if p.path == "/admin/research/analysis":
                    return self._json(200, research.analysis.start(body))
                if p.path == "/admin/research/analysis/cancel":
                    if set(body) != {"id"}:
                        raise ValueError("analysis cancellation requires id only")
                    return self._json(200, research.analysis.journal.cancel(body["id"]))
                if p.path == "/admin/research/activate":
                    return self._json(200, research.activate(body))
                if p.path == "/admin/research/rollback":
                    return self._json(200, research.rollback(body))
                if p.path == "/admin/research/recover":
                    return self._json(200, research.recover(body))
                if p.path == "/admin/research/collect":
                    if not {"source"} <= set(body) or set(body) - {"source", "options"}:
                        raise ValueError("collection requires source and optional options")
                    return self._json(200, research.market_sources.collect(body["source"], body.get("options")))
                if p.path == "/admin/pause":
                    reason = _reason(body)
                    if not asset or asset == "*":
                        port.paused = True
                        port.journal.log("WARN", f"PAUSE ALL requested: {reason}")
                        results = _run_all_assets("pause_all", lambda r: r.set_paused(True))
                        return self._json(200, {
                            "ok": True, "note": "paused all - no new entries",
                            "paused": sorted(results), "global_pause_intent": True,
                        })
                    for r in targets:
                        r.set_paused(True)
                    port.journal.log("WARN", f"PAUSED {asset}: {reason}")
                    return self._json(200, {"ok": True, "note": f"paused {asset} - no new entries"})
                if p.path == "/admin/resume":
                    if not asset or asset == "*":
                        port.paused = False
                        port.journal.log("INFO", "RESUME ALL requested")
                        results = _run_all_assets("resume_all", lambda r: r.set_paused(False))
                        return self._json(200, {
                            "ok": True, "note": "resumed all",
                            "resumed": sorted(results), "global_pause_intent": False,
                        })
                    for r in targets:
                        r.set_paused(False)
                    port.journal.log("INFO", f"RESUMED {asset}")
                    return self._json(200, {"ok": True, "note": f"resumed {asset}"})
                if p.path == "/admin/flatten":
                    if not body.get("confirm"):
                        return self._json(400, {"detail": "pass {\"confirm\": true}"})
                    reason = _reason(body, "dashboard")
                    if not asset or asset == "*":
                        closed = _run_all_assets("flatten_all", lambda r: r.flatten(reason))
                    else:
                        closed = {r.symbol: r.flatten(reason) for r in targets}
                    return self._json(200, {"ok": True, "closed": closed, "note": f"flattened {sum(closed.values())} position(s)"})
                if p.path == "/admin/market-data/mbo-snapshot":
                    if len(targets) != 1 or targets[0] is None:
                        raise ValueError("MBO snapshot requires exactly one running asset")
                    r = targets[0]
                    if not hasattr(r.feed, "mbo_snapshot"):
                        return self._json(409, {"error": f"{type(r.feed).__name__} does not expose MBO snapshots"})
                    timeout = max(0.1, min(30.0, float(body.get("timeout", 5.0))))
                    try:
                        rows = r.feed.mbo_snapshot(r.spec.ticker, timeout=timeout)
                    except TimeoutError as ex:
                        port.journal.log("WARN", f"market-data MBO snapshot {r.symbol}: {ex}")
                        return self._json(504, {"error": str(ex)})
                    except ValueError as ex:
                        return self._json(400, {"error": str(ex)})
                    except Exception as ex:
                        port.journal.log("WARN", f"market-data MBO snapshot {r.symbol}: {type(ex).__name__}: {ex}")
                        return self._json(502, {"error": f"{type(ex).__name__}: {ex}"})
                    return self._json(200, {"asset": r.symbol, "provider": type(r.feed).__name__.lower(),
                                            "schema": "mbo", "snapshot": rows})
                if p.path in ("/admin/inputs", "/admin/inputs/reset", "/admin/preset", "/admin/rewarm"):
                    from .runtime import resolve_inputs as _resolve
                    vals = body.get("values", {}) if p.path == "/admin/inputs" else None
                    if vals is not None and not isinstance(vals, dict):
                        raise ValueError("values must be an object")
                    chart = validate_chart_config(body.get("chart")) if p.path == "/admin/inputs" else {}
                    kwargs = {}
                    if p.path == "/admin/preset":
                        name = body.get("preset") or None
                        if name and not os.path.exists(preset_path(port.base_dir, str(name))):
                            return self._json(404, {"detail": f"preset {name} not found"})
                        kwargs["preset"] = name
                    reset = p.path == "/admin/inputs/reset"
                    with ExitStack() as locks:
                        # Hold every target from preflight through replay: no fill
                        # may race between acceptance and a later worker thread.
                        for r in sorted(targets, key=lambda r: r.symbol):
                            locks.enter_context(r.lock)
                            r.ensure_configurable()
                            r.publish_read_views()
                        port._public_equity_epoch = port.equity_epoch
                        # Preflight the entire batch before the first asset is persisted/replayed.
                        for r in targets:
                            sp = replace(r.cfg.base_spec or r.spec)
                            sp.preset = r.spec.preset
                            name = port.preset_for(r)
                            if "preset" in kwargs:
                                sp.preset = kwargs["preset"]
                                name = kwargs["preset"] or port.preset
                            inp, meta, _ = _resolve(sp, port.base_dir, port.profile, name, vals,
                                                   skip_asset_overrides=reset)
                            sp = apply_spec_meta(sp, meta)
                            sp = apply_chart_config(sp, chart)
                            r.ensure_cached_timeframes(inp)
                            r.ensure_cached_chart_timeframe(sp.chart_tf)
                        equity_epoch_before = port.equity_epoch
                        snapshots = {}
                        for r in targets:
                            override_path = os.path.join(port.base_dir, f"inputs.{r.symbol}.json")
                            snapshots[r.symbol] = {
                                "runtime": r.configuration_snapshot(),
                                "override_path": override_path,
                                "override_bytes": (Path(override_path).read_bytes() if os.path.exists(override_path) else None),
                            }
                        applied = []
                        try:
                            for r in targets:
                                port.rewarm_asset(r.symbol, vals, bool(body.get("persist", True)) if vals is not None else False,
                                                  reset=reset, chart=chart, _publish_views=False, **kwargs)
                                applied.append(r)
                        except Exception as apply_ex:
                            port.equity_epoch = equity_epoch_before
                            rollback_errors = []
                            for r in reversed(applied):
                                snap = snapshots[r.symbol]
                                try:
                                    pth = snap["override_path"]
                                    raw_before = snap["override_bytes"]
                                    if raw_before is None:
                                        if os.path.exists(pth):
                                            os.remove(pth)
                                    else:
                                        tmp = pth + ".batch-rollback.tmp"
                                        Path(tmp).write_bytes(raw_before)
                                        os.replace(tmp, pth)
                                    r.restore_configuration_snapshot(snap["runtime"])
                                except Exception as rollback_ex:
                                    rollback_errors.append(f"{r.symbol}: {type(rollback_ex).__name__}: {rollback_ex}")
                            if rollback_errors:
                                raise RuntimeError(
                                    f"batch configuration failed ({type(apply_ex).__name__}: {apply_ex}); "
                                    f"rollback incomplete: {'; '.join(rollback_errors)}"
                                ) from apply_ex
                            raise
                        # One successful batch = one paper-engine epoch. All runners were rebuilt.
                        cutover = time.time()
                        for r in targets:
                            r.live_from_ts = int(cutover)
                            r.live_closed_start = len(r.em.closed)
                        port.equity_epoch = cutover
                        # Publish only the fully committed batch. Cached readers
                        # retain the old captured values while any later target
                        # is replaying or might still roll the batch back.
                        for r in targets:
                            r.publish_read_views()
                    done = [r.symbol for r in targets]
                    return self._json(200, {"ok": True, "note": f"configuration applied and re-warmed {done}", "assets": done,
                                            "chart": chart or None})
                if p.path == "/admin/assets/add":
                    tok = str(body.get("symbol", "")).strip()
                    if not tok:
                        return self._json(400, {"detail": "symbol required"})
                    running = port.runner_list()
                    default_tf = str(body.get("tf") or (running[0].spec.chart_tf if running else "20"))
                    spec = parse_spec(tok, default_tf)
                    if body.get("tf") not in (None, "") and "@" not in tok:
                        spec = pin_config(spec, "timeframe")
                    spec = apply_chart_config(spec, {k: body[k] for k in ("chart_type", "fill_on", "security_source") if body.get(k) not in (None, "")}, pin=True)
                    if body.get("preset"):
                        name = str(body["preset"])
                        if not os.path.exists(preset_path(port.base_dir, name)):
                            return self._json(404, {"detail": f"preset {name} not found"})
                        spec.preset = name
                    r = port.add_asset(spec)
                    return self._json(200, {"ok": True, "note": f"{r.symbol} added ({spec.name}, {spec.chart_tf}m); warming up", "asset": r.symbol})
                if p.path == "/admin/assets/remove":
                    ok = port.remove_asset(str(body.get("symbol", "")))
                    return self._json(200 if ok else 404, {"ok": ok, "note": f"{body.get('symbol')} {'removed' if ok else 'not found'}"})
                if p.path == "/admin/backtest":
                    from .backtest import validate_backtest_params
                    r = self._runner(asset)
                    if not r:
                        return self._json(404, {"detail": f"unknown asset {asset}"})
                    if not r.warm:
                        return self._json(409, {"detail": f"{r.symbol} is still warming up"})
                    fields = ("preset", "fill_on", "chart_type", "timeframe", "security_source", "session",
                              "slippage_ticks", "commission", "capital", "leverage", "window_start", "window_end", "inputs")
                    params = validate_backtest_params({k: body[k] for k in fields if k in body})
                    params["asset"] = r.symbol
                    if "preset" in params and not os.path.exists(preset_path(port.base_dir, params["preset"])):
                        return self._json(404, {"detail": f"preset {params['preset']} not found"})
                    job_id = start_job(port, params)
                    return self._json(200, {"ok": True, "job": job_id, "note": f"backtest {r.symbol} started"})
                if p.path == "/admin/backtest/compare":
                    job = JOBS.get(str(body.get("job", "")))
                    if not job or job["status"] != "done":
                        return self._json(404, {"detail": "unknown or unfinished backtest job"})
                    text = str(body.get("csv", ""))
                    if not text.strip():
                        return self._json(400, {"detail": "csv text required"})
                    tv = read_tv_trades_text(text)
                    eng = engine_trades_from_rows(job["result"]["trades"])
                    rep_ = compare_lists(eng, tv, int(job["result"]["config"]["tf"]) * 60, int(body.get("tol", 1) or 1))
                    return self._json(200, {"ok": True, "report": rep_})
            except FlattenUnavailableError as ex:
                return self._json(409, {
                    "error": "flatten_unavailable",
                    "detail": str(ex),
                    "positions_remain_open": True,
                })
            except (ValueError, TypeError) as ex:
                return self._json(400, {"detail": str(ex)})
            except Exception as ex:
                port.journal.log("ERROR", f"admin {p.path}: {type(ex).__name__}: {ex}")
                return self._json(500, {"detail": f"{type(ex).__name__}: {ex}"})
            self._json(404, {"error": "not found"})

    class ResearchHTTPServer(ThreadingHTTPServer):
        def _close_background_services(self):
            closers = (
                *((mffu_bridge.close,) if mffu_bridge is not None else ()),
                access_registry.close,
                workspace_power.close,
                workspace_panels.close,
                subsystem_connections.close,
                main_intuition.close,
                lambda: autopilot.close(),
                lambda: ascendancy_autopilot.close(),
                lambda: ascendancy_native_validation.close(),
                lambda: evidence_lab_sync.close(),
                lambda: evolution_remote_sync.close(),
                lambda: brain_research_sync.close(),
                lambda: brain_remote_sync.close(),
                lambda: loop_intelligence_sync.close(),
                lambda: commissioning.close(),
                lambda: research.close(),
                lambda: apex.close(),
            )
            errors = []
            for close in closers:
                try:
                    close()
                except Exception as exc:
                    errors.append(exc)
            if errors:
                raise RuntimeError(
                    f"{len(errors)} background service(s) failed to close"
                ) from errors[0]

        def serve_forever(self, poll_interval=.5):
            background = bool(getattr(self, "background_workers_enabled", True))
            if background:
                access_registry.start()
                subsystem_connections.start()
                workspace_panels.start()
                workspace_power.start()
                research.start_background()
                autopilot.start_background()
                loop_intelligence_sync.start()
                brain_remote_sync.start()
                brain_research_sync.start()
                evolution_remote_sync.start()
                evidence_lab_sync.start()
                ascendancy_autopilot.start()
                ascendancy_native_validation.start()
                commissioning.start_background()
            try:
                return super().serve_forever(poll_interval)
            finally:
                if background:
                    self._close_background_services()

        def server_close(self):
            try:
                self._close_background_services()
            finally:
                super().server_close()

    srv = ResearchHTTPServer(("127.0.0.1", http_port), H)
    if mffu_bridge is not None:
        mffu_bridge._profile_binding_endpoint = f"http://127.0.0.1:{srv.server_port}"
    srv.shared_dashboard = shared_dashboard
    srv.access_registry = access_registry
    srv.command_centers = command_centers
    srv.workspace_jobs = workspace_jobs
    srv.workspace_power = workspace_power
    srv.account_connections = account_connections
    srv.mffu_bridge = mffu_bridge
    srv.research = research
    srv.loop_intelligence_sync = loop_intelligence_sync
    srv.brain_remote_sync = brain_remote_sync
    srv.brain_research_sync = brain_research_sync
    srv.evolution_remote_sync = evolution_remote_sync
    srv.evidence_lab_sync = evidence_lab_sync
    srv.possibility = possibility
    srv.workspace_panels = workspace_panels
    srv.performance_proof = performance_proof
    srv.latency_telemetry = latency_telemetry
    srv.source_reliability = source_reliability
    srv.subsystem_connections = subsystem_connections
    srv.qualification_receipts = qualification_receipts
    srv.autopilot = autopilot
    srv.pantheon = pantheon
    srv.sibyl = sibyl
    srv.apex = apex
    srv.ascendancy_archive = ascendancy_archive
    srv.ascendancy_foundry = ascendancy_foundry
    srv.ascendancy_unknowns = ascendancy_unknowns
    srv.ascendancy_mechanisms = ascendancy_mechanisms
    srv.ascendancy_inventions = ascendancy_inventions
    srv.ascendancy_contribution = ascendancy_contribution
    srv.ascendancy_evaluator = ascendancy_evaluator
    srv.ascendancy_native_validation = ascendancy_native_validation
    srv.ascendancy_governor = ascendancy_governor
    srv.ascendancy_executor = ascendancy_executor
    srv.ascendancy_autopilot = ascendancy_autopilot
    srv.ascendancy_work_orders = ascendancy_work_orders
    srv.learning = learning
    srv.chronofold = chronofold
    srv.commissioning = commissioning
    # In in-process/test servers, wait for active handlers before server_close
    # returns. Handlers can still own SQLite handles under Windows, where a
    # temporary data directory cannot be removed until those threads finish.
    srv.daemon_threads = bool(start)
    srv.background_workers_enabled = bool(start)
    if not start:
        return srv
    srv.serve_forever()
