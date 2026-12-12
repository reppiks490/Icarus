"""``icarus verify`` - verify this checkout in chunks and leave a receipt.

Why this exists
---------------
The engine suite runs as one job with no deadline (``.github/workflows/test.yml``).
A single hanging test therefore hides every later result, and the job that finally
fails cannot say which part of the tree broke.  This runner cuts verification into
named chunks, gives every chunk its own deadline, and writes one receipt that records
exactly what ran, on which commit, for how long, and with which verdict.

Design rules
------------
- Standard library only, no network, and no imports of the code under test: the
  runner has to work in a bare checkout and must not be able to mask a failure it
  is supposed to report.
- One verdict owner per receipt.  Every chunk receipt carries its own digest; the
  assembled receipt re-verifies those digests and refuses missing or unknown chunks,
  so a partial CI run can never assemble into "verified".
- Test routing is declared, not discovered.  Every ``tests_engine/test_*.py`` and
  ``tests/test_*.py`` file in the plan belongs to one chunk (the first matching pattern
  wins), a pattern that matches nothing fails the plan, and the catch-all chunk
  fails when it outgrows its budget so routing decisions stay enforced.

Commands
--------
    python -m icarus_engine.verify                  # every chunk, sequentially
    python -m icarus_engine.verify --chunk apex     # one chunk, one receipt
    python -m icarus_engine.verify --list-chunks    # the plan, as JSON
    python -m icarus_engine.verify --coverage-audit # routing must be exact
    python -m icarus_engine.verify --verify-docs    # SHAs cited by handoffs exist
    python -m icarus_engine.verify --assemble receipts --out verify-receipt.json
    python -m icarus_engine.verify --main-tip --branch-sha S --runs-json runs.json

Exit codes: 0 verified, 1 verification failed, 2 the plan or configuration is wrong.
"""
from __future__ import annotations

import argparse
from datetime import date
import fnmatch
import hashlib
import json
import logging
import os
import platform
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence
import xml.etree.ElementTree as ET

SCHEMA = "icarus-verify/1"
DEFAULT_RECEIPT_DIR = ".verify"
DEFAULT_OUT_NAME = "verify-receipt.json"
TAIL_LINES = 60
PYTHON = "{python}"
TMP = "{tmp}"

# pytest writes what it actually ran here; the receipt is built from that file,
# not from the exit code alone (a file that collects nothing still exits 0).
JUNIT_NAME = "junit.xml"

LOGGER = logging.getLogger(__name__)

# The last chunk keeps every test file no other chunk claims, so nothing can stop
# being verified. The coverage audit fails when the bucket exceeds this budget.
CATCH_ALL_BUDGET = 71
CATCH_ALL = "core"

PENDING_STATES = frozenset({"queued", "in_progress", "requested", "waiting", "pending"})

# A tip whose diff is entirely data or documentation does not need the code suite run
# against it, and this repository receives such bot commits every few minutes.  The
# exemption is path-based and fails closed in both directions: a file outside the data
# prefixes needs verification even if it looks like data, a code file inside them needs
# verification even if it looks like documentation, and a truncated file list needs
# verification because the API stopped telling us what changed.
DATA_TIP_PREFIXES = (
    "data/",
    "research/",
    "corpus/",
    "docs/",
    "artifacts/",
    "automation_intelligence/",
)
CODE_SUFFIXES = (
    ".py",
    ".pyi",
    ".js",
    ".mjs",
    ".cjs",
    ".jsx",
    ".ts",
    ".tsx",
    ".yml",
    ".yaml",
    ".toml",
    ".cfg",
    ".ini",
    ".sh",
    ".ps1",
    ".html",
    ".css",
)
COMMIT_FILE_LIMIT = 300


@dataclass(frozen=True)
class Command:
    """One argv to run inside a chunk."""

    label: str
    argv: tuple[str, ...]


@dataclass(frozen=True)
class Chunk:
    """One independently timed and independently receipted unit of verification."""

    name: str
    description: str
    timeout_s: int
    patterns: tuple[str, ...] = ()
    commands: tuple[Command, ...] = ()
    needs_install: bool = False
    fetch_depth: int = 1
    optional: bool = False
    # An optional chunk may skip, but not forever: after this ISO date a missing
    # prerequisite is a failure, so a gate that quietly disappeared cannot stay green.
    optional_until: str | None = None
    kind: str = "commands"
    runner: str = "ubuntu-latest"

    def optional_today(self, today: date | None = None) -> bool:
        if not self.optional:
            return False
        if self.optional_until is None:
            return True
        # Strictly before the deadline: the deadline date is already red, so a
        # published "expires on 2026-12-31" means exactly that.
        return (today or date.today()) < date.fromisoformat(self.optional_until)

    def test_commands(self, files: Sequence[str]) -> tuple[Command, ...]:
        if self.kind != "pytest":
            return self.commands
        if not files:
            # A bare ``pytest`` would run the entire suite under this chunk's budget and
            # book the result as this chunk's verdict.  Nothing routed means nothing ran.
            return ()
        return (
            Command(
                "pytest",
                (PYTHON, "-m", "pytest", f"--junitxml={TMP}/{JUNIT_NAME}", *files),
            ),
        )


