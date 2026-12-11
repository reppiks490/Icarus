# ICARUS — ChatGPT continuation handoff (2026-12-05)

> **Audience:** a fresh ChatGPT/Codex session resuming work on `reppiks490/Icarus`.
> **Purpose:** transfer the complete state of the 2026-12-04/05 CI-requalification and
> install-path-audit work so nothing is rediscovered, re-run, or accidentally merged.
> **Status:** the hardening branch is committed, pushed and CI-green; it is **not merged**.
> **Authority:** this document is evidence and context only. It grants no execution,
> merge, deployment, provider, or Stage-2 authority. `execution_authorized=false`.
> **Current state:** the repository moved after this snapshot. Read
> **“Current state — 2026-12-11”** before the 2026-12-05 sections.

---

## Current state — 2026-12-11

The 2026-12-05 sections below are the audit snapshot. These are the facts that changed.

- `origin/main` is `53fae4c8ba7e33c3a251473c610bb6a93617db69` (2026-12-11T20:26:05Z),
  not `fd9dd829`. The hardening branch is still at `94fdcf6d`; `git rev-list
  --left-right --count origin/main...HEAD` reports `726 78`, and the merge base is now
  `c9bf2c4e9bb1f70f16b28a7d06b4cb9faf83d1a7`.
- PRs #532, #535 and #536 all merged on 2026-12-06: #536 at `ba002774` (17:42:41Z),
  #532 at `8045d0d6` (17:44:06Z), #535 at `37b5711b` (17:44:14Z). Do not re-land them.
- `main` now contains `verify.yml`; `verify-receipt` ran successfully at `53fae4c8`
  (run `48868753993`, 20:32Z). The “no producer on main” claim in §8 is historical.
- The catalog refresh still fails `GH006` (`verify-receipt` expected) on its direct push:
  run `48878022347`, 2026-12-11T21:19Z. Provider collection succeeded at the same tip
  (run `48872509183`, 20:47Z); the federation gate was pending at 21:13Z
  (`48877015188`). The old blanket “provider/catalog/federation fail” is not current.
- #535 capped `opentelemetry-api` on both Icarus manifests, but `main`’s
  `pyproject.toml` still declares `fastapi` without a version; the branch’s explicit
  3.10/3.11 FastAPI pins and 3.10 conditional remain unmerged. `requirements.txt` is
  `fastapi==0.165.0` + otel `<1.46`.
- The docs-only branch `freebuff/chatgpt-handoff-20261205` carries this file and the
  README line. Its publication commit is `b3d859db`; this current-state update is a
  follow-up commit. The hardening branch is unchanged.
- The docs commit is not the CI matrix: `tests` was still in progress when this block was
  written. The green matrix in §6 refers only to the hardening heads.

---

## At a glance (2026-12-05 snapshot)

| Item | Value |
|---|---|
| Repository | `reppiks490/Icarus` — `https://github.com/reppiks490/Icarus.git` |
| Branch | `freebuff/icarus-reliability-audit-and-claim` |
| Handoff branch | `freebuff/chatgpt-handoff-20261205` (docs-only; the hardening branch is unchanged) |
| Local HEAD | `94fdcf6d0865828652b004aa3e14bfb25931dc23` |
| Remote HEAD | identical (verified with `git ls-remote`) |
| Branch base | `bf04f876d628a9c261c600e5506c91661910a619` |
| Commits on base | 4: `943aa08b`, `ec7633a0`, `ef7c22ed`, `94fdcf6d` |
| `origin/main` | `fd9dd829` at snapshot; **`53fae4c8` on 2026-12-11** (see current state) |
| Merge state | **not merged**; no PR; 78 ahead / 726 behind current `main` |
| Diff vs base | 4 files, +658 / −534 (hardening branch at snapshot) |
| CI matrix | hardening heads `ec7633a0`, `ef7c22ed`, `94fdcf6d` green (all four jobs); docs commit not evaluated |
| Authority flags | `execution_authorized=false`, `production_decision_authorized=false`, `stage2_implementation_authorized=false` |
| Reserved paths | untouched: `.github/workflows/test.yml`, `LICENSE.md`, root `README.md`, `icarus_engine/strategy/pulse.py`, `icarus_bridge/**`, byte-pinned native sources |
| Immediate ops blocker | at snapshot: no `verify-receipt` producer; current: producer exists on `main`, catalog direct push still fails `GH006` |
| Highest-value dependency closeout | #535 and #532 merged 2026-12-06; rebase this branch; #535 did not add the explicit FastAPI pins |
| Highest-value substantive lane | R-002 calibration revalidation, then AEGIS-029/026; AEGIS-027 owner decision in parallel |

## Contents

- §0 Read this first
- §1 Mission and ultimate objective
- §2 Constraints and acceptance criteria
- §3 Live repository state
- §4 Root cause: the FastAPI/OpenTelemetry pair
- §5 Completed implementation (Phase A)
- §6 Verification evidence (Phase A)
- §7 Install-path audit (Phase B)
- §8 Operational blocker: `verify-receipt` / `main` writes
- §9 Ranked next work
- §10 Open issues and blockers
- §11 Active workstreams and owner priorities
- §12 Exact continuation instructions
- §13 File, tool, agent and integration map
- §14 Verified vs attempted vs proposed
- §15 Commit and run ledger
- §16 Provenance and maintenance

---

## 0. Read this first

1. Read `AGENTS.md` for the federation, coordination, authority, provider-ownership and
   credential rules. This handoff does not override them.
2. Read `docs/handoffs/README.md` for the handoff index.
3. Read the canonical coordination bus in `reppiks490/icarus-owner-actions`:
   `coordination/START_HERE.md`, `coordination/ACTIVE.md`, `coordination/collisions.json`
   and applicable `coordination/directives/`.
4. Verify live state before trusting any hash below:
   `git status -sb`, `git log --oneline -8`, `git ls-remote origin <branch>`.
5. **Do not merge this branch** unless the owner explicitly asks. The branch is the
   evidence artifact for the completed CI requalification, not a merge candidate by default.

---

## 1. Mission and ultimate objective

### 1.1 Phase A — the original mission (completed)

Fix the failing CI on the already-pushed hardening branch
`freebuff/icarus-reliability-audit-and-claim`. Specifically:

- Pin and reproduce the FastAPI/OpenTelemetry version pair that failed on the first
  exact-head CI run.
- Correct the mobile Expo dependency drift.
- Rerun the full test matrix on the corrected head.
- Keep `execution_authorized=false`.
- Do not edit reserved workflow files directly.
- Leave the branch unmerged.

The user's exact Phase A wording was: *“Fix the failing CI on the pushed hardening head:
pin and reproduce the FastAPI/OpenTelemetry version pair, correct the mobile Expo drift,
and rerun the full test matrix. Keep execution_authorized false, do not edit reserved
workflow files directly, and leave the branch unmerged.”*

### 1.2 Phase B — the follow-up mission (completed)

Once the CI matrix was green, answer two questions without starting any of the work:

1. Does any **other install path** resolve the same unpinned FastAPI/OpenTelemetry pair?
2. What is the **highest-value next work** for Icarus, including new ideas, ranked?

The user's exact Phase B wording was: *“Now that the CI requalification is green, check
whether any other install path resolves the same unpinned FastAPI/OpenTelemetry pair, then
rank the highest-value next work for Icarus, including new ideas, without starting any of
it.”*

### 1.3 Phase C — this handoff (current artifact)

Produce an exhaustive, self-contained transfer document for another ChatGPT session and
export it as a downloadable Markdown file. No engineering work is to be started here.

### 1.4 Ultimate objective

