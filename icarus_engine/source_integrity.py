"""Whole-fabric source integrity: every line of every module, on every run.

ICARUS is not one package. It is seven installable packages plus the offline
tooling, studies and test suites that keep them honest. A defect that only one
package can see is still a defect in the fabric, and a rule that only one worker
remembers to run is not a rule at all.

This module is the single, executable answer to "is every line of ICARUS sound?".
It discovers every Python and JavaScript source file under the project root,
compiles or parses *every* one of them, applies a fixed rule set to every syntax
node, and reduces the result to a deterministic, reviewable report.

Two severities, two different contracts:

``error``
    A defect that is wrong under every reading: a module that does not compile,
    a ``finally`` block that discards an exception, a mutable default argument,
    a duplicated definition in the same scope, an unguarded ``eval``. The error
    budget is **zero**. There is no baseline and no allow-list; a single error
    makes ``--check`` fail. If a genuine exception is ever needed it belongs in
    the rule, with a comment saying why, not in a file of waivers.

``warn``
    A real smell whose correction is either a judgement call or too large to
    land safely in one change: an exception handler that silently discards its
    exception, an f-string with no placeholder, a library module that prints to
    stdout. Warnings are ratcheted per ``(rule, package)`` against
    :data:`WARN_CEILINGS`. A count may fall freely; it may never rise, and debt
    may not be moved into another package by keeping the total constant. Raising
    a ceiling is a reviewed edit to this file, which is the point.

The instrument is deliberately offline and read-only. It never imports the
modules it inspects (importing runs code), never writes to the repository, and
never touches the network. It reports; CI decides.

Usage::

    python -m icarus_engine.source_integrity --check
    python -m icarus_engine.source_integrity --json
    python -m icarus_engine.source_integrity --print-ratchet
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Sequence, Tuple

SCHEMA_VERSION = "icarus-source-integrity-v1"

#: Directory names that never hold fabric source. Vendored dependencies,
#: interpreter caches and build output are not ICARUS and must not dilute the
#: report; everything else is scanned, including data directories, so a stray
#: module cannot hide by living somewhere unexpected.
EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".eggs",
        "build",
        "dist",
        "site-packages",
        ".superpowers",
        ".omc",
        ".freebuff",
    }
)

#: Packages whose modules are test fixtures rather than shipped behaviour.
#: Credential-looking literals and stdout writes are normal there.
TEST_PACKAGES = frozenset({"tests", "tests_engine"})

#: Files that are entry points by design and may legitimately print.
_ENTRY_POINT_NAMES = re.compile(
    r"(^|_)(cli|main|__main__|doctor|preview|demo|probe|report|advisory_cli)$"
)

_CREDENTIAL_NAME = re.compile(
    r"(api[_-]?key|secret|token|passwd|password|credential)", re.IGNORECASE
)
_CREDENTIAL_SUFFIX = re.compile(
    r"(_env|_var|_name|_path|_file|_url|_uri|_header|_prefix|_field|_param|_kind|_type|_attr|_key_name)$",
    re.IGNORECASE,
)
_CREDENTIAL_PLACEHOLDER = re.compile(
    r"(your[_-]|example|placeholder|dummy|fake|redacted|\*\*\*|xxxx|<[a-z_]+>|\$\{|^test[_-])",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------- #
# Rule registry
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Rule:
    """One mechanically checkable property of a source file."""

    id: str
    severity: str  # "error" | "warn"
    title: str
    guidance: str


RULES: Tuple[Rule, ...] = (
    Rule(
        "syntax-error",
        "error",
        "module does not parse",
        "A file that cannot be parsed cannot run. Fix the syntax before anything else.",
    ),
    Rule(
        "syntax-warning",
        "error",
        "compiler emitted a syntax or deprecation warning",
        "Invalid escape sequences and identity comparison with literals are "
        "reported by the compiler as DeprecationWarning before 3.12 and "
        "SyntaxWarning from 3.12. Treat the warning as a defect.",
    ),
    Rule(
        "bare-except",
        "error",
        "bare except catches everything, including KeyboardInterrupt and SystemExit",
        "Name the exceptions the handler can actually recover from.",
    ),
    Rule(
        "mutable-default",
        "error",
        "mutable default argument shared across calls",
        "Use None as the sentinel and build the container inside the function.",
    ),
    Rule(
        "duplicate-definition",
        "error",
        "same name defined twice in one scope and the first definition is dead",
        "Rename one of them or delete the unreachable definition. Property "
        "setters, @overload stubs and deliberate facade layering are exempt: "
        "when the earlier class is captured under another module-level name "
        "(``_Base = Facade``) before being subclassed, it stays reachable.",
    ),
    Rule(
        "unreachable-code",
        "error",
        "statement after an unconditional return/raise/break/continue",
        "Delete the dead statement or make the preceding exit conditional.",
    ),
    Rule(
        "return-in-finally",
        "error",
        "return inside finally discards the in-flight exception",
        "Move the return out of the finally block.",
    ),
    Rule(
        "wildcard-import",
        "error",
        "star import hides the module's real dependency surface",
        "Import the names that are used.",
    ),
    Rule(
        "unguarded-eval",
        "error",
        "eval() of a non-constant expression",
        "Never evaluate untrusted text. Parse a literal or dispatch through a table.",
    ),
    Rule(
        "dynamic-exec",
        "warn",
        "exec() of a non-constant expression",
        "exec has legitimate code-generation uses, but it must be traceable: "
        "build the source from a reviewed literal, a template or a code object, "
        "never from request data.",
    ),
    Rule(
        "os-system",
        "error",
        "os.system runs a shell command with no argument isolation",
        "Use subprocess.run with an argument list.",
    ),
    Rule(
        "shell-true",
        "error",
        "subprocess with shell=True passes text to a shell",
        "Pass an argument list and leave the shell out of it.",
    ),
    Rule(
        "is-literal",
        "error",
        "identity comparison against a str/int/float literal",
        "Identity is not equality; interning is an implementation detail. Use ==.",
    ),
    Rule(
        "hardcoded-credential",
        "error",
        "credential-shaped name assigned a long non-URL string literal",
        "Read the value from the environment or the credential store; never "
        "commit it. Endpoint constants such as an OAuth token URL are not "
        "credentials and are not reported.",
    ),
    Rule(
        "silent-except",
        "warn",
        "exception handler whose entire body is pass",
        "Swallowing an exception is sometimes right, but it must be deliberate. "
        "Log at debug level or narrow the exception so the intent is visible.",
    ),
    Rule(
        "fstring-no-placeholder",
        "warn",
        "f-string with no replacement field",
        "Drop the f prefix; an f-string with no placeholders is dead syntax.",
    ),
    Rule(
        "missing-module-docstring",
        "warn",
        "module has no docstring",
        "One sentence saying what the module owns and what it must never do.",
    ),
    Rule(
        "print-in-library",
        "warn",
        "library module writes to stdout",
        "Return the value or use logging; stdout belongs to entry points.",
    ),
    Rule(
        "async-without-await",
        "warn",
        "async function that never awaits",
        "Either the function does no asynchronous work and should be sync, or "
        "an await is missing.",
    ),
    Rule(
        "deprecated-utcnow",
        "warn",
        "datetime.utcnow()/utcfromtimestamp() return naive UTC",
        "Use datetime.now(timezone.utc) so the value cannot be misread as local.",
    ),
    Rule(
        "logging-warn",
        "warn",
        "logging.warn() is deprecated",
        "Use logging.warning().",
    ),
    Rule(
        "type-equality",
        "warn",
        "type(x) == T instead of isinstance",
        "isinstance honours subclasses and ABC registrations.",
    ),
    Rule(
        "eq-none",
        "warn",
        "comparison with None using ==",
        "Use 'is None'/'is not None'.",
    ),
)

RULES_BY_ID: Mapping[str, Rule] = {rule.id: rule for rule in RULES}
#: The byte-pinned vendored files: exactly the paths in
#: ``icarus_engine/native_subsystems/source_manifest.json``, which a contract
#: test asserts. ``tests_engine/test_native_subsystem_sources.py`` requires these
#: bytes to match an upstream git blob exactly, so a *warning* here cannot be
#: fixed by editing them. Errors are never suppressed -- an unparseable pinned
#: file means the pin is broken, which is exactly what the gate must say.
VENDORED_FILES: frozenset[str] = frozenset({
    "icarus_engine/native_subsystems/_divine/aion/contracts.py",
    "icarus_engine/native_subsystems/_divine/aion/store.py",
    "icarus_engine/native_subsystems/_divine/nexus/contracts.py",
    "icarus_engine/native_subsystems/_divine/nexus/source_health.py",
})


ERROR_RULES = frozenset(rule.id for rule in RULES if rule.severity == "error")


# --------------------------------------------------------------------------- #
# Debt ceilings
# --------------------------------------------------------------------------- #

#: Reviewed ceiling for every warning that exists today, keyed by rule and then
#: by fabric package. ``--check`` fails when a count exceeds its ceiling. The
#: numbers may be lowered at any time; raising one is a deliberate edit to this
#: table, reviewed like any other code change.
#:
#: Ceilings are pinned at the population measured on ``origin/main`` at
#: 4488099f plus this change. They are a ratchet against growth, not a claim that
#: the debt is acceptable: ``silent-except`` deserves a comment or a narrower
#: handler at almost every site. The largest category is left whole deliberately
#: -- rewriting the remaining 83 handlers inside a federated repository, whose
#: intent is only visible one site at a time, would be an unverifiable mass edit.
#: The two sites that swallowed real failures now record them. The docstring
#: category was cleared instead of capped, and has no entry left to drift.
#:
#: Only warnings that actually occur appear here. A rule with no findings has no
#: entry, so it cannot hide a regression behind an abandoned ceiling.
#:
#: Regenerate after an intentional change with::
#:
#:     python -m icarus_engine.source_integrity --print-ratchet
WARN_CEILINGS: Mapping[str, Mapping[str, int]] = {
    # Two engine sites, each reviewed. start() is awaited by the lifespan and
    # creates the recovery task; intelligence_stream returns a StreamingResponse
    # whose generator is async. The command routes are plain ``def`` again
    # because IntelligenceFabric now serializes its own connection. The four in
    # tests_engine are async fixtures that never await.
    "async-without-await": {
        "icarus_engine": 2,
        "tests_engine": 4,
    },
    # One test executes a workflow's own inline block.
    "dynamic-exec": {
        "tests_engine": 1,
    },
    # stdout belongs to entry points. Five are in workspace_tools, owned by
    # another change; the studies and tools scripts print their report by design.
    "print-in-library": {
        "icarus_engine": 5,
        "studies": 2,
        "tools": 1,
    },
    # Reviewed one site at a time: each either records its own failure in durable
    # state, would turn shutdown into a second error, or is a best-effort close.
    # The plant supervisor and the gateway push sink used to swallow real
    # failures; both now publish what they dropped, which is why those two
    # ceilings are five and nine instead of eight and ten.
    "silent-except": {
        "icarus_agent": 1,
        "icarus_bridge": 10,
        "icarus_engine": 48,
        "icarus_futures": 2,
        "icarus_mobile_gateway": 9,
        "icarus_plant": 5,
        "tests_engine": 5,
        "tools": 3,
    },
}


# --------------------------------------------------------------------------- #
# Findings
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, order=True)
class Finding:
    """One rule violation at one location."""

    package: str
    path: str
    line: int
    rule: str
    detail: str = ""

    @property
    def severity(self) -> str:
        return RULES_BY_ID[self.rule].severity

    def as_dict(self) -> Dict[str, Any]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "package": self.package,
            "path": self.path,
            "line": self.line,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class SourceFile:
    """One discovered source file, with the evidence that it was read."""

    path: str
    package: str
    language: str  # "python" | "javascript"
    lines: int
    sha256: str

    def as_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "package": self.package,
            "language": self.language,
            "lines": self.lines,
            "sha256": self.sha256,
        }


@dataclass(frozen=True)
class PackageCoverage:
    """Per-package proof that the scan reached it."""

    package: str
    python_files: int
    javascript_files: int
    lines: int

    def as_dict(self) -> Dict[str, Any]:
        return {
            "package": self.package,
            "python_files": self.python_files,
            "javascript_files": self.javascript_files,
            "lines": self.lines,
        }


@dataclass
class Report:
    """Deterministic result of scanning the whole fabric once."""

    root: str
    files: List[SourceFile] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)
    javascript_check: str = "skipped"  # "ok" | "unavailable" | "skipped"
    js_check_error: str = ""
    #: Warning findings inside byte-pinned vendored files. They are kept as
    #: evidence but cannot enter the verdict: the pin forbids the edit that would
    #: fix them. Errors stay in ``findings`` and always block.
    vendored: List[Finding] = field(default_factory=list)

    # -- derived views ----------------------------------------------------- #

    @property
    def errors(self) -> List[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> List[Finding]:
        return [f for f in self.findings if f.severity == "warn"]

    @property
    def lines_scanned(self) -> int:
        return sum(f.lines for f in self.files)

    def counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for finding in self.findings:
            counts[finding.rule] = counts.get(finding.rule, 0) + 1
        return dict(sorted(counts.items()))

    def observed_by_rule_package(self) -> Dict[str, Dict[str, int]]:
        """Warning counts keyed by rule and then package: the ratchet's unit."""

        observed: Dict[str, Dict[str, int]] = {}
        for finding in self.warnings:
            observed.setdefault(finding.rule, {})
            observed[finding.rule][finding.package] = (
                observed[finding.rule].get(finding.package, 0) + 1
            )
        return observed

    def coverage(self) -> List[PackageCoverage]:
        table: Dict[str, List[SourceFile]] = {}
        for source in self.files:
            table.setdefault(source.package, []).append(source)
        out: List[PackageCoverage] = []
        for package, sources in sorted(table.items()):
            out.append(
                PackageCoverage(
                    package=package,
                    python_files=sum(1 for s in sources if s.language == "python"),
                    javascript_files=sum(
                        1 for s in sources if s.language == "javascript"
                    ),
                    lines=sum(s.lines for s in sources),
                )
            )
        return out

    def ceiling_breaches(
        self, ceilings: Mapping[str, Mapping[str, int]] | None = None
    ) -> List[Dict[str, Any]]:
        """Warnings above their reviewed ceiling, or with no ceiling at all.

        ``ceilings`` is resolved at call time, never bound as a default, so a
        caller that replaces ``WARN_CEILINGS`` (a profile, a test, a stricter
        gate) cannot silently keep measuring against the old ledger.
        """

        if ceilings is None:
            ceilings = WARN_CEILINGS
        observed = self.observed_by_rule_package()
        breaches: List[Dict[str, Any]] = []
        for rule, packages in sorted(observed.items()):
            allowed = ceilings.get(rule, {})
            for package, count in sorted(packages.items()):
                ceiling = allowed.get(package)
                if ceiling is None or count > ceiling:
                    breaches.append(
                        {
                            "rule": rule,
                            "package": package,
                            "count": count,
                            "ceiling": ceiling,
                            "reason": (
                                "no reviewed ceiling"
                                if ceiling is None
                                else "exceeds reviewed ceiling"
                            ),
                        }
                    )
        return breaches

    def ceiling_slack(
        self, ceilings: Mapping[str, Mapping[str, int]] | None = None
    ) -> List[Dict[str, Any]]:
        """Ledger entries above the measured count, so accumulated slack is visible.

        Debt may fall without editing the ledger; this is how the report shows
        that a tightening edit is available.
        """

        if ceilings is None:
            ceilings = WARN_CEILINGS
        observed = self.observed_by_rule_package()
        slack: List[Dict[str, Any]] = []
        for rule, packages in sorted(ceilings.items()):
            for package, ceiling in sorted(packages.items()):
                count = observed.get(rule, {}).get(package, 0)
                if count < ceiling:
                    slack.append(
                        {
                            "rule": rule,
                            "package": package,
                            "count": count,
                            "ceiling": ceiling,
                            "slack": ceiling - count,
                        }
                    )
        return slack

    def unreviewed_javascript(self) -> bool:
        """True when JavaScript files exist but no run verified them."""

        return (
            any(source.language == "javascript" for source in self.files)
            and self.javascript_check != "ok"
        )

    def blocking_reasons(
        self,
        ceilings: Mapping[str, Mapping[str, int]] | None = None,
        require_javascript: bool = True,
    ) -> List[str]:
        """Every reason the gate would fail, in a fixed order.

        This is the single owner of the verdict. ``--check``, the human report
        and the JSON summary all read it, so an exit code can never disagree
        with what a dashboard records.
        """

        reasons: List[str] = []
        if self.errors:
            reasons.append(f"{len(self.errors)} error(s)")
        breaches = self.ceiling_breaches(ceilings)
        if breaches:
            reasons.append(f"{len(breaches)} warning ceiling breach(es)")
        if require_javascript and self.unreviewed_javascript():
            reasons.append(f"JavaScript not verified ({self.javascript_check})")
        return reasons

    def is_conformant(
        self,
        ceilings: Mapping[str, Mapping[str, int]] | None = None,
        require_javascript: bool = True,
    ) -> bool:
        """True when there are no blocking reasons."""

        return not self.blocking_reasons(ceilings, require_javascript)

    @property
    def conformant(self) -> bool:
        return self.is_conformant()

    def digest(self) -> str:
        """Stable identity of this exact result, for receipts and drift checks."""

        payload = {
            "schema": SCHEMA_VERSION,
            "files": [s.as_dict() for s in self.files],
            "findings": [f.as_dict() for f in self.findings],
            "vendored": [f.as_dict() for f in self.vendored],
            "javascript_check": self.javascript_check,
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def summary(self, require_javascript: bool = True) -> Dict[str, Any]:
        blocking = self.blocking_reasons(require_javascript=require_javascript)
        return {
            "schema": SCHEMA_VERSION,
            "conformant": not blocking,
            "blocking": blocking,
            "digest": self.digest(),
            "files": len(self.files),
            "lines": self.lines_scanned,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "rules": self.counts(),
            "vendored_findings": len(self.vendored),
            "javascript_check": self.javascript_check,
            "ceiling_breaches": self.ceiling_breaches(),
        }

    def as_dict(self, require_javascript: bool = True) -> Dict[str, Any]:
        return {
            "schema": SCHEMA_VERSION,
            "root": self.root,
            "summary": self.summary(require_javascript=require_javascript),
            "coverage": [c.as_dict() for c in self.coverage()],
            "files": [s.as_dict() for s in self.files],
            "findings": [f.as_dict() for f in self.findings],
            "vendored": [f.as_dict() for f in self.vendored],
            "js_check_error": self.js_check_error,
        }


# --------------------------------------------------------------------------- #
# Discovery
# --------------------------------------------------------------------------- #


def _is_entry_point(rel: str) -> bool:
    name = Path(rel).stem
    return bool(_ENTRY_POINT_NAMES.search(name))


def iter_source_files(root: Path) -> Iterator[Tuple[Path, str, str]]:
    """Yield ``(absolute_path, relative_posix_path, language)`` for every source file.

    Discovery is sorted and directory-pruned so the same tree always produces the
    same order on Windows, Linux and macOS.
    """

    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in EXCLUDED_DIRS and not d.endswith(".egg-info")
        )
        for filename in sorted(filenames):
            if filename.endswith(".py"):
                language = "python"
            elif filename.endswith((".js", ".mjs")):
                language = "javascript"
            else:
                continue
            absolute = Path(dirpath) / filename
            rel = absolute.relative_to(root).as_posix()
            yield absolute, rel, language


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- #
# Python analysis
# --------------------------------------------------------------------------- #


