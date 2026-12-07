# Whole-fabric source integrity

Every ICARUS source file is parsed on every push, and two contracts are
enforced: **no defects** and **no new debt**.

- Instrument: `icarus_engine/source_integrity.py`
- Gate: `.github/workflows/source-integrity.yml`
- Tests: `tests_engine/test_source_integrity.py`
- Run locally: `python -m icarus_engine.source_integrity --check`

The instrument is offline and read-only. It never imports the modules it
inspects, because importing runs code; it reads, parses and reports.

## Why this exists

ICARUS is not one package. It is seven installable packages
(`icarus_engine`, `icarus_agent`, `icarus_bridge`, `icarus_control`,
`icarus_futures`, `icarus_mobile_gateway`, `icarus_plant`) plus the offline
tooling, studies and two test suites that keep them honest. The old answer to
"is the code sound?" was a list of lint commands someone remembered to run, one
package at a time.

A partial lint is a false claim of health. This module replaces it with one
deterministic pass over **732 files and 194,962 lines**, with per-package
coverage printed as evidence that nothing was skipped.

| Package | Python | JavaScript | Lines |
|---|---:|---:|---:|
| `(root)` | 1 | 0 | 274 |
| `icarus_agent` | 3 | 0 | 80 |
| `icarus_bridge` | 13 | 0 | 3,792 |
| `icarus_control` | 5 | 0 | 981 |
| `icarus_engine` | 303 | 36 | 104,451 |
| `icarus_futures` | 9 | 0 | 2,752 |
| `icarus_mobile_gateway` | 9 | 0 | 1,336 |
| `icarus_plant` | 10 | 0 | 1,425 |
| `studies` | 2 | 0 | 218 |
| `tests` | 6 | 0 | 1,179 |
| `tests_engine` | 324 | 0 | 76,239 |
| `tools` | 11 | 0 | 2,235 |
| **total** | **696** | **36** | **194,962** |

That table is the output of `--print-coverage`, not a transcription: it drifted
twice while it was typed by hand, which is exactly what a truth contract must
not do. Regenerate it with the command and paste the result.

## Two severities, two contracts

### `error` — budget zero

Thirteen rules. There is no baseline and no allow-list: a single error fails
`--check`, and therefore CI.

| Rule | What it rejects |
|---|---|
| `syntax-error` | a module that does not parse (Python or JavaScript) |
| `syntax-warning` | a compiler warning: invalid escape sequence, identity comparison (`DeprecationWarning` before 3.12, `SyntaxWarning` after) |
| `bare-except` | `except:` — catches `KeyboardInterrupt` and `SystemExit` |
| `mutable-default` | `def f(x=[])` — one list shared by every call |
| `duplicate-definition` | the same name defined twice in one scope with the first unreachable |
| `unreachable-code` | a statement after an unconditional `return`/`raise`/`break`/`continue` |
| `return-in-finally` | a `return` that discards the in-flight exception |
| `wildcard-import` | `from x import *` |
| `unguarded-eval` | `eval()` of anything that is not a string literal |
| `os-system` | `os.system(...)` |
| `shell-true` | `subprocess(..., shell=True)` |
| `is-literal` | `x is "ready"` — identity, not equality, against a `str`/`int`/`float` |
| `hardcoded-credential` | a credential-shaped name or mapping key assigned a non-URL literal of 24+ characters |

Three rules carry precision that matters more than their brevity:

- **`duplicate-definition`** is scope-aware. Two `__init__` methods in two
  classes are fine. `@x.setter` and `@overload` are fine. Progressive facade
  layering is fine: when `_Base = Facade` runs before `class Facade(_Base)`,
  the earlier class is still reachable through the alias.
- **`unguarded-eval`** only matches the **builtin called by name**.
  `model.eval()` is a torch method, not `eval()`, and is never reported.
  `exec()` is a warning, not an error: it has legitimate code-generation uses.
