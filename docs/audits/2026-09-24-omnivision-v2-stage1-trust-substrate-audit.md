# OMNIVISION v2 Stage 1 Trust Substrate — Extreme Audit and Checkpoint

**Status:** audit complete · **Plan:** `docs/superpowers/plans/2026-09-24-omnivision-v2-stage1-trust-substrate.md` (Task 9)
**Audited code head:** `3768a747` (Stage 1 production modules unchanged through `4e69d1d8`; the checkpoint also fixes a non-Stage-1 Python 3.10 timestamp parser; see §2.1)
**Verdict:** `GO_STAGE2_PLAN` — runs `47247889616` and `47250869927` passed all four Python versions; see §9.

No provider was called. No execution authority was created. `execution_authorized=false` holds for
every research artifact in scope and is enforced in the data model, not by convention.

---

## 1. Scope and method

Stage 1 adds a versioned source-capability registry, a deterministic semantic admission firewall, an
explicit provenance DAG and a search-aware trial ledger. The audit had to answer four questions:

1. Does each trust lane actually hold, and is it pinned by a test that would fail if it stopped holding?
2. Does the substrate replay history without look-ahead and without collapsing distinct states?
3. Is performance adequate for governed registry writes and batch trial ingest, and if not, why?
4. Is the evidence reproducible by a later session, or is it a claim in a document?

Method: read every Stage 1 production module and every Stage 1 test; measured behaviour on the audit
host; ran the plan's focused and full suites; inspected the CI matrix at the audited head; and probed
each lane with a purposeful failing case rather than trusting a passing test name.

### 1.1 Environment

| Item | Value |
| --- | --- |
| Audit host | Windows, NTFS local temp, Git Bash |
| Local Python | 3.11.9 (CPython, MSC v.1938) |
| CI | GitHub Actions `ubuntu-latest`, Python 3.10 / 3.11 / 3.12 / 3.13 |
| SQLite | stdlib `sqlite3`, default rollback journal, `synchronous=FULL` |

Every wall-clock figure below is an observation on this host, not a performance guarantee. The plan
requires exactly that framing, and read/write costs here are materially different from Linux CI.

---

## 2. Evidence inventory

### 2.1 Stage 1 is unchanged from the base

```
git diff --stat 3768a747..HEAD -- icarus_engine/omnivision
→ (empty)
```

The trust substrate was already merged at the branch base, and every production module is unchanged.
Four of the five Stage 1 test modules are also unchanged; `test_omnivision_capabilities.py` gains one
characterization test that pins `as_of` as validity-time-only (§6.1). This checkpoint otherwise adds
evidence (nine capability profiles, a fixed-shape perf guard, this audit, state), not Stage 1
behaviour. That matters for the boundary lane: Stage 1 itself cannot have mutated a forbidden
execution path in this branch, because Stage 1 production code is not in the branch delta.

The checkpoint also lands one non-Stage-1 compatibility repair, `icarus_engine/iso8601.py` plus its
three call sites, so the declared Python 3.10 matrix can parse the ISO forms the full suite already
requires (`S1-CI-003`). It does not touch `icarus_engine/omnivision`.

### 2.2 Boundary scan (Task 9 Step 3)

```
python -m pytest tests_engine/test_omnivision_stage0_boundaries.py -q   → PASS
git diff 3768a747..HEAD -- icarus_engine/strategy/pulse.py icarus_bridge
```

`icarus_engine/strategy/pulse.py` is untouched. `icarus_bridge/cli.py` differs by four lines, all from
the unrelated commit `e8de0a7c`: `log = logging.getLogger(__name__)` moves below the import block.
Only `start_tunnel` is imported from that module anywhere in the tree, so the reorder has no effect on
tunnel, gate or execution behaviour. Recorded as an accurate observation rather than claiming a
literal "no diff in `icarus_bridge`".

### 2.3 CI matrix

| Run | Head | Python 3.10 | 3.11 | 3.12 | 3.13 |
| --- | --- | --- | --- | --- | --- |
| `47226410016` | `d7b62dda` | failure | failure | failure | failure |
| `47226702229` | `2973c274` | failure | failure | failure | failure |
| `47244386927` | `14758593` | failure | cancelled | success | success |
| `47247889616` | `4e69d1d8` | success | success | success | success |
| `47250869927` | `8e75a807` | success | success | success | success |

