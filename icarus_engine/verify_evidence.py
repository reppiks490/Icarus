"""Evidence for what a verify chunk actually executed.

``icarus_engine/verify.py`` used to take a chunk's verdict from pytest's exit code
alone.  Two honest runs exit 0 while proving nothing: a claimed file that collects
no tests at all, and a run in which every test skips or is an expected failure.
pytest already records what it did in its JUnit report, so the receipt is built
from that report instead of from the exit status.

This module is deliberately dependency-free and imports nothing from the runner:
the gate must not be able to mask a failure it exists to report. ``verify_compare``
uses it to validate persisted execution evidence before comparing local runs.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence
import xml.etree.ElementTree as ET

#: pytest writes its report here; the chunk recipe passes this name under {tmp}.
JUNIT_NAME = "junit.xml"
COUNT_FIELDS = ("tests", "passed", "skipped", "failed")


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
        # Keep an unmapped case under the empty key. Dropping it could hide a
        # failure behind an otherwise passing report; validation rejects that key.
        row = files.setdefault(name, {"tests": 0, "passed": 0, "skipped": 0, "failed": 0})
        row["tests"] += 1
        # A skipped test can still fail during teardown. The error must win.
        if case.find("failure") is not None or case.find("error") is not None:
            row["failed"] += 1
        elif case.find("skipped") is not None:
            row["skipped"] += 1
        else:
            row["passed"] += 1
    return {
        "tests": sum(row["tests"] for row in files.values()),
        "passed": sum(row["passed"] for row in files.values()),
        "skipped": sum(row["skipped"] for row in files.values()),
        "failed": sum(row["failed"] for row in files.values()),
        "files": files,
    }


def _count_problem(counts: Any, label: str) -> str | None:
    """Reject malformed or internally contradictory count evidence."""
    if not isinstance(counts, dict):
        return f"JUnit {label} counts are not an object"
    for key in COUNT_FIELDS:
        value = counts.get(key)
        # bool is an int subclass, but is not a measured test count.
        if type(value) is not int or value < 0:
            return f"JUnit {label} count {key!r} must be a nonnegative integer"
    if counts["tests"] != counts["passed"] + counts["skipped"] + counts["failed"]:
        return f"JUnit {label} counts do not add up to the recorded test total"
    return None


def execution_problem(routed: Sequence[str], executed: dict[str, Any] | None) -> str | None:
    """Why a zero-exit run still did not verify the files it claims.

    Counts may come from a persisted receipt rather than directly from the XML
    parser. Validate their shape and arithmetic before trusting the pass total.
    """
    if not isinstance(executed, dict):
        return (
            "pytest wrote no JUnit report, so which tests actually ran cannot be "
            "checked; refusing to book this chunk as passed"
        )
    problem = _count_problem(executed, "total")
    if problem:
        return problem
    counts = executed.get("files")
    if not isinstance(counts, dict):
        return "JUnit per-file counts are not an object"
    for name, row in counts.items():
        if not isinstance(name, str) or not name:
            return "JUnit contains a testcase that could not be mapped to a file"
        problem = _count_problem(row, f"file {name!r}")
        if problem:
            return problem
        if row["tests"] == 0:
            return f"claimed file {name!r} executed no tests"
    missing = sorted(name for name in routed if name not in counts)
    if missing:
        return (
            "claimed file(s) executed no tests: "
            + ", ".join(missing)
            + " (a file that contributes nothing to the run is not verified by it)"
        )
    unexpected = sorted(name for name in counts if name not in routed)
    if unexpected:
        return "JUnit records unclaimed file(s): " + ", ".join(unexpected)
    for key in COUNT_FIELDS:
        if executed[key] != sum(row[key] for row in counts.values()):
            return f"JUnit total count {key!r} disagrees with its per-file counts"
    if executed["failed"]:
        return (
            f"JUnit records {executed['failed']} failed test(s); "
            "a successful process exit cannot override failed test evidence"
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