- **`hardcoded-credential`** ignores endpoint constants. An OAuth *token URL*
  is configuration, not a secret. It never fires under `tests/` or
  `tests_engine/`, where credential-shaped fixtures are normal, and it covers
  mapping keys and `self.api_key` attribute targets as well as plain names.

At the time of writing the fabric reports **zero errors**.

### `warn` — ratcheted, never ratcheted away

Ten rules whose correction is either a judgement call or too large to land
safely in one change:

| Rule | Current | Why it is not an error |
|---|---:|---|
| `silent-except` | 83 | mostly best-effort closes and retry loops; the two blind spots that swallowed real failures now record them |
| `print-in-library` | 8 | stdout belongs to entry points; `__main__` guards, `main`/`cli` functions and entry-point filenames are exempt |
| `async-without-await` | 6 | all reviewed: `start()` is awaited by the lifespan; `intelligence_stream` returns a `StreamingResponse` whose generator is async; the four in `tests_engine` are async fixtures that never await |
| `dynamic-exec` | 1 | a test executing a workflow's own inline block |
| `missing-module-docstring` | 0 | every ICARUS-owned module opens with a sentence saying what it owns; the four byte-pinned DIVINE files are parsed, their errors still block, and their warnings are reported separately |
| `fstring-no-placeholder` | 0 | see below: the first measurement of this rule was wrong |
| `deprecated-utcnow` | 0 | `datetime.utcnow()` returns naive UTC |
| `logging-warn` | 0 | `logging.warn()` is deprecated |
| `type-equality` | 0 | `type(x) == T` misses subclasses |
| `eq-none` | 0 | `== None` instead of `is None` |

Totals: **98 warnings, 0 errors**.

One warning deserves its own note. The first measurement reported 248 dead
`f` prefixes, and that number was wrong: CPython represents a format spec such
as `.2f` as its own constant-only `JoinedStr`, so every formatted string in the
fabric looked like an f-string with no placeholder. The rule now knows about
format specs and reports **zero**. The correction mattered -- a refactor driven
by the first number would have rewritten hundreds of valid lines for nothing.

One category has been cleared rather than merely capped: every ICARUS-owned
module that lacked a docstring now opens with a sentence saying what it owns, so
that rule is enforced at zero and has no ledger entry left to drift. The four
byte-pinned DIVINE sources are the exception, and not a quiet one: the gate still
parses them but reports their findings separately, because their bytes must match
an upstream git blob exactly and a rule that demanded an edit there would be
unsatisfiable. Only warnings are exempt: an unparseable pinned file still fails
the gate, because a broken pin is exactly what the gate must say out loud. The
two docstrings this change first added to them were reverted when
`test_native_subsystem_sources` caught the broken pin -- which is the behaviour a
truth contract should have.

The gateway needed more care. Eleven FastAPI routes declared `async` without
awaiting anything are plain `def` now, so Starlette runs them in a worker thread
and a blocking read no longer stalls the event loop. The last four could not move
at first: they query an `IntelligenceFabric` whose SQLite connection was
thread-affine, and off the loop every call raised `ProgrammingError` -- which the
command-plane suite caught. Rather than leave that as a rule the next handler
author has to remember, the fabric now opens its connection with
`check_same_thread=False` and runs every statement under one re-entrant lock, so
a worker thread is safe by construction and all eleven routes are `def`.

The ceiling is stored in `WARN_CEILINGS`, keyed by rule *and* package. A count
may fall without any ledger edit; the report then prints the accumulated
**slack** so a tightening edit is visible rather than forgotten. A count may
never rise, and debt may not be moved into another package while the
fabric-wide total stays constant. Raising a ceiling is an edit to reviewed
code, not a routine regeneration.

When `--check` fails on a breach it prints both the offending counts and the
command that regenerates the block:

```bash
python -m icarus_engine.source_integrity --print-ratchet
```

## Command line

```bash
python -m icarus_engine.source_integrity            # human report
python -m icarus_engine.source_integrity --check    # exit 1 when not conformant
python -m icarus_engine.source_integrity --json     # full machine-readable report
python -m icarus_engine.source_integrity --print-ratchet
python -m icarus_engine.source_integrity --print-coverage   # the table above
python -m icarus_engine.source_integrity --no-js    # skip node --check
python -m icarus_engine.source_integrity --root <dir>
```