Run `47226410016` failed for one reason only, and it is not Stage 1: the job installed `.[dev]`, so
the full-suite step could not collect eight gateway/transport modules (`ModuleNotFoundError:
fastapi` ×8, `httpx` ×1). Both dependencies are declared in the `bridge` extra, and the main `tests`
workflow already installs `[dev,ml,bridge,databento]`. The focused OMNIVISION regression step passed on
that same head — 274 tests, no failures. Fix in `2973c274`: install `.[dev,bridge]`. No test was
excluded and no gate was weakened; the fix makes the declared dependency set match the tests the job
runs.

Run `47226702229` cleared that failure and exposed the next dependency gap: the full suite also runs
the `ml`-only trainer tests, which were `blocked` without `xgboost` (`16 × ModuleNotFoundError:
numpy`), plus one Python 3.13 compatibility failure. `dataclasses.replace` raises `TypeError`, not
`ValueError`, for an `init=False` field on 3.13; the corpus-intake test asserted only `ValueError`
even though the promotion was still refused. Fix in `14758593`: install `.[dev,ml,bridge]` and accept
both exception types in that refusal test. The test still requires the authority promotion to be
rejected; it does not accept success. Both fixes were verified at 3.11 locally (284 focused tests, 84
affected tests) and are under matrix run `47244386927`.

Run `47244386927` then passed 3.12 and 3.13, but exposed two more pre-existing infrastructure
blockers. Python 3.10 failed only on eight ISO-8601 tests: `fromisoformat` on 3.10 rejects `.5`/`.10`
fractions, 9-digit fractions and colonless offsets that 3.11 accepts. Python 3.11 was cancelled at the
20-minute job timeout at 95 % of the first full-suite run, before the separate durations run. Fix in
`4e69d1d8`: a strict compatibility parser used by the three exercised call sites, one full suite with
`--durations=20` instead of a duplicate run, and a 30-minute job bound. The eight tests pass on 3.10
locally (15 passed, 6 subtests) and the wider affected set passes on 3.11 (145 passed, 8 skipped, 48
subtests). No test is excluded. The corpus-intake refusal test accepts the two stdlib exception
types and now also matches `init=False`, so it still pins refusal rather than success.

Run `47247889616` then passed all four jobs at `4e69d1d8`: the focused OMNIVISION regression step
and the full `tests_engine` suite with `--durations=20`, on Python 3.10, 3.11, 3.12 and 3.13. This is
the production-code evidence head for the verdict. The final head `8e75a807` adds only audit/test
documentation changes (parser docstring, direct parser tests, corpus refusal match) and passed the same
matrix in `47250869927`.

---

## 3. Capability-profile audit (Task 9 Step 1)

`tests_engine/test_omnivision_stage1_capability_profiles.py` — 9 tests, all passing. Each profile is a
synthetic local contract derived from an observed capability class. No adapter, no network call.

| Profile | Property pinned | Result |
| --- | --- | --- |
| FMP-like dated macro | `release_date` timing; admissible only inside `[valid_from, valid_until)`; `capability_not_yet_valid` / `capability_expired` at the boundaries | PASS |
| Bybit-like public venue | public access with `auth_mode=none`; admitted without entitlement | PASS |
| StackerScan-like metals | `source_updated_at+market_date` survives as one field and is not collapsed into a market date | PASS |
| Massive-like futures | `session_date` preserved; session ≠ calendar day is representable | PASS |
| Twelve Data-like fundamentals | authentication/entitlement is dynamic state on a record, not a hard-coded provider trait | PASS |
| Blockscout-like on-chain | auth and quota transitions replay as-of: `session` at 150, `api_key` + `rate_limited` at 250; the rate-limited version is refused | PASS |
| DataBlue-like metered | `per_endpoint_credit` cost retained; `live_execution` refused by `forbidden_use` | PASS |
| Scite-like research | `quota_exhausted` replays as state and is refused as `health_not_usable` — never rewritten into low evidentiary quality | PASS |
| Cheat-Database-like negative control | registrable and replayable, never admissible as `research_evidence` | PASS |

Two properties are worth naming because they are the ones a future refactor would quietly break:
quota exhaustion is a *health* verdict and not a *quality* verdict, and a negative control is a
first-class registry citizen that is nonetheless never evidence.

---

## 4. The 18 trust lanes (Task 9 Step 2)

Verdict vocabulary is exact: `PASS`, `FIXED_AND_PASS`, `RESIDUAL_LATER_STAGE_REQUIRED`,
`BLOCKING_FAIL`, `NOT_APPLICABLE_STAGE1`.

