"""Fail-closed CI contract for every GitHub Actions workflow in this repository.

A green run means:
  * no workflow inherits the repository's default token permissions,
  * no job can occupy a runner for GitHub's six-hour default when a test, a pip
    install or an external service hangs,
  * no workflow is triggered by ``pull_request_target`` (which would expose
    repository secrets to fork code),
  * no action is referenced by a floating branch ref,
  * a write-scoped token exists only where the workflow actually pushes to main,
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

_JOB_HEADER = re.compile(r"^  ([A-Za-z0-9_.-]+):\s*$")
_JOB_TIMEOUT = re.compile(r"^    timeout-minutes:\s*(\d+)\s*$")
_ACTION = re.compile(r"^\s*uses:\s*([^\s#]+)")
_WRITE_SCOPE = re.compile(
    r"^\s+(contents|actions|issues|pull-requests|checks|deployments|id-token|packages|"
    r"pages|repository-projects|security-events|statuses|discussions|attestations):\s*write\s*$"
)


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


def _jobs(lines: list[str]) -> dict[str, list[str]]:
    """Return each top-level job id mapped to its indented block."""
    start = next(
        (i for i, line in enumerate(lines) if _strip_comment(line) == "jobs:"), None
    )
    if start is None:
        return {}
    jobs: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines[start + 1:]:
        stripped = _strip_comment(line)
        if line and not line[0].isspace() and not stripped.startswith("#"):
            break
        header = _JOB_HEADER.match(stripped)
        if header:
            current = header.group(1)
            jobs[current] = []
        elif current is not None:
            jobs[current].append(line)
    return jobs


def _top_level(lines: list[str]) -> list[str]:
    return [_strip_comment(line) for line in lines if line and not line[0].isspace()]


def test_reserved_exemptions_are_current():
    present = {path.name for path in _workflow_files()}
    for name, reason in RESERVED_PERMISSION_EXEMPTIONS.items():
        assert name in present, f"stale permission exemption for a missing workflow: {name}"
        assert reason.strip(), f"exemption for {name} needs a reason"
        lines = _lines(WORKFLOW_DIR / name)
        assert "permissions:" not in _top_level(lines), (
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
    missing = []
    for path in _workflow_files():
        if path.name in RESERVED_PERMISSION_EXEMPTIONS:
            continue
        top_level = _top_level(_lines(path))
        if "permissions:" not in top_level:
            missing.append(path.name)
            continue
        assert not any(re.match(r"^permissions:\s*write-all\b", line) for line in top_level), (
            f"{path.name} requests write-all; declare only the scopes it needs"
        )
        lines = _lines(path)
        start = lines.index("permissions:")
        scopes = [
            line for line in lines[start + 1:]
            if line.startswith("  ") and not line.startswith("    ") and _strip_comment(line).strip()
        ]
        assert scopes, f"{path.name} declares an empty permissions block"
    assert missing == [], f"workflows inherit default token permissions: {missing}"


def test_write_scoped_tokens_exist_only_where_main_is_pushed():
    problems = []
    for path in _workflow_files():
        lines = _lines(path)
        write_scopes = sorted({
            match.group(1) for line in lines
            if (match := _WRITE_SCOPE.match(_strip_comment(line)))
        })
        if not write_scopes:
            continue
        if not any("git push origin HEAD:main" in line for line in lines):
            problems.append(f"{path.name} grants write {write_scopes} without pushing to main")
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
        if not any("git push origin HEAD:main" in line for line in lines):
            continue
        has_group = any(line.strip().startswith("group:") for line in lines)
        if not has_group:
            problems.append(f"{path.name} pushes to main without a concurrency group")
        if not any("cancel-in-progress:" in line for line in lines):
            problems.append(f"{path.name} pushes to main without an explicit cancel-in-progress policy")
    assert problems == [], "; ".join(problems)