CHUNKS: tuple[Chunk, ...] = (
    Chunk(
        name="integrity",
        description="source integrity gate (13 error rules, ratcheted warnings)",
        timeout_s=600,
        optional=True,
        optional_until="2026-12-31",
        commands=(
            Command(
                "source-integrity",
                (PYTHON, "-m", "icarus_engine.source_integrity", "--check"),
            ),
        ),
    ),
    Chunk(
        name="handoffs",
        description="commit SHAs cited by agent handoffs exist in this repository",
        timeout_s=300,
        fetch_depth=0,
        optional=True,
        # Same rule as integrity: an environment that cannot answer the question is a
        # skip only until this date.  After it, run `git fetch --unshallow` or fail.
        optional_until="2026-12-31",
        commands=(Command("verify-docs", (PYTHON, "-m", "icarus_engine.verify", "--verify-docs")),),
    ),
    Chunk(
        name="contracts",
        description="plant setup, control surfaces, doctor and mobile gateway entry points",
        timeout_s=900,
        needs_install=True,
        commands=(
            Command("plant-setup", (PYTHON, "-m", "icarus_plant", "--root", TMP, "setup")),
            Command("control-help", ("icarus-control", "--help")),
            Command("mobile-gateway-help", ("icarus-mobile-gateway", "--help")),
            Command("doctor-json", (PYTHON, "-m", "icarus_engine.cli", "doctor", "--json")),
        ),
    ),
    Chunk(
        name="apex",
        description="APEX perception and theory kernel",
        timeout_s=1800,
        needs_install=True,
        kind="pytest",
        patterns=("tests_engine/test_apex_*.py",),
    ),
    Chunk(
        name="ascendancy",
        description="ASCENDANCY foundry, genome, evaluator and governor",
        timeout_s=1800,
        needs_install=True,
        kind="pytest",
        patterns=("tests_engine/test_ascendancy_*.py", "tests_engine/test_aura_*.py"),
    ),
    Chunk(
        name="omnivision",
        description="OMNIVISION admissibility and stage contracts",
        timeout_s=1200,
        needs_install=True,
        kind="pytest",
        patterns=("tests_engine/test_omnivision_*.py",),
    ),
    Chunk(
        name="intelligence",
        description="intelligence fabric, delivery, gateway and command plane",
        timeout_s=1800,
        needs_install=True,
        kind="pytest",
        patterns=("tests_engine/test_intelligence_*.py",),
    ),
    # Route before the workspace, runtime and core wildcards.
    Chunk(
        name="browser",
        description="Chromium connection, runtime, workspace and performance contracts",
        timeout_s=1800,
        needs_install=True,
        kind="pytest",
        patterns=(
            "tests_engine/test_connections_layout_browser.py",
            "tests_engine/test_runtime_layout_browser.py",
            "tests_engine/test_subsystem_connections_browser.py",
            "tests_engine/test_workspace_dashboard_browser.py",
            "tests_engine/test_workspace_performance_browser.py",
            "tests_engine/test_workspace_power_browser.py",
        ),
    ),
    Chunk(
        name="workspace",
        description="workspace API, panels, jobs, charts and paper workspaces",
        timeout_s=2400,
        needs_install=True,
        kind="pytest",
        patterns=(
            "tests_engine/test_workspace_*.py",
            "tests_engine/test_paper_workspace*.py",
        ),
    ),
    Chunk(
        name="discovery",
        description="discovery registry contracts, importers and receipts",
        timeout_s=900,
        needs_install=True,
        kind="pytest",
        patterns=("tests_engine/test_discovery_registry_*.py",),
    ),
    Chunk(
        name="futures",
        description="futures catalog, contract families, execution and fees",
        timeout_s=1200,
        needs_install=True,
        kind="pytest",
        patterns=("tests_engine/test_futures*.py",),
    ),
    Chunk(
        name="world",
        description="world state, assets and cinema",
        timeout_s=900,
        needs_install=True,
        kind="pytest",
        patterns=("tests_engine/test_world_*.py",),
    ),
    Chunk(
        name="research",
        description="research gate, attempts, brain sync and UMBRA research labs",
        timeout_s=900,
        needs_install=True,
        kind="pytest",
        patterns=(
            "tests_engine/test_research*.py",
            "tests_engine/test_umbra_*.py",
            "tests_engine/test_offline_blackbox_release.py",
        ),
    ),
    Chunk(
        name="omnigenesis",
        description="OMNIGENESIS constellation, campaign and observatory",
        timeout_s=1800,
        needs_install=True,
        kind="pytest",
        patterns=("tests_engine/test_omnigenesis_*.py",),
    ),
    Chunk(
        name="external",
        description="external framework adapters and research rehearsals",
        timeout_s=1800,
        needs_install=True,
        kind="pytest",
        patterns=("tests_engine/test_external_*.py",),
    ),
    Chunk(
        name="engine",
        description="brain, corpus, providers, feeds, sources and backtests",
        timeout_s=2400,
        needs_install=True,
        kind="pytest",
        patterns=(
            "tests_engine/test_brain*.py",
            "tests_engine/test_corpus*.py",
            "tests_engine/test_provider*.py",
            "tests_engine/test_data*.py",
            "tests_engine/test_market*.py",
            "tests_engine/test_source_*.py",
            "tests_engine/test_verify_main_tip.py",
            "tests_engine/test_native_*.py",
            "tests_engine/test_temporal_integrity.py",
            "tests_engine/test_evidence*.py",
            "tests_engine/test_federation*.py",
            "tests_engine/test_live_*.py",
            "tests_engine/test_historical_trade_admission.py",
            "tests_engine/test_history_source_consistency.py",
            "tests_engine/test_bar*.py",
            "tests_engine/test_backtest*.py",
            "tests_engine/test_integrity.py",
            "tests_engine/test_verify*.py",
            "tests_engine/test_unified_intelligence.py",
            "tests_engine/test_system_index.py",
            "tests_engine/test_cross_repo_federation.py",
            "tests/test_provider_corpus_intake.py",
            "tests/test_provider_publication_bundle.py",
        ),
    ),
    Chunk(
        name="runtime",
        description="plant, doctor, execution controls, restarts, mobile and performance",
        timeout_s=2400,
        needs_install=True,
        kind="pytest",
        patterns=(
            "tests_engine/test_plant.py",
            "tests_engine/test_doctor.py",
            "tests_engine/test_execution*.py",
            "tests_engine/test_access_control.py",
            "tests_engine/test_portfolio_risk.py",
            "tests_engine/test_restart*.py",
            "tests_engine/test_runtime_*.py",
            "tests_engine/test_status_public.py",
            "tests_engine/test_mobile_*.py",
            "tests_engine/test_bridge*.py",
            "tests_engine/test_alert_template.py",
            "tests_engine/test_phone_*.py",
            "tests_engine/test_control_plane.py",
            "tests_engine/test_orchestration.py",
            "tests_engine/test_engine.py",
            "tests_engine/test_engine_control.py",
            "tests_engine/test_agent.py",
            "tests_engine/test_metrics*.py",
            "tests_engine/test_latency*.py",
            "tests_engine/test_learning_fabric.py",
            "tests_engine/test_model_log.py",
            "tests_engine/test_deep_learning_challenger.py",
            "tests_engine/test_champion_challenger.py",
            "tests_engine/test_candidate_qualification.py",
            "tests_engine/test_operator_qualification.py",
            "tests_engine/test_qualification_*.py",
            "tests_engine/test_performance_*.py",
            "tests_engine/test_slots_*.py",
            "tests_engine/test_xgb_slot1.py",
            "tests_engine/test_yahoo_*.py",
            "tests_engine/test_schwab_guard.py",
            "tests_engine/test_ibkr_paper_venue.py",
            "tests_engine/test_trainers.py",
            "tests_engine/test_as_is_launcher.py",
            "tests_engine/test_windows_background.py",
            "tests_engine/test_start*.py",
            "tests_engine/test_shadow_*.py",
            "tests_engine/test_intuition_omega.py",
        ),
    ),
    # First match wins. The SDK fixtures require Windows PowerShell.
    Chunk(
        name="mffu-sdk",
        description="Windows MFFU SDK preflight fixtures",
        timeout_s=1800,
        needs_install=True,
        kind="pytest",
        runner="windows-latest",
        patterns=("tests_engine/test_mffu_sdk_preflight.py",),
    ),
    Chunk(
        name="mffu",
        description="My Funded Futures integration, policy, journals and reconciliation",
        timeout_s=1800,
        needs_install=True,
        # The package-pin contract resolves an older immutable source commit.
        fetch_depth=0,
        kind="pytest",
        patterns=("tests_engine/test_mffu_*.py",),
    ),
    Chunk(
        name="ninjatrader-sim101",
        description="owner-operated NinjaTrader Sim101 order ticket and ATI adapter",
        timeout_s=1200,
        needs_install=True,
        kind="pytest",
        patterns=("tests_engine/test_nt_sim101*.py",),
    ),
    Chunk(
        name=CATCH_ALL,
        description="everything no other chunk claims (ceiling makes new tests visible)",
        timeout_s=2400,
        needs_install=True,
        kind="pytest",
        patterns=("tests_engine/test_*.py",),
    ),
)

CHUNKS_BY_NAME = {chunk.name: chunk for chunk in CHUNKS}

# Do not delete: asserted by the routing audit and quoted in the failure message.
TEST_ROOTS = ("tests_engine", "tests")

