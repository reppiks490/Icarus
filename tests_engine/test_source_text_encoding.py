"""Fail-closed guard: production text I/O must pin UTF-8 explicitly.

Windows resolves text files and subprocess pipelines through the active code
page. A receipt, rule catalogue, or evidence document written on a UTF-8 CI host
can therefore fail or corrupt on a cp1252 workstation unless every call pins its
encoding. This scans all production packages rather than a fixed file list, so
new modules inherit the invariant.
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_ROOTS = (
    "automation_intelligence",
    "icarus_agent",
    "icarus_bridge",
    "icarus_control",
    "icarus_engine",
    "icarus_futures",
    "icarus_mobile_gateway",
    "icarus_plant",
    "scripts",
)
TEXT_CALLS = {"read_text", "write_text"}
PROCESS_CALLS = {"run", "call", "check_call", "check_output", "Popen"}

# Reserved runtime surfaces are owned by other active coordination sessions.
# Keep this exact and documented: a blanket directory exemption would hide new
# omissions everywhere.
RESERVED_EXCEPTIONS = {
    "icarus_engine/server.py": (
        "reserved by the active MFFU/Vercel sessions; remove this exception when "
        "the reservation is released"
    ),
}


def _has_keyword(call: ast.Call, name: str) -> bool:
    return any(keyword.arg == name for keyword in call.keywords)


def violations(source: str) -> list[tuple[int, str]]:
    """Return line/reason pairs for locale-dependent text I/O in ``source``."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        name = node.func.attr
        if name in TEXT_CALLS:
            # read_text(encoding=...) and write_text(data, encoding=...) accept
            # encoding positionally, after the content argument for write_text.
            positional_encoding = (
                len(node.args) >= 1 if name == "read_text" else len(node.args) >= 2
            )
            if not positional_encoding and not _has_keyword(node, "encoding"):
                found.append((node.lineno, f"{name} without encoding"))
        elif name in PROCESS_CALLS:
            keyword_names = {keyword.arg for keyword in node.keywords}
            text_mode = "text" in keyword_names or "universal_newlines" in keyword_names
            if text_mode and "encoding" not in keyword_names:
                found.append((node.lineno, f"{name}(text=True) without encoding"))
    return found


def scan() -> list[str]:
    """Scan every production Python module for locale-dependent text I/O."""
    problems: list[str] = []
    for root_name in PRODUCTION_ROOTS:
        root = ROOT / root_name
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            relative = path.relative_to(ROOT).as_posix()
            if relative in RESERVED_EXCEPTIONS:
                continue
            try:
                source = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                problems.append(f"{relative}: source is not valid UTF-8")
                continue
            problems.extend(
                f"{relative}:{line}: {reason}" for line, reason in violations(source)
            )
    return problems


def test_production_text_io_pins_encoding() -> None:
    problems = scan()
    assert not problems, "locale-dependent text I/O:\n" + "\n".join(problems)


def test_reserved_exceptions_are_documented_and_narrow() -> None:
    assert set(RESERVED_EXCEPTIONS) == {"icarus_engine/server.py"}
    for relative, reason in RESERVED_EXCEPTIONS.items():
        assert (ROOT / relative).is_file(), relative
        assert len(reason) > 40, relative


def test_utf8_artifact_round_trips_non_ascii(tmp_path: Path) -> None:
    from icarus_engine.trainers.artifact import read_json, write_json_atomic

    payload = {"note": "naïve café 日本語 — Ω", "values": [0.5]}
    path = tmp_path / "report.json"
    write_json_atomic(path, payload)
    assert read_json(path) == payload
    assert path.read_text(encoding="utf-8").startswith("{")


def test_scanner_detects_missing_encoding() -> None:
    source = """
from pathlib import Path
import subprocess
Path("x").read_text()
Path("x").write_text("y")
Path("x").read_text("utf-8")
subprocess.run(["git"], text=True)
subprocess.run(["git"], text=True, encoding="utf-8")
"""
    assert [reason for _line, reason in violations(source)] == [
        "read_text without encoding",
        "write_text without encoding",
        "run(text=True) without encoding",
    ]