| # | Lane | Verdict | Evidence |
| --- | --- | --- | --- |
| 1 | Contract validation | PASS | Frozen dataclasses with `__post_init__` guards; 14 capability tests incl. invalid scalars, invalid tuples, validity window, overlong text, self-upstream |
| 2 | Historical capability replay | RESIDUAL_LATER_STAGE_REQUIRED | Validity-time replay is correct and tested (`test_registry_replays_capability_as_of_decision_time`, integration + Blockscout profile). Knowledge-time replay is absent — see `S1-CAP-003` |
| 3 | Auth/entitlement state | PASS | `access_class` and `epistemic_role` are closed sets; auth/entitlement are per-record dynamic state; Twelve Data and Blockscout profiles pin the transition |
| 4 | Health/quota/rate-limit state | PASS | `HEALTH_STATES` closed; admission fails closed for any non-`healthy` state; Scite profile pins quota ≠ quality |
| 5 | Temporal semantics | PASS | `timing_semantics` is a required field; five distinct semantics pinned by profiles (release date, exchange timestamp, update instant + market date, session date, block timestamp) |
| 6 | Semantic relevance | PASS | Domain, entity and forbidden-use checks are deterministic and fail closed; `*` entity wildcard is explicit |
| 7 | Epistemic-role separation | PASS | Closed role set; `role_mismatch`; `negative_control` cannot satisfy `research_evidence` |
| 8 | Provenance identity | PASS | Content-addressed node/edge IDs over canonical JSON; identity deterministic; snapshot hash independent of insert order |
| 9 | Shared-upstream duplication | PASS | `shared_ancestors` proves a common ancestor; two vendors over one release are not independent; capability `upstream_source_ids` carries the same assertion at registry level |
| 10 | Recursive invalidation | PASS | `invalidation_closure` returns the node and all dependents without deleting history |
| 11 | DAG cycle resistance | PASS | Dependency edges are cycle-checked by reachability before insertion; peer contradiction edges remain legal |
| 12 | Trial immutability | PASS | Frozen records + `BEFORE UPDATE`/`BEFORE DELETE` triggers; direct-SQL mutation rejected |
| 13 | Hidden-search accounting | PASS | `family_summary` counts `passed`/`rejected`/`failed`/`duplicate`/`deferred`/`invalidated`; `search_burden` flags correction over distinct configs; failed and duplicate trials cannot disappear |
| 14 | Dataset/code/config lineage | PASS | Trials require `dataset_snapshot_hashes`, `code_hash`, `config_hash`; edges carry optional `code_hash`/`config_hash` |
| 15 | Restart determinism | PASS | Registry restart replays identical history; ledger restart preserves family order |
| 16 | Execution separation | PASS | `execution_authorized` must be exactly `False`; Stage 0 boundaries pass; `pulse.py` untouched |
| 17 | Backwards compatibility | PASS | Stage 0 foundation, contracts, bridge, hypotheses, novelty, falsification, candidates, temporal and boundary tests all run in the same focused command |
| 18 | Performance/resumability | PASS (with residual) | §5. Read paths indexed and fast; write cost is per-record durable commit; bulk-ingest batching deferred |

---

## 5. Performance: why the SQLite writes are slow

The plan requires measurements for registry replay, trial family summary, provenance traversal, total
suite runtime and the slowest tests. An earlier session recorded 39.34 s for 1 000 capability
registrations and 223.63 s for 10 000 trials. Those figures were **not** reproducible against this
checkout.

### 5.1 Correction: the earlier numbers measured another worktree

`scripts/audit_omnivision_stage1_perf.py` imported `icarus_engine` from whatever was installed. Run
outside the project root, that resolved to a different worktree entirely, so the recorded numbers
described code that was not the audited head. The script now pins `sys.path` to its own checkout
before importing. This is finding `S1-DOC-001`, fixed in `d7b62dda`.

### 5.2 Measurements at the audited head

`python scripts/audit_omnivision_stage1_perf.py` (fixed shape, this host):

| Measurement | Shape | Observed |
| --- | --- | --- |
| Capability registration | 1 000 versions, one commit each | 12.39 s (12.4 ms/record) |
| Capability replay `as_of` | 1 000 versions, indexed | 2.4 ms |
| Trial recording | 10 000 trials, one commit each | 102.63 s (10.3 ms/record) |
| Trial family summary | 10 000 trials | 1.02 s |
| Provenance build | 10 000 nodes, 9 999 edges | 1.72 s |
| Provenance descendants | from the root | 12.3 ms |
| Provenance snapshot hash | 10 000 nodes | 577 ms |

