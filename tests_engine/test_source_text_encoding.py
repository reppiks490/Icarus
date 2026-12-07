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


def _calls(source: str, path: str = "fixture.py") -> list[str]:
    return [violation.call for violation in inspect_source(path, source)]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('from pathlib import Path\nPath("x").read_text()', "read_text"),
        ('from pathlib import Path\nPath("x").write_text("y")', "write_text"),
        ('from pathlib import Path\nPath("x").read_text(encoding="latin-1")', "read_text"),
        ('open("x")', "open"),
        ('open("x", "rb")', None),
        ('open("x", mode="rb")', None),
        ('open("x", mode="r")', "open"),
        ('open("x", **{"mode": "rb"})', None),
        ('open("x", **{"encoding": "latin-1"})', "open"),
        ('from pathlib import Path\nPath("x").open("r")', "Path.open"),
        ('from pathlib import Path as P\nP("x").open("r")', "Path.open"),
        ('from pathlib import Path\np = Path("x")\np.open("r")', "Path.open"),
        ('import pathlib\npathlib.Path("x").open("r")', "Path.open"),
        ('import pathlib as pl\npl.Path("x").open("r")', "Path.open"),
        ('import os\nos.fdopen(3, "w")', "os.fdopen"),
        ('from os import fdopen\nfdopen(3, "w")', "os.fdopen"),
        ("import io\nio.TextIOWrapper(handle)", "TextIOWrapper"),
        ("from io import TextIOWrapper as TI\nTI(handle)", "TextIOWrapper"),
        ('from io import open as iopen\niopen("x")', "io.open"),
        ('from codecs import open as copen\ncopen("x")', "codecs.open"),
        ('import subprocess\nsubprocess.run(["git"], text=1)', "subprocess"),
        ('import subprocess\nsubprocess.run(["git"], **{"text": True})', "subprocess"),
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
        ('open("x", encoding="utf_8")', None),
        ('import io\nio.TextIOWrapper(handle, "utf-8")', None),
        ('open("x", **{"encoding": "utf-8"})', None),
        (
            'from pathlib import Path\np = Path("x").resolve()\np.open("r")',
            "Path.open",
        ),
        ('from pathlib import Path\np = Path("x")\nq = p\nq.open("r")', "Path.open"),
        ('import pathlib as pl\nP = pl.Path\nP("x").open("r")', "Path.open"),
        (
            'import subprocess\nopts = {"text": True}\nsubprocess.run(["git"], **opts)',
            "subprocess",
        ),
        (
            'import functools\nfunctools.partial(open, encoding="latin-1")',
            "partial-open",
        ),
        (
            'import functools\nfunctools.partial(open, encoding="utf-8")',
            None,
        ),
        (
            'from pathlib import Path\ndef rd(p: Path):\n    return p.open("r")',
            "Path.open",
        ),
        ('def open(path):\n    return path\nopen("x")', None),
        (
            'from pathlib import Path\ndef make():\n    p = Path("x")\ndef use():\n    p.open("r")',
            None,
        ),
        ('import codecs\ncodecs.open("x", "r", "utf-8")', None),
        ('import codecs\ncodecs.open("x", "r", "latin-1")', "codecs.open"),
        ('import subprocess\nsubprocess.run(["git"], encoding="latin-1")', "subprocess"),
        ('import subprocess\nsubprocess.run(["git"], encoding="utf-8")', None),
        (
            'import subprocess\nsubprocess.run(["git"], text=False, encoding="latin-1")',
            "subprocess",
        ),
        ('import subprocess\nsubprocess.run(["git"], errors="strict")', "subprocess"),
        (
            'import functools\ndef open(path):\n    return path\nfunctools.partial(open, encoding="latin-1")',
            None,
        ),
        ('from pathlib import Path\nPath.cwd().open("r")', "Path.open"),
        ('from pathlib import Path\nPath.home().open("r")', "Path.open"),
        ('from pathlib import Path\np = Path("a") / "b"\np.open("r")', "Path.open"),
        (
            'from pathlib import Path\np = Path("x").resolve().parents[1]\np.open("r")',
            "Path.open",
        ),
        (
            'from pathlib import Path\nfrom typing import Optional\ndef rd(p: Optional[Path]):\n    return p.open("r")',
            "Path.open",
        ),
        (
            'from pathlib import Path\ndef rd(p: Path | None):\n    return p.open("r")',
            "Path.open",
        ),
        (
            'from pathlib import Path\nif True:\n    p = Path("x")\np.open("r")',
            "Path.open",
        ),
        (
            'opts = {"encoding": "utf-8"}\nopts = {"encoding": "latin-1"}\nopen("x", **opts)',
            "open",
        ),
        (
            'opts = {"encoding": "latin-1"}\nopts = {"encoding": "utf-8"}\nopen("x", **opts)',
            None,
        ),
        (
            'from pathlib import Path\np = Path("x")\np = "x"\np.open("r")',
            None,
        ),
        (
            'from subprocess import run\nrun(["git"], text=True)',
            "subprocess",
        ),
        (
            'from functools import partial\npartial(open, encoding="latin-1")',
            "partial-open",
        ),
        (
            'import functools\nfrom pathlib import Path\nfunctools.partial(Path.open, encoding="latin-1")',
            "partial-open",
        ),
        (
            'opts = {"encoding": "latin-1"}\nif cond:\n    opts = {"encoding": "utf-8"}\nopen("x", **opts)',
            "open",
        ),
        (
            'import subprocess\nsubprocess.run(["git"], universal_newlines=False)',
            None,
        ),
        (
            'opts = {"encoding": "utf-8"}\nopts.update({"encoding": "latin-1"})\nopen("x", **opts)',
            "open",
        ),
        (
            'def f():\n    open("x", **opts)\nopts = {"encoding": "utf-8"}',
            None,
        ),
        (
            'from pathlib import Path\nPath = str\nPath("x").open("r")',
            None,
        ),
        (
            'opts = {"encoding": "utf-8"}\nd = opts\nd.update({"encoding": "latin-1"})\nopen("x", **opts)',
            "open",
        ),
        (
            'opts = {"encoding": "utf-8"}\nopts.update({"x": 1})\nopen("x", **opts)',
            None,
        ),
        ('open("x")\ndef open(path):\n    return path', "open"),
        ('class MyClass:\n    pass\nPath = MyClass\nPath("x").open("r")', None),
    ],
)
def test_scanner_catches_known_bypasses(source: str, expected: str | None) -> None:
    assert _calls(source) == ([expected] if expected else [])