def _is_mutable(node: ast.AST) -> bool:
    if isinstance(node, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in {
            "list",
            "dict",
            "set",
            "bytearray",
            "defaultdict",
            "OrderedDict",
            "deque",
            "Counter",
        }
    return False


def _body_is_only_pass(body: Sequence[ast.stmt]) -> bool:
    """True when a handler body is a bare ``pass`` (optionally with a comment/doc)."""

    saw_pass = False
    for statement in body:
        if isinstance(statement, ast.Pass):
            saw_pass = True
        elif isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):
            # A string constant is a comment-like statement; harmless.
            continue
        else:
            return False
    return saw_pass


def _decorator_is_property_setter(node: ast.AST) -> bool:
    """True for ``@x.setter``/``@x.getter``/``@x.deleter``/``@overload``.

    These legitimately define the same name more than once in one scope, so the
    duplicate-definition rule must not fire on them.
    """

    for decorator in getattr(node, "decorator_list", ()):
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if isinstance(target, ast.Attribute) and target.attr in {
            "setter",
            "getter",
            "deleter",
        }:
            return True
        if isinstance(target, ast.Name) and target.id == "overload":
            return True
        if isinstance(target, ast.Attribute) and target.attr == "overload":
            return True
    return False


def _scope_name(node: ast.AST) -> str:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return node.name
    if isinstance(node, ast.ClassDef):
        return node.name
    return ""


