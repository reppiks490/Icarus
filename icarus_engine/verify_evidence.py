"""Evidence for what a verify chunk actually executed.

``icarus_engine/verify.py`` used to take a chunk's verdict from pytest's exit code
alone.  Two honest runs exit 0 while proving nothing: a claimed file that collects
no tests at all, and a run in which every test skips or is an expected failure.
pytest already records what it did in its JUnit report, so the receipt is built
from that report instead of from the exit status.

This module is deliberately dependency-free and imports nothing from the runner:
the gate must not be able to mask a failure it exists to report.  ``verify.py``
imports it to require execution evidence before booking a pytest chunk as passed.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence
import xml.etree.ElementTree as ET

#: pytest writes its report here; the chunk recipe passes this name under {tmp}.
JUNIT_NAME = "junit.xml"


def file_for(classname: str, file_attr: str | None, known: Sequence[str]) -> str:
    """Map a JUnit testcase back to the file it came from.

    pytest >= 9 omits the ``file`` attribute, so the module part of ``classname`` is
    matched against the files the chunk claims.  A class-scoped case therefore lands
    on its module instead of inventing a directory per test class, and a case from a
    file the chunk never claimed keeps its derived path so it cannot be mistaken for
    one of them.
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


def executed_from_junit(path: Path, known: Sequence[str]) -> dict[str, Any] | None:
    """Per-file counts of what actually ran, or None when there is no report to read."""
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError):
        return None
    files: dict[str, dict[str, int]] = {}
    for case in tree.iter("testcase"):
        name = file_for(case.get("classname") or "", case.get("file"), known)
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


def merge_executed(reports: Sequence[dict[str, Any] | None]) -> dict[str, Any] | None:
    """Merge per-command JUnit counts; a later report never replaces an earlier one."""
    valid = [report for report in reports if isinstance(report, dict)]
    if not valid:
        return None
    files: dict[str, dict[str, int]] = {}
    for report in valid:
        for name, row in (report.get("files") or {}).items():
            if not isinstance(row, dict):
                continue
            target = files.setdefault(name, {"tests": 0, "passed": 0, "skipped": 0, "failed": 0})
            for key in target:
                target[key] += int(row.get(key) or 0)
    return {
        "tests": sum(row["tests"] for row in files.values()),
        "passed": sum(row["passed"] for row in files.values()),
        "skipped": sum(row["skipped"] for row in files.values()),
        "failed": sum(row["failed"] for row in files.values()),
        "files": files,
    }


def execution_problem(routed: Sequence[str], executed: dict[str, Any] | None) -> str | None:
    """Why a chunk that exited 0 still did not verify the files it claims."""
    if not isinstance(executed, dict):
        return (
            "pytest wrote no JUnit report, so which tests actually ran cannot be "
            "checked; refusing to book this chunk as passed"
        )
    counts = executed.get("files") or {}
    missing = sorted(name for name in routed if name not in counts)
    if missing:
        return (
            "claimed file(s) executed no tests: "
            + ", ".join(missing)
            + " (a file that contributes nothing to the run is not verified by it)"
        )
    if not executed.get("passed"):
        return (
            f"no test executed: {executed.get('tests', 0)} collected, "
            f"{executed.get('skipped', 0)} skipped, {executed.get('failed', 0)} failed; "
            "a chunk where every test skips or xfails verified nothing"
        )
    return None


def unrecorded_files(files: Sequence[str], commands: Sequence[dict[str, Any]]) -> list[str]:
    """Claimed files that no recorded argv names.

    A command with no ``argv`` names nothing and therefore backs nothing, which is
    the point: a receipt must be able to show the command that covered each file it
    claims, not merely a status field.
    """
    named = {token for command in commands for token in (command.get("argv") or [])}
    return sorted(name for name in files if name not in named)