Make ICARUS a trustworthy **paper/research** engine: reproducible dependencies, pinned
evidence, honest claim boundaries, no look-ahead, and no live execution authority until
the owner explicitly grants it. “Zero known ICARUS-owned gaps” is the federation
completion condition; external provider/account/licensing blockers stay explicit.

---

## 2. Constraints and acceptance criteria

These are standing constraints, not suggestions.

### 2.1 Authority

- `execution_authorized=false` everywhere, including
  `.icarus_loop/state.json:current_work.execution_authorized`,
  `whole_system_evolution.execution_authorized`,
  `whole_repo_hardening.execution_authorized`.
- `whole_system_evolution.production_decision_authorized=false`.
- `whole_system_evolution.stage2_implementation_authorized=false`;
  `stage2_plan.requires_explicit_authorization=true`.
- Live broker arming is disabled. Research, replay, paper/shadow execution, adapters,
  validation and UI may be built and tested; do not arm live execution or reinterpret
  paper connectivity as live authorization.
- A slow CI job is not a reason to go silent; publish `WAITING` and continue
  non-conflicting work.

### 2.2 Reserved paths

Do not edit without the owner/coordination release:

- `.github/workflows/test.yml`
- `LICENSE.md`
- root `README.md`
- `icarus_engine/strategy/pulse.py`
- `icarus_bridge/**`
- byte-pinned native subsystem sources (`source_manifest.json` provenance)

The Phase A pass deliberately did not edit `test.yml`; the 3.10 job therefore exercises
only the restart/setup path. Extending it to issue an instrumented request is blocked by
that reservation (see §6.4).

### 2.3 Credentials and providers

- GitHub Actions Secrets/Variables are the credential authority.
- Never copy plaintext API keys between accounts, chats, repositories, logs or artifacts.
- Credential presence is not proof of authentication, entitlement, collection, freshness
  or consumption.
- Provider ownership: Intrinio is preferred in Icarus; the other shared K1 providers are
  preferred in `Icarus-engine`. Preserve `STANDBY_PREFERRED_OWNER` and bounded failover;
  do not duplicate provider requests.

### 2.4 Coordination

- Before modifying shared code, workflows, UI, data contracts or reserved paths, publish a
  `PLAN` or `CLAIM` with repo-qualified targets.
- Publish `WAITING` while CI/review/provider work is pending; `UPDATE` when scope changes;
  `HANDOFF` when another chat can take over; `COMPLETE` only with fresh verification.
- If another session reserves an overlapping path, cooperate explicitly or choose another
  boundary.
- Claude is inactive by owner direction; unfinished Claude work is reclaimable after a
  takeover/cooperation note.

### 2.5 Acceptance criteria used in Phase A

- The exact pinned `pyproject.toml` installs on real Python 3.10 and 3.11.
- The failing traceback is reproducible and the pin removes it.
- `engine`, `engine-windows`, `engine-windows-python310-restart-setup` and `mobile` all
  pass on the exact pushed head.
- Mobile passes `npm ci`, `npx expo install --check`, `npm run typecheck`, and both
  `expo export` targets.
- No reserved file changes; branch remains unmerged.

### 2.6 Acceptance criteria used in Phase B

- Every declared Python install surface is enumerated and resolved.
- The answer distinguishes “same broken pair today” from “same unpinned hazard”.
- The ranking cites repo evidence and authority gates.
- No ranked work is started.

---

## 3. Live repository state (2026-12-05 snapshot)

### 3.1 Git

```
branch:      freebuff/icarus-reliability-audit-and-claim
HEAD:        94fdcf6d0865828652b004aa3e14bfb25931dc23
base:        bf04f876d628a9c261c600e5506c91661910a619
origin/main: fd9dd829b1245b6b87ebbe2e905fa4d6ecba8fcd
remote head: identical to HEAD (git ls-remote)
working tree: clean at the start of Phase C; this handoff and its README index line are the only new changes
```

At the snapshot, `git rev-list --left-right --count origin/main...HEAD` reported `63 4891`
and the clone exposed no merge base. On 2026-12-11 it reports `726 78` with merge base
`c9bf2c4e`; `origin/main` is `53fae4c8`. Treat the branch as **divergent and unmerged**,
not as a simple “ahead by 4” branch. The reliable snapshot change set is
`git diff bf04f876..94fdcf6d`:

```
docs/handoffs/WHOLE_REPO_HARDENING_CODEX_HANDOFF_20261204.md |  97 +-
mobile/package-lock.json                                     | 1072 +++++-----
mobile/package.json                                          |   6 +-
pyproject.toml                                               |  17 +-
4 files changed, 658 insertions(+), 534 deletions(-)
```

### 3.2 Commits on top of `bf04f876`

| Commit | Time (local, −0600) | Subject | Files |
|---|---|---|---|
| `943aa08b` | 2026-12-05 02:12:59 | pin the FastAPI/OpenTelemetry pair and clear Expo patch drift | pyproject, mobile package/lock, handoff doc |
| `ec7633a0` | 2026-12-05 02:35:17 | keep the bridge pin installable on Python 3.10 | pyproject, handoff doc |
| `ef7c22ed` | 2026-12-05 04:09:19 | record the green CI matrix in the hardening handoff | handoff doc |
| `94fdcf6d` | 2026-12-05 04:33:18 | correct the handoff's Expo and intermediate-run claims | handoff doc |

All four commits carry the footer:

```
🤖 Generated with Codebuff
Co-Authored-By: Codebuff <noreply@codebuff.com>
```

### 3.3 Worktrees / PRs (2026-12-05 snapshot)

Current status: #532, #535 and #536 are all merged (2026-12-06); see the current-state
block. The bullets below are the snapshot.

- This worktree is a Freebuff worktree at
  `C:\Users\tripl\.freebuff\worktrees\ceb7f1b8\1491c9d42fc1618e038950cf687d2b15dc96843cb2ac1f40`.
- The repo has a temporary worktree for PR #532 (`codebuff/otel-api-cap-20261204`) and
  PR #535 (`codebuff/requirements-otel-cap-20261204`); do not delete them without
  checking ownership.
- At the snapshot, PR #535 was open, mergeable, head `4b6778e7`, base `main`. It caps
  `requirements.txt` and `pyproject.toml` and adds `tests_engine/test_dependency_pins.py`.
- At the snapshot, PR #532 was open, mergeable, head `bea906ee`; pyproject-only subset,
  superseded by #535.
- At the snapshot, PR #536 was open, mergeable, head `b43c7f74`, base `fd9dd829`; adds the
  chunked `verify` workflow and the `verify-receipt` job.
- This branch has **no PR** (`gh pr list --head freebuff/icarus-reliability-audit-and-claim`
  is empty).

### 3.4 Local environment caveat

The repository `.venv` is **corrupt/partial**: it has `fastapi-0.165.0.dist-info` and
`opentelemetry_api-1.45.3.dist-info`, but `opentelemetry/api` is missing. It is
gitignored. Do not treat it as a valid local test environment; rebuild it with the
project setup path (`scripts/start-as-is.sh --setup`) or a fresh venv before running
local tests.

---

## 4. Root cause: the FastAPI/OpenTelemetry pair

### 4.1 Failure

The first exact-head CI run on `bf04f876` (`run 47390116080`) failed in `engine`:

```
TypeError: get_logger() takes 1 positional argument but 3 positional arguments
(and 1 keyword-only argument) were given
  at fastapi/telemetry/_asgi.py:332
```

39 tests across these files failed:

- `tests_engine/test_bridge_ingress.py`
- `tests_engine/test_intelligence_gateway_security.py`
- `tests_engine/test_intelligence_gateway_sse.py`
- `tests_engine/test_intelligence_gateway_transport.py`
- `tests_engine/test_intelligence_gateway_review.py`
- `tests_engine/test_intelligence_command_plane.py`
- `tests_engine/test_auth_boundary_failclosed.py`

