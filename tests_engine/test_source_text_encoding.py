"""Fail-closed guard: production text I/O must pin literal UTF-8.

Windows resolves text files and subprocess pipelines through the active code
page. A receipt, rule catalogue, or evidence document written on a UTF-8 CI host
can therefore fail or corrupt on a cp1252 workstation unless every call pins its
encoding. The policy and scanner live in ``icarus_engine.source_text_io`` so CI
or another federation repository can reuse them without pytest.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from icarus_engine.source_text_io import EXEMPTIONS, inspect_source, scan

ROOT = Path(__file__).resolve().parents[1]


def _calls(source: str) -> list[str]:
    return [violation.call for violation in inspect_source("fixture.py", source)]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('from pathlib import Path\nPath("x").read_text()', "read_text"),
        ('from pathlib import Path\nPath("x").write_text("y")', "write_text"),
        ('from pathlib import Path\nPath("x").read_text(encoding="latin-1")', "read_text"),
        ('open("x")', "open"),
        ('open("x", "rb")', None),
        ('from pathlib import Path\nPath("x").open("r")', "Path.open"),
        ('import os\nos.fdopen(3, "w")', "os.fdopen"),
        ("import io\nio.TextIOWrapper(handle)", "TextIOWrapper"),
        ('import subprocess\nsubprocess.run(["git"], text=1)', "subprocess"),
        (
            'import subprocess\nsubprocess.run(["git"], text=True, encoding="utf-8")',
            None,
        ),
        (
            'import subprocess\nsubprocess.run(["git"], text=True, encoding="latin-1")',
            "subprocess",
        ),
        ('from pathlib import Path\nPath("x").read_text("utf-8")', None),
        ('from pathlib import Path\nPath("x").write_text("y", "utf-8")', None),
        ('open("x", encoding="utf-8-sig")', None),
    ],
)
def test_scanner_catches_every_bypass(source: str, expected: str | None) -> None:
    assert _calls(source) == ([expected] if expected else [])


def test_production_tree_pins_literal_utf8() -> None:
    problems = scan(ROOT)
    assert not problems, "locale-dependent text I/O:\n" + "\n".join(
        str(problem) for problem in problems
    )


def test_exemptions_are_call_scoped_and_documented() -> None:
    assert {(item.path, item.call, item.marker) for item in EXEMPTIONS} == {
        ("icarus_engine/server.py", "read_text", "propfirm-rules.json"),
        ("icarus_engine/brain.py", "os.fdopen", "**options"),
    }
    for item in EXEMPTIONS:
        assert (ROOT / item.path).is_file(), item.path
        assert len(item.reason) > 40, item.reason


def test_utf8_artifact_round_trips_raw_non_ascii(tmp_path: Path) -> None:
    from icarus_engine.trainers.artifact import read_json, write_json_atomic

    payload = {"note": "naïve café 日本語 — Ω", "values": [0.5]}
    path = tmp_path / "report.json"
    write_json_atomic(path, payload)
    assert b"\xe6\x97\xa5\xe6\x9c\xac\xe8\xaa\x9e" in path.read_bytes()
    assert read_json(path) == payload
