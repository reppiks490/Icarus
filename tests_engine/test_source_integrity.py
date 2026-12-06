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
import json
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


def test_format_spec_is_not_an_fstring(tmp_path):
    # CPython represents ``.2f`` as its own constant-only JoinedStr. Treating
    # that as a dead f-string made every formatted string in the fabric a
    # false positive.
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'def f(value):\n    return f"{value:.2f}"\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "fstring-no-placeholder") == []


def test_dynamic_format_spec_is_not_an_fstring(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'def f(value, width):\n    return f"{value:{width}.2f}"\n',
    )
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


def test_print_coverage_emits_the_documentation_table(tmp_path, capsys):
    # The published table drifted twice while it was typed by hand.
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "VALUE = 1\n")
    assert si.main(["--root", str(tmp_path), "--print-coverage", "--no-js"]) == 0
    out = capsys.readouterr().out
    assert "| `icarus_engine` | 1 | 0 |" in out
    assert "| **total** | **1** | **0** |" in out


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
    assert scan_tree(tmp_path).is_conformant({"silent-except": {"icarus_engine": 1}}) is False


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
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["files"] == 1
    assert payload["coverage"][0]["package"] == "icarus_engine"


# --------------------------------------------------------------------------- #
# precision regressions found in review
# --------------------------------------------------------------------------- #


def test_nested_definition_in_finally_is_fine(tmp_path):
    # The return belongs to the nested function, not to the enclosing one, so
    # nothing is discarded and there is nothing to report.
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """

def f():
    try:
        return 1
    finally:
        def helper():
            return 2

        helper()
""",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "return-in-finally") == []


def test_type_equality_is_reported_in_both_orders(tmp_path):
    # The canonical form is the one that was missed; the reversed form was the
    # only one caught before the fix.
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """

def canonical(value):
    return type(value) == int


def reversed_(value):
    return int == type(value)
""",
    )
    report = scan_tree(tmp_path)
    assert len(findings_for(report, "type-equality")) == 2