def test_missing_root_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        scan(ROOT, ("does-not-exist",))
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(FileNotFoundError):
        scan(tmp_path, ("empty",))
    from icarus_engine.source_text_io import PRODUCTION_ROOTS

    for entry in PRODUCTION_ROOTS:
        target = ROOT / entry
        assert target.exists(), entry
        if target.is_dir():
            assert list(target.rglob("*.py")), entry


def test_production_tree_pins_literal_utf8() -> None:
    problems = scan(ROOT)
    assert not problems, "locale-dependent text I/O:\n" + "\n".join(
        str(problem) for problem in problems
    )


def test_exemptions_are_call_scoped_and_documented() -> None:
    assert {(item.path, item.call) for item in EXEMPTIONS} == {
        ("icarus_engine/server.py", "read_text"),
        ("icarus_engine/brain.py", "os.fdopen"),
    }
    for item in EXEMPTIONS:
        assert (ROOT / item.path).is_file(), item.path
        assert len(item.reason) > 40, item.reason


def test_brain_exemption_is_context_bound() -> None:
    template = (
        "import os\n"
        "descriptor = 3\n"
        "mode = 'w'\n"
        'options = {"encoding": "%s"}\n'
        "os.fdopen(descriptor, mode, **options)\n"
    )
    assert _calls(template % "utf-8", "icarus_engine/brain.py") == []
    assert _calls(template % "latin-1", "icarus_engine/brain.py") == ["os.fdopen"]
    comment_only = template % "latin-1" + '# "encoding": "utf-8"\n'
    assert _calls(comment_only, "icarus_engine/brain.py") == ["os.fdopen"]
    after_call = template % "latin-1" + 'options = {"encoding": "utf-8"}\n'
    assert _calls(after_call, "icarus_engine/brain.py") == ["os.fdopen"]


def test_utf8_artifact_round_trips_non_ascii(tmp_path: Path) -> None:
    from icarus_engine.trainers.artifact import read_json, write_json_atomic

    payload = {"note": "naïve café 日本語 — Ω", "values": [0.5]}
    path = tmp_path / "report.json"
    write_json_atomic(path, payload)
    assert read_json(path) == payload
