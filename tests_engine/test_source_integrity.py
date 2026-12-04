"""Contract tests for the whole-fabric source-integrity instrument.

Every rule is exercised twice: once with a construct that must be reported and
once with the nearest legitimate construct that must *not* be. A rule that only
has a positive case will drift into false positives the first time someone
legitimately needs the construct it forbids.

The final group asserts the real repository: zero errors, reviewed warning
ceilings, and coverage of every package in the fabric.
"""

from __future__ import annotations

import ast
import shutil
import textwrap
from pathlib import Path

import pytest

from icarus_engine import source_integrity as si

PROJECT_ROOT = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def write(root: Path, rel: str, source: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(source).lstrip("\n"), encoding="utf-8")
    return path


def scan_tree(root: Path, **kwargs):
    kwargs.setdefault("check_javascript", False)
    return si.scan(root, **kwargs)


def rules(report) -> list[str]:
    return sorted(finding.rule for finding in report.findings)


def findings_for(report, rule: str):
    return [finding for finding in report.findings if finding.rule == rule]


DOCSTRING = '"""Module under test."""\n'


# --------------------------------------------------------------------------- #
# rule registry invariants
# --------------------------------------------------------------------------- #


def test_rule_ids_are_unique():
    ids = [rule.id for rule in si.RULES]
    assert len(ids) == len(set(ids))


def test_every_rule_has_a_known_severity_and_guidance():
    for rule in si.RULES:
        assert rule.severity in {"error", "warn"}, rule.id
        assert rule.title and rule.guidance, rule.id


def test_error_rules_are_never_ratcheted():
    # The whole design rests on errors having a zero budget. A ceiling entry for
    # an error rule would silently reintroduce the baseline this module exists
    # to remove.
    assert si.ERROR_RULES.isdisjoint(si.WARN_CEILINGS.keys())


def test_every_ceiling_rule_exists():
    for rule_id in si.WARN_CEILINGS:
        assert rule_id in si.RULES_BY_ID, rule_id
        assert si.RULES_BY_ID[rule_id].severity == "warn", rule_id


def test_ceiling_packages_are_non_negative():
    for rule_id, packages in si.WARN_CEILINGS.items():
        for package, ceiling in packages.items():
            assert ceiling >= 0, (rule_id, package)
            assert package, rule_id


# --------------------------------------------------------------------------- #
# parsing
# --------------------------------------------------------------------------- #


def test_syntax_error_is_reported_once_without_traceback(tmp_path):
    write(tmp_path, "icarus_engine/broken.py", "def broken(:\n    pass\n")
    report = scan_tree(tmp_path)

    syntax = findings_for(report, "syntax-error")
    assert len(syntax) == 1
    assert syntax[0].severity == "error"
    assert not report.conformant
    # The scan must keep going; a single unparseable file cannot abort the fabric.
    assert report.files


def test_clean_module_is_conformant(tmp_path):
    write(
        tmp_path,
        "icarus_engine/clean.py",
        DOCSTRING
        + """
def add(left: int, right: int) -> int:
    return left + right
""",
    )
    report = scan_tree(tmp_path)
    assert report.errors == []
    assert report.conformant


def test_excluded_directories_are_not_scanned(tmp_path):
    write(tmp_path, "node_modules/vendored.py", "def broken(:\n")
    write(tmp_path, "icarus_engine/clean.py", DOCSTRING + "VALUE = 1\n")
    report = scan_tree(tmp_path)

    assert all("node_modules" not in source.path for source in report.files)
    assert report.errors == []


def test_line_and_hash_evidence_is_recorded(tmp_path):
    write(tmp_path, "icarus_engine/clean.py", DOCSTRING + "VALUE = 1\n")
    report = scan_tree(tmp_path)

    source = next(s for s in report.files if s.path.endswith("clean.py"))
    assert source.lines == 2
    assert len(source.sha256) == 64
    assert source.language == "python"


# --------------------------------------------------------------------------- #
# error rules
# --------------------------------------------------------------------------- #


def test_bare_except_is_an_error(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "try:\n    pass\nexcept:\n    pass\n",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "bare-except")
    assert any(f.rule == "bare-except" and f.severity == "error" for f in report.errors)


def test_typed_except_is_not_bare(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "try:\n    pass\nexcept ValueError:\n    raise\n",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "bare-except") == []