def test_isinstance_is_not_type_equality(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "def f(value):\n    return isinstance(value, int)\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "type-equality") == []


def test_identity_comparison_with_literal_on_the_left(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + 'def f(value):\n    return "ready" is value\n')
    report = scan_tree(tmp_path)
    assert findings_for(report, "is-literal")


def test_none_comparison_with_none_on_the_left(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "def f(value):\n    return None == value\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "eq-none")


def test_is_none_is_fine(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "def f(value):\n    return value is None\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "eq-none") == []


def test_chained_logger_warn_is_reported(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'import logging\n\nlogging.getLogger(__name__).warn("legacy")\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "logging-warn")


def test_logger_object_warn_is_reported(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'import logging\n\nLOG = logging.getLogger(__name__)\nLOG.warn("legacy")\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "logging-warn")


def test_logging_warning_is_not_deprecated(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'import logging\n\nlogging.warning("fine")\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "logging-warn") == []


def test_async_generator_is_not_flagged(tmp_path):
    # An async generator produces values asynchronously without awaiting.
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "async def stream():\n    yield 1\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "async-without-await") == []


def test_credential_in_a_mapping_is_reported(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'CONFIG = {"api_key": "abcdefghijklmnopqrstuvwxyz012345"}\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "hardcoded-credential")


def test_file_to_workflow_mapping_is_not_a_credential(tmp_path):
    write(tmp_path, "tests/test_credentials.py", DOCSTRING)
    write(tmp_path, ".github/workflows/provider-exhaustive-collection.yml", "name: collect\n")
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'ROUTES = {"tests/test_credentials.py": "provider-exhaustive-collection.yml"}\n',
    )
    assert findings_for(scan_tree(tmp_path), "hardcoded-credential") == []


def test_file_named_mapping_key_with_secret_value_is_reported(tmp_path):
    write(tmp_path, "tests/credentials.py", DOCSTRING)
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'CONFIG = {"tests/credentials.py": "abcdefghijklmnopqrstuvwxyz012345"}\n',
    )
    assert findings_for(scan_tree(tmp_path), "hardcoded-credential")


def test_credential_field_with_filename_shaped_value_is_reported(tmp_path):
    write(tmp_path, ".github/workflows/abcdefghijklmnopqrstuvwxyz012345.yml", "name: collect\n")
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'CONFIG = {"api_key": "abcdefghijklmnopqrstuvwxyz012345.yml"}\n',
    )
    assert findings_for(scan_tree(tmp_path), "hardcoded-credential")


def test_unresolved_workflow_reference_is_not_a_credential_exemption(tmp_path):
    write(tmp_path, "tests/test_credentials.py", DOCSTRING)
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'ROUTES = {"tests/test_credentials.py": "provider-exhaustive-collection.yml"}\n',
    )
    assert findings_for(scan_tree(tmp_path), "hardcoded-credential")


def test_credential_assigned_to_an_attribute_is_reported(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """
class Client:
    def configure(self):
        self.api_key = "abcdefghijklmnopqrstuvwxyz012345"
""",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "hardcoded-credential")


def test_credential_in_tuple_unpacking_is_reported(tmp_path):
    # A scalar check of the assignment value would miss this entirely.
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + 'api_key, host = "abcdefghijklmnopqrstuvwxyz012345", "api.example.com"\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "hardcoded-credential")


def test_tuple_unpacking_of_safe_values_is_fine(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + 'api_key, host = load_credentials()\n',
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "hardcoded-credential") == []


def test_from_os_import_system_is_reported(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "from os import system\n\n\ndef run(command):\n    system(command)\n",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "os-system")


def test_abstract_method_duplicate_is_an_error(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + """
from abc import abstractmethod


class Base:
    @abstractmethod
    def run(self):
        ...

    @abstractmethod
    def run(self):
        ...
""",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "duplicate-definition")


def test_invalid_escape_sequence_is_a_syntax_warning(tmp_path):
    # 3.11 raises DeprecationWarning, 3.12 SyntaxWarning; both must be caught so
    # the zero-error budget means the same thing on every interpreter.
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + 'PATTERN = "\\d+"\n')
    report = scan_tree(tmp_path)
    assert findings_for(report, "syntax-warning")


def test_unreachable_code_needs_a_terminal_statement(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "def f(flag):\n    if flag:\n        return 1\n    return 2\n",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "unreachable-code") == []


def test_named_import_is_not_a_wildcard(tmp_path):
    write(tmp_path, "icarus_engine/x.py", DOCSTRING + "from os.path import join\n")
    report = scan_tree(tmp_path)
    assert findings_for(report, "wildcard-import") == []


def test_deprecated_utcnow_is_a_warning(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "from datetime import datetime\n\nVALUE = datetime.utcnow()\n",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "deprecated-utcnow")


def test_timezone_aware_now_is_fine(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING
        + "from datetime import datetime, timezone\n\nVALUE = datetime.now(timezone.utc)\n",
    )
    report = scan_tree(tmp_path)
    assert findings_for(report, "deprecated-utcnow") == []


# --------------------------------------------------------------------------- #
# the gate itself
# --------------------------------------------------------------------------- #


def _unverified_js_report(root: Path) -> si.Report:
    return si.Report(
        root=str(root),
        files=[
            si.SourceFile(
                path="icarus_engine/app.js",
                package="icarus_engine",
                language="javascript",
                lines=1,
                sha256="0" * 64,
            )
        ],
        javascript_check="unavailable",
        js_check_error="node executable not found on PATH",
    )


def test_check_fails_when_javascript_was_not_verified(tmp_path, monkeypatch, capsys):
    report = _unverified_js_report(tmp_path)
    monkeypatch.setattr(si, "scan", lambda *args, **kwargs: report)

    assert si.main(["--check"]) == 1
    capsys.readouterr()


def test_json_verdict_agrees_with_the_exit_code(tmp_path, monkeypatch, capsys):
    # The defect this guards: --check exited 1 while the JSON said conformant.
    report = _unverified_js_report(tmp_path)
    monkeypatch.setattr(si, "scan", lambda *args, **kwargs: report)

    assert si.main(["--check", "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["conformant"] is False
    assert payload["summary"]["blocking"] == [
        "JavaScript not verified (unavailable)"
    ]


def test_check_accepts_explicitly_skipping_javascript(tmp_path, monkeypatch, capsys):
    report = _unverified_js_report(tmp_path)
    monkeypatch.setattr(si, "scan", lambda *args, **kwargs: report)

    assert si.main(["--check", "--no-js"]) == 0
    capsys.readouterr()


def test_print_ratchet_does_not_mask_a_failing_check(tmp_path, capsys):
    write(tmp_path, "icarus_engine/broken.py", "def broken(:\n")
    assert si.main(["--root", str(tmp_path), "--check", "--print-ratchet", "--no-js"]) == 1
    capsys.readouterr()


def test_ledger_is_resolved_at_call_time(tmp_path, monkeypatch):
    # A ledger bound as a default argument fails open: a stricter replacement is
    # ignored and the gate reports green against the old numbers.
    _two_silent_modules(tmp_path)
    report = scan_tree(tmp_path)

    monkeypatch.setattr(si, "WARN_CEILINGS", {"silent-except": {"icarus_engine": 1}})
    assert len(report.ceiling_breaches()) == 1
    assert report.is_conformant() is False
    assert report.conformant is False


def test_ceiling_slack_is_reported(tmp_path):
    write(
        tmp_path,
        "icarus_engine/x.py",
        DOCSTRING + "try:\n    pass\nexcept OSError:\n    pass\n",
    )
    report = scan_tree(tmp_path)
    slack = report.ceiling_slack({"silent-except": {"icarus_engine": 3}})
    assert [(entry["count"], entry["ceiling"], entry["slack"]) for entry in slack] == [
        (1, 3, 2)
    ]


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


def _parse_ratchet(report: si.Report) -> dict[str, dict[str, int]]:
    tree = ast.parse(si._format_ratchet(report))
    assignment = tree.body[0]
    assert isinstance(assignment, ast.AnnAssign)
    assert assignment.target.id == "WARN_CEILINGS"
    return ast.literal_eval(assignment.value)


def test_real_fabric_ratchet_block_covers_every_observed_warning(fabric):
    # Debt may fall without a ledger edit: the ratchet only fails on growth.
    # This asserts the complementary direction -- no observed warning is left
    # without a ceiling, which is what would let it grow unnoticed.
    recovered = _parse_ratchet(fabric)
    for rule, packages in fabric.observed_by_rule_package().items():
        for package, count in packages.items():
            assert recovered.get(rule, {}).get(package, 0) >= count, (
                rule,
                package,
                count,
            )


def test_real_fabric_ledger_has_slack_only_where_debt_fell(fabric):
    observed = fabric.observed_by_rule_package()
    for entry in fabric.ceiling_slack():
        assert observed.get(entry["rule"], {}).get(entry["package"], 0) == entry["count"]
        assert entry["slack"] == entry["ceiling"] - entry["count"] > 0


def test_pinned_vendored_sources_are_scanned_but_never_asked_to_change(tmp_path):
    # The DIVINE tree is byte-pinned upstream. A finding here would demand an
    # edit the pinning contract forbids, so it is evidence, not a verdict.
    write(tmp_path, "icarus_engine/native_subsystems/_divine/nexus/contracts.py", "VALUE = 1\n")

    report = scan_tree(tmp_path)

    assert [f.path for f in report.files] == [
        "icarus_engine/native_subsystems/_divine/nexus/contracts.py"
    ]
    assert report.findings == []
    assert [f.rule for f in report.vendored] == ["missing-module-docstring"]
    assert report.summary()["vendored_findings"] == 1
    assert report.is_conformant(require_javascript=False)


def test_vendored_exemption_covers_only_the_pinned_manifest():
    manifest = json.loads(
        (PROJECT_ROOT / "icarus_engine" / "native_subsystems" / "source_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    pinned = {
        "icarus_engine/native_subsystems/" + row["path"] for row in manifest["files"]
    }
    assert set(si.VENDORED_FILES) == pinned


def test_a_pinned_vendored_file_that_does_not_parse_still_fails_the_gate(tmp_path):
    write(
        tmp_path,
        "icarus_engine/native_subsystems/_divine/nexus/contracts.py",
        "def broken(:\n",
    )

    report = scan_tree(tmp_path)

    assert [f.rule for f in report.findings] == ["syntax-error"]
    assert report.vendored == []
    assert report.is_conformant(require_javascript=False) is False


def test_vendored_exemption_does_not_leak_to_the_next_door(tmp_path):
    # `_divine/__init__.py` is an ICARUS-owned adapter, not a pinned upstream file.
    write(
        tmp_path,
        "icarus_engine/native_subsystems/_divine/__init__.py",
        DOCSTRING + "def f(x=[]):\n    return x\n",
    )

    report = scan_tree(tmp_path)

    assert [f.rule for f in report.findings] == ["mutable-default"]
    assert report.vendored == []
