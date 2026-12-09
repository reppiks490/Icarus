# Horizon PC Dashboard Adoption: Guarded Local UI Installer Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or superpowers:subagent-driven-development task by task, with verification-before-completion.

**Goal:** Make the Horizon dashboard source already merged through PR #609 safely adoptable by an agent with qualified access to the owner's actual serving PC package; do not represent GitHub publication as deployment.

**Architecture:** Preserve native Icarus dashboard routes and engine process. Apply only two hash-pinned frontend assets through a standard-library Python CLI, with loopback served-byte qualification, recognized historical baseline checks, protected backups, a local exclusive lock, per-file atomic replace, served-byte verification, and rollback on failures. Use synthetic fake local HTTP server tests for the installer. A separate real-PC visual acceptance is mandatory to claim live adoption.

**Tech Stack:** Python 3.10+ standard library, existing GitHub repo; no new runtime dependencies, no remote update, no broker or external network calls.

**Spec:** docs/ui/horizon-observatory-20261209/RUNTIME_ADOPTION.md and docs/ui/horizon-observatory-20261209/DESIGN_SPEC.md; supplementary runbook docs/ui/horizon-observatory-20261209/PC_ADOPTION_TOOL.md.

## Global Constraints
- No engine restart; preserve standing restart hold.
- No broker arming, trading, strategy/default mutation, credential copying, secret publishing, or provider spending.
- No external hosts, bearer tokens, proxy use, or redirects from installer. Probe only local 127.0.0.1 bounded paths.
- Preserve Main and CC1–CC4 native frontend routes, chart semantics, and existing paper controls.
- Stop for unknown/currently modified serving assets, mixed versions, stale remote bytes, wrong package, missing hooks/research routes, or failed health.
- The installer source is never authoritative without exact reviewed SHA-256 identity. Historical Git blob identities identify acceptable prior assets; do not guess current PC files.
- Local backed-up files and machine-specific receipts remain private. GitHub gets only sanitized evidence.

## Review Focus
1. Running server may serve a different package from an old checkout: compare two served assets to selected package before and after replacement.
2. Target assets may contain local work: do not overwrite unknown or mixed assets.
3. HTTP may be stale, redirecting, unavailable, or proxied: fail closed with bounded localhost-only reads.
4. Replacement or readback may fail after one asset changes: restore both originals and report incomplete rollback explicitly.
5. An apparently good source update may still fail browser interaction: no PC adoption claim without real Main/CC visual acceptance and corroborating sanitized receipt.

---

### Task 1: Implement and verify local-only guarded adopter

**Files:**
- Create: scripts/adopt_horizon_ui.py
- Test: tests_engine/test_workspace_horizon_adoption.py

**Interfaces:**
- Consumes: exact merged icarus_engine/experience-ui.js and .css assets, the historical target Git blob identifiers, existing /healthz and /experience-ui.* routes.
- Produces: CLI --source-root ABSOLUTE --target-package ABSOLUTE [--port N] [--apply | --restore RECEIPT]; JSON ready/applied/already-installed/restored/blocked output and protected receipt backups.

- [x] Step 1: Define synthetic old/new asset contract, fake HTTP serving package, baseline/identity checks.
  - Expected: explicit no-write dry run, and fail closed if source/served bytes do not match the target.
- [x] Step 2: Add local HTTP fake-server regression tests for 12 behaviors including both positive apply/restore and refusal/rollback failure paths.
  - Expected: all twelve test cases pass, no dependence on owner PC or broker.
- [x] Step 3: Implement guarded installer and restore with SHA-256 and Git blob verification and protected backups.
  - Expected: positive tests verify actual local HTTP served bytes; negative tests preserve original files.
- [x] Step 4: Run focused tests and syntax compile in isolated workspace.
  - Actual: Python 3.13.5, 12 tests passed, py_compile passed in isolated /mnt/data workspace on December 9. Code published on branch chatgpt/horizon-pc-adoption-20261209; two GitHub blob readbacks match local git hash-object identifiers.
- [ ] Step 5: Run hosted exact-branch verification and inspect status before merging.
  - Expected: tests and source-integrity workflows report green, or blockers documented unambiguously. No claim of source merge based solely on local tests.

### Task 2: Document PC acceptance and agent handoff

**Files:**
- Create: docs/ui/horizon-observatory-20261209/PC_ADOPTION_TOOL.md
- Create: this file
- Update: canonical coordination session event + summary in reppiks490/icarus-owner-actions.

**Interfaces:**
- Consumes: reviewed commit and asset hash identities, existing RUNTIME_ADOPTION.md, GitHub CI evidence.
- Produces: qualified operator runbook, exact CLI commands, conditions for success and rollback, source/PC status distinction, sanitized cross-agent status.

- [x] Step 1: Publish runbook and exact asset identities/rollback process in branch.
- [x] Step 2: Register new session chatgpt-20261209-horizon-pc-adoption-1553 and PLAN coordination event, with non-overlapping files and external PC qualification dependency.
- [ ] Step 3: Publish PR and evidence-backed canonical HANDOFF/WAITING/summary.
- [ ] Step 4: After CI, merge only if exact head meets checks, then read back main. When no PC access, publish BLOCKED not COMPLETE for live adoption.

### Task 3: Actual owner-PC adoption — external gate

**Files:** Two existing PC-hosted assets only; no repository modification.

**Interfaces:**
- Consumes: verified actual serving package on the owner PC, its local checkout of the reviewed assets, available health/asset endpoints.
- Produces: local receipt and corroborating browser observations, then sanitized canonical COMPLETE event.

- [ ] Step 1: A PC-authorized agent identifies serving process/package and verifies local port, health, all required research routes.
- [ ] Step 2: Run no-write CLI dry run and inspect result; stop and coordinate if unknown target drift.
- [ ] Step 3: Run --apply; inspect receipt and served-byte identity.
- [ ] Step 4: Reload and visually qualify Main/CC1–CC4 and key Horizon interactions; preserve engine running. Restore if any acceptance issue.
- [ ] Step 5: Publish sanitized COMPLETE with PC-served hashes, revision and scope. Until then, current status is **source ready; PC deployment unobserved**.

## Rulings / limitations

- No automatic GitHub Action/Render deployment lane can establish access to a loopback-only owner PC. Do not fabricate a remote-control path or publish a public tunnel.
- The adapter deliberately only accepts one historical baseline. This may block a legitimately evolved installed package, and is a *safety outcome*, not permission to widen its policy without current PC evidence and review.
- Per-file os.replace is individually atomic, not a guaranteed two-file transaction under sudden process termination or power loss; backups and the explicit rollback path mitigate but do not eliminate this risk.
- The installer has no dashboard credentials and tests only static assets/health. Visual acceptance and live source behavior must be reported separately.

## Evidence
- PR #609 merged: https://github.com/reppiks490/Icarus/pull/609
- Reviewed merge: https://github.com/reppiks490/Icarus/commit/55b73b8a3fa2f4b06f952706de96a736204a6570
- Previous owner-PC adoption boundary: docs/ui/horizon-observatory-20261209/RUNTIME_ADOPTION.md
- New script, tests, runbook and GitHub hosted checks under branch chatgpt/horizon-pc-adoption-20261209.