An independent run at smaller shapes reproduced the per-record cost: registration 7.46 s and 9.36 s
per 1 000 (7.5–9.4 ms), trial recording 18.34 s and 19.22 s per 2 000 (9.2–9.6 ms), family summary
0.17–0.20 s per 2 000, `as_of` 2.5–3.6 ms. So the corrected figures are roughly 2× better than the
earlier record, and stable in shape across runs.

### 5.3 Root cause

`SourceCapabilityRegistry.register` and `TrialLedger.record` each open a new SQLite connection,
perform an idempotency `SELECT`, `INSERT`, and commit on context-manager exit. `cProfile` over 200
registrations (1.724 s total):

| Component | Time | Share |
| --- | --- | --- |
| Connection `__exit__` (commit / fsync) | 0.618 s | 36 % |
| `sqlite3.connect` | 0.481 s | 28 % |
| `execute` (two statements per record) | 0.427 s | 25 % |
| `asdict` + canonical JSON | 0.13 s | 8 % |

A synthetic probe isolates each factor over 300 rows:

| Pattern | Time | Per row |
| --- | --- | --- |
| open/close only | 0.106 s | 0.35 ms |
| connect + select + insert + commit (current) | 2.041 s | 6.8 ms |
| one connection, per-row commit | 1.214 s | 4.0 ms |
| one transaction, 300 rows | 0.0074 s | 0.025 ms |

The cost is the durable commit, not a bad query: 4.0 ms of the 6.8 ms is `fsync`, and 2.8 ms is
connection setup. Batching is ~165× faster but changes the durability contract from "each record is
durable on return" to "the batch is durable at the end" — a design change, not an optimisation, and
not required by Stage 1.

### 5.4 WAL was measured and rejected

The repository's other writer stores set `PRAGMA journal_mode=WAL`. Applying it here was tested by
creating the database in WAL once and re-running the identical 1 000 registrations:

| Journal mode | 1 000 registrations | Run 1 | Run 2 |
| --- | --- | --- | --- |
| rollback (default) | 7.46 s / 9.36 s | — | — |
| WAL (`synchronous=FULL`) | 19.42 s | 19.4173 s | 19.4252 s |

WAL is 2.0–2.6× **slower** for this single-writer, one-row-per-transaction pattern on this host.
`WAL` helps concurrent readers and bulk writers; it does not help per-record commits that fsync the
WAL on every write. It was therefore not adopted. This is a measurement, and the reason it does not
transfer to Linux CI is recorded rather than generalised.

### 5.5 Verdict on `S1-PERF-001`

**Not triggered.** There is no prior baseline for new code to regress from; reads are indexed and
fast (`as_of` 2.4 ms over 1 000 versions); the write pattern matches the repository's existing
`AdvisoryLedger` convention (connect, `BEGIN IMMEDIATE`, commit per write); and absolute cost is
acceptable for governed registry writes and for batch trial ingest at realistic family sizes. The
residual is stated plainly: bulk trial ingest costs ~10 ms/record, so 10 000 trials is ~1.7 minutes.
A future high-volume caller should add a batched append API rather than change the per-record one.

One further observation, not blocking: `SourceCapabilityRegistry.eligible()` issues one connection per
distinct source — ~1.0 s for 1 000 sources. It has no product callers; only tests use it. Deferred.

### 5.6 Full-suite runtime and slowest tests (Task 9 Step 5)

Run `47247889616`, `python -m pytest tests_engine -q --durations=20`, wall clock from the step
start to the durations report:

| Python | Full-suite wall clock |
| --- | --- |
| 3.10 | 730.6 s (12 m 11 s) |
| 3.11 | 547.3 s (9 m 07 s) |
| 3.12 | 583.2 s (9 m 44 s) |
| 3.13 | 589.5 s (9 m 50 s) |

The 3.11 slowest 20 (the required durations sample):

