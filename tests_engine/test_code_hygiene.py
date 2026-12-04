"""Repo-wide code-hygiene guards for every production package and operator tool.

These are the invariants this repository's whole-repo analysis repaired, kept
from regressing: locale-dependent text IO (the owner runs Windows, where the
default codec is cp1252), production ``assert`` statements that vanish under
``python -O``, bare ``except:``, and dynamic-code/deserialisation primitives.
The checks are AST-based and dependency-free.
"""
from __future__ import annotations

import ast
from functools import lru_cache
from pathlib import Path

PACKAGES = ("icarus_engine", "icarus_agent", "icarus_control", "icarus_futures",
            "icarus_mobile_gateway", "icarus_plant", "icarus_bridge", "tools",
            "scripts", "studies")
ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def _trees():
    trees = []
    for package in PACKAGES:
        for path in sorted((ROOT / package).rglob("*.py")):
            trees.append((
                path.relative_to(ROOT).as_posix(),
                ast.parse(path.read_text(encoding="utf-8")),
            ))
    return tuple(trees)


def _text_open_without_encoding(node: ast.Call) -> bool:
    if not isinstance(node.func, ast.Name) or node.func.id != "open":
        return False
    mode = "r"
    if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
        mode = node.args[1].value
    for keyword in node.keywords:
        if keyword.arg == "mode" and isinstance(keyword.value, ast.Constant):
            mode = keyword.value.value
    if not isinstance(mode, str) or "b" in mode:
        return False
    return "encoding" not in {keyword.arg for keyword in node.keywords}


def test_text_io_declares_utf8():
    offenders = []
    for name, tree in _trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if _text_open_without_encoding(node):
                    offenders.append(f"{name}:{node.lineno} open")
                if (isinstance(node.func, ast.Attribute)
                        and node.func.attr in {"read_text", "write_text"}
                        and "encoding" not in {kw.arg for kw in node.keywords}):
                    offenders.append(f"{name}:{node.lineno} {node.func.attr}")
    assert offenders == [], "locale-dependent text IO: " + ", ".join(offenders)


def test_production_code_has_no_assert_statements():
    offenders = [
        f"{name}:{node.lineno}"
        for name, tree in _trees()
        for node in ast.walk(tree)
        if isinstance(node, ast.Assert)
    ]
    assert offenders == [], "assert disappears under -O: " + ", ".join(offenders)


def test_no_bare_except():
    offenders = [
        f"{name}:{node.lineno}"
        for name, tree in _trees()
        for node in ast.walk(tree)
        if isinstance(node, ast.ExceptHandler) and node.type is None
    ]
    assert offenders == [], "bare except: " + ", ".join(offenders)


_MUTABLE_CONSTRUCTORS = {
    "list", "dict", "set", "deque", "defaultdict",
    "Counter", "OrderedDict", "bytearray",
}


def _constructor_name(func):
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        if (func.attr == "fromkeys" and isinstance(func.value, ast.Name)
                and func.value.id == "dict"):
            return "fromkeys"
        if isinstance(func.value, ast.Name) and func.value.id == "collections":
            return func.attr
    return ""


def _mutable_value(node):
    if isinstance(node, (ast.List, ast.Dict, ast.Set,
                         ast.ListComp, ast.DictComp, ast.SetComp)):
        return True
    if not isinstance(node, ast.Call):
        return False
    return _constructor_name(node.func) in _MUTABLE_CONSTRUCTORS | {"fromkeys"}


def test_mutable_constructor_detection_covers_initialized_and_qualified_forms():
    tree = ast.parse("""
class Sample:
    a = list([1])
    b = dict(k=1)
    c = set([1])
    d = deque([1])
    e = defaultdict(list)
    f = collections.defaultdict(list)
    g = collections.deque([1])
    h = dict.fromkeys(["a"])
    i = []
""")
    sample = tree.body[0]
    assert all(_mutable_value(statement.value) for statement in sample.body)


def test_no_mutable_class_attributes_without_classvar():
    offenders = []
    for name, tree in _trees():
        if name.startswith("icarus_engine/native_subsystems/"):
            # Vendored sources are byte-pinned by source_manifest.json; editing
            # them breaks the provenance contract even for a typing fix.
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for statement in node.body:
                if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
                    continue
                if not _mutable_value(statement.value):
                    continue
                target = (
                    statement.target.id
                    if isinstance(statement, ast.AnnAssign)
                    and isinstance(statement.target, ast.Name)
                    else statement.targets[0].id
                    if isinstance(statement, ast.Assign)
                    and len(statement.targets) == 1
                    and isinstance(statement.targets[0], ast.Name)
                    else ""
                )
                bases = {ast.unparse(base) for base in node.bases}
                if target == "_fields_" and any("Structure" in base for base in bases):
                    # ctypes.Structure requires a mutable _fields_ list; it is
                    # class metadata, not mutable shared state.
                    continue
                annotation = (
                    ast.unparse(statement.annotation)
                    if isinstance(statement, ast.AnnAssign) else ""
                )
                if "ClassVar" in annotation:
                    continue
                offenders.append(f"{name}:{statement.lineno}")
    assert offenders == [], (
        "mutable class attribute without ClassVar: " + ", ".join(offenders)
    )


def test_no_self_assignment():
    offenders = [
        f"{name}:{node.lineno}"
        for name, tree in _trees()
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Name)
        and node.targets[0].id == node.value.id
    ]
    assert offenders == [], "self-assignment: " + ", ".join(offenders)


def test_no_dynamic_code_or_unsafe_deserialisation():
    offenders = []
    for name, tree in _trees():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Name) and func.id in {"eval", "exec", "compile"}:
                offenders.append(f"{name}:{node.lineno} {func.id}")
            if isinstance(func, ast.Attribute) and func.attr in {"load", "loads", "load_session"}:
                owner = func.value
                if isinstance(owner, ast.Name) and owner.id in {"pickle", "dill", "shelve"}:
                    offenders.append(f"{name}:{node.lineno} {owner.id}.{func.attr}")
    assert offenders == [], "dynamic code/unsafe deserialisation: " + ", ".join(offenders)
