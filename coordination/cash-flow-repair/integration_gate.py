"""Explicit local, non-Codex regression gate for the synthetic RRE product.

Run from any directory: python products/revenue_recovery/integration_gate.py
No provider calls, deployment, customer records, or network service startup.

Discovery contracts (all derived from measured failures in the QA stack):

* JavaScript regressions are discovered recursively under ``web/`` and are never
  followed through symlinks, so ``web/regressions/nested.test.cjs`` runs.
* JavaScript sources are discovered recursively and every one of them is passed
  to ``node --check``; nested invalid modules cannot reach a green gate.
* ``unittest`` discovery stays inside this tree and its child processes run with
  this tree as their working directory and ``PYTHONPATH``, so same-named test
  modules in another checkout cannot collide with it.
* Symlinked source/test files and directories, and a symlinked web root, fail
  closed with a named reason and exit 2 before any subprocess starts.
"""
from __future__ import annotations

import contextlib
import os
import re
import signal
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

COMMAND_TIMEOUT_SECONDS = 600  # Bound hung tests without skipping any checks.

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent

EXCLUDED_DIR_NAMES = frozenset(
    {"node_modules", "vendor", "vendors", "dist", "build", "coverage", ".cache", "__pycache__"}
)
SOURCE_SUFFIXES = (".js", ".mjs")
TEST_SUFFIXES = (".js", ".mjs", ".cjs")


class UnsafeJavaScriptPath(ValueError):
    """A symlinked or out-of-root JavaScript path; callers must fail closed."""


def _is_test_name(name: str) -> bool:
    return name.startswith("test_") or ".test." in name


def _walk_javascript(web: Path, suffixes: tuple[str, ...], tests: bool) -> tuple[list[Path], list[Path]]:
    """Return (found, rejected) for one deterministic recursive walk.

    ``followlinks=False`` alone would silently omit symlinked directories, so
    each symlinked entry is collected as ``rejected`` instead of being skipped.
    """
    root = web.resolve()
    found: set[Path] = set()
    rejected: list[Path] = []
    for current, dirs, files in os.walk(web, topdown=True, followlinks=False):
        parent = Path(current)
        keep: list[str] = []
        for name in sorted(dirs):
            candidate = parent / name
            if name in EXCLUDED_DIR_NAMES:
                continue
            if candidate.is_symlink():
                rejected.append(candidate)
                continue
            keep.append(name)
        dirs[:] = keep
        for name in sorted(files):
            if not name.endswith(suffixes):
                continue
            if tests and not _is_test_name(name):
                continue
            candidate = parent / name
            if candidate.is_symlink():
                rejected.append(candidate)
                continue
            if not candidate.is_file():
                continue
            resolved = candidate.resolve()
            if not resolved.is_relative_to(root):
                rejected.append(candidate)
                continue
            found.add(resolved)
    return sorted(found), sorted(set(rejected))


def discover_js_tests(web: Path) -> list[Path]:
    """Find nested Node regressions deterministically without following symlinks."""
    if web.is_symlink() or not web.is_dir():
        return []
    found, _rejected = _walk_javascript(web, TEST_SUFFIXES, tests=True)
    return found


def discover_js_sources(web: Path) -> list[Path]:
    """Discover browser scripts recursively; reject symlinked JS sources."""
    if web.is_symlink():
        raise UnsafeJavaScriptPath(f"unsafe symlinked browser directory: {web}")
    if not web.is_dir():
        return []
    found, rejected = _walk_javascript(web, SOURCE_SUFFIXES, tests=False)
    if rejected:
        raise UnsafeJavaScriptPath(f"unsafe symlinked browser source: {rejected[0]}")
    return found


def unsafe_javascript_paths(web: Path) -> list[Path]:
    """Every symlinked source/test file or directory under the browser root."""
    if web.is_symlink():
        return [web]
    if not web.is_dir():
        return []
    _, rejected_sources = _walk_javascript(web, SOURCE_SUFFIXES, tests=False)
    _, rejected_tests = _walk_javascript(web, TEST_SUFFIXES, tests=True)
    return sorted(set(rejected_sources + rejected_tests))


@contextlib.contextmanager
def _repo_importable():
    """Expose the repository root only while discovering this tree.

    Product tests import ``products.revenue_recovery`` absolutely, so the
    repository root must be importable during discovery and during the child
    run. Keeping it scoped avoids a permanently widened import path.
    """
    entry = str(REPO)
    inserted = entry not in sys.path
    if inserted:
        sys.path.insert(0, entry)
    try:
        yield
    finally:
        if inserted:
            try:
                sys.path.remove(entry)
            except ValueError:
                pass


_SCRIPT_SRC = re.compile(
    r"""<script\b[^>]*\bsrc\s*=\s*["']([^"']+)["']""", re.IGNORECASE | re.DOTALL
)


def browser_entrypoint(root: Path) -> tuple[Path, str]:
    """The script ``web/index.html`` actually loads, else the shipped ``app.js``.

    A gate that hardcodes one filename can disagree with the page it gates. The
    shipped page loads ``./app.js``; fixture trees predate ``index.html`` and
    write ``app.js`` directly, so the fallback keeps their contract. When the
    page names its entrypoint, follow the page — including a future rename —
    and refuse a page that loads anything from outside ``web/``.
    """
    web = root / "web"
    index = web / "index.html"
    if index.is_file():
        try:
            html = index.read_text(encoding="utf-8")
        except OSError:
            html = ""
        for src in _SCRIPT_SRC.findall(html):
            if src.startswith(("http://", "https://", "//", "data:", "#")):
                continue
            relative = src.split("?", 1)[0].split("#", 1)[0]
            if not relative:
                continue
            candidate = (web / relative).resolve()
            try:
                candidate.relative_to(web.resolve())
            except ValueError:
                continue
            if candidate.is_file():
                return candidate, candidate.name
    return web / "app.js", "app.js"