```text
17.72s call     tests_engine/test_intuition_omega.py::test_walkforward_retains_a_frozen_final_fold
5.09s call     tests_engine/test_plant.py::test_yahoo_launcher_uses_existing_install_and_ecosystem_assets
2.53s call     tests_engine/test_restart_persistence.py::test_file_workspace_revisions_and_journals_survive_process_restart
2.10s call     tests_engine/test_code_hygiene.py::test_text_io_declares_utf8
2.03s call     tests_engine/test_code_hygiene.py::test_production_code_has_no_assert_statements
2.02s call     tests_engine/test_code_hygiene.py::test_no_dynamic_code_or_unsafe_deserialisation
2.00s call     tests_engine/test_databento.py::test_daily_refresh_preserves_exact_core_and_depth_schema_sets
2.00s call     tests_engine/test_databento.py::test_terminal_databento_close_prevents_any_session_reopen
1.96s call     tests_engine/test_brain_historical_context_gate.py::test_historical_context_gate_checks_journal_beyond_snapshot_window[1001]
1.94s call     tests_engine/test_code_hygiene.py::test_no_bare_except
1.50s teardown tests_engine/test_phone_access_proxy.py::test_rejects_non_loopback_host_without_contacting_an_upstream[127.0.0.1.evil.example]
1.50s teardown tests_engine/test_phone_access_proxy.py::test_allows_preflight_from_the_hosted_phone_site_without_contacting_upstream
1.50s teardown tests_engine/test_phone_access_proxy.py::test_rejects_default_token_before_routing
1.50s teardown tests_engine/test_phone_access_proxy.py::test_rejects_untrusted_cross_origin_requests
1.50s teardown tests_engine/test_phone_access_proxy.py::test_preflight_rejects_unsupported_methods_and_headers[POST-authorization, x-forwarded-for-400]
1.50s teardown tests_engine/test_phone_access_proxy.py::test_hides_internal_validation_route_from_proxy_clients
1.50s teardown tests_engine/test_phone_access_proxy.py::test_rejects_missing_or_empty_bearer_on_data_and_command_routes[None-/api/state]
1.50s teardown tests_engine/test_phone_access_proxy.py::test_rejects_non_loopback_host_without_contacting_an_upstream[evil.example]
1.50s teardown tests_engine/test_phone_access_proxy.py::test_preflight_rejects_unsupported_methods_and_headers[TRACE-authorization-405]
1.50s teardown tests_engine/test_phone_access_proxy.py::test_rejects_missing_or_empty_bearer_on_data_and_command_routes[None-/status/public]
```

No Stage 1 OMNIVISION test appears in the slowest 20; the slowest entry is an unrelated
walk-forward test. The CI step uses the repository's `-q` addopts plus `-q`, so the final pass-count
line is suppressed; the job conclusion is the pass signal, and the local focused runs supply the
counts quoted in §2 and §3. Run `47250869927` (final test-only head) also passed all four jobs; the
table above is the production-head sample from `47247889616`.

---

## 6. Findings and dispositions

| ID | Severity | Finding | Status |
| --- | --- | --- | --- |
| `S1-DOC-001` | Important | Perf guard imported an ambient `icarus_engine`, so recorded measurements described a different worktree; the audit/checkpoint itself was missing | FIXED_AND_PASS (`d7b62dda`) |
| `S1-CI-001` | Important | OMNIVISION matrix installed `.[dev]` only, so the full-suite step could not collect 8 gateway modules (`fastapi`, `httpx`) — pre-existing at base, not Stage 1 | FIXED (`2973c274`); bridge collection clean in `47226702229` |
| `S1-CI-002` | Important | Matrix omitted the `ml` extra (`xgboost`, `numpy`), and a Python 3.13 `dataclasses.replace` exception-type change failed the corpus-intake refusal test — both pre-existing, not Stage 1 | FIXED_AND_PASS (`14758593`; `47247889616`) |
| `S1-CI-003` | Important | Python 3.10 rejected ISO fractions and colonless offsets that the full suite's timestamp tests require — pre-existing, not Stage 1 | FIXED_AND_PASS (`4e69d1d8`; `47247889616`); direct table-driven parser tests in `test_iso8601_compat.py` |
| `S1-CI-004` | Important | The 3.11 job ran the full suite twice and hit its 20-minute timeout at 95 % of the first run | FIXED_AND_PASS (`4e69d1d8`; `47247889616`): one durations-enabled run and a 30-minute bound |
| `S1-CAP-003` | Important | `as_of()` filters on `valid_from` only and ignores `recorded_at`: a capability recorded at 200 but valid from 100 replays at 150, i.e. before ICARUS knew it. See §7 | RESIDUAL_LATER_STAGE_REQUIRED |
| `S1-CAP-004` | Minor | `auth_mode`, `entitlement_state`, `rate_limit_state`, `cost_class`, `timing_semantics`, `revision_semantics`, `freshness_policy` are free text, unlike the closed `access_class`/`epistemic_role`/`health_state` sets | Accepted for Stage 1 |
| `S1-PERF-002` | Minor | `eligible()` does one connection per source (N+1); no product callers | Deferred |
| `S1-PROV-004` | Minor | `ProvenanceEdge.code_hash`/`config_hash` are optional, so an edge may omit code/config binding; trial records still require both | Accepted for Stage 1 |