def test_mutable_default_is_an_error(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "def f(items=[]):\n    return items\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "mutable-default")


def test_immutable_default_is_fine(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "def f(items=None):\n    return items\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "mutable-default") == []


def test_duplicate_definition_in_one_scope_is_an_error(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "def run():\n    return 1\n\n\ndef run():\n    return 2\n",
    )
    report = scan_tree(tmp_path)
    duplicates = findings_for(report, "duplicate-definition")
    assert len(duplicates) == 1
    assert "first defined" in duplicates[0].detail


def test_same_method_name_in_different_classes_is_fine(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """
class First:
    def __init__(self):
        self.value = 1


class Second:
    def __init__(self):
        self.value = 2
""",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "duplicate-definition") == []


def test_property_setter_redefinition_is_fine(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """
class Holder:
    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, new):
        self._value = new
""",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "duplicate-definition") == []


def test_alias_captured_facade_layering_is_fine(tmp_path):
    # Deliberate progressive layering: the earlier class stays reachable through
    # the alias, so the first definition is not dead.
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """
class Facade:
    def base(self):
        return 1


_BaseFacade = Facade


class Facade(_BaseFacade):
    def extra(self):
        return 2
""",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "duplicate-definition") == []


def test_unreachable_code_is_an_error(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """
def f():
    return 1
    value = 2
""",
    )
    report = scan_tree(tmp_path)
    unreachable = findings_for(report, "unreachable-code")
    assert len(unreachable) == 1
    assert "after return" in unreachable[0].detail


def test_return_in_finally_is_an_error(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """
def f():
    try:
        return 1
    finally:
        return 2
""",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "return-in-finally")


def test_wildcard_import_is_an_error(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "from os.path import *\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "wildcard-import")


def test_os_system_and_shell_true_are_errors(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """
import os
import subprocess


def run(command):
    os.system(command)
    return subprocess.run(command, shell=True)
""",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "os-system")
    assert findings_for(report, "shell-true")


def test_string_identity_comparison_is_an_error(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'def f(value):\n    return value is "ready"\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "is-literal")


def test_bool_identity_comparison_is_fine(tmp_path):
    # ``flag is True`` is a deliberate strict check, not an equality mistake.
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "def f(flag):\n    return flag is True\n",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "is-literal") == []


def test_eval_of_a_variable_is_an_error(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "def f(text):\n    return eval(text)\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "unguarded-eval")


def test_eval_of_a_constant_is_guarded(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + 'VALUE = eval("1 + 1")\n')
    report = scan_tree(tmp_path)
    assert findings_for(report, "unguarded-eval") == []


def test_model_eval_method_call_is_not_eval(tmp_path):
    # torch's ``model.eval()`` is a method on an object, not the builtin.
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "def predict(model):\n    model.eval()\n    return model\n",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "unguarded-eval") == []
    assert findings_for(report, "dynamic-exec") == []


def test_exec_of_a_variable_is_a_warning_not_an_error(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "def f(text):\n    exec(text)\n")
    report = scan_tree(tmp_path)
    executed = findings_for(report, "dynamic-exec")
    assert executed and executed[0].severity == "warn"
    assert findings_for(report, "unguarded-eval") == []


def test_hardcoded_credential_is_an_error(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'API_KEY = "abcdefghijklmnopqrstuvwxyz012345"\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "hardcoded-credential")


def test_credential_reference_in_tests_is_not_reported(tmp_path):
    # Fixtures legitimately carry credential-shaped constants.
    write(
        tmp_path,
        "tests_engine/test_x.py",
        DOCSTRING + 'API_KEY = "abcdefghijklmnopqrstuvwxyz012345"\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "hardcoded-credential") == []


def test_url_endpoint_constant_is_not_a_credential(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'TOKEN = "https://api.schwabapi.com/v1/oauth/token"\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "hardcoded-credential") == []


def test_placeholder_credential_is_not_reported(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'API_KEY = "your-api-key-goes-here-please"\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "hardcoded-credential") == []


# --------------------------------------------------------------------------- #
# warning rules
# --------------------------------------------------------------------------- #


def test_silent_except_is_a_warning(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "try:\n    pass\nexcept OSError:\n    pass\n",
    )
    report = scan_tree(tmp_path)
    silent = findings_for(report, "silent-except")
    assert silent and silent[0].severity == "warn"


def test_except_with_a_comment_only_is_still_silent(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "try:\n    pass\nexcept OSError:\n    pass  # best effort\n",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "silent-except")


def test_except_that_logs_is_not_silent(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """
import logging

LOG = logging.getLogger(__name__)

try:
    pass
except OSError:
    LOG.warning("close failed", exc_info=True)
""",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "silent-except") == []


def test_fstring_without_placeholder_is_a_warning(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + 'VALUE = f"static"\n')
    report = scan_tree(tmp_path)
    assert findings_for(report, "fstring-no-placeholder")


def test_fstring_with_placeholder_is_fine(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + 'def f(name):\n    return f"hello {name}"\n')
    report = scan_tree(tmp_path)
    assert findings_for(report, "fstring-no-placeholder") == []


def test_missing_module_docstring_is_a_warning(tmp_path):
    write(tmp_path, "icarus_engine/x.py", "VALUE = 1\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "missing-module-docstring")


def test_package_init_is_exempt_from_the_docstring_rule(tmp_path):
    write(tmp_path, "icarus_engine/__init__.py", "VALUE = 1\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "missing-module-docstring") == []


def test_print_inside_a_function_is_reported(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "def helper():\n    print('debug')\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "print-in-library")


def test_print_under_main_guard_is_fine(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'if __name__ == "__main__":\n    print("manual run")\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "print-in-library") == []


def test_print_inside_main_function_is_fine(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "def main():\n    print('ok')\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "print-in-library") == []


def test_async_without_await_is_a_warning(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "async def handler():\n    return 1\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "async-without-await")


def test_async_with_await_is_fine(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "async def handler(client):\n    return await client.get()\n",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "async-without-await") == []


def test_nested_async_function_does_not_make_the_outer_one_asynchronous(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """
async def outer():
    async def inner(client):
        return await client.get()

    return inner
""",
    )
    report = scan_tree(tmp_path)
    details = [f.detail for f in findings_for(report, "async-without-await")]
    assert details == ["outer"]


# --------------------------------------------------------------------------- #
# ceiling ratchet
# --------------------------------------------------------------------------- #


def _two_silent_modules(root: Path) -> None:
    body = DOCSTRING + "try:\n    pass\nexcept OSError:\n    pass\n"
    write(root, "icarus_engine/one.py", body)
    write(root, "icarus_engine/two.py", body)


def test_warning_above_ceiling_is_a_breach(tmp_path):
    _two_silent_modules(tmp_path)
    report = scan_tree(tmp_path)
    breaches = report.ceiling_breaches({"silent-except": {"icarus_engine": 1}})
    assert [(b["rule"], b["count"], b["ceiling"]) for b in breaches] == [
        ("silent-except", 2, 1)
    ]
    assert not report.is_conformant({"silent-except": {"icarus_engine": 1}})


def test_warning_at_ceiling_is_conformant(tmp_path):
    _two_silent_modules(tmp_path)
    report = scan_tree(tmp_path)
    assert report.ceiling_breaches({"silent-except": {"icarus_engine": 2}}) == []
    assert report.conformant


def test_unlisted_warning_rule_is_a_breach(tmp_path):
    _two_silent_modules(tmp_path)
    report = scan_tree(tmp_path)
    breaches = report.ceiling_breaches({})
    assert any(breach["reason"] == "no reviewed ceiling" for breach in breaches)


def test_debt_moved_to_another_package_still_breaches(tmp_path):
    # Keeping the fabric-wide total constant must not launder new debt.
    _two_silent_modules(tmp_path)
    report = scan_tree(tmp_path)
    breaches = report.ceiling_breaches(
        {"silent-except": {"icarus_engine": 1, "icarus_bridge": 1}}
    )
    assert [(b["package"], b["count"]) for b in breaches] == [("icarus_engine", 2)]


# --------------------------------------------------------------------------- #
# report shape, determinism, CLI
# --------------------------------------------------------------------------- #


def test_report_digest_is_stable_across_runs(tmp_path):
    _two_silent_modules(tmp_path)
    assert scan_tree(tmp_path).digest() == scan_tree(tmp_path).digest()


def test_report_digest_changes_when_source_changes(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "VALUE = 1\n")
    before = scan_tree(tmp_path).digest()
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "VALUE = 2\n")
    assert scan_tree(tmp_path).digest() != before


def test_summary_exposes_the_contract(tmp_path):
    _two_silent_modules(tmp_path)
    summary = scan_tree(tmp_path).summary()

    assert summary["schema"] == si.SCHEMA_VERSION
    assert summary["files"] == 2
    assert summary["lines"] == 10
    assert summary["errors"] == 0
    assert summary["warnings"] == 2
    assert summary["rules"] == {"silent-except": 2}
    # Two swallowed OSErrors sit far below the reviewed engine ceiling, so the
    # tree is conformant against the real ratchet but not against a strict one.
    assert summary["conformant"] is True
    assert report_for_strict_ceiling(tmp_path) is False


def report_for_strict_ceiling(root: Path) -> bool:
    return scan_tree(root).is_conformant({"silent-except": {"icarus_engine": 1}})


def test_coverage_splits_python_and_javascript(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "VALUE = 1\n")
    write(tmp_path, "icarus_engine/x.mjs", "export const value = 1;\n")
    report = scan_tree(tmp_path)

    coverage = {entry.package: entry for entry in report.coverage()}
    assert coverage["icarus_engine"].python_files == 1
    assert coverage["icarus_engine"].javascript_files == 1


def test_ratchet_output_is_reusable(tmp_path):
    _two_silent_modules(tmp_path)
    block = si._format_ratchet(scan_tree(tmp_path))
    assert '"silent-except"' in block
    assert block.rstrip().endswith("}")


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_javascript_syntax_error_is_an_error(tmp_path):
    write(tmp_path, "icarus_engine/bad.js", "function broken( {\n")
    write(tmp_path, "icarus_engine/good.js", "export const value = 1;\n")
    report = scan_tree(tmp_path, check_javascript=True)

    assert report.javascript_check == "ok"
    syntax = findings_for(report, "syntax-error")
    assert [f.path for f in syntax] == ["icarus_engine/bad.js"]


def test_cli_check_fails_on_error(tmp_path, capsys):
    write(tmp_path, "icarus_engine/broken.py", "def broken(:\n")
    assert si.main(["--root", str(tmp_path), "--check", "--no-js"]) == 1
    capsys.readouterr()


def test_cli_check_passes_on_conformant_tree(tmp_path, capsys):
    write(tmp_path, "icarus_engine/clean.py", DOCSTRING + "VALUE = 1\n")
    assert si.main(["--root", str(tmp_path), "--check", "--no-js"]) == 0
    capsys.readouterr()


def test_cli_json_is_machine_readable(tmp_path, capsys):
    write(tmp_path, "icarus_engine/clean.py", DOCSTRING + "VALUE = 1\n")
    assert si.main(["--root", str(tmp_path), "--json", "--no-js"]) == 0
    import json

    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["files"] == 1
    assert payload["coverage"][0]["package"] == "icarus_engine"


# --------------------------------------------------------------------------- #
# the real fabric
# --------------------------------------------------------------------------- #


@pytest.fixture(scope="module")
def fabric():
    return si.scan(PROJECT_ROOT, check_javascript=False)


def test_real_fabric_has_zero_errors(fabric):
    rendered = "\n".join(
        f"{finding.path}:{finding.line} {finding.rule} {finding.detail}"
        for finding in fabric.errors
    )
    assert fabric.errors == [], rendered


def test_real_fabric_matches_reviewed_warning_ceilings(fabric):
    assert fabric.ceiling_breaches() == []


def test_real_fabric_is_conformant(fabric):
    assert fabric.conformant is True


def test_real_fabric_covers_every_package(fabric):
    packages = {entry.package for entry in fabric.coverage()}
    assert {
        "icarus_engine",
        "icarus_bridge",
        "icarus_control",
        "icarus_futures",
        "icarus_plant",
        "icarus_mobile_gateway",
        "icarus_agent",
        "tests_engine",
    } <= packages


def test_real_fabric_scans_substantially_every_line(fabric):
    # A guard against the scan silently collapsing to a handful of files.
    assert len(fabric.files) > 700
    assert fabric.lines_scanned > 190_000


def test_real_fabric_findings_are_sorted(fabric):
    assert fabric.findings == sorted(fabric.findings)


def test_real_fabric_ratchet_block_round_trips(fabric):
    block = si._format_ratchet(fabric)
    tree = ast.parse(block)
    assignment = tree.body[0]
    assert isinstance(assignment, ast.AnnAssign)
    assert assignment.target.id == "WARN_CEILINGS"
    recovered = ast.literal_eval(assignment.value)
    assert recovered == {rule: dict(packages) for rule, packages in si.WARN_CEILINGS.items()}