def _purge_discovered_modules(root: Path | None = None) -> None:
    """Drop test modules imported from another tree or from deleted trees.

    ``unittest.TestLoader.discover`` imports modules into this process. A module
    of the same name left over from a previous tree (for example another
    temporary checkout) makes the next discovery fail with "module incorrectly
    imported from X". Only test-style module names are touched.
    """
    resolved_root = root.resolve() if root is not None else None
    for name, module in list(sys.modules.items()):
        if not name.startswith(("test", "rre_")):
            continue
        filename = getattr(module, "__file__", None)
        if not filename:
            continue
        path = Path(filename)
        if resolved_root is not None:
            try:
                if path.resolve().is_relative_to(resolved_root):
                    del sys.modules[name]
                    continue
            except OSError:
                pass
        if not path.exists():
            del sys.modules[name]


def run_bounded(argv: list[str], env: dict[str, str], timeout: int = COMMAND_TIMEOUT_SECONDS) -> int:
    """Run a test in its own process group and terminate its descendants on timeout.

    This is local regression tooling, not a sandbox for untrusted executables.
    The working directory is this tree (``ROOT``), so child discovery can only
    see the tree under test.
    """
    options = {"cwd": ROOT, "env": env}
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    process = subprocess.Popen(argv, **options)
    try:
        return process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        cleanup_error = None
        try:
            if os.name == "nt":
                # A nonzero taskkill exit must not be silently treated as cleanup.
                result = subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=15,
                )
                if result.returncode != 0:
                    cleanup_error = RuntimeError(f"taskkill failed: exit {result.returncode}")
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        except (OSError, subprocess.TimeoutExpired) as exc:
            cleanup_error = RuntimeError(f"process-tree cleanup failed: {exc}")
        finally:
            # Reap the direct process even if group/tree cleanup failed.
            if process.poll() is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    # Child exited between poll and kill; still reap it below.
                    pass
                except OSError as exc:
                    cleanup_error = RuntimeError(f"direct process kill failed: {exc}")
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired as exc:
                cleanup_error = RuntimeError(f"direct process did not exit: {exc}")
        if cleanup_error is not None:
            raise cleanup_error
        raise


def main() -> int:
    if not (ROOT / "backend" / "app.py").is_file():
        print("FAIL: expected RRE source tree missing", flush=True)
        return 2
    if shutil.which("node") is None:
        print("FAIL: Node.js required; refusing to silently skip JS regressions", flush=True)
        return 2
    web = ROOT / "web"
    unsafe = unsafe_javascript_paths(web)
    if unsafe:
        print(f"FAIL: unsafe symlinked JavaScript path: {unsafe[0]}", flush=True)
        return 2
    # The gate follows index.html's own entrypoint; test-only trees must not pass
    # the browser gate, and a page that loads a missing or outside script fails.
    entrypoint, entrypoint_name = browser_entrypoint(ROOT)
    if not entrypoint.is_file():
        print(f"FAIL: expected {entrypoint_name} browser entrypoint missing", flush=True)
        return 2
    try:
        js_sources = discover_js_sources(web)
        js_tests = discover_js_tests(web)
    except (OSError, ValueError) as exc:
        print(f"FAIL: browser JavaScript discovery: {exc}", flush=True)
        return 2
    if not js_sources or not js_tests:
        print("FAIL: expected browser source and JS regression tests missing", flush=True)
        return 2
    # A zero-test unittest discovery exits successfully; never treat it as coverage.
    _purge_discovered_modules()
    try:
        with _repo_importable():
            suite = unittest.TestLoader().discover(
                str(ROOT), pattern="test_*.py", top_level_dir=str(ROOT)
            )
            python_count = suite.countTestCases()
    except Exception as exc:
        print(f"FAIL: Python test discovery: {exc}", flush=True)
        return 2
    finally:
        _purge_discovered_modules(ROOT)
    if python_count == 0:
        print("FAIL: Python test discovery found zero tests", flush=True)
        return 2
    print(
        f"DISCOVERED: {python_count} Python test cases and {len(js_tests)} JavaScript test files",
        flush=True,
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT), str(REPO)])
    commands = [
        *[
            (f"JavaScript syntax: {path.name}", ["node", "--check", str(path)])
            for path in js_sources
        ],
        (
            "Python product regressions",
            [
                sys.executable, "-m", "unittest", "discover",
                "-s", str(ROOT), "-t", str(ROOT), "-p", "test_*.py", "-v",
            ],
        ),
        ("JavaScript interaction regressions", ["node", "--test", *map(str, js_tests)]),
    ]
    for label, argv in commands:
        print(f"RUN: {label}", flush=True)
        try:
            returncode = run_bounded(argv, env)
        except subprocess.TimeoutExpired:
            print(f"FAIL: {label}: exceeded {COMMAND_TIMEOUT_SECONDS}s timeout", flush=True)
            return 2
        except (OSError, RuntimeError) as exc:
            print(f"FAIL: {label}: {exc}", flush=True)
            return 2
        if returncode != 0:
            print(f"FAIL: {label}: exit {returncode}", flush=True)
            return 1
        print(f"PASS: {label}", flush=True)
    print("PASS: local synthetic regression gate; NOT production certification", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
