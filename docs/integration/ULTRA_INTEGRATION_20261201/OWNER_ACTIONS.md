# Owner actions — nothing here is authorized by this packet

Each item needs the owner (or an explicitly authorized lead). The worker that produced this file did **not** perform any of them. Rationale and evidence are in `INTEGRATION_PLAN.md`.

## A1. Relay the local bus mirror to the canonical bus — required

This workspace has no write credential for `reppiks490/icarus-owner-actions`; an anonymous push is refused, so the records live in `coordination/bus/` as a declared local mirror (`publication_channel: LOCAL_MIRROR_ONLY`). A session that reads only the canonical repository cannot see them.

```bash
# from a checkout that may write to reppiks490/icarus-owner-actions
mkdir -p /tmp/bus-stage/coordination
cp -r coordination/bus/sessions coordination/bus/events coordination/bus/summaries /tmp/bus-stage/coordination/
cd /tmp/bus-stage && python -m coordination_fabric validate && python -m coordination_fabric compile
```

Acceptance: `validate` reports the records with a non-zero event count, and `compile` reports the sessions with `collisions: 0`. **Do not run `validate` at the repository root** — it returns `0 events / 0 sessions / valid: true` and proves nothing (plan §3.1).

Then copy the same three directories into the canonical repository on a branch and open its PR. Do not copy `INDEX.json` blindly; see A3.

## A2. Decide on merging the DATA lane — required

Branch `freebuff/4b0cdcfc958932111f212294` head `41737dbf` ("Harden discovery lineage, readiness and licensing records") carries four commits on top of the reverted `6c377c33`. `main`'s content is byte-identical to its pre-incident state (`f0c7b951…`), so a merge re-applies the repair on purpose.

Acceptance: review `docs/audits/DATA_PROVIDER_READINESS_20261201.md` §1–§7, confirm the eight repairs are additive and external blockers unchanged, then let the GitHub `tests` workflow run on the PR head. This worker reproduced the lane's 213-test claim but did not review the code as a merger.

## A3. Regenerate the mirror index at merge time — required, one command

The current `coordination/bus/INDEX.json` is single-session. Any second lane's records break `tests_engine/test_coordination_bus_records.py::test_index_lists_every_mirrored_record`, which asserts `listed == actual`.

```bash
python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json
```

That writes `icarus-coordination-index-v2` with `sessions[]`. The DATA lane's test must then union `sessions[].session_record`, `sessions[].summary_record` and `events[]`; the replacement block is in plan §6. That test file is the DATA lane's; this worker did not edit it.

## A4. Run the full suite where the browser ids can execute — required for closure

This sandbox executed 4,359 of 4,447 collected test ids (`4,298 passed, 61 skipped, 0 failed, 111 subtests`). The remaining 88 ids are `tests_engine/test_workspace_dashboard_browser.py`, which needs Chromium/Playwright and stalls a capped run. The GitHub `tests` workflow (with `ml`, `bridge`, `databento` extras and browser-capable jobs) is the right place to close that gap.

Acceptance: a run URL whose suite includes that file, not a skipped substitute.

## A5. Keep the external provider blockers external — no action beyond a decision

Unchanged from the DATA receipt and not resolvable by code: nine provider lanes have no credential in the Actions plane, `intrinio` presents a credential and still fails authentication, vendor terms-of-service review is outstanding, and Databento entitlement remains `UNVERIFIED`. No key was sought or read. If the owner wants coverage, the change is a GitHub Actions secret or a licensing decision, not a repository edit.

## A6. Keep execution disabled — standing constraint

`execution_authorized=false`. Live broker arming remains disabled. This packet adds evidence only: no strategy threshold, broker route, sizing rule, Pine behaviour, execution gate or provider credential changed.

## A7. Do not read this packet as a restart or phone-pairing step

`coordination/START_HERE.md` holds the phone-pairing stopping point and the held full restart. This worker started no process, restarted nothing and paired nothing. The PC/phone state is exactly as the owner left it; the runbooks in `docs/PHONE_ACCESS.md` and `docs/recovery/PRIME_AS_IS_RESTART.md` remain the authority.

## A8. Close the campaign only when the receipts exist

Two of four roles (`SCIENCE`, `RELIABILITY`) published nothing reachable from this workspace. The campaign is **incomplete**, not green. Either those lanes publish, or the owner decides explicitly to close without them — silence is not completion, and absence is not evidence.
