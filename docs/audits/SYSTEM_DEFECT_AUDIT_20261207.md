# System defect audit — 2026-12-07

Audited tree: `reppiks490/Icarus` @ `efc30f7e` (`fix(gateway): throttle /v1/session by peer… (#567)`), which is also `origin/main` (`git rev-list --left-right --count HEAD...FETCH_HEAD` → `0 0`).
Host: cloud Linux, Python 3.12.3, full (non-shallow) clone. `execution_authorized=false` throughout. No product code changed; this file is the only write. No merge, push, credential read, provider call, restart or arming.

## What this audit could and could not read

| Item | State |
|---|---|
| `icarus_engine/` | 308 `.py`, 36 `.js`, 108,840 lines (integrity coverage report) |
| Tests | 335 test files (`tests_engine/` 333 py, `tests/` 5 py); verify routes 330, excludes 5 |
| CI | 45 workflow files; cron on 5, `secrets.*` in 2 |
| Coordination bus | **Not present.** `reppiks490/icarus-owner-actions` is not checked out; `coordination/` here is the legacy in-repo directory whose last commit is 2026-12-01. No bus claim below is verified. |
| Handoffs named in the brief | **The five 2026-12-05 handoffs do not exist in this repository.** `git log --all --diff-filter=A -- docs/handoffs docs/agent-handoffs` yields only the three 2026-10/12-04 agent handoffs and `docs/handoffs/MARKET_NOCTURNE_CODEX.md`. Every finding below is therefore re-derived from code, data artifacts and command output, not from those handoffs. |
| GitHub Actions / PR state | **Not observable.** No `gh` binary, no Actions token in this workspace. CI verdicts below are inferred from workflow files plus `git ls-remote origin` (the exact ref set `actions/checkout` fetches), never from a run listing. |

Reproduce block used throughout (exit codes captured with `pipefail`, never through `tail`):

```bash
python -m icarus_engine.verify --coverage-audit                 # exit 0
python -m icarus_engine.verify --verify-docs                    # exit 1, 8 problem lines
python -m icarus_engine.verify --chunk handoffs --receipt-dir /tmp/rcpt   # exit 1, status "failed"
python -m icarus_engine.source_integrity --check                 # exit 0, 0 errors / 98 warnings
python -m icarus_engine.subsystem_realization --check            # exit 0, conformant
python -m icarus_engine.federation_index --check                 # exit 0, 6 surfaces / 388 routes
git ls-remote origin | grep -Ei 'c748357e|6ae69e7e|5eed0659'     # only 5eed0659 resolves
```

## Ranked defects

Severity: **S1** blocks the verification story or main's required check · **S2** silently weakens evidence · **S3** debt/limitation. Class: **P** product code · **E** environment/test · **D** documentation/provenance.