### 4.2 Mechanism

- FastAPI 0.165.x declares `opentelemetry-api>=1.44.0` with **no upper bound**.
- FastAPI's native telemetry calls
  `opentelemetry._logs.get_logger("fastapi", __version__, logger_provider, schema_url=...)`
  positionally.
- OpenTelemetry 1.46.0 moved the implementation to `opentelemetry.logs` and made every
  parameter after `name` keyword-only. The pair therefore raises on the first
  instrumented request.
- The failure is independent of the hardening diff: it is a resolver-drift failure that
  appeared when CI re-resolved unpinned dependencies.

### 4.3 Timeline (UTC)

| Package | Version | Uploaded |
|---|---|---|
| opentelemetry-api | 1.45.3 | 2026-12-01T09:38:07Z |
| opentelemetry-api | **1.46.0** (breaking) | 2026-12-04T17:20:17Z |
| opentelemetry-api | **1.46.1** (restores compatibility) | 2026-12-04T21:25:41Z |
| fastapi | 0.165.0 | 2026-11-18T19:15:35Z |
| fastapi | 0.165.1 | 2026-12-03T13:11:38Z |
| fastapi | 0.165.2 | 2026-12-05T12:53:14Z |
| fastapi | 0.162.5 (last 3.10 line) | 2026-11-11T22:29:51Z |

The failure occurred inside the ~4-hour 1.46.0 window. The pin was committed after
1.46.1 restored compatibility; it remains conservative and deterministic (see §5.1, §7.4).

---

## 5. Completed implementation (Phase A)

### 5.1 Dependency pin

`pyproject.toml` `[project.optional-dependencies].bridge` now reads:

```toml
bridge = [
  # FastAPI 0.165.x calls opentelemetry._logs.get_logger() with positional
  # arguments; OpenTelemetry 1.46.0 made those parameters keyword-only, so the
  # pair raises TypeError on the first instrumented request. Hold the API below
  # 1.46 until FastAPI's telemetry call accepts the keyword-only signature.
  # FastAPI 0.165 requires Python 3.11, so the Python 3.10 restart-setup job
  # keeps the last line that supports 3.10. Both lines ship the same native
  # telemetry, so the OpenTelemetry bound applies on every interpreter.
  "fastapi>=0.165,<0.166; python_version >= '3.11'",
  "fastapi>=0.162.5,<0.163; python_version < '3.11'",
  "opentelemetry-api>=1.44,<1.46",
  "uvicorn",
  "httpx",
  "mcp>=2,<3",
  "python-dotenv>=1,<2",
]
```

Why these bounds:

- `fastapi>=0.165,<0.166` keeps the verified 0.165 line on 3.11+. It admits patch
  releases such as 0.165.2, which appeared after the green matrix (see §7.5).
- `fastapi>=0.162.5,<0.163` is the last line that supports Python 3.10; FastAPI 0.165
  declares `Requires-Python>=3.11`.
- `opentelemetry-api>=1.44,<1.46` applies on every interpreter because both FastAPI
  lines carry the same native telemetry. It excludes 1.46.0 and, conservatively, the
  fixed 1.46.1.

There is exactly one FastAPI-declaring extra in the repo. No other Python manifest or
Python lockfile exists in HEAD; the only other lockfile is `mobile/package-lock.json`
(Node/Expo). See §7.

### 5.2 Python 3.10 correction

Commit `943aa08b` used one unconditional `fastapi>=0.165,<0.166` line. That made `engine`
and `mobile` pass but broke `engine-windows-python310-restart-setup`, because FastAPI
0.165 requires Python 3.11 and that job installs the `bridge` extra under 3.10.

Commit `ec7633a0` added the environment-marked 3.10 line. It was verified with a real
Python 3.10.11 interpreter, not with pip's `--python-version` flag alone. That flag filters
`Requires-Python` but does **not** evaluate PEP 508 environment markers against the target,
so it is not a valid 3.10 test.

### 5.3 Mobile Expo drift

The `mobile` CI job rejected the installed patches against SDK 57. The fix used
`npx expo install --fix` and regenerated `mobile/package-lock.json` with **npm 10.9.2**,
the npm major CI uses.

`mobile/package.json` changed:

```diff
-    "expo": "~57.0.17",
+    "expo": "~57.0.34",
-    "expo-constants": "~57.0.8",
+    "expo-constants": "~57.0.25",
-    "expo-notifications": "~57.0.8"
+    "expo-notifications": "~57.0.26"
```

The lock is `lockfileVersion: 3` and carries roughly 104 changed packages, including major
bumps in `glob` (13.0.6→14.0.7), `path-scurry` (2.0.2→3.0.3) and `regjsparser`
(0.13.4→1.0.1); 3 packages added, 2 removed (`zod`, `deepmerge`). Every changed package is
either a root dependency in `package.json` or reachable from the Expo SDK graph
(`expo`/`expo-*` plus `babel-preset-expo`); the root dependency set matches
`package.json`.

Local checks that passed after the fix:

```
npm ci
npx expo install --check        # "Dependencies are up to date"
npm run typecheck
npx expo export --platform ios --output-dir dist-ci-ios
npx expo export --platform android --output-dir dist-ci-android
```

### 5.4 Documentation corrections

Two doc-only commits corrected the hardening handoff rather than chasing every CI run:

- `ef7c22ed`: recorded the green run, corrected the mobile description and pre-run
  wording.
- `94fdcf6d`: corrected the Expo provenance claim (root dependency or reachable from the
  Expo SDK graph) and the intermediate-run claim (run `47497953646` also cancelled
  `engine-windows`); recorded run `47507936718`.

The handoff intentionally records runs #8187 and #8195 but **not** #8204, to avoid an
endless doc-commit → CI → doc-commit loop. Run #8204 is recorded here instead.

### 5.5 Reserved-path discipline

No changes to `.github/workflows/test.yml`, `LICENSE.md`, root `README.md`,
`icarus_engine/strategy/pulse.py`, `icarus_bridge/**`, or byte-pinned native sources. The
Phase A diff is exactly the four files in §3.1.

---

## 6. Verification evidence (Phase A)

### 6.1 Pair reproduction matrix

Clean venvs outside the repository; a real `TestClient` request:

| Pair | Result |
|---|---|
| fastapi 0.165.1 + otel-api 1.46.0 | `TypeError` at `fastapi/telemetry/_asgi.py:332` on the first instrumented request |
| fastapi 0.165.0 + otel-api 1.46.0 | same `TypeError`; downgrading FastAPI alone is not a fix |
| fastapi 0.165.1 + otel-api 1.45.3 | `HTTP 200` |
| fastapi 0.162.5 + otel-api 1.45.3 | `HTTP 200` |
| fastapi 0.162.5 + otel-api 1.46.1 | `HTTP 200` |
| fastapi 0.165.1 + otel-api 1.46.1 | `HTTP 200` |
| fastapi 0.165.2 + otel-api 1.45.3 | `HTTP 200` (Phase B re-check) |
| fastapi 0.165.2 + otel-api 1.46.1 | `HTTP 200` (Phase B re-check) |
| fastapi 0.165.0 + otel-api 1.46.1 | `HTTP 200` (Phase B Vercel re-check) |

The 39 test IDs that failed in CI passed in a clean pinned venv.

### 6.2 CI matrix

All four jobs: `engine`, `engine-windows`,
`engine-windows-python310-restart-setup`, `mobile`.

