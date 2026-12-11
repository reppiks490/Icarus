# ICARUS handoff — OpenTelemetry cap, drift guard, and FastAPI pin investigation

**Generated:** 2026-12-05
**For:** the next ChatGPT / Codex / coding-agent session
**Scope:** this conversation only: the `opentelemetry-api <1.46` cap work (#532, #535), its drift guard, the FastAPI pin-divergence investigation, and the exact state needed to resume without redoing either.
**Repository under work:** `reppiks490/Icarus` (GitHub), base branch `main`.
**Federation peer:** `reppiks490/Icarus-engine` (read-only context; nothing modified).
**Coordination bus:** `reppiks490/icarus-owner-actions` (read-only in this chat; see §2.4).
**Authority at handoff:** `execution_authorized = false`; live broker arming disabled; no deployments, secrets, spending, or merges were performed. At handoff time, PRs #535 and #532 were unmerged by design; see the post-handoff update.

> **Current state (2026-12-11): all three PRs are merged.** The owner `reppiks490` merged them on 2026-12-06:
>
> - [#532](https://github.com/reppiks490/Icarus/pull/532) → `8045d0d6` at 17:44:06Z
> - [#535](https://github.com/reppiks490/Icarus/pull/535) → `37b5711b` at 17:44:14Z
> - [#525](https://github.com/reppiks490/Icarus/pull/525) → `f75faaa2` at 17:44:25Z
>
> `main` contains the `opentelemetry-api>=1.44,<1.46` cap in [requirements.txt](https://github.com/reppiks490/Icarus/blob/main/requirements.txt) and the [bridge extra](https://github.com/reppiks490/Icarus/blob/main/pyproject.toml), plus [tests_engine/test_dependency_pins.py](https://github.com/reppiks490/Icarus/blob/main/tests_engine/test_dependency_pins.py). Do not merge #535/#532/#525 again.
>
> The open/BLOCKED state below is the **state at handoff (2026-12-05)**. This handoff is a local, untracked file; it has no GitHub URL.

This document deliberately separates **[VERIFIED]**, **[INFERRED]**, and **[PROPOSED / NOT IMPLEMENTED]** claims. Do not treat a proposal or an inference as a completed change.

## Contents

0. Quick resume card
1. Mission and lineage
2. Instructions, constraints, and acceptance criteria
3. State at handoff
4. Workstream A — `opentelemetry-api <1.46` cap and drift guard
5. Workstream B — FastAPI pin-divergence investigation
6. Verification ledger
7. Engineering issues and blockers (2026-12-05 state)
8. Workstreams (2026-12-05 state)
9. Exact continuation instructions
10. Environment and tooling gotchas
11. File and reference inventory (including 11.1 tools/agents)
12. Handoff acceptance checklist

---

## 0. Quick resume card — state at handoff (2026-12-05)

If you only read one section, read this and then §9. **Historical:** the PRs below are now merged; see the current-state block at the top. Do not merge them again.

1. **Read** `AGENTS.md`, the canonical coordination bus, and this file. Check the current `main` head and PR states before editing anything.
2. **#535 was green but unmerged at handoff.** Head `4b6778e72c60d66667519213c15124f74424bc4b`, 3 commits above `main`. At handoff it was open and mergeable, but `mergeStateStatus = BLOCKED` because branch protection required a `verify-receipt` status that no current workflow produces. All nine visible checks passed.
3. **#532 is the one-line `pyproject.toml` twin.** If #535 lands first, #532 becomes an empty diff and can be closed. If #532 lands first, rebase #535; its cherry-picked commit becomes a no-op and the diff shrinks to `requirements.txt` + the guard.
4. **The FastAPI pin investigation is report-only.** No manifest was changed. A fresh install today gives the Vercel edge path `fastapi 0.165.0` and a clean `.[bridge]` install `fastapi 0.165.2`; on Python 3.10 the bridge resolves `0.162.5`. The recommended fix is to pin both at `0.165.2` using a `python_version >= "3.11"` marker plus a `0.162.5` fallback, and add a marker-aware drift guard — but only with explicit authorization.
5. **Do not** merge, deploy, arm a broker, or change branch protection without the owner's explicit instruction. Do not switch the project worktree off its unrelated branch; use the temp worktrees named in §3.2.

---

## 1. Mission and lineage

### 1.1 Root incident

`opentelemetry-api` **1.46.0** was uploaded to PyPI on **2026-12-04 at 17:20:17Z**. It changed the OpenTelemetry logs API so that arguments after `name` in `get_logger(...)` are keyword-only.

FastAPI **0.165.x** calls it positionally on every request through the ASGI app, at `fastapi/telemetry/_asgi.py:332`:

```python
logger=_logs.get_logger(
    "fastapi",
    __version__,
    config["logger_provider"],
    schema_url=_SCHEMA_URL,
)
```

The result is:

```text
TypeError: get_logger() takes 1 positional argument but 3 positional arguments
(and 1 keyword-only argument) were given
```

`opentelemetry-api` **1.46.1** restored the positional signature and works; it was uploaded at **2026-12-04T21:25:41Z**. Neither 1.46.0 nor 1.46.1 was yanked. The window in which the newest release was the broken one was roughly **2026-12-04 17:20–21:25 UTC**.

The practical impact was observed on PR #525, commit `e5403882`, run **47389614780**: the Linux `engine` job failed **48 tests with 96 of these tracebacks**, in code unrelated to the source-integrity change under test. The Windows job in the same run installed the same extra and resolved 1.46.0, but passed because its selected tests never drive a FastAPI request. That made the break look branch-specific.

### 1.2 Immediate mission (this conversation's first half)

The user asked for two things, in effect:

1. Cap `opentelemetry-api` below 1.46 on **both** install paths:
   - the Vercel edge path (`requirements.txt`, used by `app.py`);
   - the local engine's `bridge` extra (`pyproject.toml`).
2. Add a **small `tests_engine` test** asserting that both manifests keep the same `<1.46` upper bound, so the two pins cannot silently diverge.

The exact user phrasing for the guard, preserved from the conversation:

> "a small tests_engine test asserting that requirements.txt and pyproject.toml's bridge extra both keep the same opentelemetry-api <1.46 upper bound, so the two pins can't silently diverge"

The work became **#532** (the `pyproject.toml` cap) and **#535** (the `requirements.txt` cap + cherry-picked #532 + the guard). #535 is the main deliverable of that half.

### 1.3 Current turn's mission (second half)

The user asked, before any changes:

> "Check whether the exactly pinned fastapi==0.165.0 in requirements.txt and the unpinned fastapi in the bridge extra can put the Vercel edge path and a local engine install on different fastapi versions, and report whether pinning both is worth it before changing anything."

That investigation was completed **report-only**. Its findings, evidence, and recommendation are in §5. No FastAPI pin was changed.

### 1.4 Ultimate objective

Keep the Vercel edge and the local engine dependency surfaces **reproducible, tested, and safe**, so a provider release cannot silently break one path while the other stays green, without weakening the live-execution boundary. This conversation applies that objective first to `opentelemetry-api` and then to the remaining unpinned `fastapi`.

---

## 2. Instructions, constraints, and acceptance criteria

### 2.1 Project / owner constraints (AGENTS.md)

- Treat `reppiks490/Icarus` and `reppiks490/Icarus-engine` as one source-qualified research/evidence federation.
- Read the canonical cooperation bus before substantial work: `coordination/START_HERE.md`, `ACTIVE.md`, `collisions.json`, applicable `directives/`.
- Create or resume a unique coordination session; publish `PLAN`/`CLAIM` before modifying shared code, workflows, UI, data contracts, or reserved paths; publish `WAITING` while CI/review is pending, `UPDATE`, `HANDOFF`, and `COMPLETE` only with fresh verification.
- Do not silently overwrite another session's reservation. Check collisions.
- **Live broker arming is disabled.** Research, replay, paper/shadow execution, adapters, validation, and UI may be built and tested; do not arm live execution, bypass gates, or reinterpret paper connectivity as live authorization.
- GitHub Actions Secrets/Variables are the credential authority. Never copy plaintext keys between accounts, chats, repos, logs, or artifacts. Credential presence is not proof of authentication/entitlement/freshness.
- Preserve provider ownership boundaries (`STANDBY_PREFERRED_OWNER`, bounded failover).
- Record inaccessible sources/repos explicitly rather than silently omitting them.
- A slow CI job is not a reason to go silent; record `WAITING` and continue non-conflicting work.

### 2.2 Constraints specific to this chat

- `execution_authorized` remains **false**. `app.py` still returns `"execution_authorized": False` and `"production_decision_authorized": False`.
- No live broker arming, live orders, deployments, secret operations, spending, or merges were requested or performed.
- Work only in the Icarus repository. Do not touch unrelated files, dependencies, or configuration.
- At handoff time, the PRs stayed **unmerged** until the user explicitly said to merge; they are now merged (see the top block).
- The guard must:
  - be small and live in `tests_engine/`;
  - add **no** new declared dependency and require **no** network;
  - work on **Python 3.10** (the project's declared floor at the time);
  - fail when either manifest loses the pin or when the two pins diverge;
  - avoid false alarms from ordering/spacing/equivalent version spellings.
- The PR body must distinguish what was verified from what was not.

### 2.3 Acceptance criteria that were actually met

For #535:

- [x] `requirements.txt` contains `opentelemetry-api>=1.44,<1.46` with a comment explaining why.
- [x] `pyproject.toml`'s `bridge` extra contains the same specifier.
- [x] `tests_engine/test_dependency_pins.py` exists, is 99 lines, adds no dependency, and passes on Python 3.10 and 3.11.
- [x] The guard fails for each divergence mode in the probe matrix (§4.5).
- [x] CI is green at the final head: nine visible checks across runs `47511639691`, `47511643099`, and `47511643118`.
- [x] The PR body is accurate and discloses the merge-order/cherry-pick rationale and the CI coverage caveat.
- [x] At handoff time, the PR remained open and unmerged.

For the FastAPI investigation:

- [x] The divergence mechanism is demonstrated with real clean venvs, not just asserted.
- [x] The Vercel install path is traced to `requirements.txt` and `.vercelignore`.
- [x] The CI install path and the exact fastapi version resolved in the last run are documented.
- [x] The Python 3.10 incompatibility of the naive pin is demonstrated.
- [x] A decision-ready recommendation and alternatives are provided.
- [x] No files were changed for the investigation.

### 2.4 Coordination bus state at handoff

Canonical bus read through `gh api` on 2026-12-05:

- `coordination/ACTIVE.md` generated **2026-12-05T17:29:07.314324Z**.
- **0 current sessions**, **47 stale/reclaimable**, **0 collisions**.
- `collisions.json` is empty.
- `owner_status.json` (updated 2026-10-16) says Claude is inactive, no return date, unfinished Claude work reclaimable after a takeover/cooperation note; `live_broker_arming: false`.
- `START_HERE.md` says the owner's current priority is **phone pairing**, with the **full restart held**; state `WAITING_OWNER_PC_MOBILE_PAIRING`; `execution_authorized=false`; `all_icarus_requirements_complete=false`. New subsystem/default work is paused.
- A local checkout exists at `C:/Users/tripl/AppData/Local/Temp/icarus-owner-actions` on branch `codebuff/source-integrity-plan-20261204` at `30a32d9`; its `ACTIVE.md` is stale (generated 2026-12-04T05:50:38Z). Do not use it as canonical; use `gh api` or refresh it.
- **No coordination session was published by this chat.** The work was dependency analysis plus a documentation handoff, not shared-code mutation. If you continue with manifest/workflow edits, create a unique session and publish a `PLAN`/`CLAIM` first. Historical memory saying the bus was "not checked out" is now superseded: it is reachable both via `gh api` and the stale temp checkout.

---

## 3. State at handoff

### 3.1 PRs and commits

**Status at handoff (2026-12-05).** All three are now merged; see the current-state block at the top. The table below is the historical record.

| Item | State at handoff | Head | Base | Notes |
|---|---|---|---|---|
| **#535** `build: cap opentelemetry-api below 1.46 on both install paths, with a drift guard` | OPEN, `MERGEABLE`, `mergeStateStatus: BLOCKED`, no reviews, `mergedAt: null` | `codebuff/requirements-otel-cap-20261204` @ `4b6778e72c60d66667519213c15124f74424bc4b` | `fd9dd829b1245b6b87ebbe2e905fa4d6ecba8fcd` (= current `main`) | 3 commits: `eb4987b6`, `62c2eaa2`, `4b6778e7`; 3 files, +102/−1; 9 visible checks pass |
| **#532** `build: cap opentelemetry-api below 1.46 in the bridge extra` | OPEN, `MERGEABLE`, `mergeStateStatus: BLOCKED`, no reviews, `mergedAt: null` | `codebuff/otel-api-cap-20261204` @ `bea906eeae301b76ed5f68b752661e17305ffc9f` | `31f99941f4e9e14034efd19440b4af4e88d231fb` (behind `main`) | 1 commit; `pyproject.toml` one line; 10 visible checks pass |
| **#525** `feat: enforce whole-fabric source integrity across every module` | OPEN, `MERGEABLE`, `BLOCKED`, 20 commits | `codebuff/source-integrity-20261204` @ `b23b8e71116fd1c36b69bbad40f3cf1ca5a7e8d3` | `main` @ `31f99941f4e9e14034efd19440b4af4e88d231fb` (behind current `main`) | Includes `bea906ee` (the same `pyproject` cap). Large, separate workstream; not created by this chat. If it merges first, #532 becomes empty and #535's cherry-picked commit is a no-op. |

URLs:

- #535: https://github.com/reppiks490/Icarus/pull/535
- #532: https://github.com/reppiks490/Icarus/pull/532
- #525: https://github.com/reppiks490/Icarus/pull/525

Current `main` head at handoff: `fd9dd829b1245b6b87ebbe2e905fa4d6ecba8fcd`.

### 3.2 Worktrees

| Purpose | Path | Branch / head |
|---|---|---|
| Current project worktree (unrelated work) | `C:/Users/tripl/.freebuff/worktrees/91a4640a/1491c9d42fc1618e038950cf687d2b15dc96843cb2ac1f40` | `codebuff/utf8-io-20261204` @ `7ac423aa6d72` |
| #535 | `C:/Users/tripl/AppData/Local/Temp/icarus-reqcap` | `codebuff/requirements-otel-cap-20261204` @ `4b6778e7` |
| #532 | `C:/Users/tripl/AppData/Local/Temp/icarus-otel-cap` | `codebuff/otel-api-cap-20261204` @ `bea906ee` |
| #525 | `C:/Users/tripl/AppData/Local/Temp/icarus-integrity` | `codebuff/source-integrity-20261204` @ `b23b8e71` |
| Coordination bus (stale) | `C:/Users/tripl/AppData/Local/Temp/icarus-owner-actions` | `codebuff/source-integrity-plan-20261204` @ `30a32d9` |

All three Icarus temp worktrees were clean (`git status --short` empty) at handoff. **Do not switch the project worktree** off `codebuff/utf8-io-20261204`; it holds unrelated UTF-8 work.

### 3.3 The real merge blocker: `verify-receipt`

`gh pr view 535` reports `mergeStateStatus: BLOCKED` even though every visible check passes. The reason is branch protection, not a failing test.

`GET /repos/reppiks490/Icarus/branches/main/protection` returns:

```json
{
  "required_status_checks": {
    "strict": false,
    "contexts": ["verify-receipt"],
    "checks": [{"context": "verify-receipt", "app_id": 15368}]
  },
  "enforce_admins": {"enabled": false}
}
```

But `GET /repos/reppiks490/Icarus/commits/4b6778e72c60d66667519213c15124f74424bc4b/check-runs` lists only:

- `engine`, `engine-windows`, `engine-windows-python310-restart-setup`, `mobile`, `pytorch-contract` — all `completed/success`.

No `verify-receipt` check-run exists. `GET .../commits/4b6778e7/status` returns `pending`. A repository-wide grep of `.github/workflows` finds **no** workflow that emits `verify-receipt`. In other words, the required context is orphaned: it is expected by branch protection but no current workflow produces it.

Consequences:

- `gh pr merge 535` will not merge normally until the check exists or protection changes.
- `enforce_admins` is false, so an admin could bypass, but that is **not authorized** and should not be done without the owner's explicit decision.
- The owner/admin must either restore the workflow/app that produces `verify-receipt`, remove that required context, or explicitly authorize a one-off merge. This was **not** investigated further or changed in this chat.

### 3.4 Current project worktree cleanliness

At the start of the handoff turn, `git status --short` in the project worktree was empty at `7ac423aa6d72`. This handoff file is the only file added by the turn; it is **untracked** and not committed. The handoff was generated on `codebuff/utf8-io-20261204`, not on the #535 branch; if you want it on `main` or on a PR branch, move/copy it deliberately.

---

## 4. Workstream A — `opentelemetry-api <1.46` cap and drift guard

### 4.1 Incident verification

The break was reproduced in a clean venv with `fastapi==0.165.1`, `httpx`, and one `TestClient` GET:

| `opentelemetry-api` | Result |
|---|---|
| `1.46.0` | `TypeError` at `fastapi/telemetry/_asgi.py:332` |
| `1.46.1` | HTTP 200 |
| `1.45.3` | HTTP 200 |

Resolution with the cap:

```text
$ pip install --dry-run --ignore-installed "fastapi==0.165.1" "opentelemetry-api>=1.44,<1.46"
Would install ... fastapi-0.165.1 ... opentelemetry-api-1.45.3 ...
```

`1.45.3` is the newest release that satisfies both fastapi's own `opentelemetry-api>=1.44.0` floor and the `<1.46` cap.

### 4.2 PR #532 — the `pyproject.toml` line

Commit `bea906eeae301b76ed5f68b752661e17305ffc9f` changes exactly one line:

```diff
-bridge = ["fastapi", "uvicorn", "httpx", "mcp>=2,<3", "python-dotenv>=1,<2"]
+bridge = ["fastapi", "uvicorn", "httpx", "mcp>=2,<3", "python-dotenv>=1,<2", "opentelemetry-api>=1.44,<1.46"]
```

Rationale recorded in the PR body:

- `>=1.44` mirrors fastapi's own floor and matches how the other bounded extras are written.
- `<1.46` excludes 1.46.0, the release that breaks the call.
- 1.46.1 restored the positional signature; the cap is deliberately conservative rather than surgical, and should be dropped once fastapi is verified against the whole 1.46 line.
- Capping fastapi is **not** an alternative: 0.165.0 makes the identical three-positional-argument call.
- No runtime behavior changes: the bridge code does not import OpenTelemetry itself; the dependency arrives with fastapi.

All ten visible checks passed on `bea906ee` (run pairs `47430763627`/`47430774078` plus `pytorch-contract` `47430763623`/`47430774506`).

### 4.3 PR #535 — commits and rationale

| Commit | Message | Change |
|---|---|---|
| `eb4987b6` | `build: cap opentelemetry-api below 1.46 on the Vercel edge path` | `requirements.txt`: comment + `opentelemetry-api>=1.44,<1.46` |
| `62c2eaa2` | `build: cap opentelemetry-api below 1.46 in the bridge extra` | `pyproject.toml`: the #532 line, cherry-picked unchanged |
| `4b6778e7` | `test: guard the shared opentelemetry-api cap across both install paths` | new `tests_engine/test_dependency_pins.py` (99 lines) |

Why #532's commit rides in #535:

- The guard cannot be green on a branch that caps only one path.
- Opening a third PR that duplicated the same `requirements.txt` line would have created an unnecessary three-way conflict.
- Either merge order works:
  - If #532 lands first, #535 shrinks to `requirements.txt` + the test.
  - If #535 lands first, #532 becomes an empty diff and can be closed.

This rationale is disclosed in the #535 body.

### 4.4 Guard design (`tests_engine/test_dependency_pins.py`)

Constants:

```python
REPO_ROOT = Path(__file__).resolve().parents[1]
PIN = "opentelemetry-api"
CAP = Version("1.46")
WORKING = "1.45.3"
```

Helpers:

- `_pin_specifier(source, entries)`: maps each string through `packaging.requirements.Requirement`, keeps entries whose `.name == PIN`, collects their `.specifier` values, raises if there is more than one distinct specifier, and returns the single `SpecifierSet` (or `None`).
- `_requirements_pin()`: reads `requirements.txt`, strips comments/blank/pip-option lines, passes the rest to `_pin_specifier`.
- `_bridge_pin()`: reads `pyproject.toml`, locates `[project.optional-dependencies]`, bracket-scans the `bridge` array, parses it with `ast.literal_eval`, and passes the entries to `_pin_specifier`.
  - `ast.literal_eval` is deliberate: `tomllib` is Python 3.11+, while the project declares `requires-python = ">=3.10"`.
- `_pins()`: asserts both manifests still pin `opentelemetry-api`; returns `[("requirements.txt", edge), ("the bridge extra", bridge)]`.

Tests:

1. `test_both_install_paths_pin_the_same_opentelemetry_api_specifier`: the two `SpecifierSet`s are equal.
2. `test_opentelemetry_api_cap_excludes_1_46_and_still_admits_1_45`: for each path:
   - `1.46.0` is not admitted;
   - `1.45.3` is admitted;
   - there is a literal `<` bound on version `1.46` (this rejects `<=1.46` and `!=1.46.0`).

Why `packaging`:

- It ships with `pytest` (verified: pytest 9.2.0 → packaging 26.4), so no new declared dependency.
- It gives order-insensitive `SpecifierSet` equality, so `<1.46,>=1.44` and `>=1.44,<1.46` compare equal and do not false-alarm.
- It parses requirement strings and markers correctly.

The test's docstring explicitly states:

- It compares **what the manifests declare**, not what pip resolves.
- A future fastapi that itself required `>=1.46` would still pass this guard.
- The ceiling lives in `requirements.txt`, the `bridge` extra, and `CAP`; raise all three together, then re-run the suite against the release that was broken.

To read the guard without GitHub:

```bash
git -C C:/Users/tripl/AppData/Local/Temp/icarus-reqcap show 4b6778e7:tests_engine/test_dependency_pins.py
```

### 4.5 Probe matrix (mutation checks, each reverted)

| Change | Result |
|---|---|
| As committed | 2 passed |
| `requirements.txt` `<1.46` → `<1.47` | 2 failed: specifiers differ; requirements admits 1.46.0 |
| Bridge extra loses the pin | 2 failed: "the bridge extra no longer pins opentelemetry-api" |
| Bridge `<1.46` → `<1.46.1` | 2 failed: specifiers differ; 1.46.0 admitted |
| Both files as they are on today's `main` | 2 failed: "requirements.txt no longer pins opentelemetry-api" |
| Floor moved to `>=1.45` in one file | 1 failed: "requirements.txt pins opentelemetry-api<1.46,>=1.44 but the bridge extra pins <1.46,>=1.45" |
| Both relaxed to `<1.47` | 1 failed: "admits 1.46.0" |
| Both switched to `!=1.46.0` | 1 failed: "must keep a <1.46 upper bound, not !=1.46.0" |
| Both switched to `<=1.46` | 1 failed: "admits 1.46.0" |
| Contradictory second pin line in `requirements.txt` | 2 failed: "pins opentelemetry-api more than once and the pins disagree: <1.46,>=1.44, >=1.46" |
| Duplicate pin inside the `bridge` array | 2 failed: same message, naming the bridge extra |
| Both written `<1.46.0` (same cap) | 2 passed (no false alarm) |
| A package duplicated with env markers | 2 passed (no false alarm) |
| `opentelemetry-api` repeated with an env marker, same cap | 2 passed (no false alarm) |
| Specifier reordered `<1.46,>=1.44` | 2 passed (no false alarm) |

The suite also passes on Python 3.10.

### 4.6 Local end-to-end verification

Fresh venv **on the #535 branch**, using the install `docs/VERCEL.md` prescribes:

```bash
python -m pip install -r requirements.txt uvicorn httpx pytest
python -m pytest tests_engine/test_vercel_edge.py -q
```

Verified:

- resolves `fastapi 0.165.0` + `opentelemetry-api 1.45.3`;
- `18 passed`, exit 0;
- forcing `opentelemetry-api==1.46.0` on top makes the same suite raise the `TypeError` at `fastapi/telemetry/_asgi.py:332` on every request;
- reinstalling from `requirements.txt` returns the venv to 1.45.3 and the suite passes again.

The guard itself: 2 passed under both Python 3.11 and 3.10 (using `-o addopts=""` to see the summary, because the repo's pytest config sets `addopts = "-q"`).

### 4.7 Audits of #535

Three audit rounds were run against the #535 work. Findings fixed:

1. Duplicate-name false positive; `<1.46.0` false positive; helper duplication; CI wording, table wording, title wording.
2. Folded `_by_name`/`_bridge_entries` into `_pin_specifier`; added docstring language distinguishing declarations from resolutions; documented that the ceiling must be raised in all three places; corrected `pytorch-contract` attribution.
3. Found a contradictory-duplicate false negative: a second `requirements.txt` line such as `<1.46,>=1.44, >=1.46` could be accepted if the first line won. Fixed by making `_pin_specifier` raise on any two distinct specifiers for the same name.

The final test is the result of those audits. Do not "simplify" it back to a first-match scan; the duplicate-disagreement check is intentional.

### 4.8 CI evidence for #535

The canonical PR/CI ledger, including durations and check counts, is §6.1. Final head `4b6778e7`: PR run `47511639691`, push run `47511643099`, separate `pytorch-contract` run `47511643118`; all nine visible checks green.

Important coverage caveat, disclosed in the PR body:

- The `engine` job runs `pytest tests_engine`, so it collects and runs the new guard.
- The Windows job uses an explicit file list that does **not** include `test_dependency_pins.py`.
- The 3.10 job does not run pytest.
- **No CI job installs from `requirements.txt`.** The Vercel cap itself is covered by the local matrix in §4.6, not by CI. CI installs the `bridge` extra, so it exercises the `pyproject.toml` side of the cap.

### 4.9 Merge order and current blocker

Merge order:

- **#532 first:** #535 rebases; the `pyproject.toml` line is already present, so the cherry-picked commit becomes a no-op. The resulting diff is `requirements.txt` + the guard. Re-run the guard and edge tests.
- **#535 first:** #532 becomes an empty diff; close it with a note.
- **#525 first:** #525 already contains `bea906ee`, so #532 becomes empty and #535's cherry-pick is a no-op. Rebase and verify.

Current blocker: `verify-receipt`, as described in §3.3. This must be resolved by the owner/admin before a normal merge. Do not use an admin bypass without explicit authorization.

### 4.10 What the cap does and does not buy

- With the cap, the edge path resolves `opentelemetry-api 1.45.3`.
- Uncapped, pip today picks `1.46.1`, which restored the positional signature and works. The danger was the window when the newest release was 1.46.0; the cap keeps the known-bad release out of the one path that has no lockfile.
- One shared upper bound, rather than a `!=1.46.0` exclusion, is deliberate: it is what the guard can compare, so both paths can be audited and relaxed together once fastapi's telemetry is verified against the 1.46 line.
- The cap is conservative; drop it only after that verification, and raise the ceiling in `requirements.txt`, the `bridge` extra, and `CAP` together.

---

## 5. Workstream B — FastAPI pin-divergence investigation (report-only)

### 5.1 The question

Can the exact `fastapi==0.165.0` in `requirements.txt` and the unpinned `fastapi` in the `bridge` extra put the Vercel edge path and a local engine install on different fastapi versions? Is pinning both worth it, before changing anything?

### 5.2 Mechanism (verified)

- `requirements.txt` is the only **dependency manifest** a Vercel build sees:
  - `.vercelignore` starts with `/*` and allowlists only `app.py`, `requirements.txt`, `vercel.json`, `.vercelignore`, `.python-version`, `README.md`, `LICENSE.md`.
  - It explicitly excludes `pyproject.toml`.
  - `docs/VERCEL.md` says the Install Command should be left empty so Vercel uses `requirements.txt`.
  - Caveat: `docs/VERCEL.md` also says the edge "has not been deployed from this checkout". This is a **build-time install**, not an observed running deployment.
- The engine's documented install is `pip install -e ".[bridge]"`; the `bridge` extra is bare `"fastapi"`. pip therefore takes the latest release at install time, and **leaves an already-installed satisfying version alone**.
- CI installs `pip install -e ".[dev,ml,bridge,databento]"`, also unpinned, then runs `pytest tests_engine`, which collects `tests_engine/test_vercel_edge.py`.

The pin is deliberate, not an accident: commit `bbf26e34` (2026-12-03) added the read-only edge surface and `requirements.txt` with `fastapi==0.165.0`; its message describes a "pinned edge dependency." It merged via `721c51f2`. Treat the pin as an intentional production choice for the edge, separate from the engine's unpinned extra.

### 5.3 Clean-venv evidence

Two real clean venvs on the current `main` manifests (requirements.txt has only `fastapi`; #535 adds the otel cap and would resolve 1.45.3), Python 3.11:

| Path | Spec | Resolved fastapi | starlette | opentelemetry-api |
|---|---|---|---|---|
| Vercel path: `pip install -r requirements.txt` | `fastapi==0.165.0` | **0.165.0** | 1.10.0 | 1.46.1 |
| Engine path: bridge extra dependency set | bare `fastapi` | **0.165.2** | 1.10.0 | 1.46.1 |

The canonical test ledger is §6.2; this table shows the resolution only. The current default Python happens to already have `fastapi 0.165.0` installed, which makes the gap invisible on this machine. A fresh venv does not inherit that.

### 5.4 Python 3.10 and the naive pin

`fastapi` 0.165.x declares `Requires-Python >=3.11`. The project declares `requires-python = ">=3.10"`.

- On Python 3.10, `pip install fastapi==0.165.0` fails: `ERROR: Could not find a version that satisfies the requirement fastapi==0.165.0` / `No matching distribution found`.
- On Python 3.10, the unpinned extra resolves **fastapi 0.162.5**, the newest release that still allows 3.10. `0.162.6` and later require >=3.11.
- CI's `engine-windows-python310-restart-setup` job runs `bash scripts/start-as-is.sh --setup --help`; `--setup` actually installs `.[bridge,ml,databento]` on 3.10. Its log **in the #535 run** shows `fastapi-0.162.5`, `starlette-1.7.0`, `opentelemetry-api-1.45.3`; on `main`, the same job would install otel 1.46.1, because #535 adds the cap.
- Therefore a bare `fastapi==0.165.0` or `==0.165.2` in the `bridge` extra would fail that CI job and the documented 3.10 setup path. Any exact pin must either use an environment marker with a 3.10 fallback or raise the project floor to >=3.11.

### 5.5 CI evidence

The last `test.yml` run at handoff was **47511643099**, started **2026-12-05T10:53:18Z** and completed 11:17:42Z. It ran on #535's head `4b6778e7`.

From the CI log:

- Linux `engine` job downloaded **`fastapi-0.165.1`** at 10:53:36Z.
- Windows 3.10 job installed **`fastapi-0.162.5`** (plus starlette 1.7.0, otel 1.45.3).

`fastapi 0.165.2` was uploaded at **2026-12-05T12:53:14Z**, after that run. **No `test.yml` run has used 0.165.2 yet**; any run starting after 12:53Z today would be expected to resolve it, but that is an inference, not observed.

CI never resolves the pinned `0.165.0`: it installs the unpinned `bridge` extra, so it follows whatever is newest at run time.

### 5.6 Release facts

- `0.165.0` (2026-11-18): feature — configurable form parsing limits.
- `0.165.1` (2026-12-03): fix — multiple file upload pickers in Swagger UI. `app.py` disables docs (`docs_url=None`, `redoc_url=None`, `openapi_url=None`), so this cannot affect the edge.
- `0.165.2` (2026-12-05): patch release — fixes OpenTelemetry 1.46 logging compatibility (PR #16881), docs, internal. No breaking changes. `requires_dist` is identical across 0.165.0/0.165.1/0.165.2.
- The repository has **no** OpenTelemetry usage of its own (grep found only unrelated research paths). The 0.165.2 OTel fix is therefore not a reason to choose it for this app; choose it as the latest patch.
- All **18** tests in `tests_engine/test_vercel_edge.py` pass on:
  - fastapi 0.165.0 (requirements-only venv),
  - fastapi 0.165.2 (bridge-set venv),
  - fastapi 0.162.5 on Python 3.10.
  - Only the edge file was run; the full `tests_engine` suite was not run on 0.165.2 or 0.162.5 in this investigation.

### 5.7 Impact

- `app.py` and the engine **never import each other**; the edge imports no repo package. A fastapi version difference is therefore **not an interoperability bug**.
- The real exposure is **behavioral and test coverage**:
  - the edge's exact production version is never tested;
  - CI follows the newest fastapi, so a future 0.x minor can change behavior, CI can stay green, and the edge stays on 0.165.x;
  - a local developer on the unpinned `bridge` extra can write code against a newer fastapi that is absent from the edge's pinned environment.
- The unpinned extra can also move the engine under a breaking 0.x release with no repository change. FastAPI 0.x has no semver guarantee; the release notes contain breaking changes in several 0.x minors.
- Pinning fastapi does **not** pin `starlette`, `pydantic`, or `anyio`; both paths happened to resolve `starlette 1.10.0` today, but that is not guaranteed. This is targeted parity, not reproducibility.

### 5.8 Recommendation (not implemented)

**Worth pinning both for version parity and for making CI test the production version; not required for runtime correctness.** The recommended target is **0.165.2**, with a 3.10 fallback.

| Option | Parity | CI tests prod pin | Keeps 3.10 | Edge pin |
|---|---|---|---|---|
| **Pin both at 0.165.2, with 3.10 marker** (recommended) | Yes on >=3.11; deterministic 0.162.5 on 3.10 | Yes | Yes | 0.165.0 → 0.165.2 |
| Raise `requires-python` to >=3.11, plain `==0.165.2` in both | Yes, all interpreters | Yes | No | 0.165.0 → 0.165.2 |
| CI leg only (`requirements.txt` + `pytest` + `httpx2`) | No | Yes | Yes | unchanged |

Recommended edits, if authorized:

1. `requirements.txt`: change `fastapi==0.165.0` to `fastapi==0.165.2`.
2. `pyproject.toml` bridge extra:
   ```toml
   "fastapi==0.165.2; python_version >= '3.11'",
   "fastapi==0.162.5; python_version < '3.11'",
   ```
   (TOML double-quoted strings containing single-quoted markers; this parses and pip resolves correctly. Verified with pip dry-runs: 3.10 → 0.162.5; 3.11 → 0.165.2.)
3. Add a marker-aware drift guard that parses both manifests with `packaging.Requirement` and compares only the `python_version >= "3.11"` branch to `requirements.txt`. The `0.162.5` fallback is a separate explicit pin. **This guard is unwritten; the design was not exercised.**
4. Alternatively, raise `requires-python` to `>=3.11` and use plain `==0.165.2` in both, updating the 3.10 CI job and docs.

Caveats:

- If you want **zero production change**, keep `requirements.txt` at `0.165.0` and use the same marker structure in the bridge extra: `fastapi==0.165.0; python_version >= '3.11'` plus `fastapi==0.162.5; python_version < '3.11'` (also 18/18 edge tests). Do not mix 0.165.0 and 0.165.2 across the two files, and do not put a literal `==0.165.0` in the extra without the 3.10 fallback.
- Strict all-interpreter parity would require pinning **both** to `0.162.5`, the newest 3.10-compatible release. That downgrades the edge for a dev-environment constraint; not recommended, and that option is untested on 3.11+ for the full engine suite.
- Exact pins in a shared environment can downgrade a newer fastapi or conflict with a consumer that requires a newer one. This repo's dedicated `.venv` makes that acceptable, but it is a real cost.
- The coverage-only alternative is a CI leg:
  ```bash
  python -m pip install -r requirements.txt pytest httpx2
  python -m pytest tests_engine/test_vercel_edge.py -q
  ```
  This tests the exact production pin without constraining the engine, but it fixes coverage, not parity.
- `httpx` still works with `TestClient` today but emits a `StarletteDeprecationWarning` ("install httpx2 instead"). `httpx2` is the forward path. `docs/VERCEL.md` currently names `httpx`; this was not changed.

### 5.9 What was not done

- No FastAPI version was changed.
- No `pyproject.toml` marker was added.
- No marker-aware guard was written.
- No CI leg was added.
- No Vercel deployment or preview was run.
- No full engine suite was run against 0.165.2 or 0.162.5.
- No branch protection or PR merge was touched.

### 5.10 Audits of the FastAPI report

Three audit rounds were run against the report before delivery. The substantive corrections were:

1. **The 3.10 verdict was a false dichotomy.** The first draft said pinning both was worth it only if the project dropped 3.10. The audit pointed out PEP 508 environment markers: `fastapi==0.165.2; python_version >= '3.11'` plus `fastapi==0.162.5; python_version < '3.11'`. Pip dry-runs then confirmed 0.162.5 on 3.10 and 0.165.2 on 3.11. The recommendation now keeps 3.10 with a deterministic fallback, and the raise-the-floor option is surfaced separately.
2. **The CI version claim was too specific.** The first draft said CI tested 0.165.2. The last `test.yml` run started at 10:53Z, before 0.165.2's 12:53Z upload, and the log shows 0.165.1. The final wording distinguishes the observed 0.165.1 from the inferred later-run 0.165.2.
3. **The `httpx2` claim was too strong.** The first audit pass said `TestClient` fails without `httpx2`. Re-checking in a real venv showed `httpx` still works but emits `StarletteDeprecationWarning: Using 'httpx' with 'starlette.testclient' is deprecated; install 'httpx2' instead`. The final wording says `httpx` works today and `httpx2` is the forward path; it does not claim the docs command fails.
4. **The target version and guard contract were made decisive.** The final recommendation targets 0.165.2 (latest patch, no breaking changes, 18/18 edge tests, avoids downgrading the engine) and specifies a marker-aware guard that parses with `packaging.Requirement` and compares only the >=3.11 branch. The guard remains unwritten.
5. **The Vercel claim was qualified.** `docs/VERCEL.md` says the edge has not been deployed from this checkout, so the final wording is "a Vercel build from these files installs 0.165.0," not "Vercel runs 0.165.0."

No files were changed by any of these audits; they corrected the report and the recommendation.

---

## 6. Verification ledger

### 6.1 CI / PR checks [VERIFIED]

This is the canonical PR/CI ledger; §3.1 and §4.8 are convenience summaries.

| Evidence | Result |
|---|---|
| #535 PR run 47511639691 | `engine` pass 9m57s, `engine-windows` pass 19m48s, 3.10 setup pass 1m44s, `mobile` pass 34s |
| #535 push run 47511643099 | `engine` pass 9m33s, `engine-windows` pass 24m11s, 3.10 setup pass 1m41s, `mobile` pass 38s |
| #535 `pytorch-contract` 47511643118 | pass 2m35s |
| #532 run pair 47430763627 / 47430774078 | `engine`, `engine-windows`, 3.10 setup, `mobile` all pass |
| #532 `pytorch-contract` 47430763623 / 47430774506 | pass |
| Visible check totals | #535: 9; #532: 10 |
| `gh pr view 535` | OPEN, MERGEABLE, BLOCKED, no reviews |
| `gh pr view 532` | OPEN, MERGEABLE, BLOCKED, no reviews |
| Branch protection | requires `verify-receipt`; no such check-run on the heads; combined status pending |

### 6.2 Local checks [VERIFIED]

| Check | Result |
|---|---|
| Guard, as committed (#535) | 2 passed |
| Guard, Python 3.10 (#535) | 2 passed |
| Guard probe matrix (#535) | 15 cases as in §4.5 |
| Requirements-only venv (project/main manifest) | fastapi 0.165.0, otel 1.46.1, 18 edge tests pass |
| #535 branch venv (otel cap applied) | fastapi 0.165.0, otel 1.45.3, 18 edge tests pass (recorded in the #535 PR body) |
| Force otel 1.46.0 (#535) | `TypeError` at `fastapi/telemetry/_asgi.py:332` |
| Bridge-set venv (main bridge extra) | fastapi 0.165.2, starlette 1.10.0, otel 1.46.1, 18 edge tests pass |
| Python 3.10 venv (main 3.10 resolution) | fastapi 0.162.5, starlette 1.7.0, 18 edge tests pass |
| PIP exact `fastapi==0.165.0` on 3.10 | `No matching distribution found` |
| PIP markers on 3.10 / 3.11 | 0.162.5 / 0.165.2 |

### 6.3 PyPI facts [VERIFIED]

| Version | Upload time | Notes |
|---|---|---|
| 0.165.0 | 2026-11-18T19:15:35Z | form parsing limits |
| 0.165.1 | 2026-12-03T13:11:38Z | Swagger UI fix |
| 0.165.2 | 2026-12-05T12:53:14Z | OTel 1.46 logging fix; no breaking changes |

| `opentelemetry-api` release | Upload time | Notes |
|---|---|---|
| 1.46.0 | 2026-12-04T17:20:17Z | broke the positional `get_logger` call |
| 1.46.1 | 2026-12-04T21:25:41Z | restored the signature |
| 1.45.3 | 2026-12-01T09:38:07Z | working release admitted by the cap |

Neither 1.46.0 nor 1.46.1 was yanked.

### 6.4 Coordination [VERIFIED at read time]

- Canonical `ACTIVE.md`: 0 current sessions, 47 stale/reclaimable, 0 collisions, generated 2026-12-05T17:29:07Z.
- `collisions.json`: empty.
- `owner_status.json`: Claude inactive; live broker arming false.
- No session published by this chat.

### 6.5 Inferred / not verified

- Any `test.yml` run starting after 2026-12-05T12:53Z would resolve fastapi 0.165.2. No such run was observed.
- A Vercel build from these files installs 0.165.0 under the documented empty Install Command; the edge has **not** been deployed from this checkout, so no running deployment was observed.
- The marker-aware drift guard is a design proposal; it was not written or run.
- The full engine suite was not run on 0.165.2 or 0.162.5.
- The `verify-receipt` required check has no current producer; whether a deleted workflow or a separate app is responsible was not investigated.

---

## 7. Engineering issues and blockers (2026-12-05 state; resolutions noted)

**Resolved 2026-12-06:** #535, #532, and #525 merged (see the top block). Items 1–3 and 13 below are historical; do not act on them. The still-open items are 4–12 and 14.

1. **[RESOLVED 2026-12-06] `verify-receipt` branch-protection blocker.** #535 and #532 could not merge normally until this check existed or protection changed. All visible checks were green. The owner merged them; how the check was handled was not investigated.
2. **[RESOLVED 2026-12-06] #535 and #532 merged.** #535 head `4b6778e7`; #532 head `bea906ee`.
3. **[RESOLVED 2026-12-06] #532 was behind `main`** (`31f99941` vs `fd9dd829`). It was rebased/merged by the owner.
4. **FastAPI pin decision is pending.** No manifest change. The 3.10 floor makes a naive exact pin a regression; the marker or raise-the-floor decision is a product choice.
5. **Marker-aware guard is unwritten.** The #535 guard handles `opentelemetry-api` only; it does not know about `fastapi` or environment markers.
6. **Transitive dependency parity is unsolved.** `starlette`, `pydantic`, `anyio` still float on both paths. Full reproducibility would need a constraints/lock file or more exact pins.
7. **CI never installs `requirements.txt`.** The Vercel edge pin is tested only by the local matrix, not by CI. A dedicated CI leg is the cheapest fix.
8. **`docs/VERCEL.md` names `httpx` rather than `httpx2`.** It works today with a deprecation warning, but the forward-compatible client is `httpx2`. Not changed.
9. **The Vercel edge has not been deployed from this checkout.** Any statement about production behavior is a build-time inference, not an observed deployment.
10. **No coordination session was published by this chat.** The bus shows 0 active sessions and 0 collisions; if you edit shared code, publish a session/`PLAN`/`CLAIM` first.
11. **The local bus checkout is stale** (2026-12-04) versus the canonical generated 2026-12-05 state. Refresh or use `gh api`.
12. **Owner priority is phone pairing / full restart held**, not dependency work. The dependency lane is a side lane; do not present it as the owner's current stopping point.
13. **[RESOLVED 2026-12-06] #525 merged.** It already contained `bea906ee`; it no longer changes the #532/#535 calculus.
14. **No live broker arming, no deployments, no spending.** Keep it that way unless the owner explicitly changes the boundary.

---

## 8. Workstreams (2026-12-05 state; #535/#532/#525 completed)

**Completed 2026-12-06:** #535, #532, and #525 are merged. The remaining active work is the FastAPI pin decision, CI coverage, transitive pins, and this handoff.

- **[COMPLETED] #535** — merged as `37b5711b`; the cap and guard are on `main`.
- **[COMPLETED] #532** — merged as `8045d0d6`; its one-line `pyproject.toml` change is on `main`.
- **[COMPLETED] #525** — merged as `f75faaa2`; the large source-integrity workstream is closed.
- **FastAPI pin decision** — report complete; implementation deliberately not started.
- **CI coverage** — no job installs `requirements.txt`; open.
- **Transitive pins** — `starlette`, `pydantic`, `anyio` still float; open.
- **This handoff** — `docs/handoffs/2026-12-05-fastapi-otel-pin-handoff.md`, untracked on the current worktree.

---

## 9. Exact continuation instructions

### 9.1 First steps for the next session

```bash
export PATH="/c/Program Files/GitHub CLI:$PATH"

# Current canonical state
gh pr view 535 --json number,state,mergeable,mergeStateStatus,headRefOid,baseRefOid,reviewDecision
gh pr view 532 --json number,state,mergeable,mergeStateStatus,headRefOid,baseRefOid,reviewDecision
gh pr view 525 --json number,state,mergeable,mergeStateStatus,headRefOid,baseRefOid

# Branch protection / required checks
gh api repos/reppiks490/Icarus/branches/main/protection
gh api repos/reppiks490/Icarus/commits/4b6778e72c60d66667519213c15124f74424bc4b/check-runs \
  --jq '.check_runs[] | [.name,.status,.conclusion] | @tsv'

# Worktree state (do not switch the project worktree)
git -C C:/Users/tripl/AppData/Local/Temp/icarus-reqcap status --short
git -C C:/Users/tripl/AppData/Local/Temp/icarus-reqcap log --oneline -4
```

Then read `AGENTS.md`, the canonical bus (`ACTIVE.md`, `collisions.json`, relevant directives), and this file.

### 9.2 Merge #535 / #532 — historical, do not execute

**Do not execute these steps.** #535 and #532 merged on 2026-12-06; this procedure is kept for the record only.

1. **Resolve `verify-receipt` first.** Either restore the workflow/app that produces it, remove the required context with owner/admin approval, or obtain explicit authorization for an admin merge. Do not silently bypass.
2. If **#532 first**:
   - Merge #532 (only with authorization).
   - Rebase `codebuff/requirements-otel-cap-20261204` onto `main`.
   - The `pyproject.toml` line should already be present; the cherry-picked `62c2eaa2` becomes a no-op.
   - Re-run the guard and the edge tests.
3. If **#535 first**:
   - Merge #535 (only with authorization).
   - Close #532 as an empty diff with a note pointing at #535.
4. After merge, verify `main`:
   ```bash
   git fetch origin
   git show origin/main:requirements.txt | grep opentelemetry
   git show origin/main:pyproject.toml | grep opentelemetry
   ```
5. Do not deploy the Vercel edge or arm a broker as part of the merge.

### 9.3 If the task is the FastAPI pin

Get explicit authorization first. **Create a new branch/worktree from `main` for this change; do not edit the #535 worktree (`icarus-reqcap`).** Use `icarus-reqcap` only to read the existing guard; the FastAPI pin is a separate change. Then choose one option from §5.8.

**Option A — pin both at 0.165.2, keep 3.10 (recommended):**

- `requirements.txt`:
  ```text
  fastapi==0.165.2
  ```
- `pyproject.toml` bridge extra:
  ```toml
  "fastapi==0.165.2; python_version >= '3.11'",
  "fastapi==0.162.5; python_version < '3.11'",
  ```
- Add a marker-aware guard (new test or extend `test_dependency_pins.py`) that:
  - parses both manifests with `packaging.Requirement`;
  - compares only the `python_version >= "3.11"` branch to `requirements.txt`;
  - treats `0.162.5` as a separate explicit fallback;
  - fails if the `>=3.11` pin and the requirements pin disagree.
- Prepare a venv on the new branch (the bridge extra supplies pytest and an HTTP client):
  ```bash
  py -3.11 -m venv C:/Users/tripl/AppData/Local/Temp/icarus-fastapi-verify
  C:/Users/tripl/AppData/Local/Temp/icarus-fastapi-verify/Scripts/python.exe -m pip install -e ".[dev,bridge]"
  ```
- Run from the new worktree with that venv:
  ```bash
  C:/Users/tripl/AppData/Local/Temp/icarus-fastapi-verify/Scripts/python.exe -m pytest tests_engine/test_dependency_pins.py -q
  C:/Users/tripl/AppData/Local/Temp/icarus-fastapi-verify/Scripts/python.exe -m pytest tests_engine/test_vercel_edge.py -q
  ```
  and a Python 3.10 venv/dry-run for the fallback. Do not use the #535 worktree's branch for this change.
- Run the full `pytest tests_engine` on 3.11 and let CI run the 3.10 setup job.

**Option B — raise the floor to >=3.11:**

- Change `requires-python = ">=3.11"`.
- Use plain `fastapi==0.165.2` in both manifests.
- Update the 3.10 CI job, docs, and any setup language that promises 3.10.
- This is simpler but drops declared 3.10 support; get owner approval.

**Option C — coverage only:**

- Leave the `bridge` extra unpinned.
- Add a CI leg that installs `requirements.txt` plus `pytest` and `httpx2`, then runs `tests_engine/test_vercel_edge.py`.
- This fixes coverage, not parity. State that explicitly.

Do not mix 0.165.0 and 0.165.2 across the two files. Do not pin both to 0.162.5 unless you deliberately want all-interpreter parity at the cost of downgrading the edge.

### 9.4 Coordination and delivery

- If you modify shared code/workflows/manifests, create a unique session in `reppiks490/icarus-owner-actions` and publish a `PLAN`/`CLAIM` with narrow `repo` + `path` targets. Check `collisions.json` first.
- Publish `WAITING` while CI is pending; `UPDATE` if scope changes; `COMPLETE` only with fresh evidence (PR/head, run ID, test output).
- Keep the handoff file current if you change the state it describes.

### 9.5 Commit / PR conventions

- Commit footer used in this conversation:
  ```
  🤖 Generated with Codebuff
  Co-Authored-By: Codebuff <noreply@codebuff.com>
  ```
- `AGENTS.md` contains no attribution opt-out.
- Keep PR bodies factual and mark unverified claims as such.

---

## 10. Environment and tooling gotchas

- **OS/shell:** Windows, Git Bash. Use POSIX syntax (`ls`, `mv`, `rm`, `cp`, `/dev/null`), not `dir`/`move`/`del`.
- **`gh` path:** add `/c/Program Files/GitHub CLI` to `PATH` in each shell.
- **Python on PATH:** `python` is 3.11 (its site-packages currently has fastapi 0.165.0); `py -3` may select 3.13. `py -3.10` and `py -3.12` are available. Be explicit about the interpreter.
- **`/tmp` mapping:** native Python/`gh` may resolve `/tmp/x` as `C:/tmp/x`, not the Git Bash temp dir. Use explicit paths such as `C:/Users/tripl/AppData/Local/Temp/...` when passing files to Python or `gh`.
- **CRLF:** `core.autocrlf=true`. `requirements.txt` may be CRLF in the worktree and LF in git. The guard reads with `encoding="utf-8"` and does not care about line endings.
- **Index gotcha:** `git checkout <ref> -- <path>` pollutes the index; afterwards `git checkout -- <path>` restores the wrong version. Use:
  ```bash
  git restore --source=HEAD --staged --worktree <paths>
  ```
- **pytest:** repo config sets `addopts = "-q"` and `testpaths = ["tests_engine"]`. Use `-o addopts=""` to see "2 passed". If piping pytest output, use `set -o pipefail` or capture `$?` directly; `... | tail` reports `tail`'s status.
- **CI coverage:** the Linux `engine` job runs `pytest tests_engine`; the Windows job uses an explicit list that omits `test_dependency_pins.py`; the 3.10 job only runs the setup path. No job installs `requirements.txt`.
- **`gh pr checks`** does not show the orphaned `verify-receipt`; use the check-runs/status/branch-protection APIs in §3.3.
- **Do not** switch the project worktree off `codebuff/utf8-io-20261204`; use `icarus-reqcap`, `icarus-otel-cap`, or `icarus-integrity`.
- **Do not** use `tomllib` in the guard; it is 3.11+ and the project declares 3.10. Use `ast.literal_eval` over the bracket-scanned array.
- **Do not** replace `SpecifierSet` equality with string comparison; ordering and equivalent spellings would false-alarm.
- **Do not** remove the `>=1.44` lower bound; it mirrors fastapi's own floor.
- **Do not** cap fastapi to fix the otel bug; 0.165.0 makes the same positional call.
- **`@Superpowers`:** no executable handoff skill or template was found in this checkout. `.superpowers/` contains only `sdd/2026-10-14-champion-paper-activation/progress.md`; `docs/superpowers/` contains plans and specs. This handoff follows the existing `docs/handoffs/` convention instead.

---

## 11. File and reference inventory

| Path | Role | State |
|---|---|---|
| `requirements.txt` | Vercel edge dependencies | `main`: `fastapi==0.165.0`; #535 adds `opentelemetry-api>=1.44,<1.46` |
| `pyproject.toml` | Project metadata + `bridge` extra | `main`: bare `fastapi` and no otel pin; #532/#535 add `opentelemetry-api>=1.44,<1.46` |
| `tests_engine/test_dependency_pins.py` | The #535 guard | Only on #535 (`4b6778e7`); not on #525 and not in the current worktree |
| `app.py` | Vercel edge FastAPI entrypoint | Unchanged; `execution_authorized`/`production_decision_authorized` false |
| `.vercelignore` | Edge upload allowlist | Excludes `pyproject.toml`; allowlists `app.py`, `requirements.txt`, `vercel.json`, `.vercelignore`, `.python-version`, README, LICENSE |
| `.python-version` | Vercel Python | `3.12` |
| `docs/VERCEL.md` | Edge deployment/local-dev docs | Says edge not deployed from checkout; local command uses `httpx` |
| `.github/workflows/test.yml` | CI | `engine` installs `".[dev,ml,bridge,databento]"`; 3.10 job runs `scripts/start-as-is.sh --setup --help`; no requirements.txt install |
| `scripts/start-as-is.sh` | Local setup | `--setup` creates `.venv` and installs `".[bridge,ml,databento]"` on the selected interpreter |
| `docs/handoffs/2026-12-05-fastapi-otel-pin-handoff.md` | This handoff | Added by this turn; untracked |
| `AGENTS.md` | Federation/coordination rules | Read; no attribution opt-out |
| `coordination/*` (owner-actions) | Canonical bus | 0 sessions/47 stale/0 collisions at 2026-12-05T17:29Z; local temp checkout stale |

### 11.1 Tools, agents, and integrations used

- **GitHub CLI (`gh`)** — PR state, check runs/statuses, branch protection, and the coordination-bus contents.
- **GitHub Actions** — CI runs and logs; no deployment workflow was run.
- **PyPI JSON API** — release dates, `requires_python`, and `requires_dist`.
- **Python `venv` + `pip`** — clean-install resolution probes and TestClient runs.
- **`pytest`** — guard and edge tests; **`packaging`** — `Requirement`/`SpecifierSet`/`Version` parsing; **`ast`** — parsing the `bridge` array without `tomllib` on Python 3.10.
- **Git / Git Bash** — worktrees, diffs, blame, log, and status.
- **`freebuff-auditor` via `spawn_agents`** — three audit rounds for #535 and three for the FastAPI report, plus this handoff's audit rounds.
- No other external integrations (no email, Slack, CRM, payment, or deployment service) were used. No secrets or broker integration were touched.

PR bodies are on GitHub at the URLs in §3.1. The full #535 body includes the incident explanation, the guard contract, the probe matrix, the local verification, and the CI caveat. The full #532 body includes the reproduction table and the scope/exit rationale.

---

## 12. Handoff acceptance checklist

- [x] Original mission and ultimate objective: §1.
- [x] All instructions, constraints, acceptance criteria: §2.
- [x] Every substantial discovery/breakthrough: §4.1, §4.4, §4.5, §5.2–§5.6, §3.3.
- [x] Completed implementations and modifications: §4.2–§4.8 (and explicit "none" for FastAPI in §5.9).
- [x] Repositories, branches, files, tools, agents, integrations: §3, §11, §11.1.
- [x] Verified test results and evidence: §6.
- [x] Unresolved issues and blockers: §7.
- [x] Workstreams: §8.
- [x] Exact continuation instructions: §9.
- [x] Verified vs attempted/proposed distinction: throughout, plus §6.5.
- [x] No files changed for the FastAPI investigation; this document is the only addition.

**Final state at handoff:** the OpenTelemetry cap and its guard were implemented, green, and unmerged; the FastAPI divergence is demonstrated but deliberately unchanged, with a decision-ready recommendation; at handoff time, the remaining blockers for #535/#532 and `main` were the orphaned `verify-receipt` branch-protection check, #532's rebase if it landed first, and the owner's explicit merge authorization.