def _sub_blocks(statement: ast.stmt) -> Iterator[Sequence[ast.stmt]]:
    """Yield the nested statement blocks of *statement* that need their own scope check."""

    for field_name in ("body", "orelse", "finalbody"):
        block = getattr(statement, field_name, None)
        if isinstance(block, list) and block and isinstance(block[0], ast.stmt):
            yield block
    if isinstance(statement, ast.Try):
        for handler in statement.handlers:
            if handler.body:
                yield handler.body
    match = getattr(ast, "Match", None)
    if match is not None and isinstance(statement, match):
        for case in statement.cases:  # type: ignore[attr-defined]
            if case.body:
                yield case.body


def _check_scope(body: Sequence[ast.stmt], rel: str, package: str) -> List[Finding]:
    """Duplicate definitions in exactly one scope, then recurse into children.

    Only names defined *directly* in this body are compared, so conditional
    definitions inside ``if``/``try`` blocks are not treated as shadowing: the
    ``try: import x except ImportError: x = None`` and ``if TYPE_CHECKING``
    fallback patterns are correct as written.

    A redefinition is not reported when the earlier binding was captured under a
    different name first (``_Base = Facade`` followed by ``class Facade(_Base)``).
    That is deliberate progressive layering and the earlier class is still
    reachable through the alias.
    """

    findings: List[Finding] = []
    seen: Dict[str, int] = {}
    aliased: set[str] = set()

    for statement in body:
        if isinstance(statement, ast.Assign) and isinstance(statement.value, ast.Name):
            for target in statement.targets:
                if isinstance(target, ast.Name) and statement.value.id in seen:
                    aliased.add(statement.value.id)
            continue

        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = _scope_name(statement)
            if not _decorator_is_property_setter(statement):
                if name in seen and name not in aliased:
                    findings.append(
                        Finding(
                            package=package,
                            path=rel,
                            line=statement.lineno,
                            rule="duplicate-definition",
                            detail=f"{name} first defined on line {seen[name]}",
                        )
                    )
                else:
                    seen.setdefault(name, statement.lineno)
            findings.extend(_check_scope(statement.body, rel, package))
            continue

        for block in _sub_blocks(statement):
            findings.extend(_check_scope(block, rel, package))

    return findings