| Run | Run number | Head | Result |
|---|---|---|---|
| `47497953646` | — | `943aa08b` | overall cancelled; `engine` success, `mobile` success, 3.10 job failure, `engine-windows` cancelled |
| `47499894658` | 8187 | `ec7633a0` | **success**, all four jobs |
| `47507936718` | 8195 | `ef7c22ed` | **success**, all four jobs |
| `47510012131` | 8204 | `94fdcf6d` | **success**, all four jobs; created 2026-12-05T10:33:47Z, updated 11:05:02Z |

The intermediate run is the evidence that the 3.10 conditional line was necessary.
These are hardening heads; the docs branch is not this matrix.

### 6.3 Python 3.10 exact-path replay

A real Python 3.10.11 venv was created and the CI path replayed. On the CI runner
`python` is 3.10; on this Windows host `python` is 3.11.9, so use `py -3.10` and a
disposable worktree so the owner's `.venv` is untouched:

```
git worktree add --detach /tmp/icarus310 HEAD
cd /tmp/icarus310
py -3.10 -m venv .venv
bash scripts/start-as-is.sh --setup --help
.venv/Scripts/python.exe -c 'import sys; assert sys.version_info[:2] == (3, 10)'
```

The script sees the existing 3.10 `.venv` and installs into it;
`scripts/start-as-is.sh --setup --help` exited 0, and the venv resolved
`fastapi 0.162.5 + opentelemetry-api 1.45.3` (plus `starlette 1.7.0`, `mcp 2.3.0`).
Remove the temporary worktree when done with `git worktree remove /tmp/icarus310`.

### 6.4 Residual CI coverage gap

The 3.10 job exercises the restart/setup path but never issues an instrumented FastAPI
request. The `fastapi 0.162.5` runtime pair is therefore covered by the local 3.10.11 venv,
not by CI. Closing this needs a change to `.github/workflows/test.yml`, which is reserved.
Do not claim CI verified the 3.10 runtime pair.

### 6.5 Process audits

Phase A ran three independent auditor passes (scores: SPEC 9, DESIGN 9, CORRECTNESS 9,
QUALITY 8). The final Phase A audit said no further pass was warranted. These are process
evidence, not substitutes for the run IDs above.

---

## 7. Install-path audit (Phase B)

### 7.1 Method

1. Enumerated Python manifests and installers with `glob` and ripgrep
   (`requirements*.txt`, `pyproject.toml`, `setup.py`, `Pipfile`, `environment*.yml`,
   Dockerfiles, lockfiles, `pip install`, `uv`, `poetry`, `venv`).
2. Resolved each declared surface with `pip install --dry-run --report` (pip 26.3) against
   live PyPI on 2026-12-05.
3. Exercised the resulting FastAPI/otel pairs with a real `TestClient` request.
4. Inspected `origin/main` independently (`git ls-tree`, `git show`/`git cat-file`) because
   this branch predates the Vercel edge merge.
5. Inspected the federated `reppiks490/Icarus-engine` tree and `pyproject.toml`.
6. Checked CI workflows, branch protection, PR statuses and run logs with the GitHub API.

### 7.2 Matrix

| Surface | Interpreter | Resolves on 2026-12-05 | Verdict |
|---|---|---|---|
| HEAD `pyproject.toml` `[bridge]` (used by every bridge-installing workflow and `scripts/start-as-is.sh`) | 3.11 | `fastapi 0.165.2` + `opentelemetry-api 1.45.3` + `starlette 1.10.0` + `mcp 2.3.0` | **Capped** |
| HEAD same, `[dev,ml,bridge,databento]` | 3.11 | same pair | **Capped** |
| HEAD `[dev,ml,bridge]` | 3.10 | `fastapi 0.162.5` + `otel 1.45.3` + `starlette 1.7.0` + `mcp 2.3.0` | **Capped** |
| HEAD base `pip install -e .`, `[dev]`, `[ml]`, `[deep]`, `[databento]`, `[ibkr]` | 3.11 | no FastAPI, no otel | **Unaffected** |
| HEAD `start-plant.sh`, `start-plant.ps1`, `start-yahoo.ps1` (`pip install -e .`) | 3.11 | no FastAPI | **Unaffected**; these launchers do not serve the bridge |
| `PAID_NEXT.md` `pip install alpaca-py` | 3.11 | no FastAPI, no otel | **Unaffected** |
| `origin/main` `requirements.txt` (Vercel edge, `.python-version` 3.12) | 3.12 | `fastapi 0.165.0` + `otel 1.46.1` + `starlette 1.10.0` | **Independent; otel floating** |
| `origin/main` `pyproject.toml` `[bridge]` | 3.11 | `fastapi 0.165.2` + `otel 1.46.1` | **Unpinned** (branch not merged) |
| `Icarus-engine` `pyproject.toml` `bridge` | ≥3.11 | unpinned; `["fastapi", "httpx", "mcp", "uvicorn"]` | **Declared user surface, no CI bridge coverage** |

### 7.3 Verdict

**No other path in the green branch can resolve the broken pair.** Every FastAPI-bearing
install in HEAD goes through the single pinned `bridge` extra. Extras that do not include
`bridge` install no FastAPI at all.

**Three surfaces outside the branch can:**

1. **`main`’s Vercel `requirements.txt`** — FastAPI is pinned exactly, but
   `opentelemetry-api` is not constrained. It is a genuinely independent manifest:
   `.vercelignore` excludes `pyproject.toml`, `.python-version` is `3.12`, and no CI job
   installs `requirements.txt`. Today it resolves the fixed `1.46.1`; a rebuild during the
   `1.46.0` window would have resolved the broken release, and the next incompatible otel
   release would break it again.
2. **`main`’s `pyproject.toml`** — the branch’s cap is not merged, so main’s `bridge`
   still floats both sides. It resolves `0.165.2 + 1.46.1` today.
3. **`Icarus-engine`’s `bridge`** — fully unpinned. `icarus_bridge/webhook.py` imports
   FastAPI at module scope, and no Engine workflow installs the extra, so this is a user
   install path with no CI coverage.

Precision on Vercel coverage: the edge **app** is exercised on `main` by
`tests_engine/test_vercel_edge.py` under the bridge install (the `engine` job runs
`pytest tests_engine`). What is uncovered is the `requirements.txt` **resolution** — no
workflow installs that file. PR #535’s new guard compares declared specifiers, not a pip
resolution.

### 7.4 Cap policy note

The `<1.46` cap now also excludes `1.46.1`, the release that restored compatibility. This
is conservative but deterministic. Relaxing it (for example to
`>=1.44,!=1.46.0,<1.47`) is a policy decision, not a bug fix. PR #535’s
`tests_engine/test_dependency_pins.py` hardcodes `CAP = 1.46` and asserts a `<1.46`
operator in both manifests, so the ceiling, the two manifests and the guard must change
together.

### 7.5 Residual risks from the audit

- The green matrix finished at **11:05Z** on 2026-12-05; FastAPI **0.165.2** appeared at
  **12:53Z**. HEAD now resolves 0.165.2 + 1.45.3; I tested it locally (HTTP 200), but CI
  has not run that exact pair. The otel cap is the guard; the FastAPI range admits future
  patches without a CI run.
- PR #535 and this branch edit the **same `bridge` line**, and #535 does not carry the
  3.10 conditional. One needs a rebase/resolution before the other lands.
- The 3.10 CI job does not issue an instrumented request (§6.4).
- An already-installed environment is not repaired by a no-`--setup` launch; the local
  `.venv` is exactly such a stale/corrupt environment (§3.4).
- `main`’s OMNIVISION workflow installs `.[dev]` and then collects the full suite, whose
  gateway tests import FastAPI. That is a latent collection failure, not the otel pair.
  HEAD fixed it in ancestor `2973c274` (`.[dev,ml,bridge]`); `main` still has the old file.
  The workflow only triggers on `codex/exotic-research-loop` or `workflow_dispatch`.

