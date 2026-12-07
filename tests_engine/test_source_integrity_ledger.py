"""Ledger guards for the whole-fabric source-integrity gate.

Two properties need pinning that nothing asserted on ``main`` after #546:

* a mapping key is only a credential name when it could be an assignment
  target.  #546 fixed exactly that false positive but the regression test was
  never uploaded with it;
* no reviewed ceiling may sit above the count it measures, because a ceiling
  with slack silently admits that many new violations.

Both scan real trees with the same instrument the gate uses.
"""
from __future__ import annotations

from pathlib import Path

from icarus_engine.source_integrity import scan

DOCSTRING = '"""a module."""\n\n'
ROOT = Path(__file__).resolve().parents[1]


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _credential_findings(root: Path) -> list[str]:
    report = scan(root, check_javascript=False)
    return [
        finding.detail for finding in report.errors if finding.rule == "hardcoded-credential"
    ]


def test_mapping_key_that_is_not_an_identifier_is_not_a_credential_name(tmp_path):
    # The verification plan maps a credentials test file to the workflow that owns
    # it.  The key is a path, it binds nothing, and the value is not a secret.
    _write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + "EXCLUDED = {\n"
        + '    "tests/test_github_native_provider_credentials.py": '
        + '"provider-exhaustive-collection.yml",\n'
        + "}\n",
    )
    assert _credential_findings(tmp_path) == []


def test_mapping_key_that_could_be_an_assignment_target_is_still_a_credential(tmp_path):
    _write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'CONFIG = {"api_key": "0123456789abcdefghij0123456789"}\n',
    )
    assert _credential_findings(tmp_path) == ["api_key"]


def test_no_reviewed_ceiling_sits_above_the_count_it_measures():
    """A ceiling with slack is a budget for violations nobody reviewed."""
    report = scan(ROOT, check_javascript=False)
    slack = report.ceiling_slack()
    assert slack == [], "tighten WARN_CEILINGS for: " + ", ".join(
        f"{row['rule']}/{row['package']} count {row['count']} <= ceiling {row['ceiling']}"
        for row in slack
    )