def _is_main_guard(node: ast.If) -> bool:
    """True for ``if __name__ == "__main__":`` in either operand order."""

    test = node.test
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return False
    if not isinstance(test.ops[0], ast.Eq):
        return False

    def is_name(node_: ast.AST) -> bool:
        return isinstance(node_, ast.Name) and node_.id == "__name__"

    def is_main(node_: ast.AST) -> bool:
        return isinstance(node_, ast.Constant) and node_.value == "__main__"

    left = test.left
    right = test.comparators[0]
    return (is_name(left) and is_main(right)) or (is_name(right) and is_main(left))


_LOGGER_NAMES = frozenset({"logging", "logger", "log", "LOGGER", "LOG"})


def _own_scope_nodes(node: ast.AST) -> Iterator[ast.AST]:
    """Yield *node* and its descendants without entering a nested scope.

    A ``return`` or ``await`` inside a function defined within a ``finally``
    block belongs to that function, not to the enclosing one, so scope-bounded
    rules must stop at the boundary.
    """

    pending: List[ast.AST] = [node]
    while pending:
        current = pending.pop()
        yield current
        if isinstance(
            current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
        ):
            continue
        pending.extend(ast.iter_child_nodes(current))


def _awaits_in_own_body(node: ast.AsyncFunctionDef) -> bool:
    """True when *node* itself awaits, ignoring nested scopes."""

    return any(
        isinstance(child, (ast.Await, ast.AsyncWith, ast.AsyncFor))
        for statement in node.body
        for child in _own_scope_nodes(statement)
    )


