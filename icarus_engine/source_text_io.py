"""Source policy for deterministic text I/O across every operational root.

Windows resolves text files and subprocess streams through the active code
page. Production code must therefore pin a literal UTF-8 encoding instead of
relying on the locale. This module is the single authority for that rule: the
test suite scans the tree with it, and any future CI or federation consumer can
reuse :func:`scan` without depending on pytest.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

PRODUCTION_ROOTS = (
    "app.py",
    "automation_intelligence",
    "icarus_agent",
    "icarus_bridge",
    "icarus_control",
    "icarus_engine",
    "icarus_futures",
    "icarus_mobile_gateway",
    "icarus_plant",
    "scripts",
    "tools",
)
UTF8_NAMES = frozenset({"utf-8", "utf8", "utf-8-sig", "utf8-sig"})
TEXT_METHODS = frozenset({"read_text", "write_text"})
SUBPROCESS_CALLS = frozenset({"run", "call", "check_call", "check_output", "Popen"})


@dataclass(frozen=True)
class Exemption:
    """A single reserved call whose encoding is supplied indirectly."""

    path: str
    call: str
    marker: str
    reason: str


# Exemptions are call-scoped, never file-scoped: every other call in the same
# reserved module is still checked.
EXEMPTIONS = (
    Exemption(
        path="icarus_engine/server.py",
        call="read_text",
        marker="propfirm-rules.json",
        reason=(
            "reserved by the active MFFU/Vercel sessions; remove this exception "
            "when the reservation is released"
        ),
    ),
    Exemption(
        path="icarus_engine/brain.py",
        call="os.fdopen",
        marker="**options",
        reason=(
            "reserved by the active fabric-realization session; encoding is "
            "supplied through the UTF-8 options mapping above the call"
        ),
    ),
)


@dataclass(frozen=True)
class Violation:
    path: str
    line: int
    call: str
    reason: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.call}: {self.reason}"


def _literal_utf8(node: ast.AST | None) -> bool:
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.lower() in UTF8_NAMES
    )


def _keyword(call: ast.Call, name: str) -> ast.AST | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _encoding(call: ast.Call, positional: int | None) -> ast.AST | None:
    value = _keyword(call, "encoding")
    if value is not None:
        return value
    if positional is not None and len(call.args) > positional:
        return call.args[positional]
    return None


def _text_mode(call: ast.Call, mode_index: int) -> bool:
    if len(call.args) <= mode_index:
        return True
    mode = call.args[mode_index]
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
        return "b" not in mode.value
    # A dynamic mode cannot prove binary intent, so require an encoding.
    return True


def _call_kind(call: ast.Call) -> tuple[str, int | None, int | None] | None:
    """Return ``(kind, text-mode index, encoding index)`` for a text call."""
    target = call.func
    if isinstance(target, ast.Name):
        if target.id == "open":
            return "open", 1, 3
        if target.id == "TextIOWrapper":
            return "TextIOWrapper", None, None
        return None
    if not isinstance(target, ast.Attribute):
        return None
    name = target.attr
    if name == "TextIOWrapper":
        return "TextIOWrapper", None, None
    if name in TEXT_METHODS:
        return name, None, 0 if name == "read_text" else 1
    if name == "open" and isinstance(target.value, ast.Name):
        if target.value.id == "io":
            return "io.open", 1, 3
        if target.value.id == "codecs":
            return "codecs.open", 1, 3
    if (
        name == "open"
        and isinstance(target.value, ast.Call)
        and isinstance(target.value.func, ast.Name)
        and target.value.func.id == "Path"
    ):
        return "Path.open", 0, 2
    if name == "fdopen" and isinstance(target.value, ast.Name) and target.value.id == "os":
        return "os.fdopen", 1, 3
    if name in SUBPROCESS_CALLS:
        text = _keyword(call, "text")
        universal = _keyword(call, "universal_newlines")
        text_mode = universal is not None or (
            text is not None
            and not (isinstance(text, ast.Constant) and text.value is False)
        )
        if text_mode:
            return "subprocess", None, None
    return None


def inspect_source(path: str, source: str) -> list[Violation]:
    """Return every locale-dependent text-I/O call in ``source``."""
    violations: list[Violation] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        kind = _call_kind(node)
        if kind is None:
            continue
        call, mode_index, encoding_index = kind
        if mode_index is not None and not _text_mode(node, mode_index):
            continue
        if not _literal_utf8(_encoding(node, encoding_index)):
            violation = Violation(
                path=path,
                line=node.lineno,
                call=call,
                reason="text I/O must pin a literal UTF-8 encoding",
            )
            if not _is_exempt(violation, node):
                violations.append(violation)
    return violations


def _is_exempt(violation: Violation, call: ast.Call) -> bool:
    rendered = ast.unparse(call)
    return any(
        exemption.path == violation.path
        and exemption.call == violation.call
        and exemption.marker in rendered
        for exemption in EXEMPTIONS
    )


def scan(root: str | Path, roots: Iterable[str] = PRODUCTION_ROOTS) -> list[Violation]:
    """Scan every production module under ``root`` for locale-dependent I/O."""
    base = Path(root)
    violations: list[Violation] = []
    for entry in roots:
        target = base / entry
        candidates = [target] if target.is_file() else sorted(target.rglob("*.py"))
        for path in candidates:
            if "__pycache__" in path.parts:
                continue
            relative = path.relative_to(base).as_posix()
            try:
                source = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                violations.append(
                    Violation(relative, 1, "source", "source is not valid UTF-8")
                )
                continue
            violations.extend(inspect_source(relative, source))
    return violations