### 6.1 `S1-CAP-003` — validity time is not knowledge time

Reproduced directly:

```python
registry.register(capability(version=1, valid_from=100), recorded_at=200)
registry.as_of("s", 150)   # -> returns version 1
```

The record was unknown at 150 and is nevertheless replayed there. This is defensible for the lane's
defined purpose — `valid_from` is the source-asserted start of a capability state, and the lane asks
that a source rate-limited in the past replays rate-limited — but it is not a knowledge-time replay.
Stage 1 has no decision-replay consumer, so nothing is currently wrong downstream. It becomes a
real look-ahead leak the moment a caller uses `as_of` to reconstruct what a decision could have known.

It is therefore recorded as `RESIDUAL_LATER_STAGE_REQUIRED` with a hard condition: the Stage 2 plan
must define knowledge time (`recorded_at <= decision_at`) separately from validity time before any
replay consumer is built. If Stage 2 builds one against the current API, this becomes `BLOCKING_FAIL`.

The behaviour is now pinned by
`test_as_of_replays_validity_time_only_and_ignores_recorded_at`, which asserts that `recorded_at=200`
is stored and that `as_of(..., 150)` still returns the record. A future knowledge-time filter changes
that assertion and must replace the test deliberately; the leak cannot silently become either a bug
or an unrecorded fix.

---

## 7. What this audit does not prove

- An independent model audit (`freebuff-auditor`) ran after the checkpoint. Its first pass found
  and fixed the §6 documentation/CI gaps; the second pass found only state-field cleanup; the third
  pass found only documentation/state consistency issues (the §8 interface wording, a duplicate
  revision key, and this review record), all corrected here. No independent human reviewer ran. The plan's
  native fallback was also used: whole-delta reread, comparison against the plan, per-file inspection
  of every changed production file and test, and CI job inspection. Model review is not human
  sign-off.
- CI results are evidence only once §2.3 is final. A green focused step is not a green matrix.
- Local Windows timings do not predict Linux CI timings, and neither predicts production volume.
- The audit did not exercise provider adapters, because Stage 1 contains none and calling a provider
  is out of scope for every lane.
- `tests_engine` was not re-run to completion on every Python version locally; that is the matrix's job.
- A local Windows `tests_engine` rerun was attempted and invalidated by host disk exhaustion
  (`OSError: [Errno 28] No space left on device`); its counts are not evidence. The Linux matrix is the
  full-suite authority.

---

## 8. Selected stable interfaces (carried into Stage 2)

This is a replay-facing selection, not every field or method. `SourceCapability` fields (`valid_from`,
`valid_until`, `review_after`, `upstream_source_ids`); `capability_id` is a derived property.
`SourceCapabilityRegistry` (`register`, `as_of`, `history`, `eligible`), `AdmissionRequest`,
`AdmissionDecision`, `evaluate_admission`, `ProvenanceNode`, `ProvenanceEdge`, `ProvenanceDAG`
(`add_node`, `add_edge`, `ancestors`, `descendants`, `shared_ancestors`, `invalidation_closure`,
`snapshot_hash`), `TrialRecord` (`build`), `TrialLedger` (`record`, `get`, `family`, `family_summary`,
`search_burden`).

Explicitly deferred and not implemented: a governed `control_store`, a ledger-writing `gateway`, a
shared `identity.py`, calibration, staleness decay, causal identification, regime models, integration
promotion, provider adapters.

---

## 9. Verdict

`GO_STAGE2_PLAN`

All four Python versions passed run `47247889616` at `4e69d1d8`, and the final test-only head
`8e75a807` passed again in run `47250869927`: the focused OMNIVISION regression step and the full
`tests_engine` suite with `--durations=20`. Locally, the nine capability profiles,
the 36-test capability module (including the validity-time-only contract), the 3 boundary tests and
the 284-test focused suite passed. No blocking finding remains; `S1-CAP-003` is a later-stage residual
pinned by an executable test. The next cycle may write the Stage 2 plan. It must not implement Stage 2
inside this plan, and every artifact must keep `execution_authorized=false`.