### 7.6 Current versions at audit time

- `fastapi` latest: **0.165.2** (2026-12-05T12:53:14Z).
- `opentelemetry-api` latest: **1.46.1** (2026-12-04T21:25:41Z).
- `mcp` latest: **2.3.0**, declares `opentelemetry-api>=1.28.0` — a second transitive
  route to otel, unified with the direct cap by pip.
- FastAPI 0.165.x declares `opentelemetry-api>=1.44.0` with no upper bound.

---

## 8. Operational blocker: `verify-receipt` / `main` writes

This is the most urgent **operational** finding from Phase B. It is independent of the
dependency pair.

**Current status (2026-12-11):** #536 is merged; `main` now has `verify.yml` and a
successful `verify-receipt` at `53fae4c8` (run `48868753993`). The blocker is no longer a
missing producer. The catalog refresh still direct-pushes and fails `GH006` (run
`48878022347`); provider collection succeeds at the same tip. The snapshot below explains
how the chicken-and-egg arose.

### 8.1 State (2026-12-05 snapshot)

- `main` branch protection requires exactly `["verify-receipt"]`; `strict=false`, no PR
  reviews, `enforce_admins=false`. Verified with
  `gh api repos/reppiks490/Icarus/branches/main/protection`.
- **At the snapshot, no workflow on `main` produced `verify-receipt`.** There was no
  `verify.yml` in `origin/main`; the file existed only on PR #536’s head. This is false
  on current `main`; see the current-state block.
- Three automated workflows commit locally and then push directly to `main`:
  - `.github/workflows/provider-exhaustive-collection.yml:107` (`git push origin HEAD:main`)
  - `.github/workflows/catalog-registry-refresh.yml:81` (`git push origin HEAD:main`)
  - `.github/workflows/live-engine-federation-gate.yml:512` (`git push origin HEAD:main`)
- The provider run `47546163149` (2026-12-05T17:09Z) and catalog run `47526314661`
  (13:40Z) failed with:

  ```
  remote: error: GH006: Protected branch update failed for refs/heads/main.
  remote: - Required status check "verify-receipt" is expected.
  ```

- The federation persist job succeeded at 07:45Z (run `47495605263`, both jobs success)
  before the requirement bit; its next run is exposed to the same failure.

### 8.2 Why merging #536 alone does not fix it