# Test modules this plan deliberately does not run, each with the owner that does.
# They are listed, not silently skipped: ``--coverage-audit`` prints this table, so an
# exclusion is a decision on the record rather than a file that quietly stopped being
# tested.  Everything else under the test roots must be claimed by a chunk.
EXCLUDED_TEST_FILES: dict[str, str] = {
    # Conditional hosted workflows supply the pinned peer or native wheel.
    "tests_engine/test_engine_evidence_catalog_real.py": "engine-evidence-catalog-real.yml",
    "tests_engine/test_engine_evidence_gauges_real.py": "engine-evidence-gauges-real.yml",
    "tests_engine/test_external_nautilus_causal_audit.py": "external-nautilus-causal-audit.yml",
    "tests/test_catalog_registry_ingest.py": "catalog-registry-refresh.yml",
    "tests/test_github_native_provider_credentials.py": "provider-exhaustive-collection.yml",
    "tests/test_provider_exhaustive_collection.py": "provider-exhaustive-collection.yml",
    "tests/test_provider_archive.py": "no CI owner; run by hand",
    "tests/test_shadow_broker.py": "no CI owner; run by hand",
}


# --------------------------------------------------------------------------- plan


def discover_test_files(root: Path) -> list[str]:
    """Every test module the plan must route, as POSIX paths relative to ``root``."""
    found: list[str] = []
    for base in TEST_ROOTS:
        directory = root / base
        if not directory.is_dir():
            continue
        found.extend(
            path.relative_to(root).as_posix()
            for path in sorted(directory.rglob("test_*.py"))
            if "__pycache__" not in path.parts
            and path.relative_to(root).as_posix() not in EXCLUDED_TEST_FILES
        )
    return found


def route(chunks: Sequence[Chunk], files: Iterable[str]) -> dict[str, list[str]]:
    """Assign each file to the first chunk whose patterns match it."""
    routed: dict[str, list[str]] = {chunk.name: [] for chunk in chunks}
    for name in sorted(files):
        for chunk in chunks:
            if any(fnmatch.fnmatchcase(name, pattern) for pattern in chunk.patterns):
                routed[chunk.name].append(name)
                break
    return routed


def audit_routing(
    chunks: Sequence[Chunk],
    files: Iterable[str],
) -> list[str]:
    """Return every reason the declared routing does not match the tree.

    Fails only on real defects: a pattern that matches nothing (a typo silently
    shrinking a chunk) and a file no chunk claims.  Catch-all growth is reported by
    ``catch_all_note`` instead of failing, because a file that lands there still runs.
    """
    files = sorted(files)
    problems: list[str] = []
    for chunk in chunks:
        for pattern in chunk.patterns:
            if not any(fnmatch.fnmatchcase(name, pattern) for name in files):
                problems.append(f"pattern {pattern!r} in chunk {chunk.name!r} matches no file")
    routed = route(chunks, files)
    unclaimed = [name for name in files if not any(name in names for names in routed.values())]
    for name in unclaimed:
        problems.append(f"{name} is not claimed by any chunk")
    return problems


def catch_all_note(
    chunks: Sequence[Chunk],
    files: Iterable[str],
    budget: int = CATCH_ALL_BUDGET,
) -> str | None:
    """Report the catch-all bucket outgrowing its budget, without failing the plan."""
    count = len(route(chunks, files).get(CATCH_ALL, []))
    if budget and count > budget:
        return (
            f"chunk {CATCH_ALL!r} holds {count} files, above its {budget}-file budget: "
            "route the new test with a pattern, or raise CATCH_ALL_BUDGET with a comment"
        )
    return None