def _yields_in_own_body(node: ast.AsyncFunctionDef) -> bool:
    """True when the function is an async generator in its own scope."""

    return any(
        isinstance(child, (ast.Yield, ast.YieldFrom))
        for statement in node.body
        for child in _own_scope_nodes(statement)
    )


def _is_logger_owner(node: ast.AST) -> bool:
    """True for ``logging``, a ``logger`` object, or ``getLogger(__name__)``."""

    if isinstance(node, ast.Name):
        return node.id in _LOGGER_NAMES
    if isinstance(node, ast.Attribute):
        return node.attr in _LOGGER_NAMES
    if isinstance(node, ast.Call):
        callee = node.func
        if isinstance(callee, ast.Name):
            return callee.id in {"getLogger", "get_logger"}
        if isinstance(callee, ast.Attribute):
            return callee.attr in {"getLogger", "get_logger"}
    return False


def _comparison_pairs(
    node: ast.Compare,
) -> Iterator[Tuple[ast.expr, ast.cmpop, ast.expr]]:
    """Every adjacent operand pair, so a literal on the left is seen too."""

    left = node.left
    for operator, right in zip(node.ops, node.comparators):
        yield left, operator, right
        left = right


def _target_names(targets: Sequence[ast.AST]) -> Iterator[str]:
    """Names bound by an assignment target list, including ``self.api_key``."""

    for target in targets:
        if isinstance(target, ast.Name):
            yield target.id
        elif isinstance(target, ast.Attribute):
            yield target.attr
        elif isinstance(target, (ast.Tuple, ast.List)):
            yield from _target_names(target.elts)


def _credential_shaped_literal(value: ast.AST) -> str | None:
    """The literal if it looks like a secret rather than an endpoint or path."""

    if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
        return None
    literal = value.value
    if len(literal) < 24 or _CREDENTIAL_PLACEHOLDER.search(literal):
        return None
    if literal.startswith(("http://", "https://", "ws://", "wss://")):
        return None
    head = literal.split("/", 1)[0]
    if "/" in literal and "." in head:
        return None
    return literal


def _iter_terminal_violations(body: Sequence[ast.stmt]) -> Iterator[Tuple[int, str]]:
    for index, statement in enumerate(body[:-1]):
        if isinstance(statement, ast.Return):
            kind = "return"
        elif isinstance(statement, ast.Raise):
            kind = "raise"
        elif isinstance(statement, ast.Continue):
            kind = "continue"
        elif isinstance(statement, ast.Break):
            kind = "break"
        else:
            continue
        yield body[index + 1].lineno, kind


