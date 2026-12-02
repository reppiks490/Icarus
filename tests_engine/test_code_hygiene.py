"""Repo-wide code-hygiene guards for the three production packages.

These are the invariants this repository's whole-repo analysis repaired, kept
from regressing: locale-dependent text IO (the owner runs Windows, where the
default codec is cp1252), production ``assert`` statements that vanish under
``python -O``, bare ``except:``, and dynamic-code/deserialisation primitives.
The checks are AST-based and dependency-free.
"""
from __future__ import annotations

import ast
from pathlib import Path

PACKAGES = ("icarus_engine", "icarus_mobile_gateway", "icarus_plant",
            "icarus_bridge", "tools", "studies")
ROOT = Path(__file__).resolve().parents[1]


def _trees():
    for package in PACKAGES:
        for path in sorted((ROOT / package).rglob("*.py")):
            yield path.relative_to(ROOT).as_posix(), ast.parse(
                path.read_text(encoding="utf-8")
            )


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