`--check` also fails when JavaScript files exist but were not verified, because
a gate that silently skips a language is not a gate. `--no-js` is the explicit
way to accept that gap on a machine without Node.

The ledger and the vendored exemption are keyed to repository-root paths, so
`--root <subdir>` measures a subtree cleanly but cannot be judged against them:
its ceiling keys and its exemption paths will not match. Run from the root to
judge a change.

The JSON report contains the summary, per-package coverage, every file with
its SHA-256 and line count, and every finding. `digest()` is a stable hash of
the whole result, suitable for a receipt: the same bytes produce the same
digest. It hashes file bytes, not parsed meaning, so a CRLF checkout and the LF
blob CI checks out give different digests for the same source; compare digests
within one checkout, never across machines.

## Adding a rule

1. Add a `Rule(...)` entry to `RULES` with an id, severity, title and the
   guidance a reader needs in order to fix it.
2. Add the check to `_Visitor`, or to `_check_scope`/`python_findings` if it
   needs scope or module context.
3. Add **both** a positive and a negative test to
   `tests_engine/test_source_integrity.py`. A rule with only a positive test
   drifts into false positives the first time someone legitimately needs the
   construct it forbids.
4. If the rule is a warning, add its measured count to `WARN_CEILINGS` with a
   note saying why the debt is being accepted.

Prefer precision over coverage. A rule that cries wolf gets suppressed, and a
suppressed gate is worse than no gate.

## Deliberate non-goals

- **Formatting and style.** Whitespace, line length, quote style and import
  ordering are not defects and are not reported. This gate must stay stable
  enough to run on every push.
- **Type checking.** No inference, no stub resolution.
- **Import resolution.** Modules are parsed, never imported, so a missing
  dependency is invisible here; the test jobs cover that.
- **Runtime behaviour.** A file can satisfy every rule and still be wrong. This
  is a floor, not a substitute for tests.

## Known limits

- JavaScript is checked for **syntax only**, with `node --check`. Node resolves
  `.mjs` as ESM and `.js` as CommonJS unless a `package.json` says otherwise;
  an ESM-style `.js` file would be misreported until that is configured.
- `print-in-library` ignores `if __name__ == "__main__":` blocks and functions
  named `main`/`cli`, so genuine stdout writes inside library functions are the
  only thing reported.
- `silent-except` cannot tell a deliberate `pass` from a forgotten one. Read
  the site; the ceiling exists because that judgement is not mechanical. The
  two former blind spots now leave a record: the plant supervisor keeps the
  last ingest and status-write failure in `status.json` (`failures` and
  `degraded`), and `plant status` reads that record so it survives a fresh
  process; the mobile gateway counts push attempts, sent messages and failures
  and publishes them from `/healthz`. Those four sites are why the plant and
  gateway ceilings fell to 5 and 9; the rest are teardown and best-effort
  closes, reviewed one at a time.
- The four files in `source_manifest.json` are read, counted and parsed, but
  their **warnings** stay out of the verdict and print as `vendored`; errors are
  never suppressed. The exemption is path-exact, and a contract test asserts the
  list equals the manifest: the three `_divine/__init__.py` adapters are
  ICARUS-owned and are checked like any other module. A warning in pinned bytes
  is un-actionable by construction, so counting it as debt would be noise with
  no legal fix.
- When Node is unavailable, the JavaScript check reports `unavailable` rather
  than silently passing.

## Where this sits

This is a truth contract, not a feature. It answers one question mechanically
-- *is every line of the fabric sound?* -- the same way the other fabric
contracts answer their own single question.

The shared properties are deliberate: deterministic output so two runs can be
compared, offline operation so a gate cannot fail because a provider is down,
no imports of the code under test, and no execution authority of any kind.
Passing this gate proves that a file is well formed. It proves nothing about
whether the strategy is sound, the data is fresh, or an order is safe.
