"""The two install paths for the fastapi/opentelemetry stack must share one cap.

requirements.txt serves the Vercel edge entrypoint and the ``bridge`` extra
serves the local engine. fastapi 0.165.x calls opentelemetry's get_logger()
positionally, which 1.46.0 rejects, so both manifests carry the same upper
bound below 1.46; if only one keeps it, that path floats back onto the broken
release.

This compares what the manifests declare, not what pip resolves: a fastapi
that one day required >=1.46 itself would still pass here. The ceiling lives
in requirements.txt, the ``bridge`` extra and ``CAP`` below — raise all three
together, then re-run this suite against the release that was broken.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import Version

REPO_ROOT = Path(__file__).resolve().parents[1]
PIN = "opentelemetry-api"
CAP = Version("1.46")
WORKING = "1.45.3"


def _pin_specifier(source: str, entries: list[str]) -> SpecifierSet | None:
    found = [requirement for requirement in map(Requirement, entries) if requirement.name == PIN]
    if not found:
        return None
    specifiers = {requirement.specifier for requirement in found}
    if len(specifiers) > 1:
        listed = ", ".join(sorted(str(specifier) for specifier in specifiers))
        raise AssertionError(f"{source} pins opentelemetry-api more than once and the pins disagree: {listed}")
    return specifiers.pop()


def _requirements_pin() -> SpecifierSet | None:
    text = (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8")
    entries = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if line and not line.startswith("-"):  # skip blank lines, comment only, pip options
            entries.append(line)
    return _pin_specifier("requirements.txt", entries)


def _bridge_pin() -> SpecifierSet | None:
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    table = re.search(r"(?m)^\[project\.optional-dependencies\]\s*$", text)
    if table is None:
        raise AssertionError("pyproject.toml no longer has a [project.optional-dependencies] table")
    array = re.compile(r"(?m)^bridge\s*=\s*\[").search(text, table.end())
    if array is None:
        raise AssertionError("the bridge extra is gone from pyproject.toml")
    start = array.end() - 1
    depth = 0
    for closing in range(start, len(text)):
        if text[closing] == "[":
            depth += 1
        elif text[closing] == "]":
            depth -= 1
            if depth == 0:
                literal = text[start : closing + 1]
                break
    else:
        raise AssertionError("the bridge extra array in pyproject.toml is not closed")
    try:  # tomllib is 3.11-only and the project supports 3.10
        entries = ast.literal_eval(literal)
    except (SyntaxError, ValueError) as error:
        raise AssertionError(f"cannot read the bridge extra as a list of strings: {literal!r}") from error
    return _pin_specifier("the bridge extra", entries)


def _pins() -> list[tuple[str, SpecifierSet]]:
    edge = _requirements_pin()
    bridge = _bridge_pin()
    if edge is None:
        raise AssertionError("requirements.txt no longer pins opentelemetry-api; the Vercel edge path would float")
    if bridge is None:
        raise AssertionError("the bridge extra no longer pins opentelemetry-api; local engine installs would float")
    return [("requirements.txt", edge), ("the bridge extra", bridge)]


def test_both_install_paths_pin_the_same_opentelemetry_api_specifier():
    (edge_source, edge), (bridge_source, bridge) = _pins()
    assert edge == bridge, f"{edge_source} pins opentelemetry-api{edge} but {bridge_source} pins {bridge}"


def test_opentelemetry_api_cap_excludes_1_46_and_still_admits_1_45():
    for source, specifier in _pins():
        assert not specifier.contains("1.46.0"), f"{source} admits 1.46.0, where fastapi's get_logger() call breaks"
        assert specifier.contains(WORKING), f"{source} no longer admits {WORKING}"
        caps = [item for item in specifier if item.operator == "<" and Version(item.version) == CAP]
        assert caps, f"{source} must keep a <1.46 upper bound, not {specifier}"