def matrix(chunks: Sequence[Chunk], root: Path) -> dict[str, list[dict[str, Any]]]:
    """The GitHub Actions matrix: one entry per chunk, with its own deadlines."""
    files = discover_test_files(root)
    routed = route(chunks, files)
    include = []
    for chunk in chunks:
        include.append(
            {
                "name": chunk.name,
                "description": chunk.description,
                "timeout_minutes": max(1, chunk.timeout_s // 60),
                # The job deadline is deliberately larger than the step deadline so a
                # timed-out chunk still uploads its receipt before the job is cancelled.
                "job_timeout_minutes": max(2, chunk.timeout_s // 60 + 6),
                "needs_install": chunk.needs_install,
                "fetch_depth": chunk.fetch_depth,
                "runner": chunk.runner,
                "file_count": len(routed.get(chunk.name, [])),
            }
        )
    return {"include": include}


# ---------------------------------------------------------------------- receipts


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def digest_of(payload: dict[str, Any]) -> str:
    """sha256 over the canonical payload, excluding the digest itself."""
    body = {key: value for key, value in payload.items() if key != "digest"}
    blob = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


def receipt_path(directory: Path, chunk: str) -> Path:
    return directory / f"receipt-{chunk}.json"


def write_receipt(path: Path, payload: dict[str, Any]) -> dict[str, Any]:
    payload = dict(payload)
    payload["digest"] = digest_of(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    staged.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(staged, path)
    return payload


def read_receipt(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name} is not a readable receipt: {exc}") from exc
    if not isinstance(payload, dict):
        # A list or a scalar would otherwise crash the assembly with an AttributeError
        # instead of naming the file that is wrong.
        raise ValueError(f"{path.name} is a {type(payload).__name__}, not a receipt object")
    return payload


# ------------------------------------------------------------------------- shell


def _git(root: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.strip()


def git_state(root: Path) -> dict[str, Any]:
    """What was actually verified: the checked-out commit, never the event payload."""
    commit = _git(root, "rev-parse", "HEAD")
    ref = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    status = _git(root, "status", "--porcelain")
    return {
        "commit": commit,
        "ref": None if ref in (None, "HEAD") else ref,
        "dirty": None if status is None else bool(status),
        "github_sha": os.environ.get("GITHUB_SHA") or None,
    }


def _kill_tree(proc: subprocess.Popen) -> None:
    """Best effort: kill the command and anything it started."""
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            check=False,
        )
        try:
            proc.kill()
        except OSError as exc:
            LOGGER.debug("process %s already exited: %s", proc.pid, exc)
        return
    try:
        os.killpg(os.getpgid(proc.pid), 9)
    except (OSError, ProcessLookupError) as exc:
        LOGGER.debug("process group %s already exited: %s", proc.pid, exc)
        try:
            proc.kill()
        except OSError as exc:
            LOGGER.debug("process %s already exited: %s", proc.pid, exc)


@dataclass
class ExecResult:
    exit_code: int | None
    timed_out: bool
    duration_s: float
    output_tail: str
    output_sha256: str
    output_lines: int


def execute(argv: Sequence[str], cwd: Path, timeout_s: float, echo: bool = True) -> ExecResult:
    """Run one command, streaming its output, with a hard deadline.

    ``exit_code`` is None when the deadline fired.  Output is merged into one stream so
    the receipt's tail preserves the order the command produced it in.
    """
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("PYTHONUNBUFFERED", "1")
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    started = time.monotonic()
    try:
        proc = subprocess.Popen(
            list(argv),
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            start_new_session=(os.name != "nt"),
            creationflags=creationflags,
        )
    except OSError as exc:
        return ExecResult(None, False, 0.0, f"could not start {argv[0]!r}: {exc}", "", 0)

    lines: queue.Queue[str | None] = queue.Queue()

    def pump() -> None:
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                lines.put(line)
        finally:
            lines.put(None)

    threading.Thread(target=pump, daemon=True).start()
    deadline = started + max(0.1, timeout_s)
    tail: list[str] = []
    hasher = hashlib.sha256()
    count = 0
    timed_out = False
    finished = False
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            timed_out = True
            break
        try:
            item = lines.get(timeout=min(remaining, 0.5))
        except queue.Empty:
            continue
        if item is None:
            finished = True
            break
        hasher.update(item.encode("utf-8", "replace"))
        count += 1
        tail.append(item.rstrip("\r\n"))
        del tail[:-TAIL_LINES]
        if echo:
            sys.stdout.write(item)
            sys.stdout.flush()

    if timed_out:
        _kill_tree(proc)
        drain_deadline = time.monotonic() + 2.0
        while time.monotonic() < drain_deadline:
            try:
                item = lines.get(timeout=0.1)
            except queue.Empty:
                break
            if item is None:
                break
            hasher.update(item.encode("utf-8", "replace"))
            count += 1
            tail.append(item.rstrip("\r\n"))
            del tail[:-TAIL_LINES]
            if echo:
                sys.stdout.write(item)
                sys.stdout.flush()

    try:
        exit_code = proc.wait(timeout=10 if finished else 1)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        exit_code = None
    if exit_code is None:
        timed_out = True
    duration = round(time.monotonic() - started, 3)
    return ExecResult(
        exit_code=exit_code,
        timed_out=timed_out,
        duration_s=duration,
        output_tail="\n".join(tail),
        output_sha256="sha256:" + hasher.hexdigest(),
        output_lines=count,
    )


# ---------------------------------------------------------------------- chunking


def _preflight(chunk: Chunk, root: Path, today: date | None = None) -> tuple[str, str]:
    """Return ``(skip_reason, failure_reason)``; at most one of them is set.

    A missing prerequisite is a skip only while the chunk's ``optional_until`` date has
    not passed. After it, the same absence fails: deleting the gate must not turn the
    required check green, which is the exact drift this runner exists to stop.
    """
    if chunk.name == "integrity":
        module = root / "icarus_engine" / "source_integrity.py"
        if not module.is_file():
            if chunk.optional_today(today):
                return (
                    "icarus_engine/source_integrity.py is not in this commit (it lands with "
                    f"PR #525); the chunk runs as soon as it is merged, and this skip expires "
                    f"on {chunk.optional_until}",
                    "",
                )
            return (
                "",
                "icarus_engine/source_integrity.py is still absent on "
                f"{(today or date.today()).isoformat()}: the gate cannot be skipped any more",
            )
    if chunk.name == "handoffs":
        blocker = ""
        if shutil.which("git") is None:
            blocker = "git is not installed, so cited commits cannot be checked"
        elif _git(root, "rev-parse", "--is-shallow-repository") == "true":
            blocker = "shallow clone: cited commits are absent, so the claims cannot be checked"
        if blocker:
            if chunk.optional_today(today):
                return (
                    f"{blocker}; this skip expires on {chunk.optional_until}",
                    "",
                )
            return (
                "",
                f"{blocker} on {(today or date.today()).isoformat()}: the gate cannot be "
                "skipped any more (run `git fetch --unshallow` to restore full history)",
            )
    return "", ""


def _substitute(argv: Sequence[str], tmp_dir: str) -> tuple[str, ...]:
    return tuple(
        tmp_dir
        if part == TMP
        else sys.executable
        if part == PYTHON
        else part.replace(TMP, tmp_dir)
        for part in argv
    )


def _file_for(classname: str, file_attr: str | None, known: Sequence[str]) -> str:
    """Map a JUnit testcase back to the file it came from.

    pytest >= 9 omits the ``file`` attribute, so the module part of ``classname`` is
    matched against the files the chunk claims; a class-scoped case still lands on its
    module rather than inventing a directory per test class.
    """
    if file_attr:
        return file_attr.replace("\\", "/")
    dotted = classname or ""
    for known_file in known:
        prefix = known_file[:-3].replace("/", ".") if known_file.endswith(".py") else known_file
        if dotted == prefix or dotted.startswith(prefix + "."):
            return known_file
    parts = dotted.split(".")
    return "/".join(parts[:-1]) + ".py" if len(parts) > 1 else ""


def _executed_from_junit(path: Path, known: Sequence[str]) -> dict[str, Any] | None:
    """Per-file counts of what actually ran, or None when there is no report to read."""
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError):
        return None
    files: dict[str, dict[str, int]] = {}
    for case in tree.iter("testcase"):
        name = _file_for(case.get("classname") or "", case.get("file"), known)
        if not name:
            continue
        row = files.setdefault(name, {"tests": 0, "passed": 0, "skipped": 0, "failed": 0})
        row["tests"] += 1
        if case.find("skipped") is not None:
            row["skipped"] += 1
        elif case.find("failure") is not None or case.find("error") is not None:
            row["failed"] += 1
        else:
            row["passed"] += 1
    return {
        "tests": sum(row["tests"] for row in files.values()),
        "passed": sum(row["passed"] for row in files.values()),
        "skipped": sum(row["skipped"] for row in files.values()),
        "failed": sum(row["failed"] for row in files.values()),
        "files": files,
    }


def _execution_problem(routed: Sequence[str], payload: dict[str, Any]) -> str | None:
    """Why a chunk that exited 0 still did not verify the files it claims."""
    executed = payload.get("executed")
    if not isinstance(executed, dict):
        return (
            "pytest wrote no JUnit report, so which tests actually ran cannot be "
            "checked; refusing to book this chunk as passed"
        )

    count_keys = ("tests", "passed", "skipped", "failed")
    if any(
        type(executed.get(key)) is not int or executed[key] < 0
        for key in count_keys
    ):
        return "pytest JUnit report has malformed aggregate counts"
    executed_files = executed.get("files")
    if not isinstance(executed_files, dict):
        return "pytest JUnit report has malformed per-file counts"

    totals = {key: 0 for key in count_keys}
    for filename, row in executed_files.items():
        if not isinstance(filename, str) or not isinstance(row, dict):
            return "pytest JUnit report has malformed per-file counts"
        if any(type(row.get(key)) is not int or row[key] < 0 for key in count_keys):
            return f"pytest JUnit report has malformed counts for {filename!r}"
        if row["tests"] != row["passed"] + row["skipped"] + row["failed"]:
            return f"pytest JUnit report has inconsistent counts for {filename!r}"
        for key in count_keys:
            totals[key] += row[key]
    if totals != {key: executed[key] for key in count_keys}:
        return "pytest JUnit report aggregate counts disagree with its per-file counts"

    missing = sorted(name for name in routed if name not in executed_files)
    if missing:
        return (
            "claimed file(s) executed no tests: "
            + ", ".join(missing)
            + " (a file that contributes nothing to the run is not verified by it)"
        )
    no_passes = sorted(
        name for name in routed if executed_files[name]["passed"] == 0
    )
    if no_passes:
        return (
            "claimed file(s) executed no passing tests: " + ", ".join(no_passes)
        )
    if executed["failed"]:
        return f"pytest JUnit report records {executed['failed']} failed test(s)"
    if not executed["passed"]:
        return (
            f"no test executed: {executed['tests']} collected, "
            f"{executed['skipped']} skipped, {executed['failed']} failed; "
            "a chunk where every test skips or xfails verified nothing"
        )
    return None

def _merge_executed(payload: dict[str, Any], executed: dict[str, Any]) -> None:
    """Add one command's report to the chunk's, so no command erases another's evidence."""
    merged = payload.get("executed")
    if not isinstance(merged, dict):
        payload["executed"] = executed
        return
    files: dict[str, dict[str, int]] = dict(merged.get("files") or {})
    for name, row in (executed.get("files") or {}).items():
        if name in files:
            files[name] = {key: files[name].get(key, 0) + row.get(key, 0) for key in row}
        else:
            files[name] = dict(row)
    payload["executed"] = {
        key: sum(row.get(key, 0) for row in files.values())
        for key in ("tests", "passed", "skipped", "failed")
    } | {"files": files}


def run_chunk(
    chunk: Chunk,
    root: Path,
    receipt_dir: Path,
    *,
    files: Sequence[str] | None = None,
    echo: bool = True,
    today: date | None = None,
) -> dict[str, Any]:
    """Run one chunk, write its receipt, and return it."""
    state = git_state(root)
    started = _now()
    started_clock = time.monotonic()
    routed = files if files is not None else route(CHUNKS, discover_test_files(root)).get(chunk.name, [])
    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "chunk": chunk.name,
        "description": chunk.description,
        "optional": chunk.optional,
        "commit": state["commit"],
        "ref": state["ref"],
        "dirty": state["dirty"],
        "github_sha": state["github_sha"],
        "python": platform.python_version(),
        "platform": platform.platform(),
        "started_at": started,
        "budget_s": chunk.timeout_s,
        "files": list(routed),
        "commands": [],
        "status": "passed",
        "exit_code": 0,
        "duration_s": 0.0,
        "skip_reason": None,
        "failure_reason": None,
        "optional_until": chunk.optional_until,
        "tmp_dir": None,
    }

    skip_reason, failure_reason = _preflight(chunk, root, today)
    if skip_reason:
        payload.update(
            status="skipped",
            exit_code=0,
            skip_reason=skip_reason,
            finished_at=_now(),
            duration_s=round(time.monotonic() - started_clock, 3),
        )
        return write_receipt(receipt_path(receipt_dir, chunk.name), payload)
    if failure_reason:
        payload.update(
            status="failed",
            exit_code=1,
            failure_reason=failure_reason,
            finished_at=_now(),
            duration_s=round(time.monotonic() - started_clock, 3),
        )
        return write_receipt(receipt_path(receipt_dir, chunk.name), payload)

    if chunk.kind == "pytest" and not routed and chunk.name != CATCH_ALL:
        payload.update(
            status="failed",
            exit_code=1,
            failure_reason=(
                "no test file matched this chunk, so there was nothing to verify; "
                "check its patterns against the tree"
            ),
            finished_at=_now(),
            duration_s=round(time.monotonic() - started_clock, 3),
        )
        return write_receipt(receipt_path(receipt_dir, chunk.name), payload)

    tmp_dir = tempfile.mkdtemp(prefix="icarus-verify-")
    payload["tmp_dir"] = tmp_dir
    deadline = started_clock + chunk.timeout_s
    failed = False
    timed_out = False
    exit_code = 0
    try:
        for index, command in enumerate(chunk.test_commands(list(routed))):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                exit_code = None
                if not payload.get("failure_reason"):
                    payload["failure_reason"] = (
                        f"chunk budget exhausted before command {command.label!r} started"
                    )
                payload["commands"].append(
                    {
                        "label": command.label,
                        "argv": list(_substitute(command.argv, tmp_dir)),
                        "status": "skipped",
                        "exit_code": None,
                        "duration_s": 0.0,
                        "note": "chunk budget exhausted before this command started",
                    }
                )
                failed = True
                continue
            argv = tuple(
                part.replace(JUNIT_NAME, f"junit-{index}.xml")
                for part in _substitute(command.argv, tmp_dir)
            )
            result = execute(argv, root, remaining, echo=echo)
            status = "passed"
            if result.timed_out:
                status, timed_out, failed, exit_code = "timeout", True, True, None
            elif result.exit_code != 0:
                status, failed, exit_code = "failed", True, result.exit_code
            if chunk.kind == "pytest" and status == "passed" and command.label == "pytest":
                report = Path(tmp_dir) / f"junit-{index}.xml"
                executed = _executed_from_junit(report, list(routed))
                if executed is not None:
                    _merge_executed(payload, executed)
            payload["commands"].append(
                {
                    "label": command.label,
                    "argv": list(argv),
                    "status": status,
                    "exit_code": result.exit_code,
                    "duration_s": result.duration_s,
                    "output_lines": result.output_lines,
                    "output_sha256": result.output_sha256,
                    "output_tail": result.output_tail,
                }
            )
            if result.timed_out or result.exit_code != 0:
                # Order matters: report the first failing command, not the last one.
                break
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if timed_out:
        payload["status"] = "timeout"
    elif failed:
        payload["status"] = "failed"
    elif chunk.kind == "pytest" and routed:
        problem = _execution_problem(routed, payload)
        if problem:
            payload["status"] = "failed"
            payload["failure_reason"] = problem
            exit_code = 1
    payload["exit_code"] = exit_code
    payload["finished_at"] = _now()
    payload["duration_s"] = round(time.monotonic() - started_clock, 3)
    receipt = write_receipt(receipt_path(receipt_dir, chunk.name), payload)
    return receipt


# ---------------------------------------------------------------------- assembly


def assemble(
    receipt_dir: Path,
    out_path: Path | None = None,
    *,
    chunks: Sequence[Chunk] = CHUNKS,
    summary_path: Path | None = None,
    today: date | None = None,
    require_commit: bool | None = None,
) -> tuple[int, dict[str, Any]]:
    """Verify every part receipt and fold them into one verdict.

    Missing, unknown, edited-after-writing or failed chunks all fail the assembly: a
    partial run must never look like a verified tree.  A local run on an uncommitted
    tree still passes, but the assembled receipt says ``dirty`` and names no commit; in
    CI (``require_commit``) a dirty part, unknown cleanliness, or a part with no commit
    is a problem, because the verdict then has to belong to a commit somebody can point
    at. Aggregate cleanliness is tri-state: true if any part is dirty, false only when
    every expected part reports clean, and null when any part is missing or unknown.
    """
    if require_commit is None:
        require_commit = os.environ.get("GITHUB_ACTIONS") == "true"
    expected = [chunk.name for chunk in chunks]
    optional = {chunk.name for chunk in chunks if chunk.optional_today(today)}
    chunk_by_name = {chunk.name: chunk for chunk in chunks}
    parts: dict[str, dict[str, Any]] = {}
    file_counts: dict[str, int] = {}
    problems: list[str] = []
    if not expected:
        problems.append("verification plan contains no chunks")
    for name in expected:
        path = receipt_path(receipt_dir, name)
        if not path.is_file():
            problems.append(f"chunk {name!r} produced no receipt")
            continue
        try:
            part = read_receipt(path)
        except (OSError, ValueError) as exc:
            problems.append(f"chunk {name!r} receipt is unreadable: {exc}")
            continue
        if part.get("chunk") != name:
            problems.append(f"{path.name} says it is chunk {part.get('chunk')!r}, expected {name!r}")
            continue
        if part.get("schema") != SCHEMA:
            problems.append(f"chunk {name!r} receipt has schema {part.get('schema')!r}, expected {SCHEMA!r}")
            continue
        if part.get("digest") != digest_of(part):
            problems.append(f"chunk {name!r} receipt digest does not match its content")
            continue
        if part.get("status") == "passed" and part.get("exit_code") != 0:
            problems.append(f"chunk {name!r} says it passed but exited {part.get('exit_code')}")
        if part.get("status") == "skipped" and not part.get("skip_reason"):
            problems.append(f"chunk {name!r} skipped without a reason")
        claimed_files = part.get("files")
        valid_files = isinstance(claimed_files, list) and all(
            isinstance(file_name, str) and file_name for file_name in claimed_files
        )
        file_counts[name] = len(claimed_files) if valid_files else 0
        if part.get("status") == "passed":
            is_pytest = chunk_by_name[name].kind == "pytest"
            if not valid_files and (is_pytest or "files" in part):
                problems.append(f"chunk {name!r} has a malformed claimed file list")
            elif is_pytest and not claimed_files and name != CATCH_ALL:
                problems.append(f"chunk {name!r} claims no test files")
            elif claimed_files:
                commands = part.get("commands")
                ran = [
                    command
                    for command in commands
                    if isinstance(command, dict)
                    and command.get("status") == "passed"
                    and command.get("exit_code") == 0
                ] if isinstance(commands, list) else []
                if not ran:
                    problems.append(
                        f"chunk {name!r} claims {len(claimed_files)} file(s) but records no command "
                        "that ran and passed"
                    )
                else:
                    named = {
                        token
                        for command in ran
                        for token in (
                            command.get("argv")
                            if isinstance(command.get("argv"), list)
                            else []
                        )
                        if isinstance(token, str)
                    }
                    unrecorded = sorted(
                        name_ for name_ in claimed_files if name_ not in named
                    )
                    if unrecorded:
                        problems.append(
                            f"chunk {name!r} claims {len(unrecorded)} file(s) its recorded command "
                            f"never named: {', '.join(unrecorded[:5])}"
                        )
                    if chunk_by_name[name].kind == "pytest":
                        execution_problem = _execution_problem(claimed_files, part)
                        if execution_problem:
                            problems.append(f"chunk {name!r} {execution_problem}")
        github_sha = part.get("github_sha")
        if require_commit and github_sha and part.get("commit") and github_sha != part.get("commit"):
            problems.append(
                f"chunk {name!r} verified commit {str(part['commit'])[:12]} but the CI event "
                f"GITHUB_SHA is {str(github_sha)[:12]}"
            )
        dirty_state = part.get("dirty")
        if require_commit and type(dirty_state) is not bool:
            problems.append(
                f"chunk {name!r} never observed whether its working tree was clean"
            )
        if require_commit and dirty_state is True:
            problems.append(f"chunk {name!r} verified a working tree with uncommitted changes")
        if require_commit and not part.get("commit"):
            problems.append(f"chunk {name!r} records no commit")
        parts[name] = part

    unknown = sorted(
        path.stem[len("receipt-"):]
        for path in receipt_dir.glob("receipt-*.json")
        if path.stem[len("receipt-"):] not in expected
    )
    for name in unknown:
        problems.append(f"receipt for unknown chunk {name!r} is present")

    commits = {part.get("commit") for part in parts.values() if part.get("commit")}
    if len(commits) > 1:
        problems.append(f"part receipts disagree on the commit: {', '.join(sorted(commits))}")
    missing_commit = sorted(name for name, part in parts.items() if not part.get("commit"))
    if commits and missing_commit:
        problems.append(
            "part receipts disagree on the commit: "
            f"{', '.join(sorted(commits))} and none for {', '.join(missing_commit)}"
        )
    dirty = sorted(name for name, part in parts.items() if part.get("dirty") is True)
    cleanliness_unknown = (
        not parts
        or len(parts) != len(expected)
        or any(type(part.get("dirty")) is not bool for part in parts.values())
    )
    aggregate_dirty: bool | None = True if dirty else (None if cleanliness_unknown else False)

    failed = [
        name
        for name, part in parts.items()
        if part.get("status") not in ("passed", "skipped")
    ]
    skipped = [name for name, part in parts.items() if part.get("status") == "skipped"]
    unexpected_skips = [name for name in skipped if name not in optional]
    for name in failed:
        problems.append(f"chunk {name!r} ended {parts[name].get('status')}")
    for name in unexpected_skips:
        problems.append(f"non-optional chunk {name!r} skipped")

    verdict_passed = not problems
    assembled: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_at": _now(),
        "commit": next((part.get("commit") for part in parts.values() if part.get("commit")), None),
        "ref": next((part.get("ref") for part in parts.values() if part.get("ref")), None),
        "dirty": aggregate_dirty,
        "dirty_chunks": dirty,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "chunks": [
            {
                "chunk": name,
                "status": parts[name].get("status"),
                "exit_code": parts[name].get("exit_code"),
                "duration_s": parts[name].get("duration_s"),
                "budget_s": parts[name].get("budget_s"),
                "files": file_counts[name],
                "digest": parts[name].get("digest"),
            }
            for name in expected
            if name in parts
        ],
        "verdict": {
            "passed": verdict_passed,
            "failed_chunks": failed,
            "skipped_chunks": skipped,
            "problems": problems,
        },
    }
    assembled["digest"] = digest_of(assembled)
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(assembled, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if summary_path is not None:
        write_summary(summary_path, assembled)
    return (0 if verdict_passed else 1), assembled


def write_summary(path: Path, assembled: dict[str, Any]) -> None:
    """GitHub step summary: the one page a reviewer reads before merging."""
    verdict = assembled["verdict"]
    lines = [
        f"## icarus verify: {'verified' if verdict['passed'] else 'NOT verified'}",
        "",
        f"Commit `{assembled.get('commit') or 'unknown'}` · Python {assembled.get('python')} · "
        f"{len(assembled['chunks'])} chunks",
        "",
        "| chunk | status | exit | duration | files |",
        "|---|---|---|---|---|",
    ]
    if assembled.get("dirty") is True:
        lines.insert(4, "Uncommitted working tree: this verdict describes the checkout, not a commit.")
        lines.insert(5, "")
    elif assembled.get("dirty") is None:
        lines.insert(4, "Working-tree cleanliness: unknown; this verdict cannot claim a clean checkout.")
        lines.insert(5, "")
    for row in assembled["chunks"]:
        duration = row.get("duration_s") or 0
        lines.append(
            f"| {row['chunk']} | {row['status']} | {row.get('exit_code')} | "
            f"{duration:.1f}s | {row.get('files')} |"
        )
    if verdict["problems"]:
        lines.extend(["", "### Problems", ""])
        lines.extend(f"- {problem}" for problem in verdict["problems"])
    if verdict["skipped_chunks"]:
        lines.extend(["", "### Skipped", ""])
        lines.extend(f"- {name}" for name in verdict["skipped_chunks"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


# -------------------------------------------------------------------- main tip


def _tip_commit_paths(commit: Any, branch_sha: str) -> list[str] | None:
    """Read every affected path from the GitHub commit response for this tip."""
    sha = commit.get("sha") if isinstance(commit, dict) else None
    if not isinstance(sha, str) or sha.lower() != branch_sha.strip().lower():
        return None
    files = commit.get("files")
    if not isinstance(files, list) or not 0 < len(files) < COMMIT_FILE_LIMIT:
        return None

    paths = []
    for entry in files:
        if not isinstance(entry, dict):
            return None
        status = entry.get("status")
        if status not in ("added", "removed", "modified", "renamed", "copied", "changed", "unchanged"):
            return None
        affected = [entry.get("filename")]
        if status in ("renamed", "copied"):
            affected.append(entry.get("previous_filename"))
        for path in affected:
            if (
                not isinstance(path, str)
                or "\\" in path
                or "\0" in path
                or any(part in ("", ".", "..") for part in path.split("/"))
            ):
                return None
            paths.append(path)
    return list(dict.fromkeys(paths))


def tip_exemption(changed_paths: Sequence[str] | None) -> str | None:
    """Say why a tip needs no verification, or None when it does.

    Fails closed: no file list, an empty list or a truncated list all mean "verify it".
    """
    if not changed_paths:
        return None
    if len(changed_paths) >= COMMIT_FILE_LIMIT:
        return None
    for path in changed_paths:
        lowered = path.lower()
        if not lowered.startswith(DATA_TIP_PREFIXES):
            return None
        if lowered.endswith(CODE_SUFFIXES):
            return None
    return f"all {len(changed_paths)} affected path(s) are bot data or documentation, not code"


def check_main_tip(
    branch_sha: str,
    runs: Any,
    changed_paths: Sequence[str] | None = None,
) -> tuple[str, list[str]]:
    """Decide whether the current main tip carries a successful verify run.

    ``runs`` is the workflow-runs API payload (or its ``workflow_runs`` list).  A run
    that is still queued or running is not an alarm: the tip is being verified right
    now.  A data-only tip is exempt, so a bot packet commit does not page anyone.  A
    code tip without a successful completed run on exactly that commit is an alarm.
    """
    if isinstance(runs, dict):
        runs = runs.get("workflow_runs")
    if not isinstance(runs, list):
        return "failed", ["the workflow-runs payload is not a list"]
    for run in runs:
        head = run.get("head_sha") if isinstance(run, dict) else None
        if not isinstance(head, str) or not _FULL_SHA.fullmatch(head.lower()):
            return "failed", ["the workflow-runs payload contains a run without a valid head SHA"]
        status = run.get("status")
        if not isinstance(status, str) or (status != "completed" and status not in PENDING_STATES):
            return "failed", ["the workflow-runs payload contains a run without a valid status"]
    branch_sha = (branch_sha or "").strip().lower()
    if not branch_sha:
        return "failed", ["no branch tip SHA was provided"]
    candidates = [run for run in runs if run["head_sha"].lower() == branch_sha]
    completed = [run for run in candidates if run.get("status") == "completed"]
    for run in completed:
        if run.get("conclusion") == "success":
            return "verified", []
    # An executed failure is never excused by what the commit happened to touch: the
    # suite ran and did not pass, which is exactly the thing worth alarming about.
    failed_runs = [
        run
        for run in completed
        if run.get("conclusion") in ("failure", "timed_out", "startup_failure", "action_required")
    ]
    if failed_runs:
        conclusions = ", ".join(
            f"{run.get('status')}/{run.get('conclusion')}" for run in failed_runs
        )
        return "failed", [f"main tip {branch_sha[:8]} ran and did not succeed ({conclusions})"]
    if not completed and any(run.get("status") in PENDING_STATES for run in candidates):
        return "pending", []
    exemption = tip_exemption(changed_paths)
    if exemption is not None:
        return "exempt", [exemption]
    if not candidates:
        newest = ""
        if runs:
            newest = f"; the newest recorded run is on {str(runs[0].get('head_sha'))[:8]}"
        return "missing", [f"main tip {branch_sha[:8]} has no verify run at all{newest}"]
    conclusions = ", ".join(
        f"{run.get('status')}/{run.get('conclusion')}" for run in (completed or candidates)
    )
    return "failed", [f"main tip {branch_sha[:8]} has no successful verify run ({conclusions})"]


def _assemble_out(receipt_dir: Path, out: str | None) -> Path:
    """Resolve the assembled receipt path; keep the default next to the part receipts."""
    return Path(out) if out else receipt_dir / DEFAULT_OUT_NAME


# ---------------------------------------------------------------- handoff claims

_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_HEX_TOKEN = re.compile(r"[0-9a-f]{8,40}")
_FULL_SHA = re.compile(r"\b([0-9a-f]{40})\b")
_SHORT_SHA = re.compile(r"\b([0-9a-f]{8,39})\b")
_OTHER_REPO = re.compile(r"\breppiks490/([A-Za-z0-9._-]+)\b")
_FILE_MARKER = re.compile(r"<!--\s*verify-docs:\s*historical\s*-->")
_LINE_MARKERS = ("historical", "superseded", "pre-rebase", "pre_rebase", "rolled back")


def _looks_like_commit(token: str) -> bool:
    """A commit SHA contains a hex letter; a date, counter or numeric id does not.

    Without this, ``codebuff/source-integrity-20261204`` inside a code span reads as a
    commit claim and the handoff chunk fails on text that never claimed a commit.
    """
    return bool(_HEX_TOKEN.fullmatch(token)) and any(char in "abcdef" for char in token)


def _claimed_shas(line: str) -> list[str]:
    """Commit-SHA-shaped tokens a line claims: backticked shorts, any full SHA."""
    claims = []
    for span in _CODE_SPAN.findall(line):
        claims.extend(_SHORT_SHA.findall(span.lower()))
    claims.extend(_FULL_SHA.findall(line.lower()))
    claims = [sha for sha in claims if _looks_like_commit(sha)]
    seen: list[str] = []
    for sha in claims:
        if sha not in seen:
            seen.append(sha)
    return seen


def _claim_blocks(lines: Sequence[str]) -> list[list[tuple[int, str]]]:
    """Group wrapped lines into the block that carries one markdown claim.

    A blank line, a new bullet, a heading or a table row ends a block.  Markdown
    prose wraps mid-sentence, so a claim and the repository it names can land on
    different physical lines; keeping them in one block lets the exemption see
    the whole statement.
    """
    blocks: list[list[tuple[int, str]]] = []
    block: list[tuple[int, str]] = []
    for number, line in enumerate(lines, 1):
        starts_block = not line.strip() or line.lstrip().startswith(
            ("- ", "* ", "| ", "|", "#", ">")
        )
        if starts_block and block:
            blocks.append(block)
            block = []
        if line.strip():
            block.append((number, line))
    if block:
        blocks.append(block)
    return blocks


def verify_docs(
    root: Path, paths: Sequence[str], notes: list[str] | None = None
) -> tuple[int, list[str]]:
    """Check that commits cited by handoffs exist in this repository.

    Scope is deliberately narrow: only SHAs in code spans (short) or full 40-character
    SHAs anywhere are claims, so prose numbers and table cells are not mistaken for
    commits.  A file marked ``<!-- verify-docs: historical -->``, a line that says
    historical/superseded/pre-rebase, and a line naming another ``reppiks490``
    repository are exempt: a claim about another repository is not a claim about this
    one, and a deliberately archived head is not a live one.  Echo lines are appended
    to ``notes`` when a list is supplied, so stdout stays owned by the entry point.
    """
    problems: list[str] = []
    targets: list[tuple[str, list[Path]]] = []
    for relative in paths:
        target = root / relative
        if not target.exists():
            problems.append(f"{relative} does not exist, so its claims were not checked")
            continue
        files = sorted(target.glob("*.md")) if target.is_dir() else [target]
        if target.is_dir() and not files:
            problems.append(f"{relative} contains no markdown files, so its claims were not checked")
            continue
        targets.append((relative, files))
    # A path that was not checked is a configuration error even when the repository
    # cannot answer the commit question, so validate first and only then fall back to
    # skipping on a missing git or a shallow clone.
    if problems:
        return 1, problems

    if shutil.which("git") is None:
        return 0, ["skipped: git is not installed"]
    shallow = _git(root, "rev-parse", "--is-shallow-repository")
    if shallow == "true":
        return 0, ["skipped: shallow clone, cited commits are absent from this checkout"]

    checked = 0
    skipped_files = 0
    for relative, files in targets:
        for path in files:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            label = path.relative_to(root).as_posix()
            if _FILE_MARKER.search(text):
                skipped_files += 1
                if notes is not None:
                    notes.append(f"{label}: historical, not checked")
                continue
            exempt_lines = 0
            for block in _claim_blocks(text.splitlines()):
                # A wrapped bullet is one claim: the repository it names can sit on
                # its first line while the commit it cites wraps to the next, and a
                # commit in a sibling repository is not a claim about this one.
                other = [
                    repo
                    for _, line in block
                    for repo in _OTHER_REPO.findall(line)
                    if repo != "Icarus"
                ]
                for number, line in block:
                    lowered = line.lower()
                    if any(marker in lowered for marker in _LINE_MARKERS):
                        exempt_lines += 1
                        continue
                    if other:
                        exempt_lines += 1
                        continue
                    for sha in _claimed_shas(line):
                        checked += 1
                        if _git(root, "cat-file", "-e", sha) is None:
                            problems.append(
                                f"{label}:{number} cites {sha}, which is not an object in this repository"
                            )
            if notes is not None:
                suffix = f", {exempt_lines} historical line(s)" if exempt_lines else ""
                notes.append(f"{label}: checked{suffix}")
    if notes is not None:
        notes.append(f"{checked} commit claim(s) checked in {len(paths)} path(s)")
        if skipped_files:
            notes.append(f"{skipped_files} file(s) marked historical")
    return (0 if not problems else 1), problems


# ------------------------------------------------------------------------ entry


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="icarus verify",
        description="Verify this checkout in chunks with per-chunk deadlines and a receipt.",
    )
    parser.add_argument("--root", default=".", help="repository root (default: the current directory)")
    parser.add_argument("--chunk", action="append", default=[], help="run only this chunk (repeatable)")
    parser.add_argument("--receipt-dir", default=DEFAULT_RECEIPT_DIR, help="where part receipts are written")
    parser.add_argument("--list-chunks", action="store_true", help="print the plan as JSON and exit")
    parser.add_argument("--github-matrix", action="store_true", help="print the Actions matrix line and exit")
    parser.add_argument("--coverage-audit", action="store_true", help="fail if test routing is not exact")
    parser.add_argument("--verify-docs", action="store_true", help="check commit SHAs cited by handoffs")
    parser.add_argument("--docs-path", action="append", default=[], help="docs directory or file to check")
    parser.add_argument("--assemble", default=None, metavar="DIR", help="fold DIR's part receipts into one verdict")
    parser.add_argument("--out", default=None, help="assembled receipt path (default: inside --receipt-dir)")
    parser.add_argument("--summary", default=None, help="append a Markdown summary here (GitHub step summary)")
    parser.add_argument("--main-tip", action="store_true", help="require a successful verify run on a tip")
    parser.add_argument("--branch-sha", default=None, help="tip SHA for --main-tip")
    parser.add_argument("--runs-json", default=None, help="workflow-runs API payload for --main-tip")
    parser.add_argument("--commit-json", default=None, help="commit API payload for --main-tip (SHA and changed files)")
    parser.add_argument("--quiet", action="store_true", help="do not echo command output")
    args = parser.parse_args(list(argv) if argv is not None else None)

    root = Path(args.root).resolve()
    if not (root / "icarus_engine").is_dir():
        print(f"not an Icarus checkout: {root}", file=sys.stderr)
        return 2

    if args.main_tip:
        if not args.branch_sha:
            print("--main-tip needs --branch-sha", file=sys.stderr)
            return 2
        if not args.runs_json:
            print("--main-tip needs --runs-json", file=sys.stderr)
            return 2
        try:
            runs = json.loads(Path(args.runs_json).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"could not read {args.runs_json}: {exc}", file=sys.stderr)
            return 2
        changed = None
        if args.commit_json:
            try:
                commit = json.loads(Path(args.commit_json).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                print(f"could not read {args.commit_json}: {exc}", file=sys.stderr)
                return 2
            changed = _tip_commit_paths(commit, args.branch_sha)
        state, problems = check_main_tip(args.branch_sha, runs, changed)
        if state == "verified":
            print(f"main tip {args.branch_sha[:8]} is verified by a successful verify run")
            return 0
        if state == "exempt":
            print(f"main tip {args.branch_sha[:8]} needs no code verification: {problems[0]}")
            return 0
        if state == "pending":
            print(f"main tip {args.branch_sha[:8]} has a verify run in progress; not an alarm")
            return 0
        for problem in problems:
            print(f"main tip: {problem}", file=sys.stderr)
        print(
            "Push a commit that runs verify.yml on main, or dispatch it with --ref main.",
            file=sys.stderr,
        )
        return 1

    if args.coverage_audit:
        problems = audit_routing(CHUNKS, discover_test_files(root))
        for problem in problems:
            print(f"routing: {problem}", file=sys.stderr)
        if problems:
            return 2
        files = discover_test_files(root)
        note = catch_all_note(CHUNKS, files)
        if note:
            print(f"routing: {note}", file=sys.stderr)
            return 2
        print(f"routing: {len(files)} test files, every one claimed exactly once")
        for chunk in CHUNKS:
            if chunk.runner != "ubuntu-latest":
                print(f"routing: {chunk.name} on {chunk.runner} owns {', '.join(chunk.patterns)}")
        for name, owner in sorted(EXCLUDED_TEST_FILES.items()):
            print(f"routing: excluded {name} ({owner})")
        return 0

    if args.list_chunks:
        print(json.dumps(matrix(CHUNKS, root), indent=2, sort_keys=True))
        return 0

    if args.github_matrix:
        print("chunks=" + json.dumps(matrix(CHUNKS, root), separators=(",", ":")))
        return 0

    if args.verify_docs:
        paths = args.docs_path or ["docs/agent-handoffs"]
        notes: list[str] = []
        code, problems = verify_docs(root, paths, None if args.quiet else notes)
        for note in notes:
            print(note)
        for problem in problems:
            print(problem, file=sys.stderr)
        return code

    if args.assemble:
        out = _assemble_out(Path(args.assemble), args.out)
        summary = Path(args.summary) if args.summary else None
        code, assembled = assemble(Path(args.assemble), out, summary_path=summary)
        verdict = assembled["verdict"]
        print(
            f"verify: {'verified' if verdict['passed'] else 'NOT verified'} "
            f"({len(assembled['chunks'])} chunk(s), {len(verdict['problems'])} problem(s))"
        )
        for problem in verdict["problems"]:
            print(f"  {problem}", file=sys.stderr)
        return code

    names = args.chunk or [chunk.name for chunk in CHUNKS]
    unknown = [name for name in names if name not in CHUNKS_BY_NAME]
    if unknown:
        print(f"unknown chunk(s): {', '.join(unknown)}", file=sys.stderr)
        print(f"known: {', '.join(CHUNKS_BY_NAME)}", file=sys.stderr)
        return 2

    receipt_dir = Path(args.receipt_dir)
    failed: list[str] = []
    for name in names:
        chunk = CHUNKS_BY_NAME[name]
        print(f"== {chunk.name}: {chunk.description} (budget {chunk.timeout_s // 60}m)")
        receipt = run_chunk(chunk, root, receipt_dir, echo=not args.quiet)
        status = receipt["status"]
        detail = receipt.get("skip_reason") or f"{receipt['duration_s']:.1f}s"
        print(f"== {chunk.name}: {status} - {detail}")
        if status not in ("passed", "skipped"):
            failed.append(chunk.name)

    if len(names) == len(CHUNKS) and not args.chunk:
        # A local full run gets the same folded verdict CI consumes.
        out = _assemble_out(receipt_dir, args.out)
        code, assembled = assemble(receipt_dir, out)
        verdict = "verified" if assembled["verdict"]["passed"] else "NOT verified"
        if assembled.get("dirty"):
            where = "uncommitted tree"
        elif assembled.get("dirty") is None:
            where = "working-tree cleanliness unknown"
        else:
            where = f"commit {assembled.get('commit') or 'unknown'}"
        print(f"== receipt: {out} ({verdict}, {where})")
        return code
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