`verify.yml` (PR #536) triggers on:

```yaml
on:
  push:
    branches: [main]
  pull_request:
  workflow_dispatch:
```

On a direct push, the check run is created **after** the commit is pushed. Branch
protection evaluates the pushed commit, which has no check. Merging #536 gives PRs a
producer, but it cannot authorize a direct push that needs the check it is about to
create. The check is also Ubuntu-only; it is not a Windows test-list replacement.

### 8.3 PR #536 (merged 2026-12-06 as `ba002774`)

- At the snapshot: open, `MERGEABLE`, `mergeStateStatus: CLEAN`, base `fd9dd829`, head `b43c7f74`.
- Adds `icarus_engine/verify.py` (stdlib, ~1.2k lines), `.github/workflows/verify.yml`
  (17 chunks + `verify-receipt`), `.github/workflows/verify-main-tip.yml`, CLI wiring,
  docs and 48 tests.
- Its `verify-receipt` check passed (9s) on the PR’s synthetic merge commit; the PR body
  records run `47510430039` on `b43c7f74`: 19 jobs green, receipt
  `{"schema":"icarus-verify/1","passed":true,"problems":[],"failed_chunks":[],"skipped_chunks":["integrity"]}`.
- It does not by itself restore direct pushes.

### 8.4 Options for the owner/admin

Pick one before re-enabling the gate:

1. **Drop the required check now** (fastest; loses the gate until a writer policy exists).
2. **Convert the three writers to branch + PR** (push a branch, let `verify` run, merge;
   keeps the gate; real work).
3. **Add an automation bypass actor/PAT** (keeps the gate; security trade-off;
   `enforce_admins=false` makes admin bypass possible, but `GITHUB_TOKEN` is not an
   admin).
4. **Move machine-generated data off `main`** (data branch/artifact; no direct push gate).

#536 merged on 2026-12-06 and supplies the PR producer. The catalog direct push still
fails; (2), (3) or (4) is still needed for automated writers.

---

## 9. Ranked next work (2026-12-05 ranking; see current state)

**If you only do three things: 1, 3, 4.** Item 2 is already done.

The full evidence-backed ranking. Effort is engineering effort, not calendar time.
“Gate” is the authority/coordination prerequisite.

### Tier 0 — unblock now

**1. Decide the `main` write policy.** See §8 and the current-state block. The producer
now exists, but the catalog direct push still fails `GH006`; provider collection succeeds.
This is the remaining automation-write question. Gate: owner/admin decision.
- Effort: S (drop check) / M (PR flow) / S + security review (bypass) / M (data branch).

**2. Rebase this branch after #532/#535.** Done on 2026-12-06: #535 merged as `37b5711b`,
#532 as `8045d0d6`; do not re-land them. #535 capped otel on both manifests but left
`fastapi` unpinned in `pyproject.toml`; this branch still carries the explicit 3.10/3.11
FastAPI pins and the 3.10 conditional. Gate: rebase/conflict resolution. Effort: S.

### Tier 1 — highest substantive value

**3. Revalidate R-002, then rerun clean calibration/evaluation separation.** The
control-plane registry’s first P2 action (`docs/icarus-control-plane/GAP_AND_GOAL_REGISTRY.md`
§10). Isotonic calibration reportedly used a nominal holdout; affected performance claims
remain unqualified until the canonical artifact is revalidated and the separation rerun.
Gate: canonical artifact/revision; no execution authority. Effort: M.

**4. AEGIS-029, then AEGIS-026.** Run one causal stream through offline/batch and
live/incremental feature paths and compare keys, order, units, values, missingness,
timestamps and preprocessing state (029). Then make PARTIAL/FINAL and as-of semantics
explicit, add future-tail mutation and live-vs-causal MTF parity across requested
timeframes (026). The registry calls 029/026 the best next parity/leakage lever for this
cross-timeframe strategy. Gate: frozen inputs; no authority. Effort: M–L.

**5. Pin `Icarus-engine`’s `bridge` and add an install-surface CI contract (new).** The
Engine extra is unpinned and has no CI coverage. The contract job resolves every declared
surface (base, `dev`, `bridge`, `ml`, `deep`, `databento`, `ibkr`, and the edge
`requirements.txt`) on both Python 3.10 and 3.11, and asserts the pair plus “FastAPI absent
where it should be.” The 3.10 `[dev,ml,bridge]` combination is the regression surface for
the conditional pin. It must also issue one instrumented request through a tiny FastAPI
app (`TestClient`), because a resolution-only job can accept a manifest that resolves
`1.46.0` without exercising the failing call. This generalizes the Phase B audit and would
have caught the 1.46.0 float, the Vercel manifest, and the `.[dev]`-without-bridge path. Gate: Engine PR/coordination claim; new workflow (not the
reserved `test.yml`). Effort: S–M.

**6. AEGIS-028 decision deadline/readiness envelope.** The only `OPEN` AEGIS item: add an
analytical decision deadline and readiness envelope; stress the p50/p95/p99 critical path;
delayed mandatory evidence becomes `LATE` and cannot retain authority. Research/paper
validity, not live trading. Gate: none beyond a claim. Effort: M.

### Tier 2 — owner-gated

**7. OMNIVISION Stage 2 → vintage as-of consumer/replay receipt.** Stage 2 fixes
`SourceCapabilityRegistry.as_of()` ignoring `recorded_at` (`S1-CAP-003`); building a
replay consumer before that would bake in look-ahead. `stage2_implementation_authorized=false`;
runtime consumption/attestation is an owner decision. The plan is
`docs/superpowers/plans/2026-09-24-omnivision-v2-stage2-epistemic-limits.md` and is
`PLAN ONLY — NOT EXECUTED`. Gate: explicit owner authorization. Effort: L.

**7a. AEGIS-027 / F-003 vintage integrity (owner decision).** The matrix’s #1 highest-value
sequence item. Local hash chain and explicit PIT export are `STRONG PARTIAL` /
`VERIFIED_LOCAL`; the open residual is the owner decision on external signature/venue
attestation and owner-approved runtime consumption. Stage 2 supplies the runtime half;
the attestation decision is separate. It is owner-gated and does not block starting
029/026. Do not claim venue proof.

**8. Mobile phone pairing / working stopping point.** The coordination bus’s current owner
direction: begin phone pairing; full restart is HELD. PR #529 is in flight; the mobile
gateway paths are reserved by the active `chatgpt-20261204-vercel-portal-repair` session;
physical device/readback is the remaining step. Not agent-actionable from this worktree.
Gate: owner device/reservation. Effort: S owner-side.

### Tier 3 — later

**9. H1 Windows test list.** The Windows job still enumerates tests manually;
`test_data_vintage.py` and eight other new files are absent. Needs the reserved
`.github/workflows/test.yml` owner. This is separate from #536, whose verifier is
Ubuntu-only. Gate: workflow release. Effort: S–M.

**Later / candidate:** a recurring **shared provider-data freshness** surface (the Engine
health snapshot is generated, but Icarus has only per-source and peer-packet freshness,
not a recurring shared-manifest check); a **paper qualification receipt** composing
`workspace_performance` + `paper_pnl` into a dated, exportable artifact (a composition,
not a new subsystem).

**Blocked / waiting:**

- **MFFU first-firm integration** — owner reprioritized MFFU first among six firms;
  external NinjaTrader/account credentials and explicit arm approval are missing; PRs
  #513/#514/#517/#530/#531 overlap. No live arming.
- **A200 qualification** — 0/200 qualified; Yahoo returned bars and matching symbol echoes
  for 200/200 in a 2026-10-15 probe, but canonical identity, entitlements and historical
  qualification remain unverified. FMP was `NOT_CONFIGURED` without a key.
- **Sibling defects** — AION `source_gap_history` chain gap and DAEDALUS protected-holdout
  lineage gap are sibling-owned; do not touch them from Icarus.
- **Static hygiene** — 112 test `F811`, 5 pulse Ruff, 2 bridge imports, 1 byte-pinned
  `RUF012`; mostly reserved/unsafe, low value.

### New ideas (explicit)

- **Install-surface CI contract** (item 5): the direct generalization of this audit.
- **Decision/replay receipt** (inside item 7): bind code revision + config hash + vintage
  view hash + decisions/P&L into one offline-verifiable artifact; only after the Stage 2
  knowledge-time fix, otherwise it bakes in look-ahead.
- **Move machine-generated data off `main`** (option 4 under item 1): removes the
  direct-push/branch-protection conflict structurally.

---

## 10. Open issues and blockers (consolidated)

### 10.1 Dependency / packaging

- #535 capped otel in `main`’s Vercel `requirements.txt`; no CI installs it, so the cap is unguarded.
- #535 capped otel in `main`’s `pyproject.toml`, but `fastapi` is still unpinned; this branch’s explicit FastAPI pins and 3.10 conditional are unmerged.
- `Icarus-engine`’s `bridge` is unpinned.
- The `<1.46` cap excludes the fixed 1.46.1; relaxing is a joint manifest+guard change.
- FastAPI 0.165.2 postdates the green matrix; locally tested, not CI-tested.
- #535 is merged; this branch still conflicts on the `bridge` line and carries the 3.10 conditional that #535 lacks.
- The local `.venv` is corrupt/partial.

### 10.2 CI / operations

- On current `main`, `verify-receipt` has a producer and passed at `53fae4c8`; the catalog
  refresh still fails `GH006` on its direct push. Provider collection succeeds; federation
  gate pending. The snapshot’s “no producer” claim is historical.
- #536 is merged; it did not fix the catalog direct push. Choose a write policy for the remaining automated writer.
- The 3.10 job never issues an instrumented request.
- H1: `test.yml` reserved; Windows list omits `test_data_vintage.py` and eight other new
  files.
- `test.yml` on `main` runs `pytest tests_engine` under `.[dev,ml,bridge,databento]`, which
  includes `test_vercel_edge.py`; the Vercel manifest resolution is still uncovered.

### 10.3 Research integrity / authority

- R-002: calibration/holdout contamination; affected performance claims unqualified until
  revalidated and rerun.
- `as_of()` ignores `recorded_at` (S1-CAP-003); no current consumer, so latent; a replay
  consumer would turn it into look-ahead.
- Stage 2 is plan-only; `stage2_implementation_authorized=false`.
- AEGIS-027/F-003 is `STRONG PARTIAL` (local hash chain + explicit PIT export); external
  signature/venue attestation and owner-approved runtime consumption remain open. Do not
  claim venue proof.
- AEGIS-028 latency leakage is `OPEN`.
- AEGIS-029/026 parity and MTF leakage are `PARTIAL`/`STRONG_PARTIAL`.
- A200 is 0/200 qualified; provider entitlements unverified.

### 10.4 External / owner

- MFFU credentials/account/arm approval.
- Provider authentication: the Engine manifest records Unusual Whales and Finnhub
  `BLOCKED_AUTHENTICATION` (HTTP 401) and other lanes partial; the provider gap ledger is
  from 2026-10-16, while `data_health.json` was generated 2026-12-03 with 86 sources
  (34 OK / 37 failing / 6 blocked / 3 degraded / 6 stale). Do not collapse those dates.
- Physical phone pairing and full-restart approval.
- Coordination bus: 1 current session, 44 stale/reclaimable, 0 collisions (2026-12-04
  snapshot).

---

## 11. Active workstreams and owner priorities

- **Owner’s current stopping point:** begin mobile phone pairing. Full restart is HELD.
  Bus state: `WAITING_OWNER_PC_MOBILE_PAIRING; FULL_RESTART_HELD`. The phone command
  fetches immutable Git objects and runs a hash-verified stdlib relay; it does not restart
  the working desktop engine. Physical PC/phone connectivity remains unverified until the
  owner readback.
- **Active bus session:** `chatgpt-20261204-vercel-portal-repair` reserves
  `icarus_mobile_gateway/store.py`, `server.py`, `browser_observer.py`,
  `tests_engine/test_mobile_browser_observer.py`, and `docs/PRIVATE_BROWSER_OBSERVER.md`.
  Do not edit those without cooperation.
- **MFFU** is the owner’s first firm in the six-firm effort, but externally blocked.
- **Claude** is inactive by owner direction; unfinished work is reclaimable after a
  takeover/cooperation note.
- **This chat:** no active implementation workstream. Phase A and Phase B are complete;
  this handoff and its `docs/handoffs/README.md` index line are the only Phase C artifacts.

---

## 12. Exact continuation instructions

### 12.1 Verify state first (do this before trusting the handoff)

```bash
cd <worktree>
git status -sb
git log --oneline -8
git rev-parse HEAD
git rev-parse origin/main
git ls-remote origin refs/heads/freebuff/icarus-reliability-audit-and-claim
git diff --stat bf04f876..HEAD
python -c "import json;d=json.load(open('.icarus_loop/state.json'));print(d['execution_authorized'], d['whole_system_evolution']['stage2_implementation_authorized'])"
```

Run this on the hardening branch, not on the docs-only handoff branch; the handoff branch
adds only this file and the README index line. Expected: HEAD `94fdcf6d…`, remote head
identical, clean tree, four-file diff vs base, both flags `False`. If `origin/main` is not
`fd9dd829`, that is expected after 2026-12-05; read the current-state block. If HEAD or the
remote differs, re-read the new commits; do not assume this document is still current.

### 12.2 Choose a lane and claim it

1. Read `AGENTS.md`, `docs/handoffs/README.md`, and the bus files in §0.
2. Pick one item from §9. Do not start multiple overlapping lanes.
3. Publish a `PLAN`/`CLAIM` with repo-qualified targets. For reserved paths, wait for the
   owner or cooperate explicitly.
4. Keep `execution_authorized=false`; never arm live trading, call providers, spend money,
   or copy credentials.

### 12.3 Recommended sequence for the next session

**If the owner asks for the dependency closeout:**

1. #535 and #532 are already merged (2026-12-06); do not re-land them. Rebase this
   hardening branch on current `main` (`53fae4c8` at this writing).
2. Resolve the `bridge` line conflict by keeping the 3.10 conditional and the shared
   `<1.46` cap; #535 left `fastapi` unpinned.
3. Re-run the full matrix and the 3.10 local replay. Do not merge this branch unless the
   owner asks.

**If the owner asks for the ops unblock:**

1. Choose one of the four options in §8.4. Do not silently drop branch protection.
2. If converting writers to PRs, claim each workflow path and preserve its existing
   evidence/authority semantics. The catalog refresh is the writer still failing GH006.
3. #536 is merged; `verify-receipt` already passed on `main` at `53fae4c8` (run
   `48868753993`). Verify the next automated push, not the producer.