| ID | Sev | Area | What is wrong | Evidence | Blast radius | Class | Actor | Smallest next step |
|---|---|---|---|---|---|---|---|---|
| D-01 | S1 | verify gate | The `handoffs` chunk **fails today**, so a full local verify can never assemble a passing receipt. It demands that every SHA cited in `docs/agent-handoffs/*.md` be a local git object, but the cited heads were destroyed by squash merges. | `python -m icarus_engine.verify --chunk handoffs` → `status: "failed"`, `exit_code: 1`; 6 distinct SHAs unresolvable: `c748357e` (`2026-12-04-restart-safety-hardening.md:115`), `abc05f4f` (:121), `515a3331` (:132), `6ae69e7e` (`2026-12-04-source-integrity-handoff.md:25,26,176`). `git ls-remote origin` matches only `5eed0659` (refs/pull/485/head + `codex/icarus-cloud-readiness-20261026`); `refs/pull/516/head` is now `f8b0e5fb`, `refs/pull/525/head` is `b23b8e71`. Both PRs landed squashed (`25f15443 … (#516)`) so the pre-squash heads exist in no ref. | `verify.yml` propagates any non-`passed` chunk to `verify-receipt`, the required check. `actions/checkout` fetches heads+tags only, so CI cannot resolve those SHAs either; main tip is red for a documentation reason. Also blocks every agent's local full run. | D + P | **Agent** (add `<!-- verify-docs: historical -->` to the two files, or cite surviving merge SHAs) / **Owner** (policy choice) | Mark both handoffs historical and re-run the chunk; then decide whether the gate should accept a squash-parent prefix instead of an exact object. |
| D-02 | S1 | verify gate | `verify_evidence.py` (#566) is **unused by the runner**. A chunk whose tests all skip, or whose claimed file collects nothing, still books `passed` from pytest's exit code. | `grep -rn verify_evidence` → only `tests_engine/test_verify_evidence.py`; module docstring says *"Nothing imports it yet"*; commit `c617531f feat(verify): receipt-evidence module, unused by the runner yet (#566)`. `verify.py:740-760` decides status from command exit codes only. | Whole verification story: "quietly verified nothing" is exactly the failure mode the gate exists to prevent, and 98 integrity warnings + several skip-bearing suites make it reachable. | P | **Agent** | Wire `executed_from_junit`/`execution_problem` into `run_chunk` for `kind="pytest"`, add `--junitxml` to the chunk command, and let its test file keep its own contract. |
| D-03 | S1 | verify gate | Handoff verification scope is one directory. `docs/handoffs/` and `docs/audits/` are never checked, so a claim in either is outside every gate. | `icarus_engine/verify.py:1340` `paths = args.docs_path or ["docs/agent-handoffs"]`; the chunk also pins `paths` through `verify-docs` only. `docs/handoffs/MARKET_NOCTURNE_CODEX.md` is therefore unverified by construction. | Every handoff outside one folder — including this audit and the reconstruction handoff — can cite a dead SHA unnoticed. | P | **Agent** | Extend the default list to `["docs/agent-handoffs", "docs/handoffs", "docs/audits"]` and let D-01's fix land first so the chunk stays green. |
| D-09 | S1 | Data readiness | **No provider has ever collected a row.** All 11 lanes are credential-blocked in the persisted cycles. | Latest cycles (`2026-12-05T07:38`, `2026-12-04T23:53`): 10 lanes `BLOCKED_MISSING_CREDENTIAL` with `credential_present: false, requests: 0, collected_rows: 0`; scan of all 2,468 committed receipts returns **zero** providers with `collected_rows > 0` (`automation_intelligence/provider_collection_v1/cycles/*/receipt.json`). | Every downstream claim about "shared GitHub-native evidence" (AGENTS.md, `docs/AI_DATA_ACCESS.md`) currently rests on an empty collection plane; the catalog itself is `INCOMPLETE_UNTIL_EVERY_OPERATION_ASSET_PAGE_TIME_RANGE_AND_TRANSPORT_IS_VERIFIED`. | E (secrets) | **Owner** | Add the 10 provider keys as GitHub Actions Secrets for `provider-exhaustive-collection.yml`; nothing else in the chain can be measured until one lane returns `collected_rows > 0`. |
| D-10 | S2 | Data readiness | `intrinio` is the one lane with a credential present and it is **rejected by the provider**. | `receipt.json` `2026-12-05T07:38:19`: `intrinio … "status": "BLOCKED_AUTHENTICATION", "credential_present": true, "requests": 1, "collected_rows": 0`. | Intrinio is declared this repo's preferred owner for its lane; a bad key silently disables the only lane that could prove the plane works. | E (secrets) | **Owner** | Rotate the Intrinio key in Actions Secrets and re-dispatch the lane; if it still 401s, the entitlement, not the key, is the blocker. |
| D-11 | S2 | Data readiness | The provider catalog is 0% qualified while presenting as "230 operations". | `latest/fmp.json`: `operations: 230, pending_pages: 121, assets: 0, asset_datasets_collected: 0, collected_operations: 0, qualification: "INCOMPLETE_UNTIL_EVERY_OPERATION_ASSET_PAGE_TIME_RANGE_AND_TRANSPORT_IS_VERIFIED"`. | Any capability claim derived from `endpoint_count` overstates readiness by 230 operations / 121 pages. | D | **Agent** | Report the qualification string, not `operations`, wherever the catalog is surfaced; do not re-run the lane before D-09. |
| D-13 | S2 | Federation / claims | The accepted peer packet has **five lanes, four durability-only and zero substantive**; the truth contract itself says durability is not research evidence. | `automation_intelligence/federation/icarus_engine_acceptance.json:19` `"peer_substantive_lane_count": 0`, `peer_durability_only_lane_count: 4`, `peer_lane_count: 5`, plus `truth_contract.durability_only_is_not_substantive_research_evidence: true`. | Cross-repo "federation is connected" summaries read as evidence flow while carrying no research content; promotion paths that consume the packet inherit nothing. | D | **Owner** (producer repo) / **Agent** (label) | Label the acceptance snapshot `DURABILITY_ONLY` wherever it is displayed, and treat substantive-lane count as the only readiness number. |
| D-14 | S2 | Claim / reliability | Claim confidence is **never calibrated**, and the reliability ledger has no persisted observations, so a fresh host reports `observation_count: 0`. | `intelligence_fabric.py:653` "source confidence is preserved, not calibrated by the fabric"; `server.py:3009` is the only writer of `SourceReliabilityStore.record_observation` (runtime only); `brain.py:823` falls back to `{"observation_count": 0, …}` when no snapshot exists. No committed JSON in `automation_intelligence/` or `docs/` carries `source_reliability` observations. | Any UI or report reading reliability on a cold start shows a zeroed-but-valid-looking structure; calibration claims cannot be audited from the repo. | P | **Agent** | Make the zero state render as `NOT_OBSERVED` rather than zeros, and record one observation sample as a fixture. |
| D-15 | S2 | Science worker | The "science" worker is a **structural validator only** and no code path ever evaluates scientific performance. | `ascendancy/contract_worker.py:45-47` `scientific_performance_evaluated: False`, `observation_availability_verified: False`, `source_authorship_attested: False`; `native_validation.py:157-160` degrades worker errors to `INCONCLUSIVE` with the same flag; `grep 'scientific_performance_evaluated": True'` returns no hits. `umbra_lab/science.py` is explicitly "small independent statistical reference oracles, not a full validation suite". | Promotion/qualification language can cite a worker whose only output is identity/source-shape checks; scientific evidence has no producer. | P (by design) | **Owner** (scope decision) | Decide whether a scientific-performance stage is in scope; until then label every receipt `STRUCTURAL_ONLY` so downstream cannot read it as science. |
| D-04 | S2 | Environment/test | The CI `engine` job runs the **entire** suite in one step with **no timeout**, duplicating the chunked verify matrix. | `.github/workflows/test.yml:23` `python -m pytest tests_engine tests/test_provider_corpus_intake.py -q`; no `timeout-minutes` on that job (`grep timeout-minutes` → only lines 37 and 165, other jobs). | One hung network/process test burns up to GitHub's 6 h default and blocks the `tests` workflow that a PR needs; two suites race on the same failure. | E | **Agent** | Add `timeout-minutes: 45` to the job (matching the observed suite cost) or delete the job and let `verify` own it. |
| D-05 | S3 | verify routing | The catch-all chunk is **over budget and the audit exits 0 by design**. | `--coverage-audit` prints `chunk 'core' holds 75 files, above its 71-file budget…` and returns 0; `verify.py:70-71` `CATCH_ALL_BUDGET = 71`, `CATCH_ALL = "core"`; `catch_all_note` is documented as "not a gate". | Pattern routing erodes quietly: 4 tests already need no named owner, and every new unrouted test lands in a 75-file bucket with a 40-minute budget. | E | **Agent** | Route the newest tests to named chunks (or raise the budget in a reviewed commit); decide separately whether budget breach should fail. |
| D-06 | S2 | Test ownership | Two test modules have **no CI owner** and are declared run-by-hand. | `EXCLUDED_TEST_FILES`: `tests/test_provider_archive.py` → "no CI owner; run by hand"; `tests/test_shadow_broker.py` → same. Printed by `--coverage-audit`. | Broker/shadow and provider-archive behaviour can regress with a green main. | E | **Agent** | Add a chunk pattern or a small workflow that runs both; otherwise delete the files rather than keep unrun tests. |
| D-07 | S2 | Edge pin | The fastapi/OTel pin is **correct but untested**, so it is protected only by a comment. | `requirements.txt`: `fastapi==0.165.0`, `opentelemetry-api>=1.44,<1.46` with the comment "fastapi's telemetry calls opentelemetry's get_logger() positionally". Verified: `fastapi/telemetry/_asgi.py:332` calls `get_logger("fastapi", __version__, config["logger_provider"], schema_url=…)`; on `opentelemetry-api==1.46.0` `get_logger("fastapi","0.165.0",None,…)` → `TypeError: get_logger() takes 1 positional argument but 3 … were given`. `tests_engine/test_vercel_edge.py` passes with 1.46.1 but never enables telemetry, so it does not exercise the pinned path. | A dependency bump (fastapi 0.165.2 exists) or an env var enabling FastAPI telemetry breaks the edge at request time only; CI stays green. | P | **Agent** | One test that imports the pinned pair and calls `get_logger` with three positionals, asserting the TypeError contract (or an import-time version assertion). |
| D-08 | S2 | Edge deploy | Vercel is configured to **never build**, so any green Vercel status is not a build of this code. | `vercel.json:56-58`: `"deploymentEnabled": false`, `"ignoreCommand": "exit 0"`. `ignoreCommand` exit 0 means "skip this build"; combined with disabled deployments nothing is produced. | The whole `app.py` edge surface is unexercised on the platform that is supposed to run it; "Vercel succeeded" in any report is meaningless. | E | **Owner** (deployment decision) | Decide whether the edge is deployed at all; if yes, remove `ignoreCommand` and re-enable in a controlled change. |
| D-12 | S3 | Repo hygiene | 2,468 per-cycle provider receipt directories (20 MB, 2,481 files) are committed under `automation_intelligence/`. | `ls -d …/cycles/*/` count → 2468; `du -sh` → 20M; repo 53 MB total. | Every collection run adds diff noise and clone weight; the signal (latest state) is drowned by history nobody reads. | E | **Agent** | Move cycles to an artifact/archive branch or prune to `latest/` + N retained cycles, with the retention rule documented. |
| D-16 | S3 | Provenance | Both 2026-12-04 handoffs assert a verified head that **cannot be reproduced**, and one asserts "this PR is not merged" for code that is on main. | `2026-12-04-restart-safety-hardening.md:115` "All 12 GitHub Actions checks passed on the code head `c748357e`" — no ref contains it; `:110`/`:208` "#516 … is not merged" vs main `25f15443 … (#516)`; `2026-12-04-source-integrity-handoff.md:25` "run on head `6ae69e7e`" — no ref contains it. | Reviewers cannot reproduce either verification; the audit trail becomes narrative. | D | **Agent** | Replace unrewritable heads with the merge commits (`25f15443`) or mark the files historical; add the merge SHA to the handoff template. |
| D-17 | S3 | Provenance | `docs/handoffs/MARKET_NOCTURNE_CODEX.md` is a **reconstruction**: no commit, PR, publication or test receipt was ever confirmed. | File states "No remote feature commit, PR, successful site publication, completed MP4 or passing integration test receipt was confirmed… This document is a reconstruction handoff." No `market-nocturne.js`/`.css` exists in `icarus_engine/`. | Anyone reading `docs/handoffs/` can mistake a lost-work narrative for a checkpoint, and D-03 means no gate sees it. | D | **Agent** | Mark it `<!-- verify-docs: historical -->` + "NOT IMPLEMENTED — search for surviving work first", or delete it once the site/preview is confirmed. |
| D-18 | S3 | Legacy ledgers | Pre-existing control-plane ledgers carry **open defects against other repositories** and a stale pinned baseline, so they cannot be cleared from here. | `docs/icarus-control-plane/HANDOFF_STATE.json`: baseline `007e7018…`, `prepared_at_ct 2026-09-24`; `EVIDENCE_FINDINGS_LEDGER.md` F-006 (AION `source_gap_history`), F-007 (DAEDALUS lineage), F-008 (canonical ARGUS/ATHENA/NEXUS/ORACLE repos not found) — all `OPEN DEFECT`, none in this tree. | Readers treat the ledger as this repo's backlog and re-open work that lives elsewhere. | D | **Owner** (routing) | Add a header line per entry naming the owning repository, or retire the file in favour of the out-of-repo ledgers. |
| D-19 | S3 | Subsystem contract | Conformance is green while 6 subsystems are registry-only and 1 has no test. | `subsystem_realization --check` → `referenced: 47, referenced_without_test: 1, registry_only: 6, unexplained: 0, conformant: true`. | "Conformant" can be read as "realised" for 7 of 53 subsystems. | P | **Agent** | Name the 6 + 1 in the report output so the gap is visible next to `conformant: true`. |

## Handoff conflicts (which side the code supports)

| # | Claim A | Claim B | Code/data supports |
|---|---|---|---|
| C-1 | Restart handoff: "#516 … is not merged", CI green on `c748357e` | main log shows `25f15443 Harden restart capture provenance and port proof (#516)` | **B.** #516 is merged (squash). A's head no longer exists; its verification is unreproducible. |
| C-2 | Source-integrity handoff: branch sits on `origin/main 18ba53a4`, verified on `6ae69e7e` | main tip is `efc30f7e` and `refs/pull/525/head` is `b23b8e71` | **B.** #525 also landed via a head that is gone; the rebase story in the handoff is moot. |
| C-3 | Source-integrity handoff: "do not commit the uncommitted work from other sessions — `restart_defaults.py`, `workspace_tools.py`, `subsystem_realization.py`, `docs/ascendancy/`" | All four paths are tracked on main (`#516`, `#523`) | **B.** The warning is stale; those tranches landed. |
| C-4 | Restart handoff: Vercel "reported success on head 515a3331" | `vercel.json` `deploymentEnabled:false` + `ignoreCommand:"exit 0"` | **Neither surface is a build.** The config proves every Vercel status is a skip, so 515a3331's "success" was never a preview. |
| C-5 | 2026-10-16 matrix: "A200 … 0 source-connected, entitlement-verified … entries" | Current A200 code/tests exist (`test_a200_*`), provider lane still returns 0 rows | **A remains true.** Nothing collected since; the matrix's 0-qualified verdict still holds (D-09). |
| C-6 | Brief describes five 2026-12-05 handoffs (verify/bus, FastAPI/OTel, data readiness, claim/reliability, science) | Repository tree and full added-file history contain none of them | **Neither: the artifacts are absent.** Their subject areas were audited directly; their specific claims cannot be attributed or checked. |

## (a) Only the owner can clear

1. **Provider secrets** for the 10 `BLOCKED_MISSING_CREDENTIAL` lanes, and a valid Intrinio key (D-09, D-10). Nothing about data readiness is measurable before one lane returns rows.
2. **Vercel intent** (D-08): deploy the edge or retire it; as configured no build ever happens.
3. **Scope of the "science" stage** (D-15): build a scientific-performance evaluator or relabel every receipt `STRUCTURAL_ONLY`.
4. **Substantive-content requirement for the federation peer** (D-13): the producer repo must publish a substantive lane; this repo can only label the gap.
5. **Merge/close decisions** for the open PRs cited by the handoffs (#485 draft, #516, #525) — none was touched here, and live arming stays off.

## (b) An agent can do immediately (no authorization needed)

| Order | Fix | Why first |
|---|---|---|
| 1 | D-01 (mark the two 2026-12-04 handoffs historical / cite merge SHAs) | It is the only thing making `verify` red on main; every other verification statement is downstream of a green receipt. |
| 2 | D-02 (wire `verify_evidence` into `run_chunk`) | Converts "exited 0" into "actually executed", closing the largest silent-failure hole in the gate. |
| 3 | D-03 (extend verify-docs paths) | One-line change once D-01 is green; prevents the next dead-SHA handoff. |
| 4 | D-04 (`timeout-minutes` on the `engine` job) | Stops a hung suite from occupying a runner for six hours. |
| 5 | D-07 (pin assertion test) | Protects a compatibility fact that is currently only a comment. |
| 6 | D-12 (retention for `cycles/`) | 20 MB and 2,468 dirs of noise, removable without touching product behaviour. |
| 7 | D-14, D-19, D-11, D-17, D-18 (labels, not logic) | Each makes a silent zero/absent state explicit; no behaviour change. |
| 8 | D-05, D-06 (routing + unowned tests) | Test coverage hygiene; safe to defer behind the gate fixes. |

## (c) Cannot be established on this host at all

| Item | Why |
|---|---|
| The five 2026-12-05 handoffs | Not in the tree, not in any ref; they are the property of other chat sessions and are not readable from this workspace. |
| GitHub Actions run history, PR drafts/heads, branch protection | No `gh`, no Actions token; `cloud_git` exposes fetch/pull/push only. All CI statements above are inferred from workflow files and the origin ref set. |
| Coordination bus state (`icarus-owner-actions`) | Repository not checked out; the in-repo `coordination/` folder is legacy (last commit 2026-12-01) and is not the bus. |
| Live engine / Plant runtime | Ports 8791/8792, `/healthz` warm state, dashboard rendering and provider entitlement require the owner's Windows machine. |
| Vercel build reality | Config proves builds are skipped; nothing can prove what a real build would produce. |
| Windows-only contracts | The Python 3.10 restart rehearsal, the unprivileged-symlink skip and the `pwsh`-dependent plant test need Windows; two `-S` rehearsal tests also need system tzdata. |
| Provider authentication/entitlement | Credentials are Actions secrets; their presence is not observable here, and D-09/D-10 already show why presence ≠ collection. |

## Top three to fix first

1. **D-01 — the handoff SHA gate.** It is the only defect actively turning main's required verification red, and it makes every other "verified" statement unbacked. Fix cost: two comment markers plus a re-run. Without it, no one can hand the owner a green receipt.
2. **D-02 — `verify_evidence` is dead code.** The gate's entire value is refusing to book a chunk that ran nothing; today a suite of skips passes. It is a contained change in one function with an existing, tested module waiting for it.
3. **D-09 — zero provider rows, ever.** Every data, reliability and federation claim in the system is downstream of an empty collection plane. It is owner-gated, so raising it now is what unblocks the largest share of the remaining list; agents cannot fix it by writing code.

## Handoff claims that could not be verified

- **FastAPI/OTel pin (area):** the pin itself is verified correct (D-07), but no handoff text existed to check; the claim "1.46.0 rejects positional `get_logger`" is confirmed by direct reproduction.
- **Verify-gate and bus repair (area):** the gate defects are reproduced (D-01…D-05); **nothing about the bus could be checked** — the repository is absent.
- **Data readiness (area):** reproduced from receipts (D-09…D-11); any handoff claim about "fresh" data is unsupported because every lane is blocked and no rows exist.
- **Claim/reliability (area):** the uncalibrated-claim and empty-ledger facts are verified (D-14); no handoff text was available to attribute further claims.
- **Science worker (area):** structural-only behaviour is verified (D-15); whether a scientific evaluator was intended is a scope question only the owner can answer.
- **Specific unverifiable sentences:** "All 12 GitHub Actions checks passed on `c748357e`", "Vercel reported success on `515a3331`", "42 passed, 1 skipped" on this host, "#485 remains an open draft at `5eed0659`" (the ref exists, the draft state does not), and every bus event ID in the source-integrity coordination trail.
- **One claim actively contradicted:** "the remaining 2 `async-without-await` warnings" etc. are consistent, but "verification is recorded once, on head `6ae69e7e`" is not reproducible (D-16).

## What I need from the owner

1. **Authorization for the eight agent-side fixes** in (b) — D-01 through D-07 and D-12 touch CI, the verify runner and repo hygiene, never product behaviour or execution authority.
2. **Provider secrets** (10 lanes + Intrinio rotation) so D-09/D-10 can be closed by measurement rather than by receipt inspection.
3. **A decision on the edge surface** (D-08): deploy it for real, or record it as retired so no future report cites a Vercel status as evidence.
4. **A decision on scientific scope** (D-15) and on the substantive-lane requirement for the federation peer (D-13).
5. **The five 2026-12-05 handoffs**, committed or pasted, if their individual claims are to be audited; they are the one input this audit could not obtain.

## Counts

| Bucket | Defects |
|---|---|
| Owner-only | 5 (D-08, D-09, D-10, D-13, D-15) |
| Agent-immediate | 8 (D-01, D-02, D-03, D-04, D-05, D-06, D-07, D-12) |
| Agent labelling/provenance (also immediate, lower risk) | 6 (D-11, D-14, D-16, D-17, D-18, D-19) |
| Not establishable on this host | 7 categories (see (c)) |
| **Total defects recorded** | **19** |
