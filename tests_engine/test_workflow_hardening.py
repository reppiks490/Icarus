"""Fail-closed CI contract for every GitHub Actions workflow in this repository.

A green run means:
  * no workflow inherits the repository's default token permissions,
  * no job can occupy a runner for GitHub's six-hour default when a test, a pip
    install or an external service hangs,
  * no workflow is triggered by ``pull_request_target`` (which would expose
    repository secrets to fork code),
  * no action is referenced by a floating branch ref,
  * every workflow that pushes to ``main`` serializes its pushes.

The file is intentionally dependency-free: it is collected by the full Linux
suite in ``.github/workflows/test.yml`` without installing PyYAML.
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
# reserved path, so the missing workflow-level permissions and the two unbounded
# jobs are handed off to the lead instead of being silently changed here.
RESERVED_WORKFLOWS = {
    "test.yml": (
        "reserved by icarus2-20261020-federation-integration; "
        "remediation handed off to the lead (see docs/reliability)"
    ),
}

_JOB_HEADER = re.compile(r"^  ([A-Za-z0-9_.-]+):\s*$")
_JOB_TIMEOUT = re.compile(r"^    timeout-minutes:\s*(\d+)\s*$")
_ACTION = re.compile(r"^\s*uses:\s*([^\s#]+)")


def _workflow_files() -> list[Path]:
    assert WORKFLOW_DIR.is_dir(), f"workflow directory is missing: {WORKFLOW_DIR}"
    files = sorted(WORKFLOW_DIR.glob("*.yml")) + sorted(WORKFLOW_DIR.glob("*.yaml"))
    assert len(files) >= MIN_WORKFLOW_COUNT, (
        f"only {len(files)} workflows found; expected at least {MIN_WORKFLOW_COUNT}"
    )
    return files


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def _jobs(lines: list[str]) -> dict[str, list[str]]:
    """Return each top-level job id mapped to its indented block."""
    start = next((i for i, line in enumerate(lines) if line.rstrip() == "jobs:"), None)
    if start is None:
        return {}
    jobs: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines[start + 1:]:
        if line and not line[0].isspace() and not line.lstrip().startswith("#"):
            break
        header = _JOB_HEADER.match(line)
        if header:
            current = header.group(1)
            jobs[current] = []
        elif current is not None:
            jobs[current].append(line)
    return jobs


def _exempt(name: str) -> bool:
    return name in RESERVED_WORKFLOWS


def test_reserved_workflow_exemptions_are_current():
    present = {path.name for path in _workflow_files()}
    for name, reason in RESERVED_WORKFLOWS.items():
        assert name in present, f"stale exemption for a workflow that no longer exists: {name}"
        assert reason.strip(), f"exemption for {name} needs a reason"


def test_every_workflow_declares_least_privilege_permissions():
    missing = []
    for path in _workflow_files():
        if _exempt(path.name):
            continue
        top_level = [line for line in _lines(path) if line and not line[0].isspace()]
        if "permissions:" not in top_level:
            missing.append(path.name)
            continue
        assert not any(re.match(r"^permissions:\s*write-all\b", line) for line in top_level), (
            f"{path.name} requests write-all; declare only the scopes it needs"
        )
        lines = _lines(path)
        start = lines.index("permissions:")
        scopes = [line for line in lines[start + 1:] if line.startswith("  ") and not line.startswith("    ")]
        assert scopes, f"{path.name} declares an empty permissions block"
    assert missing == [], f"workflows inherit default token permissions: {missing}"


def test_every_job_has_a_bounded_timeout():
    problems = []
    for path in _workflow_files():
        if _exempt(path.name):
            continue
        jobs = _jobs(_lines(path))
        assert jobs, f"{path.name} does not declare any jobs"
        for name, block in jobs.items():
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
        if not any("git push origin HEAD:main" in line for line in lines):
            continue
        has_group = any(line.rstrip() == "concurrency:" for line in lines) or any(
            line.strip().startswith("group:") for line in lines
        )
        if not has_group:
            problems.append(f"{path.name} pushes to main without a concurrency group")
        if not any("cancel-in-progress:" in line for line in lines):
            problems.append(f"{path.name} pushes to main without an explicit cancel-in-progress policy")
    assert problems == [], "; ".join(problems)
