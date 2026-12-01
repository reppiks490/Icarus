"""Fail-closed CI contract for every GitHub Actions workflow in this repository.

A green run means:
  * every non-exempt workflow declares its own token permissions (test.yml is
    the documented reserved exemption),
  * no job can occupy a runner for GitHub's six-hour default when a test, a pip
    install or an external service hangs,
  * no workflow or job can obtain a write-scoped token unless it pushes to main,
  * no workflow is triggered by ``pull_request_target`` (which would expose
    repository secrets to fork code),
  * no action is referenced by a floating branch ref,
  * every workflow that pushes to ``main`` serializes its pushes.

The file is intentionally dependency-free: it is collected by the full Linux
suite in ``.github/workflows/test.yml`` without installing PyYAML. It therefore
parses the small, regular structure it needs (top-level keys, ``jobs:`` children,
``permissions:`` block or inline mappings) rather than the whole YAML grammar.
"""
from __future__ import annotations

import re
from pathlib import Path

WORKFLOW_DIR = Path(__file__).resolve().parents[1] / ".github" / "workflows"
MAX_JOB_TIMEOUT_MINUTES = 90
MIN_WORKFLOW_COUNT = 15

# ``.github/workflows/test.yml`` is reserved by coordination session
# ``icarus2-20261020-federation-integration`` (bus ACTIVE.md reservation
# ``reppiks490/Icarus:.github/workflows/test.yml``). This worker must not edit a
# reserved path, so only the exact gaps handed to the lead are exempt. The
# exemption is self-destructing: once the lead adds the guard, the test fails and
# asks for the exemption to be deleted instead of silently widening it.
RESERVED_PERMISSION_EXEMPTIONS = {
    "test.yml": "reserved by icarus2-20261020-federation-integration; see docs/reliability handoff H1",
}
RESERVED_TIMEOUT_EXEMPTIONS = {
    ("test.yml", "engine"): "reserved by icarus2-20261020-federation-integration; see docs/reliability handoff H1",
    ("test.yml", "engine-windows"): "reserved by icarus2-20261020-federation-integration; see docs/reliability handoff H1",
}

_JOB = re.compile(r"^( *)([A-Za-z0-9_.-]+|\"[^\"]+\"|'[^']+'):\s*$")
_JOB_TIMEOUT = re.compile(r"^ *timeout-minutes:\s*(\d+)\s*$")
_ACTION = re.compile(r"^\s*uses:\s*([^\s#]+)")
_PERMISSIONS = re.compile(r"^(\s*)permissions:\s*(.*)$")
_SCOPE = re.compile(r"^\s*([a-z][a-z-]*):\s*(read|write|none)\s*$")
_INLINE_SCOPE = re.compile(r"([a-z][a-z-]*)\s*:\s*(read|write|none)")
_PUSH_MAIN = re.compile(r"\bgit\s+push\b[^\n]*\bmain\b")


def _workflow_files() -> list[Path]:
    assert WORKFLOW_DIR.is_dir(), f"workflow directory is missing: {WORKFLOW_DIR}"
    files = sorted(WORKFLOW_DIR.glob("*.yml")) + sorted(WORKFLOW_DIR.glob("*.yaml"))
    assert len(files) >= MIN_WORKFLOW_COUNT, (
        f"only {len(files)} workflows found; expected at least {MIN_WORKFLOW_COUNT}"
    )
    return files


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def _strip_comment(line: str) -> str:
    return re.sub(r"\s+#.*$", "", line).rstrip()


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _jobs(lines: list[str]) -> dict[str, list[str]]:
    """Map every job under ``jobs:`` to its block, whatever the child indent is."""
    start = next(
        (i for i, line in enumerate(lines) if _strip_comment(line) == "jobs:"), None
    )
    if start is None:
        return {}
    child_indent = None
    for line in lines[start + 1:]:
        stripped = _strip_comment(line)
        if not stripped:
            continue
        if _indent(line) == 0:
            return {}
        child_indent = _indent(line)
        break
    if child_indent is None:
        return {}
    jobs: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines[start + 1:]:
        stripped = _strip_comment(line)
        if not stripped:
            continue
        width = _indent(line)
        if width == 0:
            break
        header = _JOB.match(stripped)
        if width == child_indent and header:
            current = header.group(2).strip("\"'")
            jobs[current] = []
            continue
        if current is not None:
            jobs[current].append(line)
    return jobs


def _permissions_entries(lines: list[str]) -> list[tuple[int, str, dict[str, str]]]:
    """Return ``(indent, inline_value, scopes)`` for every permissions declaration."""
    entries: list[tuple[int, str, dict[str, str]]] = []
    for index, line in enumerate(lines):
        match = _PERMISSIONS.match(_strip_comment(line))
        if not match:
            continue
        width = len(match.group(1))
        inline = match.group(2).strip()
        scopes: dict[str, str] = {}
        if inline.startswith("{") and inline.endswith("}"):
            scopes = dict(_INLINE_SCOPE.findall(inline))
        elif inline == "write-all":
            scopes = {"*": "write-all"}
        elif inline == "":
            for following in lines[index + 1:]:
                text = _strip_comment(following)
                if not text:
                    continue
                if _indent(following) <= width:
                    break
                scope = _SCOPE.match(following)
                if scope:
                    scopes[scope.group(1)] = scope.group(2)
        entries.append((width, inline, scopes))
    return entries


