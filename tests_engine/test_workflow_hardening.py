"""Fail-closed CI contract for every GitHub Actions workflow in this repository.

A green run means:
  * every non-exempt workflow declares its own token permissions (test.yml is
    the documented reserved exemption),
  * no job can occupy a runner for GitHub's six-hour default when a test, a pip
    install or an external service hangs,
  * no workflow or job can obtain a write-scoped token unless it pushes to main,
  * no workflow reachable from a pull request can obtain a write-scoped token,
  * no multi-OS matrix gate hides one platform's failure behind another's,
  * no pull-request workflow leaves the checkout token in ``.git/config`` where
    the code under test can read it,
  * no workflow is triggered by ``pull_request_target`` (which would expose
    repository secrets to fork code),
  * no action is referenced by a floating branch ref,
  * every workflow that pushes to ``main`` serializes its pushes and exits
    cleanly when the generated diff is empty (an hourly no-op is not a failure).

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
RESERVED_CHECKOUT_EXEMPTIONS = {
    "test.yml": "reserved by icarus2-20261020-federation-integration; see docs/reliability handoff H1",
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


def _mapping_blocks(lines: list[str], key: str) -> list[list[str]]:
    """Return the lines under every ``key:`` mapping, top-level or job-level."""
    target = f"{key}:"
    blocks: list[list[str]] = []
    index = 0
    while index < len(lines):
        line = _strip_comment(lines[index])
        if line.strip() != target:
            index += 1
            continue
        base_indent = _indent(lines[index])
        block: list[str] = []
        index += 1
        while index < len(lines):
            nested = _strip_comment(lines[index])
            if nested and _indent(lines[index]) <= base_indent:
                break
            block.append(lines[index])
            index += 1
        blocks.append(block)
    return blocks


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


def _triggers(lines: list[str]) -> set[str]:
    """Return the event names under the top-level ``on:`` key."""
    for index, line in enumerate(lines):
        stripped = _strip_comment(line)
        if _indent(line) != 0 or not stripped.startswith("on:"):
            continue
        inline = stripped[3:].strip()
        if inline:
            if inline.startswith("["):
                return {
                    part.strip().strip("'\"")
                    for part in inline.strip("[]").split(",")
                    if part.strip()
                }
            # ``on: pull_request`` is a valid scalar form.
            return {inline.strip("'\"")}
        events: set[str] = set()
        for following in lines[index + 1:]:
            text = _strip_comment(following)
            if not text:
                continue
            if _indent(following) == 0:
                break
            events.add(text.strip().split(":", 1)[0].strip())
        return events
    return set()


def _job_spans(lines: list[str]) -> list[tuple[str, int, int]]:
    """Return ``(name, start, end)`` for every job, including its line range."""
    start = next(
        (i for i, line in enumerate(lines) if _strip_comment(line) == "jobs:"), None
    )
    if start is None:
        return []
    child_indent = next(
        (_indent(line) for line in lines[start + 1:] if _strip_comment(line)), None
    )
    if child_indent is None:
        return []
    spans: list[tuple[str, int, int]] = []
    current: str | None = None
    block_start = None
    for index in range(start + 1, len(lines)):
        text = _strip_comment(lines[index])
        if not text:
            continue
        if _indent(lines[index]) == 0:
            break
        header = _JOB.match(text)
        if _indent(lines[index]) == child_indent and header:
            if current is not None:
                spans.append((current, block_start, index))
            current = header.group(2).strip("\"'")
            block_start = index
    if current is not None:
        spans.append((current, block_start, len(lines)))
    return spans


def _checkout_steps(lines: list[str]):
    """Yield ``(index, block)`` for every ``actions/checkout`` step body."""
    for index, line in enumerate(lines):
        match = re.match(r"^(\s*)(-\s+)?uses:\s*actions/checkout@", _strip_comment(line))
        if not match:
            continue
        step_indent = len(match.group(1)) if match.group(2) else max(0, len(match.group(1)) - 2)
        block = []
        for following in lines[index + 1:]:
            if _strip_comment(following) and _indent(following) <= step_indent:
                break
            block.append(following)
        yield index, block


def _excludes_pull_request(block: list[str]) -> bool:
    """True when a job-level ``if:`` can only run outside pull requests."""
    for line in block:
        text = line.strip()
        if not text.startswith("if:") or "github.event_name" not in text:
            continue
        if "pull_request" in text:
            if "!=" in text or "! " in text:
                return True
            # ``== 'pull_request'`` (including an OR with other events) does not
            # exclude PR runs, so keep looking at any later if-line.
            continue
        if "contains(github.event_name," in text and "pull" not in text:
            # ``contains(github.event_name, 'push')`` is equally push-only.
            return True
        if "==" in text:
            # ``github.event_name == 'push'`` (or schedule/workflow_dispatch)
            # can never be a pull_request run.
            return True
    return False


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
    for name, reason in RESERVED_CHECKOUT_EXEMPTIONS.items():
        assert name in present, f"stale checkout exemption for a missing workflow: {name}"
        assert reason.strip(), f"checkout exemption for {name} needs a reason"
        lines = _lines(WORKFLOW_DIR / name)
        if {"pull_request", "pull_request_target"} & _triggers(lines):
            steps = [block for _index, block in _checkout_steps(lines)]
            assert steps, f"{name} no longer checks out code; delete its stale exemption"
            assert not all(
                any("persist-credentials: false" in line for line in block)
                for block in steps
            ), f"{name} now disables checkout credential persistence; delete its stale exemption"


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


def test_pull_request_workflows_cannot_reach_write_tokens():
    problems = []
    for path in _workflow_files():
        lines = _lines(path)
        if not ({"pull_request", "pull_request_target"} & _triggers(lines)):
            continue
        top_level = sorted({
            name
            for width, _inline, scopes in _permissions_entries(lines)
            if width == 0
            for name, access in scopes.items()
            if access == "write"
        })
        if top_level:
            problems.append(f"{path.name} grants workflow-level write {top_level} to pull requests")
        for job, block in _jobs(lines).items():
            writes = sorted({
                name
                for _width, _inline, scopes in _permissions_entries(block)
                for name, access in scopes.items()
                if access == "write"
            })
            if not writes:
                continue
            if not _excludes_pull_request(block):
                problems.append(
                    f"{path.name}:{job} can run on a pull request with write {writes}"
                )
    assert problems == [], "; ".join(problems)


def test_matrix_gates_do_not_hide_failures():
    problems = []
    for path in _workflow_files():
        for job, block in _jobs(_lines(path)).items():
            if not any(_strip_comment(line).strip().startswith("matrix:") for line in block):
                continue
            if not any(
                re.match(r"^\s*fail-fast:\s*false\s*$", _strip_comment(line))
                for line in block
            ):
                problems.append(f"{path.name}:{job} matrix defaults to fail-fast: true")
    assert problems == [], "matrix gates hide platform failures: " + "; ".join(problems)


def test_pull_request_workflows_do_not_persist_checkout_credentials():
    problems = []
    for path in _workflow_files():
        if path.name in RESERVED_CHECKOUT_EXEMPTIONS:
            continue
        lines = _lines(path)
        if not ({"pull_request", "pull_request_target"} & _triggers(lines)):
            continue
        skipped: set[int] = set()
        for _job, start, end in _job_spans(lines):
            if _excludes_pull_request(lines[start + 1:end]):
                skipped.update(range(start, end))
        for index, block in _checkout_steps(lines):
            if index in skipped:
                continue
            if not any("persist-credentials: false" in _strip_comment(line) for line in block):
                problems.append(
                    f"{path.name}:{index + 1} leaves the checkout token readable by pull-request code"
                )
    assert problems == [], "; ".join(problems)


def test_main_writing_workflows_exit_cleanly_on_an_empty_diff():
    problems = []
    for path in _workflow_files():
        lines = _lines(path)
        if not any(_PUSH_MAIN.search(line) for line in lines):
            continue
        guarded = any(
            "git diff --cached --quiet" in line or "git diff --quiet" in line
            for line in lines
        )
        if not guarded:
            problems.append(
                f"{path.name} fails its main push when the generated diff is empty"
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
        concurrency = _mapping_blocks(lines, "concurrency")
        if not concurrency:
            problems.append(f"{path.name} pushes to main without a concurrency block")
            continue
        for block in concurrency:
            if not any(line.strip().startswith("group:") for line in block):
                problems.append(f"{path.name} has a concurrency block without a group")
            policies = [
                _strip_comment(line).split(":", 1)[1].strip().lower()
                for line in block
                if _strip_comment(line).strip().startswith("cancel-in-progress:")
            ]
            if not policies:
                problems.append(
                    f"{path.name} has a concurrency block without an explicit cancel-in-progress policy"
                )
            elif any(policy != "false" for policy in policies):
                problems.append(
                    f"{path.name} can cancel an in-flight main push; cancel-in-progress must be false"
                )
    assert problems == [], "; ".join(problems)


def test_acceptance_gate_retains_pending_runs():
    blocks = _mapping_blocks(
        _lines(WORKFLOW_DIR / "live-engine-federation-gate.yml"), "concurrency"
    )
    assert len(blocks) == 1, "the acceptance gate must declare exactly one concurrency block"
    block = blocks[0]
    assert any(_strip_comment(line).strip().lower() == "cancel-in-progress: false" for line in block)
    assert any(_strip_comment(line).strip().lower() == "queue: max" for line in block), (
        "the acceptance gate must retain pending runs instead of replacing them"
    )


def test_trigger_parser_accepts_scalar_and_list_forms():
    # ``on: pull_request`` and ``on: [push, pull_request]`` are valid YAML; a
    # parser that only understands the block form silently sees no triggers,
    # which used to let a write-scoped workflow pass the PR checks.
    assert _triggers(["on: pull_request"]) == {"pull_request"}
    assert _triggers(["on: [push, pull_request]"]) == {"push", "pull_request"}
    assert _triggers(["on:", "  push:", "  pull_request:"]) == {"push", "pull_request"}


def test_pr_exclusion_recognises_positive_non_pr_conditions():
    # ``github.event_name == 'push'`` can never run on a pull request, so a
    # job guarded that way is not PR-reachable; an equality to pull_request is.
    assert _excludes_pull_request(["    if: github.event_name == 'push'"])
    assert _excludes_pull_request(["    if: github.event_name != 'pull_request'"])
    assert _excludes_pull_request(["    if: contains(github.event_name, 'push')"])
    assert not _excludes_pull_request(["    if: contains(github.event_name, 'pull_request')"])
    assert not _excludes_pull_request(["    if: github.event_name == 'pull_request'"])
    assert not _excludes_pull_request([
        "    if: github.event_name == 'push' || github.event_name == 'pull_request'"
    ])


def test_job_spans_follow_the_declared_child_indent():
    # The span parser must agree with the job parser for non-2-space files.
    lines = ["jobs:", "    build:", "        timeout-minutes: 5"]
    assert [name for name, _start, _end in _job_spans(lines)] == ["build"]