**If the owner asks for research integrity:**

1. Revalidate R-002 against the canonical artifact; if absent, record the blocker.
2. Rerun clean calibration/evaluation separation; do not promote affected metrics.
3. Then pick AEGIS-029 (feature parity) or AEGIS-026 (MTF) and write the failing contract
   first.

**If the owner authorizes Stage 2:**

1. Read the Stage 2 plan and the Stage 1 audit; confirm the authorization is explicit.
2. Implement the knowledge gate (`recorded_at`-aware `as_of`) before any replay consumer.
3. Keep `execution_authorized=false`; the receipt is research evidence, not authority.

### 12.4 Commands used in Phase A/B

```bash
# Dependency resolution (dry-run; no install; use Python 3.11+; this host: 3.11.9)
python -m venv /tmp/audit-venv
VP=/tmp/audit-venv/Scripts/python.exe   # or /tmp/audit-venv/bin/python
"$VP" -m pip install --dry-run --report report.json -e ".[dev,ml,bridge,databento]"

# Pair runtime check (use the venv interpreter, not the default python)
"$VP" -m pip install "fastapi==0.165.2" "opentelemetry-api==1.45.3" httpx
"$VP" - <<'PY'
from fastapi import FastAPI
from fastapi.testclient import TestClient
app = FastAPI()
@app.get("/")
def root(): return {"ok": True}
with TestClient(app) as c:
    print(c.get("/").status_code)
PY

# CI (use the rebuilt project venv: 3.11+, from scripts/start-as-is.sh --setup;
# do not use the default python or the corrupt checkout .venv)
source .venv/Scripts/activate    # Git Bash on Windows; POSIX: source .venv/bin/activate
python -m pytest tests_engine tests/test_provider_corpus_intake.py -q
python -m pytest tests_engine -q
python -m icarus_plant --root /tmp/icarus-plant-ci setup
icarus-control --help
icarus-mobile-gateway --help
python -m icarus_engine.cli doctor --json

# 3.10 exact path (this host's `python` is 3.11.9; use py -3.10 in a disposable worktree)
git worktree add --detach /tmp/icarus310 HEAD
( cd /tmp/icarus310 && py -3.10 -m venv .venv && bash scripts/start-as-is.sh --setup --help )

# Mobile
cd mobile
npm ci --no-audit --no-fund
npx expo install --check
npm run typecheck
npx expo export --platform ios --output-dir dist-ci-ios
npx expo export --platform android --output-dir dist-ci-android

# GitHub
gh pr checks 535
gh pr checks 536
gh run view 47390116080 --log-failed
gh api repos/reppiks490/Icarus/branches/main/protection
```

### 12.5 Do not

- Do not merge `freebuff/icarus-reliability-audit-and-claim` unless asked.
- Do not edit `.github/workflows/test.yml`, `LICENSE.md`, root `README.md`,
  `icarus_engine/strategy/pulse.py`, `icarus_bridge/**`, or byte-pinned native sources.
- Do not enable live broker arming, call providers, spend funds, or copy credentials.
- Do not claim the 3.10 runtime pair is CI-verified; it is local-only.
- Do not claim the Vercel deployment is independently verified; it is bus-recorded only,
  and the `requirements.txt` resolution is not CI-installed.
- Do not build a replay consumer before the Stage 2 knowledge-time gate; it would bake in
  look-ahead.
- Do not treat `main` as simply “4 commits behind”; it is divergent in this clone, and
  `git merge-base` returns nothing.
- Do not delete the PR worktrees or the local `.venv` without checking ownership.

---

## 13. File, tool, agent and integration map

### 13.1 Files that matter

| Path | Why |
|---|---|
| `pyproject.toml` (lines 19–34; pins 27–29) | the only FastAPI-declaring extra; 3.10/3.11 conditional pins + `<1.46` otel cap |
| `mobile/package.json` | expo 57.0.34 / expo-constants 57.0.25 / expo-notifications 57.0.26 |
| `mobile/package-lock.json` | npm 10.9.2 regeneration; ~104 packages |
| `docs/handoffs/WHOLE_REPO_HARDENING_CODEX_HANDOFF_20261204.md` | CI requalification record from line 109; runs #8187/#8195; residual risk |
| `docs/handoffs/ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md` | vintage/as-of lane; §13 recommended next work; only CLI/test consumers |
| `docs/handoffs/ICARUS_VINTAGE_CHAIN_20261203.patch` | portable vintage transfer; verify SHA-256 from JSON manifest |
| `docs/icarus-control-plane/GAP_AND_GOAL_REGISTRY.md` | consolidated priorities; §10 immediate execution order |
| `docs/icarus-control-plane/AEGIS_IMPLEMENTATION_MATRIX.md` | AEGIS 019–030 anchors and next work |
| `docs/icarus-control-plane/EVIDENCE_FINDINGS_LEDGER.md` | R-002/R-003 findings; F-001–F-010 statuses |
| `docs/superpowers/plans/2026-09-24-omnivision-v2-stage2-epistemic-limits.md` | Stage 2 plan; PLAN ONLY |
| `icarus_engine/omnivision/capabilities.py` | `SourceCapabilityRegistry.as_of()`; ignores `recorded_at` |
| `icarus_engine/feeds/vintage.py` | `vintage_as_of()`; local hash chain + PIT export |
| `icarus_engine/paper_pnl.py` | fail-closed four-ledger validation |
| `icarus_engine/performance_proof.py` | adaptation forecast/outcome proof ledger |
| `icarus_engine/workspace_performance.py` | read-only realized closure P&L (20+ days) |
| `icarus_engine/brain_evidence.py` | per-source freshness/causality validation |
| `icarus_engine/brain_sync.py` | peer-packet freshness (30 min) |
| `tests_engine/test_data_vintage.py` | 34 tests collected in this HEAD; the registry records 41 at the vintage-lane revision; absent from Windows list |
| `tests_engine/test_vercel_edge.py` | edge app tests on main; under bridge install |
| `tests_engine/test_dependency_pins.py` | #535’s declaration guard; not on this branch |
| `scripts/start-as-is.sh` | exact 3.10/3.11 setup path; installs `[bridge,ml,databento]` |
| `.github/workflows/test.yml` | reserved; four jobs; Windows manual list |
| `.icarus_loop/state.json` | authority flags; stage/plan state |
| `coordination/` (local) | older local bus records; canonical bus is the other repo |