def test_reserved_exemptions_are_current():
    present = {path.name for path in _workflow_files()}
    for name, reason in RESERVED_PERMISSION_EXEMPTIONS.items():
        assert name in present, f"stale permission exemption for a missing workflow: {name}"
        assert reason.strip(), f"exemption for {name} needs a reason"
        entries = _permissions_entries(_lines(WORKFLOW_DIR / name))
        assert not any(width == 0 for width, _inline, _scopes in entries), (
            f"{name} now declares permissions; delete its stale exemption"
        )
    for (name, job), reason in RESERVED_TIMEOUT_EXEMPTIONS.items():
        assert name in present, f"stale timeout exemption for a missing workflow: {name}"
        assert reason.strip(), f"exemption for {name}:{job} needs a reason"
        jobs = _jobs(_lines(WORKFLOW_DIR / name))
        assert job in jobs, f"{name} no longer has job {job}; delete its stale exemption"
        assert not any(_JOB_TIMEOUT.match(line) for line in jobs[job]), (
            f"{name}:{job} now has a timeout; delete its stale exemption"
        )


def test_every_workflow_declares_least_privilege_permissions():
    problems = []
    for path in _workflow_files():
        if path.name in RESERVED_PERMISSION_EXEMPTIONS:
            continue
        entries = _permissions_entries(_lines(path))
        if not any(width == 0 for width, _inline, _scopes in entries):
            problems.append(f"{path.name} inherits the default token permissions")
            continue
        for width, inline, scopes in entries:
            if any(access == "write-all" for access in scopes.values()):
                problems.append(f"{path.name} grants write-all at indent {width}")
            if width == 0 and inline == "" and not scopes:
                problems.append(f"{path.name} has an empty permissions block")
    assert problems == [], "; ".join(problems)


def test_write_scoped_tokens_exist_only_where_main_is_pushed():
    problems = []
    for path in _workflow_files():
        lines = _lines(path)
        write_scopes = sorted({
            name
            for _width, _inline, scopes in _permissions_entries(lines)
            for name, access in scopes.items()
            if access == "write"
        })
        if not write_scopes:
            continue
        if not any(_PUSH_MAIN.search(line) for line in lines):
            problems.append(
                f"{path.name} grants write {write_scopes} without a push to main"
            )
    assert problems == [], "; ".join(problems)


def test_every_job_has_a_bounded_timeout():
    problems = []
    for path in _workflow_files():
        jobs = _jobs(_lines(path))
        assert jobs, f"{path.name} does not declare any jobs"
        for name, block in jobs.items():
            if (path.name, name) in RESERVED_TIMEOUT_EXEMPTIONS:
                continue
            match = next((m for m in (_JOB_TIMEOUT.match(line) for line in block) if m), None)
            if match is None:
                problems.append(f"{path.name}:{name} has no timeout-minutes")
                continue
            value = int(match.group(1))
            if not 1 <= value <= MAX_JOB_TIMEOUT_MINUTES:
                problems.append(
                    f"{path.name}:{name} timeout-minutes={value} outside 1..{MAX_JOB_TIMEOUT_MINUTES}"
                )
    assert problems == [], "unbounded CI jobs: " + "; ".join(problems)


def test_no_workflow_uses_pull_request_target():
    offenders = [
        path.name for path in _workflow_files()
        if any(re.match(r"^\s*pull_request_target:", line) for line in _lines(path))
    ]
    assert offenders == [], f"pull_request_target exposes secrets to fork code: {offenders}"


def test_actions_are_not_referenced_by_floating_branch_refs():
    offenders = []
    for path in _workflow_files():
        for line in _lines(path):
            match = _ACTION.match(line)
            if not match:
                continue
            reference = match.group(1)
            if reference.startswith("./") or reference.startswith("docker://"):
                continue
            ref = reference.rsplit("@", 1)[-1] if "@" in reference else ""
            if ref.lower() in {"main", "master", "latest", "head"}:
                offenders.append(f"{path.name}:{reference}")
    assert offenders == [], f"floating action refs: {offenders}"


def test_main_writing_workflows_serialize_their_pushes():
    problems = []
    for path in _workflow_files():
        lines = _lines(path)
        if not any(_PUSH_MAIN.search(line) for line in lines):
            continue
        if not any(line.strip().startswith("group:") for line in lines):
            problems.append(f"{path.name} pushes to main without a concurrency group")
        if not any("cancel-in-progress:" in line for line in lines):
            problems.append(f"{path.name} pushes to main without an explicit cancel-in-progress policy")
    assert problems == [], "; ".join(problems)
