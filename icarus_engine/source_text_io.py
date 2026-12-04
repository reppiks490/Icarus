"""Source policy for deterministic text I/O across every operational root.

Windows resolves text files and subprocess streams through the active code
page. Production code must therefore pin a literal UTF-8 encoding instead of
relying on the locale. This module is the single authority for that rule: the
test suite scans the tree with it, and any future CI or federation consumer can
reuse :func:`scan` without depending on pytest.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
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
    "studies",
    "tools",
)
UTF8_NAMES = frozenset(
    {"utf-8", "utf8", "utf-8-sig", "utf8-sig", "utf_8", "utf_8_sig"}
)
SUBPROCESS_CALLS = frozenset({"run", "call", "check_call", "check_output", "Popen"})
PATH_RETURNS = frozenset(
    {"resolve", "absolute", "expanduser", "joinpath", "with_name", "with_suffix", "relative_to"}
)


@dataclass(frozen=True)
class CallSpec:
    """How to find the text mode and encoding arguments for one call family."""

    mode_index: int | None
    encoding_index: int | None


SPECS = {
    "open": CallSpec(mode_index=1, encoding_index=3),
    "io.open": CallSpec(mode_index=1, encoding_index=3),
    "codecs.open": CallSpec(mode_index=1, encoding_index=2),
    "Path.open": CallSpec(mode_index=0, encoding_index=2),
    "os.fdopen": CallSpec(mode_index=1, encoding_index=3),
    "TextIOWrapper": CallSpec(mode_index=None, encoding_index=1),
    "read_text": CallSpec(mode_index=None, encoding_index=0),
    "write_text": CallSpec(mode_index=None, encoding_index=1),
    "subprocess": CallSpec(mode_index=None, encoding_index=None),
    "partial-open": CallSpec(mode_index=None, encoding_index=None),
}


@dataclass(frozen=True)
class Exemption:
    """A single reserved call whose encoding is supplied indirectly."""

    path: str
    call: str
    reason: str
    marker: str | None = None
    call_repr: str | None = None
    utf8_options: bool = False


# Exemptions are call-scoped, never file-scoped. The brain exemption also
# requires the exact fdopen call and an actual UTF-8 options mapping in the
# enclosing function, so a comment or a changed mapping cannot satisfy it.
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
        utf8_options=True,
        reason=(
            "reserved by the active fabric-realization session; encoding is "
            "supplied through the function's UTF-8 options mapping"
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


@dataclass
class _Scope:
    parent: "_Scope | None" = None
    modules: dict[str, str] = field(default_factory=dict)
    symbols: dict[str, tuple[str, str]] = field(default_factory=dict)
    path_vars: set[str] = field(default_factory=set)
    path_classes: set[str] = field(default_factory=set)
    dict_vars: dict[str, ast.Dict] = field(default_factory=dict)
    functions: set[str] = field(default_factory=set)
    children: dict[int, "_Scope"] = field(default_factory=dict)

    def lookup(self, attribute: str, name: str):
        scope: _Scope | None = self
        while scope is not None:
            mapping = getattr(scope, attribute)
            if name in mapping:
                return name if isinstance(mapping, set) else mapping[name]
            scope = scope.parent
        return None


def _literal_utf8(node: ast.AST | None) -> bool:
    if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
        return False
    return node.value.lower().replace("_", "-") in UTF8_NAMES


def _mapping_value(call: ast.Call, name: str, scope: _Scope) -> ast.AST | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
        if keyword.arg is None:
            mapping = keyword.value
            if isinstance(mapping, ast.Name):
                mapping = scope.lookup("dict_vars", mapping.id)
            if isinstance(mapping, ast.Dict):
                for key, value in zip(mapping.keys, mapping.values):
                    if isinstance(key, ast.Constant) and key.value == name:
                        return value
    return None


def _encoding(call: ast.Call, positional: int | None, scope: _Scope) -> ast.AST | None:
    value = _mapping_value(call, "encoding", scope)
    if value is not None:
        return value
    if positional is not None and len(call.args) > positional:
        return call.args[positional]
    return None


def _text_mode(call: ast.Call, mode_index: int | None, scope: _Scope) -> bool:
    mode = _mapping_value(call, "mode", scope)
    if mode is None and mode_index is not None and len(call.args) > mode_index:
        mode = call.args[mode_index]
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
        return "b" not in mode.value
    # A missing or dynamic mode cannot prove binary intent, so require an
    # encoding unless the mode is a literal containing "b".
    return True


def _module_of(node: ast.AST, scope: _Scope) -> str | None:
    if isinstance(node, ast.Name):
        return scope.lookup("modules", node.id) or node.id
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        base = scope.lookup("modules", node.value.id) or node.value.id
        return f"{base}.{node.attr}"
    return None


def _is_path_class(node: ast.AST, scope: _Scope) -> bool:
    if isinstance(node, ast.Name):
        return node.id in scope.path_classes or (
            node.id == "Path" and scope.lookup("symbols", "Path") in {None, ("pathlib", "Path")}
        )
    return _module_of(node, scope) == "pathlib.Path"


def _returns_path(node: ast.AST | None, scope: _Scope) -> bool:
    if node is None:
        return False
    if isinstance(node, ast.Name):
        return node.id in scope.path_vars
    if isinstance(node, ast.Attribute):
        return node.attr == "parent" and _returns_path(node.value, scope)
    if isinstance(node, ast.Subscript):
        target = node.value
        return (
            isinstance(target, ast.Attribute)
            and target.attr == "parents"
            and _returns_path(target.value, scope)
        )
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _returns_path(node.left, scope)
    if isinstance(node, ast.Call):
        if _is_path_class(node.func, scope):
            return True
        target = node.func
        if isinstance(target, ast.Attribute):
            if target.attr in PATH_RETURNS:
                return _returns_path(target.value, scope)
            if target.attr in {"cwd", "home"} and _is_path_class(target.value, scope):
                return True
    return False


def _annotation_is_path(node: ast.AST | None, scope: _Scope) -> bool:
    if node is None:
        return False
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            return _annotation_is_path(ast.parse(node.value, mode="eval").body, scope)
        except SyntaxError:
            return False
    if isinstance(node, ast.Subscript):
        slice_node = node.slice
        if isinstance(slice_node, ast.Tuple):
            return any(_annotation_is_path(item, scope) for item in slice_node.elts)
        return _annotation_is_path(slice_node, scope)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _annotation_is_path(node.left, scope) or _annotation_is_path(node.right, scope)
    return _is_path_class(node, scope)


def _record_assignment(scope: _Scope, target: ast.AST, value: ast.AST | None) -> None:
    if not isinstance(target, ast.Name):
        return
    if value is None:
        return
    name = target.id
    if _returns_path(value, scope):
        scope.path_vars.add(name)
    else:
        scope.path_vars.discard(name)
    if isinstance(value, ast.Dict):
        scope.dict_vars[name] = value
    else:
        scope.dict_vars.pop(name, None)
    if _is_path_class(value, scope):
        scope.path_classes.add(name)
    else:
        scope.path_classes.discard(name)


def _record_import(statement: ast.Import | ast.ImportFrom, scope: _Scope) -> None:
    if isinstance(statement, ast.ImportFrom) and statement.module:
        for alias in statement.names:
            local = alias.asname or alias.name
            scope.symbols[local] = (statement.module, alias.name)
            if statement.module == "pathlib" and alias.name == "Path":
                scope.path_classes.add(local)
        return
    if isinstance(statement, ast.Import):
        for alias in statement.names:
            local = alias.asname or alias.name.split(".", 1)[0]
            scope.modules[local] = alias.name


def _build_scope(node: ast.AST, parent: _Scope | None) -> _Scope:
    scope = _Scope(parent=parent)
    body = getattr(node, "body", [])
    for statement in body:
        if isinstance(statement, (ast.Import, ast.ImportFrom)):
            _record_import(statement, scope)
        elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            scope.functions.add(statement.name)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        arguments = node.args
        positional = list(arguments.posonlyargs) + list(arguments.args)
        for argument in positional + list(arguments.kwonlyargs):
            if _annotation_is_path(argument.annotation, scope):
                scope.path_vars.add(argument.arg)
    for statement in body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            scope.children[id(statement)] = _build_scope(statement, scope)
    return scope


def _is_path_open(call: ast.Call, scope: _Scope) -> bool:
    target = call.func
    if not isinstance(target, ast.Attribute) or target.attr != "open":
        return False
    return _returns_path(target.value, scope) or _is_path_class(target.value, scope)


def _subprocess_is_text(call: ast.Call, scope: _Scope) -> bool:
    # Supplying encoding= or errors= enables text mode even without text=True.
    if _mapping_value(call, "encoding", scope) is not None:
        return True
    if _mapping_value(call, "errors", scope) is not None:
        return True
    text = _mapping_value(call, "text", scope)
    universal = _mapping_value(call, "universal_newlines", scope)
    return universal is not None or (
        text is not None and not (isinstance(text, ast.Constant) and text.value is False)
    )


def _partial_kind(call: ast.Call, scope: _Scope) -> str | None:
    if not call.args or not _is_text_callee(call.args[0], scope):
        return None
    encoding = _mapping_value(call, "encoding", scope)
    if encoding is not None and not _literal_utf8(encoding):
        return "partial-open"
    return None


def _call_kind(call: ast.Call, scope: _Scope) -> str | None:
    target = call.func
    if isinstance(target, ast.Name):
        if scope.lookup("functions", target.id) is not None:
            return None
        symbol = scope.lookup("symbols", target.id)
        if symbol == ("io", "open"):
            return "io.open"
        if symbol == ("codecs", "open"):
            return "codecs.open"
        if symbol == ("os", "fdopen"):
            return "os.fdopen"
        if symbol == ("io", "TextIOWrapper"):
            return "TextIOWrapper"
        if symbol is not None and symbol[0] == "subprocess" and symbol[1] in SUBPROCESS_CALLS:
            return "subprocess" if _subprocess_is_text(call, scope) else None
        if symbol == ("functools", "partial"):
            return _partial_kind(call, scope)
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
        if _is_path_open(call, scope):
            return "Path.open"
        module = _module_of(target.value, scope)
        if module == "io":
            return "io.open"
        if module == "codecs":
            return "codecs.open"
        return None
    if name == "fdopen" and _module_of(target.value, scope) == "os":
        return "os.fdopen"
    if name == "TextIOWrapper" and _module_of(target.value, scope) == "io":
        return "TextIOWrapper"
    if name == "partial" and _module_of(target.value, scope) == "functools":
        return _partial_kind(call, scope)
    if name in SUBPROCESS_CALLS:
        return "subprocess" if _subprocess_is_text(call, scope) else None
    return None


def _is_text_callee(node: ast.AST, scope: _Scope) -> bool:
    if isinstance(node, ast.Name):
        if scope.lookup("functions", node.id) is not None:
            return False
        symbol = scope.lookup("symbols", node.id)
        return node.id == "open" or symbol in {("io", "open"), ("codecs", "open")}
    return isinstance(node, ast.Attribute) and node.attr == "open" and (
        _module_of(node.value, scope) in {"io", "codecs"} or _is_path_open(
            ast.Call(func=node, args=[], keywords=[]), scope
        )
    )


def _dict_mappings(node: ast.AST) -> Iterable[ast.Dict]:
    if isinstance(node, ast.Dict):
        yield node
    elif isinstance(node, ast.IfExp):
        yield from _dict_mappings(node.body)
        yield from _dict_mappings(node.orelse)


def _function_nodes(function: ast.AST) -> Iterable[ast.AST]:
    for child in ast.iter_child_nodes(function):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield child
        yield from _function_nodes(child)


def _function_has_utf8_options(function: ast.AST | None, call: ast.Call) -> bool:
    """True only when the mapping passed to this call is UTF-8 at this point."""
    if function is None:
        return False
    options_name = None
    for keyword in call.keywords:
        if keyword.arg is None and isinstance(keyword.value, ast.Name):
            options_name = keyword.value.id
            break
    if options_name is None:
        return False
    latest: ast.Assign | None = None
    for statement in _function_nodes(function):
        if not isinstance(statement, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == options_name for target in statement.targets):
            continue
        if statement.lineno >= call.lineno:
            continue
        if latest is None or statement.lineno > latest.lineno:
            latest = statement
    if latest is None:
        return False
    return any(
        isinstance(key, ast.Constant) and key.value == "encoding" and _literal_utf8(value)
        for mapping in _dict_mappings(latest.value)
        for key, value in zip(mapping.keys, mapping.values)
    )


def _is_exempt(
    violation: Violation, call: ast.Call, function: ast.AST | None
) -> bool:
    rendered = ast.unparse(call)
    for exemption in EXEMPTIONS:
        if exemption.path != violation.path or exemption.call != violation.call:
            continue
        if exemption.marker is not None and exemption.marker not in rendered:
            continue
        if exemption.call_repr is not None and rendered != exemption.call_repr:
            continue
        if exemption.utf8_options and not _function_has_utf8_options(function, call):
            continue
        return True
    return False


def inspect_source(path: str, source: str) -> list[Violation]:
    """Return every locale-dependent text-I/O call in ``source``."""
    tree = ast.parse(source)
    root_scope = _build_scope(tree, None)
    violations: list[Violation] = []

    def visit(node: ast.AST, scope: _Scope, function: ast.AST | None) -> None:
        if isinstance(node, ast.Call):
            kind = _call_kind(node, scope)
            if kind is not None:
                spec = SPECS[kind]
                if _text_mode(node, spec.mode_index, scope) and not _literal_utf8(
                    _encoding(node, spec.encoding_index, scope)
                ):
                    violation = Violation(
                        path=path,
                        line=node.lineno,
                        call=kind,
                        reason="text I/O must pin a literal UTF-8 encoding",
                    )
                    if not _is_exempt(violation, node, function):
                        violations.append(violation)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            child = scope.children.get(id(node))
            if child is None:
                child = _build_scope(node, scope)
                scope.children[id(node)] = child
            for decorator in getattr(node, "decorator_list", []):
                visit(decorator, scope, function)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for default in list(node.args.defaults) + [
                    item for item in node.args.kw_defaults if item is not None
                ]:
                    visit(default, scope, function)
            for statement in node.body:
                visit(statement, child, node if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else function)
            return
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            _record_import(node, scope)
            return
        if isinstance(node, ast.Assign):
            visit(node.value, scope, function)
            for target in node.targets:
                visit(target, scope, function)
                _record_assignment(scope, target, node.value)
            return
        if isinstance(node, ast.AnnAssign):
            if node.value is not None:
                visit(node.value, scope, function)
                visit(node.target, scope, function)
                _record_assignment(scope, node.target, node.value)
            elif _annotation_is_path(node.annotation, scope) and isinstance(node.target, ast.Name):
                scope.path_vars.add(node.target.id)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, scope, function)

    visit(tree, root_scope, None)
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