### 13.2 Tools / services used

- `git`, `gh` (authenticated as `reppiks490`), GitHub REST API.
- pip 26.3 `--dry-run --report`, Python 3.10.11/3.11.9 venvs, FastAPI `TestClient`.
- npm 10.9.2, Expo CLI 57.
- PyPI JSON API for release dates/versions.
- No connected third-party apps; no provider calls; no deployments; no browser/DOM audit.

### 13.3 Agents

- Phase A: three `freebuff-auditor` passes on the implementation/report.
- Phase B: one read-only `freebuff-projects-subagent` inventory, plus three
  `freebuff-auditor` passes (install claims, ranking order, final check).
- No subagent changed files; the main agent made all edits and verification.

### 13.4 Integrations

- GitHub only. The Vercel edge is a repo surface, not a connected integration in this
  session; no Vercel API call was made.
- Coordination bus is read through `gh api`; this session did not publish to it.

---

## 14. Verified vs attempted vs proposed

### 14.1 Verified (2026-12-05 snapshot)

- The 1.46.0 `TypeError` and the 1.46.1 restoration; the exact traceback and call path.
- The pin resolves on real 3.10 and 3.11; all four CI jobs green on three heads.
- Mobile checks and both Expo exports pass locally; the mobile CI job passes.
- HEAD install paths: only the `bridge` extra carries FastAPI; base/dev/launchers/
  `alpaca-py` do not.
- At the snapshot, `main`’s Vercel manifest floated otel; #535 later capped it below 1.46.
- At the snapshot, `main`’s `pyproject` was unpinned; #535 later capped otel but left
  `fastapi` unpinned. Engine’s `bridge` is unpinned and has no CI bridge coverage.
- PR #535/#536 statuses at the snapshot; #532/#535/#536 are merged as of 2026-12-06.
  Branch protection and the GH006 failures.
- Authority flags are false; the branch is unmerged; the reserved-path diff is empty.
- `vintage_as_of()` has only CLI/test consumers; `as_of()` ignores `recorded_at`.
- R-002/AEGIS statuses and the registry’s execution order.

### 14.2 Attempted and locally verified, not CI-verified

- FastAPI 0.165.2 + otel 1.45.3 (current HEAD resolution) → HTTP 200 locally.
- The Python 3.10.11 exact setup path → exit 0 and 0.162.5 + 1.45.3.
- 1.46.1 with 0.165.0/0.165.1/0.165.2 → HTTP 200 locally.

### 14.3 Not verified / unknown

- The live Vercel deployment. No GitHub deployments/statuses/check-runs for it; only the
  coordination-bus note of a successful 04:35Z build. Do not claim production health.
- The 3.10 runtime pair in CI (no instrumented request).
- Engine runtime/bridge behavior; only the manifest and import were inspected.
- Provider authentication/entitlement/freshness beyond the recorded health/manifest.
- A200 canonical identity/entitlement; qualification remains 0/200.
- Physical phone pairing; MFFU account/platform readiness.

### 14.4 Proposed only (no implementation)

- The §9 ranking, the install-surface CI contract, the decision/replay receipt, the
  paper qualification receipt, the shared provider-data freshness surface, and the
  data-off-main option. None was started.

---

## 15. Commit and run ledger

The docs-only branch `freebuff/chatgpt-handoff-20261205` contains this file and the README
index line; it is not part of the hardening code state and is not listed below. The
publication commit is `b3d859db`; the 2026-12-11 current-state update is a follow-up.

### 15.1 Commits

```
94fdcf6d correct the handoff's Expo and intermediate-run claims
ef7c22ed record the green CI matrix in the hardening handoff
ec7633a0 keep the bridge pin installable on Python 3.10
943aa08b pin the FastAPI/OpenTelemetry pair and clear Expo patch drift
bf04f876 docs: record the pushed whole-repo hardening head   <- base
```

### 15.2 CI runs

| Run | Head | Result |
|---|---|---|
| `47390116080` | `bf04f876` | failure: 1.46.0 `get_logger` TypeError; mobile Expo drift |
| `47497953646` | `943aa08b` | cancelled: engine/mobile pass, 3.10 failure, Windows cancelled |
| `47499894658` | `ec7633a0` | success, all four jobs (#8187) |
| `47507936718` | `ef7c22ed` | success, all four jobs (#8195) |
| `47510012131` | `94fdcf6d` | success, all four jobs (#8204) |
| `47546163149` | `fd9dd829` (main) | failure: GH006 `verify-receipt` (provider collection) |
| `47526314661` | `fd9dd829` (main) | failure: GH006 `verify-receipt` (catalog refresh) |
| `47495605263` | `main` | federation persist success at 07:45Z (before the requirement bit) |
| `48868753993` | `53fae4c8` (main) | verify success; `verify-receipt` success at 20:32Z |
| `48872509183` | `53fae4c8` (main) | provider-exhaustive-collection success at 20:47Z |
| `48878022347` | `53fae4c8` (main) | catalog-registry-refresh failure: GH006 at 21:19Z |
| `48877015188` | `53fae4c8` (main) | federation-gate-clock pending at 21:13Z |

### 15.3 PR ledger

| PR | Head | State | Notes |
|---|---|---|---|
| #535 | `4b6778e7` | merged 2026-12-06T17:44:14Z | merge `37b5711b`; caps otel on both manifests; no explicit FastAPI pin |
| #532 | `bea906ee` | merged 2026-12-06T17:44:06Z | merge `8045d0d6`; pyproject-only subset |
| #536 | `b43c7f74` | merged 2026-12-06T17:42:41Z | merge `ba002774`; verify workflow + `verify-receipt`; Ubuntu-only |
| — | this branch | no PR | leave unmerged unless asked |

---

## 16. Provenance and maintenance

Prepared on 2026-12-05 from live repository state, `origin/main`, the GitHub API,
PyPI JSON, pip dry-run reports, runtime `TestClient` checks, and the coordination/control-
plane records. The 2026-12-11 current-state overlay was checked against `origin/main`,
the merged PRs, and Actions runs. The underlying Phase A and Phase B work were each
independently audited three times; this handoff is a new document prepared from that
evidence and was independently reviewed in three adversarial passes, with corrections
applied. It is a handoff, not a release verdict; a recorded fix is not re-proven merely by
appearing here.

**Delivery status:** this file and its `docs/handoffs/README.md` index line are committed
on the docs-only branch `freebuff/chatgpt-handoff-20261205` and pushed to `origin`; the
branch also carries the 2026-12-11 current-state follow-up. The hardening branch described
above remains at `94fdcf6d` and is not merged. The file is not on `main`. The final chat
message gives the GitHub view, raw-download and commit links.
The `@Superpowers` tag was interpreted as a request for a repo-style handoff; this tree
has no dedicated handoff template under `.superpowers/` or `docs/superpowers/`, so this
follows the `docs/handoffs/` convention.

If you change the state, update this file or add a newer handoff and add it to
`docs/handoffs/README.md`. If you publish the branch or a PR, record the exact head and
run IDs; do not claim remote availability from the existence of a handoff.

**End of handoff.**