class _Visitor(ast.NodeVisitor):
    """Rule checks that only need one node and its immediate neighbourhood."""

    def __init__(
        self, rel: str, package: str, is_test: bool, root: Path | None = None
    ) -> None:
        self.root = root
        self.rel = rel
        self.package = package
        self.is_test = is_test
        self.findings: List[Finding] = []
        self._main_guard_depth = 0
        self._os_system_names: set[str] = set()
        self._format_spec_depth = 0

    def add(self, node: ast.AST, rule: str, detail: str = "") -> None:
        self.findings.append(
            Finding(
                package=self.package,
                path=self.rel,
                line=getattr(node, "lineno", 1),
                rule=rule,
                detail=detail,
            )
        )

    # -- handlers ---------------------------------------------------------- #

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.type is None:
            self.add(node, "bare-except")
        elif _body_is_only_pass(node.body):
            self.add(node, "silent-except", ast.unparse(node.type)[:60])
        self.generic_visit(node)

    # -- calls ------------------------------------------------------------- #

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func

        # A bare-name eval/exec is the dangerous form. ``model.eval()`` is a
        # method call on a torch module and must never be reported as eval().
        # eval is an error, exec a ratcheted warning: exec has legitimate
        # code-generation uses, eval almost never does.
        if isinstance(func, ast.Name) and func.id in {"eval", "exec"}:
            first = node.args[0] if node.args else None
            if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                self.add(
                    node,
                    "unguarded-eval" if func.id == "eval" else "dynamic-exec",
                    func.id,
                )

        if isinstance(func, ast.Attribute):
            if (
                func.attr == "system"
                and isinstance(func.value, ast.Name)
                and func.value.id == "os"
            ):
                self.add(node, "os-system")
        elif isinstance(func, ast.Name) and func.id in self._os_system_names:
            # ``from os import system`` reaches the same shell without the prefix.
            self.add(node, "os-system", func.id)

        for keyword in node.keywords:
            if (
                keyword.arg == "shell"
                and isinstance(keyword.value, ast.Constant)
                and keyword.value.value is True
            ):
                self.add(node, "shell-true")

        if isinstance(func, ast.Attribute) and func.attr == "warn":
            if _is_logger_owner(func.value):
                self.add(node, "logging-warn")

        if (
            isinstance(func, ast.Name)
            and func.id == "print"
            and not self.is_test
            and not self._main_guard_depth
            and not _is_entry_point(self.rel)
        ):
            self.add(node, "print-in-library")

        self.generic_visit(node)

    # -- __main__ guard ---------------------------------------------------- #

    def visit_If(self, node: ast.If) -> None:
        if _is_main_guard(node):
            self._main_guard_depth += 1
            self.generic_visit(node)
            self._main_guard_depth -= 1
            return
        self.generic_visit(node)

    # -- definitions ------------------------------------------------------- #

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._check_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._check_function(node)

    def _check_function(self, node: ast.AST) -> None:
        # ``def main()``/``def cli()`` is where a module is allowed to speak to
        # a human; stdout anywhere else in a library is a design smell.
        is_cli_entry = getattr(node, "name", "") in {"main", "cli"}
        if is_cli_entry:
            self._main_guard_depth += 1
        args = node.args  # type: ignore[attr-defined]
        for default in list(args.defaults) + [d for d in args.kw_defaults if d is not None]:
            if _is_mutable(default):
                self.add(node, "mutable-default", node.name)  # type: ignore[attr-defined]
                break

        if isinstance(node, ast.AsyncFunctionDef):
            # An async generator produces values asynchronously without awaiting.
            if not _awaits_in_own_body(node) and not _yields_in_own_body(node):
                self.add(node, "async-without-await", node.name)

        self.generic_visit(node)
        if is_cli_entry:
            self._main_guard_depth -= 1

    # -- expressions ------------------------------------------------------- #

    def visit_Compare(self, node: ast.Compare) -> None:
        # Both operands matter: ``"ready" is value`` is the same defect as
        # ``value is "ready"``, and ``None == value`` the same as ``value == None``.
        for left, operator, right in _comparison_pairs(node):
            if isinstance(operator, (ast.Eq, ast.NotEq)):
                if any(
                    isinstance(candidate, ast.Constant) and candidate.value is None
                    for candidate in (left, right)
                ):
                    self.add(node, "eq-none")
                    continue

            if isinstance(operator, (ast.Is, ast.IsNot)):
                for candidate in (left, right):
                    if not isinstance(candidate, ast.Constant):
                        continue
                    value = candidate.value
                    # bool identity (``flag is True``) is a deliberate strict
                    # check; str/int/float identity is the real defect.
                    if isinstance(value, (str, int, float)) and not isinstance(
                        value, bool
                    ):
                        self.add(node, "is-literal", repr(value)[:40])
                        break
                continue

            if isinstance(operator, ast.Eq):
                for candidate in (left, right):
                    if (
                        isinstance(candidate, ast.Call)
                        and isinstance(candidate.func, ast.Name)
                        and candidate.func.id == "type"
                    ):
                        self.add(node, "type-equality")
                        break

        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if any(alias.name == "*" for alias in node.names):
            self.add(node, "wildcard-import", node.module or "")
        if node.module == "os":
            for alias in node.names:
                if alias.name == "system":
                    self._os_system_names.add(alias.asname or alias.name)
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr in {"utcnow", "utcfromtimestamp"}:
            self.add(node, "deprecated-utcnow", node.attr)
        self.generic_visit(node)

    def visit_FormattedValue(self, node: ast.FormattedValue) -> None:
        # A format spec (``{value:.2f}``) is itself a JoinedStr containing only
        # a constant. It is not an f-string and must never be reported as one.
        self.visit(node.value)
        if node.format_spec is not None:
            self._format_spec_depth += 1
            self.visit(node.format_spec)
            self._format_spec_depth -= 1

    def visit_JoinedStr(self, node: ast.JoinedStr) -> None:
        if not self._format_spec_depth and not any(
            isinstance(value, ast.FormattedValue) for value in node.values
        ):
            self.add(node, "fstring-no-placeholder")
        self.generic_visit(node)

    def visit_Try(self, node: ast.Try) -> None:
        for statement in node.finalbody:
            # Scope-bounded: a return inside a function *defined* in the finally
            # block is that function's return and does not discard anything.
            for child in _own_scope_nodes(statement):
                if isinstance(child, ast.Return):
                    self.add(child, "return-in-finally")
                    break
        self.generic_visit(node)

    # -- unreachable ------------------------------------------------------- #

    def _visit_block(self, body: Sequence[ast.stmt]) -> None:
        for line, kind in _iter_terminal_violations(body):
            self.findings.append(
                Finding(self.package, self.rel, line, "unreachable-code", f"after {kind}")
            )

    def generic_visit(self, node: ast.AST) -> None:
        for field_name, value in ast.iter_fields(node):
            if field_name == "body" and isinstance(value, list):
                self._visit_block([s for s in value if isinstance(s, ast.stmt)])
            elif field_name in {"orelse", "finalbody"} and isinstance(value, list):
                self._visit_block([s for s in value if isinstance(s, ast.stmt)])
        super().generic_visit(node)

    # -- credentials ------------------------------------------------------- #

    def visit_Assign(self, node: ast.Assign) -> None:
        self._check_credentials(node, node.targets, node.value)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self._check_credentials(node, [node.target], node.value)
        self.generic_visit(node)

    def _check_credentials(
        self, node: ast.AST, targets: Sequence[ast.AST], value: ast.AST
    ) -> None:
        if self.is_test:
            return
        if isinstance(value, ast.Dict):
            # ``{"api_key": "..."}`` is the same leak as ``API_KEY = "..."``.
            for key, item in zip(value.keys, value.values):
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    if not self._is_workflow_reference(key.value, item):
                        self._check_credential_name(node, key.value, item)
            return
        if len(targets) == 1 and isinstance(targets[0], (ast.Tuple, ast.List)):
            # ``api_key, host = "...", "..."`` binds the secret positionally; a
            # scalar check of the whole tuple would miss it entirely.
            elements: Sequence[ast.AST] = targets[0].elts
            if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(
                elements
            ):
                for target, item in zip(elements, value.elts):
                    self._check_credentials(node, [target], item)
                return
        for name in _target_names(targets):
            self._check_credential_name(node, name, value)

    def _is_workflow_reference(self, name: str, value: ast.AST) -> bool:
        # A mapping from an existing Python file to an existing workflow is
        # file routing metadata, not a credential assignment. Unresolved
        # references and ordinary credential fields retain the normal check.
        if self.root is None or not isinstance(value, ast.Constant):
            return False
        workflow = value.value
        if not isinstance(workflow, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+\.ya?ml", workflow):
            return False
        if not re.fullmatch(r"[A-Za-z0-9_./-]+\.py", name) or "/" not in name:
            return False
        try:
            source = (self.root / name).resolve()
            target = (self.root / ".github/workflows" / workflow).resolve()
            return (
                source.is_relative_to(self.root)
                and target.is_relative_to(self.root / ".github/workflows")
                and source.is_file()
                and target.is_file()
            )
        except (OSError, RuntimeError):
            return False

    def _check_credential_name(self, node: ast.AST, name: str, value: ast.AST) -> None:
        if _credential_shaped_literal(value) is None:
            return
        if not _CREDENTIAL_NAME.search(name):
            return
        if _CREDENTIAL_SUFFIX.search(name):
            return
        self.add(node, "hardcoded-credential", name)


def python_findings(
    source: str, rel: str, package: str, *, root: Path | None = None
) -> List[Finding]:
    """Analyse one Python file and return every finding.

    A file that cannot be parsed yields exactly one ``syntax-error`` finding; the
    scan continues with the rest of the fabric.
    """

    is_test = package in TEST_PACKAGES
    findings: List[Finding] = []

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            tree = ast.parse(source, filename=rel)
        except SyntaxError as exc:
            return [
                Finding(
                    package,
                    rel,
                    exc.lineno or 1,
                    "syntax-error",
                    f"{exc.__class__.__name__}: {exc.msg}",
                )
            ]
        except Exception as exc:  # noqa: BLE001 - a broken file must not abort the scan
            return [
                Finding(
                    package,
                    rel,
                    1,
                    "syntax-error",
                    f"{exc.__class__.__name__}: {str(exc)[:120]}",
                )
            ]

        for warning in caught:
            # 3.11 reports invalid escapes as DeprecationWarning; 3.12 and later
            # as SyntaxWarning. Both are the same defect.
            if issubclass(warning.category, (SyntaxWarning, DeprecationWarning)):
                findings.append(
                    Finding(
                        package,
                        rel,
                        getattr(warning, "lineno", 1),
                        "syntax-warning",
                        str(warning.message)[:120],
                    )
                )

    visitor = _Visitor(rel, package, is_test, root)
    visitor.visit(tree)
    findings.extend(visitor.findings)
    findings.extend(_check_scope(tree.body, rel, package))

    if not is_test and ast.get_docstring(tree) is None and Path(rel).name not in {
        "__init__.py",
        "__main__.py",
    }:
        findings.append(Finding(package, rel, 1, "missing-module-docstring"))

    return findings


# --------------------------------------------------------------------------- #
# JavaScript analysis
# --------------------------------------------------------------------------- #


def _javascript_findings(
    files: Sequence[Tuple[Path, str, str]]
) -> Tuple[List[Finding], str, str]:
    """Syntax-check every JavaScript file with ``node --check``.

    Returns ``(findings, status, error)``. When Node is not installed the check
    is reported as ``unavailable`` rather than silently passing.
    """

    node = shutil.which("node")
    if not node:
        return [], "unavailable", "node executable not found on PATH"

    findings: List[Finding] = []
    for absolute, rel, _ in files:
        try:
            completed = subprocess.run(
                [node, "--check", str(absolute)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            # Keep what was already proven: a timeout on file 30 of 36 must not
            # erase the verdict on files 1-29.
            return findings, "unavailable", f"{absolute}: {exc}"
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip().splitlines()
            message = detail[0] if detail else "node --check failed"
            findings.append(
                Finding(
                    package=rel.split("/", 1)[0],
                    path=rel,
                    line=1,
                    rule="syntax-error",
                    detail=f"javascript: {message[:160]}",
                )
            )
    return findings, "ok", ""


# --------------------------------------------------------------------------- #
# Scan
# --------------------------------------------------------------------------- #


def _package_of(rel: str) -> str:
    return rel.split("/", 1)[0] if "/" in rel else "(root)"


def scan(root: Path | str, check_javascript: bool = True) -> Report:
    """Scan every source file under *root* and return a deterministic report."""

    root = Path(root).resolve()
    report = Report(root=str(root))

    python_sources: List[Tuple[str, str]] = []
    javascript_files: List[Tuple[Path, str, str]] = []

    for absolute, rel, language in iter_source_files(root):
        try:
            raw = absolute.read_bytes()
        except OSError as exc:
            report.findings.append(
                Finding(
                    package=_package_of(rel),
                    path=rel,
                    line=1,
                    rule="syntax-error",
                    detail=f"unreadable: {exc.__class__.__name__}",
                )
            )
            continue

        text = raw.decode("utf-8", errors="replace")
        package = _package_of(rel)
        report.files.append(
            SourceFile(
                path=rel,
                package=package,
                language=language,
                lines=text.count("\n") + (1 if text and not text.endswith("\n") else 0),
                sha256=_sha256(raw),
            )
        )
        if language == "python":
            # The bytes were already decoded to count lines and hash the file;
            # re-reading the path would double the I/O for no gain.
            python_sources.append((rel, text))
        else:
            javascript_files.append((absolute, rel, language))

    for rel, source in python_sources:
        found = python_findings(source, rel, _package_of(rel), root=root)
        if rel in VENDORED_FILES:
            report.findings.extend(f for f in found if f.severity == "error")
            report.vendored.extend(f for f in found if f.severity == "warn")
        else:
            report.findings.extend(found)

    if check_javascript and javascript_files:
        js_findings, status, error = _javascript_findings(javascript_files)
        report.findings.extend(js_findings)
        report.javascript_check = status
        report.js_check_error = error
    elif javascript_files:
        report.javascript_check = "skipped"

    report.findings.sort()
    return report


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #


def _format_human(
    report: Report, limit: int = 25, require_javascript: bool = True
) -> str:
    lines: List[str] = []
    lines.append(
        f"source integrity: {len(report.files)} files, {report.lines_scanned} lines "
        f"(javascript syntax check: {report.javascript_check})"
    )
    lines.append(
        f"errors: {len(report.errors)}   warnings: {len(report.warnings)}   "
        f"digest: {report.digest()[:16]}"
    )
    if report.vendored:
        by_rule: Dict[str, int] = {}
        for finding in report.vendored:
            by_rule[finding.rule] = by_rule.get(finding.rule, 0) + 1
        detail = ", ".join(f"{rule} x{count}" for rule, count in sorted(by_rule.items()))
        lines.append(
            "vendored (byte-pinned, not editable): "
            f"{len(report.vendored)} findings suppressed ({detail})"
        )

    if report.errors:
        lines.append("")
        lines.append("ERRORS (budget is zero):")
        for finding in report.errors[:limit]:
            detail = f"  [{finding.detail}]" if finding.detail else ""
            lines.append(f"  {finding.path}:{finding.line}  {finding.rule}{detail}")
        if len(report.errors) > limit:
            lines.append(f"  ... {len(report.errors) - limit} more")

    breaches = report.ceiling_breaches()
    if breaches:
        lines.append("")
        lines.append("WARNING CEILING BREACHES:")
        for breach in breaches[:limit]:
            lines.append(
                f"  {breach['rule']} in {breach['package']}: "
                f"{breach['count']} > {breach['ceiling']} ({breach['reason']})"
            )
        lines.append("")
        lines.append(
            "  Fix the new findings, or raise the ceiling in "
            "icarus_engine/source_integrity.py::WARN_CEILINGS as a reviewed change."
        )
        lines.append(
            "  Print the current block with: python -m icarus_engine.source_integrity "
            "--print-ratchet"
        )

    failing_rules = sorted(
        {finding.rule for finding in report.errors}
        | {breach["rule"] for breach in breaches}
    )
    if failing_rules:
        lines.append("")
        lines.append("how to fix:")
        for rule_id in failing_rules:
            rule = RULES_BY_ID[rule_id]
            lines.append(f"  {rule_id}  ({rule.title})")
            lines.append(f"      {rule.guidance}")

    counts = report.counts()
    if counts:
        lines.append("")
        lines.append("counts by rule:")
        for rule, count in counts.items():
            lines.append(f"  {count:6d}  {rule}  [{RULES_BY_ID[rule].severity}]")

    lines.append("")
    for coverage in report.coverage():
        lines.append(
            f"  {coverage.package:24s} {coverage.python_files:4d} py  "
            f"{coverage.javascript_files:4d} js  {coverage.lines:7d} lines"
        )

    if report.unreviewed_javascript():
        lines.append("")
        lines.append(
            f"JavaScript NOT verified ({report.javascript_check}): "
            f"{report.js_check_error or 'no detail'}"
        )
        lines.append(
            "  --check fails in this state; pass --no-js to acknowledge the gap."
        )

    slack = report.ceiling_slack()
    if slack:
        total = sum(entry["slack"] for entry in slack)
        lines.append("")
        lines.append(
            f"ledger slack: {total} finding(s) below their ceilings; "
            "run --print-ratchet to tighten the ledger."
        )

    reasons = report.blocking_reasons(require_javascript=require_javascript)
    lines.append("")
    if reasons:
        lines.append("NOT CONFORMANT: " + "; ".join(reasons))
    else:
        lines.append("CONFORMANT")
    return "\n".join(lines)


def _format_ratchet(report: Report) -> str:
    observed = report.observed_by_rule_package()

    lines = [
        "# Generated by: python -m icarus_engine.source_integrity --print-ratchet",
        "# Paste into WARN_CEILINGS. Counts may fall freely; raising one is a",
        "# reviewed decision, not a routine regeneration.",
        "WARN_CEILINGS: Mapping[str, Mapping[str, int]] = {",
    ]
    for rule in sorted(observed):
        lines.append(f'    "{rule}": {{')
        for package in sorted(observed[rule]):
            lines.append(f'        "{package}": {observed[rule][package]},')
        lines.append("    },")
    lines.append("}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def _format_coverage(report: Report) -> str:
    """Markdown table of what the scan actually read, for the documentation.

    Hand-typed counts drift the moment a file is added, and a document that calls
    itself a truth contract must not carry numbers nobody regenerated.
    """

    rows = ["| Package | Python | JavaScript | Lines |", "|---|---:|---:|---:|"]
    python_files = javascript_files = lines = 0
    for coverage in report.coverage():
        rows.append(
            f"| `{coverage.package}` | {coverage.python_files} | "
            f"{coverage.javascript_files} | {coverage.lines:,} |"
        )
        python_files += coverage.python_files
        javascript_files += coverage.javascript_files
        lines += coverage.lines
    rows.append(
        f"| **total** | **{python_files}** | **{javascript_files}** | **{lines:,}** |"
    )
    return "\n".join(rows)


def _default_root() -> Path:
    return Path(__file__).resolve().parents[1]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m icarus_engine.source_integrity",
        description="Scan every ICARUS source file and enforce the integrity contract.",
    )
    parser.add_argument(
        "--root",
        default=None,
        help=(
            "project root (default: repository root); the ledger and the vendored "
            "exemption are repository-root-relative, so a subtree measures cleanly "
            "but cannot be judged against them"
        ),
    )
    parser.add_argument("--json", action="store_true", help="emit the full JSON report")
    parser.add_argument("--check", action="store_true", help="exit 1 when not conformant")
    parser.add_argument(
        "--no-js",
        action="store_true",
        help="skip `node --check` and explicitly accept that JavaScript is unverified",
    )
    parser.add_argument(
        "--print-ratchet",
        action="store_true",
        help="print the WARN_CEILINGS block for the current tree and exit",
    )
    parser.add_argument(
        "--print-coverage",
        action="store_true",
        help="print the per-package coverage table for the documentation and exit",
    )
    parser.add_argument("--limit", type=int, default=25, help="max findings to render")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = scan(args.root or _default_root(), check_javascript=not args.no_js)

    if args.print_coverage:
        print(_format_coverage(report))
        if not args.check:
            return 0
        print()

    if args.print_ratchet:
        print(_format_ratchet(report))
        if not args.check:
            return 0
        print()

    require_javascript = not args.no_js
    if args.json:
        print(
            json.dumps(
                report.as_dict(require_javascript=require_javascript),
                indent=2,
                sort_keys=False,
            )
        )
    else:
        print(
            _format_human(
                report,
                limit=args.limit,
                require_javascript=require_javascript,
            )
        )

    # A gate that silently skips a language is not a gate. `--no-js` is the
    # explicit way to accept the gap, so a runner without Node fails loudly
    # instead of reporting green after checking only Python.
    if args.check and report.blocking_reasons(require_javascript=require_javascript):
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
