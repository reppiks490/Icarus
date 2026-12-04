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
UTF8_NAMES = frozenset(
    {"utf-8", "utf8", "utf-8-sig", "utf8-sig", "utf_8", "utf_8_sig"}
)
SUBPROCESS_CALLS = frozenset({"run", "call", "check_call", "check_output", "Popen"})


@dataclass(frozen=True)
class CallSpec:
    """How to find the text mode and encoding arguments for one call family."""

    mode_index: int | None
    encoding_index: int | None


SPECS = {
    "open": CallSpec(mode_index=1, encoding_index=3),
    "io.open": CallSpec(mode_index=1, encoding_index=3),
    "codecs.open": CallSpec(mode_index=1, encoding_index=3),
    "Path.open": CallSpec(mode_index=0, encoding_index=2),
    "os.fdopen": CallSpec(mode_index=1, encoding_index=3),
    "TextIOWrapper": CallSpec(mode_index=None, encoding_index=1),
    "read_text": CallSpec(mode_index=None, encoding_index=0),
    "write_text": CallSpec(mode_index=None, encoding_index=1),
    "subprocess": CallSpec(mode_index=None, encoding_index=None),
}


@dataclass(frozen=True)
class Exemption:
    """A single reserved call whose encoding is supplied indirectly."""

    path: str
    call: str
    reason: str
    marker: str | None = None
    call_repr: str | None = None
    context_marker: str | None = None


# Exemptions are call-scoped, never file-scoped. The brain exemption also
# requires the exact fdopen call and the UTF-8 options mapping in its source
# context, so changing the mapping to another code page revokes the exemption.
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
        call_repr="os.fdopen(descriptor, mode, **options)",
        context_marker='"encoding": "utf-8"',
        reason=(
            "reserved by the active fabric-realization session; encoding is "
            "supplied through the UTF-8 options mapping above the exact call"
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
    if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
        return False
    return node.value.lower().replace("_", "-") in UTF8_NAMES


def _mapping_value(call: ast.Call, name: str) -> ast.AST | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
        if keyword.arg is None and isinstance(keyword.value, ast.Dict):
            for key, value in zip(keyword.value.keys, keyword.value.values):
                if isinstance(key, ast.Constant) and key.value == name:
                    return value
    return None


def _encoding(call: ast.Call, positional: int | None) -> ast.AST | None:
    value = _mapping_value(call, "encoding")
    if value is not None:
        return value
    if positional is not None and len(call.args) > positional:
        return call.args[positional]
    return None


def _text_mode(call: ast.Call, mode_index: int | None) -> bool:
    mode = _mapping_value(call, "mode")
    if mode is None and mode_index is not None and len(call.args) > mode_index:
        mode = call.args[mode_index]
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
        return "b" not in mode.value
    # A missing or dynamic mode cannot prove binary intent, so require an
    # encoding unless the mode is a literal containing "b".
    return True


class _Resolver:
    """Resolve local import aliases and variables assigned from ``Path()``."""

    def __init__(self, tree: ast.AST) -> None:
        self.modules: dict[str, str] = {}
        self.symbols: dict[str, tuple[str, str]] = {}
        self.path_vars: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    self.symbols[alias.asname or alias.name] = (node.module, alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    local = alias.asname or alias.name.split(".", 1)[0]
                    self.modules[local] = alias.name
        for node in ast.walk(tree):
            targets: list[ast.AST] = []
            value = None
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                targets, value = [node.target], node.value
            if value is None or not self._is_path_constructor(value):
                continue
            for target in targets:
                if isinstance(target, ast.Name):
                    self.path_vars.add(target.id)

    def module_of(self, node: ast.AST) -> str | None:
        if isinstance(node, ast.Name):
            return self.modules.get(node.id, node.id)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            base = self.modules.get(node.value.id, node.value.id)
            return f"{base}.{node.attr}"
        return None

    def _is_path_constructor(self, node: ast.AST) -> bool:
        if not isinstance(node, ast.Call):
            return False
        target = node.func
        if isinstance(target, ast.Name):
            if target.id == "Path":
                return True
            return self.symbols.get(target.id) == ("pathlib", "Path")
        return self.module_of(target) == "pathlib.Path"

    def is_path_open(self, call: ast.Call) -> bool:
        target = call.func
        if not isinstance(target, ast.Attribute) or target.attr != "open":
            return False
        receiver = target.value
        if self._is_path_constructor(receiver):
            return True
        return isinstance(receiver, ast.Name) and receiver.id in self.path_vars

    def symbol_of(self, name: str) -> tuple[str, str] | None:
        return self.symbols.get(name)


def _call_kind(call: ast.Call, resolver: _Resolver) -> str | None:
    target = call.func
    if isinstance(target, ast.Name):
        symbol = resolver.symbol_of(target.id)
        if symbol == ("io", "open"):
            return "io.open"
        if symbol == ("codecs", "open"):
            return "codecs.open"
        if symbol == ("os", "fdopen"):
            return "os.fdopen"
        if symbol == ("io", "TextIOWrapper"):
            return "TextIOWrapper"
        if target.id == "open":
            return "open"
        if target.id == "TextIOWrapper":
            return "TextIOWrapper"
        return None
    if not isinstance(target, ast.Attribute):
        return None
    name = target.attr
    if name in {"read_text", "write_text"}:
        return name
    if name == "open":
        if resolver.is_path_open(call):
            return "Path.open"
        module = resolver.module_of(target.value)
        if module == "io":
            return "io.open"
        if module == "codecs":
            return "codecs.open"
        return None
    if name == "fdopen" and resolver.module_of(target.value) == "os":
        return "os.fdopen"
    if name == "TextIOWrapper" and resolver.module_of(target.value) == "io":
        return "TextIOWrapper"
    if name in SUBPROCESS_CALLS:
        text = _mapping_value(call, "text")
        universal = _mapping_value(call, "universal_newlines")
        enabled = universal is not None or (
            text is not None
            and not (isinstance(text, ast.Constant) and text.value is False)
        )
        if enabled:
            return "subprocess"
    return None


def _is_exempt(violation: Violation, call: ast.Call, source: str) -> bool:
    rendered = ast.unparse(call)
    for exemption in EXEMPTIONS:
        if exemption.path != violation.path or exemption.call != violation.call:
            continue
        if exemption.marker is not None and exemption.marker not in rendered:
            continue
        if exemption.call_repr is not None and rendered != exemption.call_repr:
            continue
        if exemption.context_marker is not None and exemption.context_marker not in source:
            continue
        return True
    return False


def inspect_source(path: str, source: str) -> list[Violation]:
    """Return every locale-dependent text-I/O call in ``source``."""
    tree = ast.parse(source)
    resolver = _Resolver(tree)
    violations: list[Violation] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        kind = _call_kind(node, resolver)
        if kind is None:
            continue
        spec = SPECS[kind]
        if not _text_mode(node, spec.mode_index):
            continue
        if _literal_utf8(_encoding(node, spec.encoding_index)):
            continue
        violation = Violation(
            path=path,
            line=node.lineno,
            call=kind,
            reason="text I/O must pin a literal UTF-8 encoding",
        )
        if not _is_exempt(violation, node, source):
            violations.append(violation)
    return violations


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
