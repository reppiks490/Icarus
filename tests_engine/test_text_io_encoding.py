"""Locale-independence regressions for text I/O on Windows.

The owner runs ICARUS on Windows, where the default text encoding is the ANSI
code page (cp1252 on this host), not UTF-8. A text-mode ``open``/``read_text``/
``write_text`` without an explicit encoding therefore either raises
``UnicodeDecodeError`` or silently corrupts any non-ASCII asset name, note or
provider label. These tests pin the two fixed modules and prove that the
restart-defaults and paper-workspace helpers round-trip UTF-8 content even when
the process runs with UTF-8 mode disabled.
"""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _text_io_without_encoding(path: Path) -> list[str]:
    """Return text-mode open/read_text/write_text calls that omit encoding."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    problems: list[str] = []

    def mode_of(node: ast.Call) -> str:
        mode = "r"
        if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            mode = node.args[0].value
        for keyword in node.keywords:
            if keyword.arg == "mode" and isinstance(keyword.value, ast.Constant):
                mode = keyword.value.value
        return mode

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        keywords = {keyword.arg for keyword in node.keywords}
        if isinstance(function, ast.Name) and function.id == "open":
            if "b" not in mode_of(node) and "encoding" not in keywords:
                problems.append(f"{path.name}:{node.lineno} open without encoding")
        elif isinstance(function, ast.Attribute) and function.attr in {"read_text", "write_text"}:
            if "encoding" not in keywords:
                problems.append(f"{path.name}:{node.lineno} {function.attr} without encoding")
    return problems


def test_fixed_modules_have_no_locale_dependent_text_io():
    problems = []
    for name in ("account_connections.py", "process_identity.py"):
        problems.extend(_text_io_without_encoding(ROOT / "icarus_engine" / name))
    assert problems == [], "; ".join(problems)


def test_helpers_round_trip_non_ascii_with_utf8_mode_disabled(tmp_path):
    # A child process with UTF-8 mode off is the closest reproduction of the
    # owner's Windows default encoding. Both helpers must still round-trip.
    from icarus_engine import paper_workspaces, restart_defaults

    note = "café–NQ session"
    script = r"""
import json
import sys
from pathlib import Path

from icarus_engine import paper_workspaces, restart_defaults

root = Path(sys.argv[1])
payload = json.dumps({"note": "café–NQ session"}, ensure_ascii=False).encode("utf-8")
restart_defaults._atomic_write(root / "settings.json", payload)
value = restart_defaults._json(root / "settings.json", required=True)

profile_id = sorted(paper_workspaces._IDS)[0]
class _Manager:
    def _path(self, profile_id):
        return root / (profile_id + ".json")
paper_workspaces.PaperWorkspaceManager._save(_Manager(), {
    "id": profile_id, "schema_version": 2, "name": "café–NQ session",
})
saved = json.loads((root / (profile_id + ".json")).read_bytes().decode("utf-8"))
print(value["note"] + "|" + saved["name"])
"""
    environment = {
        **os.environ,
        "PYTHONUTF8": "0",
        "PYTHONPATH": str(ROOT),
        # stdio only: this must not change the locale default that open() uses.
        "PYTHONIOENCODING": "utf-8",
    }
    completed = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        cwd=str(ROOT),
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=True,
    )
    assert completed.stdout.strip() == f"{note}|{note}"
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))["note"] == note
    assert sorted(paper_workspaces._IDS)[0] in {path.stem for path in tmp_path.glob("*.json")}
