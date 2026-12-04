# OMNIVISION v2 Stage 2 — Epistemic Limits Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Reconciliation status (2026-12-04): PLAN ONLY — NOT EXECUTED.**
>
> This document is the Stage 2 plan authorized by the Stage 1 verdict `GO_STAGE2_PLAN`. It adds **no
> Stage 2 production code, no Stage 2 test, no workflow change, no provider call, no merge, no
> deployment, and no execution authority**. Stage 2 execution starts only after explicit user
> authorization. `execution_authorized=false` is invariant for every artifact this plan describes.
>
> The only repository changes made in this plan-writing cycle are this file and additive plan/status
> pointers in `.icarus_loop/state.json`. No Stage 1 evidence, verdict, test, or module is altered.

**Goal:** Make OMNIVISION's epistemic limits explicit, measurable, and enforceable: separate
knowledge time from validity time, decompose confidence instead of emitting one opaque scalar,
calibrate probabilistic claims prospectively, decay evidence by domain-specific half-life, and abstain
deterministically when the evidence package cannot support a research claim.

**Architecture:** Stage 2 is one assessment pipeline layered on the verified Stage 1 trust substrate:

```text
Stage 1 capability registry / trial ledger / provenance DAG
        │
        ▼
Knowledge gate (observed ≤ available ≤ known ≤ decision_at)
        │
        ▼
Evidence package (admission + provenance completeness + independence)
        │
        ▼
Confidence profile (8 dimensions; aggregate = weakest load-bearing dimension)
        │
        ▼
Calibration report (prospective, mature, non-overlapping outcomes only)
        │
        ▼
Staleness assessment (registered domain policy; half-life + hard age bound)
        │
        ▼
Abstention decision (closed reason set; fail-closed; recorded as a result)
        │
        ▼
Research assessment (`RESEARCH_READY` or `ABSTAINED`; never execution-authorized)
```

**Tech Stack:** Python 3.10+ standard library, frozen dataclasses, SQLite, canonical JSON + SHA-256,
pytest, and the existing GitHub Actions Python 3.10–3.13 matrix. No new runtime dependency.

**Spec:** `docs/superpowers/specs/2026-09-24-omnivision-epistemic-control-plane-v2-design.md`
(§4 epistemic state engine, §5 information half-life, §9 calibration, and the Stage 2 sequence entry).

**Inputs (authoritative):**

| Input | Value |
| --- | --- |
| Stage 1 audit | `docs/audits/2026-09-24-omnivision-v2-stage1-trust-substrate-audit.md` |
| Stage 1 verdict | `GO_STAGE2_PLAN` |
| Matrix authority | run `47250869927` at `8e75a80752389fd8346050ec0ca43eeaf80ce593`, Python 3.10/3.11/3.12/3.13 all success |
| Production code head | `4e69d1d885d369aecfdba5efa566fd9bba3cf26c` |
| Stage 1 checkpoint | `.icarus_loop/state.json`, `execution_authorized=false` |
| Stage 1 focused evidence | 284 passed; 36 capability-module tests; 9 capability profiles; 3 boundary tests |
| Blocking residual | `S1-CAP-003`: `as_of` filters `valid_from` only and ignores `recorded_at` |
| Deferred by Stage 1 | `LOCAL-SCOPE-001`: calibration, staleness decay, confidence decomposition, abstention |

**Reading order:** §1–§5 fix scope and constraints; §6–§13 are the normative contracts and are the
source of truth; §14–§21 are the execution slices, acceptance evidence, and handoff. Task sections
repeat only what an executor needs at that step. If a task summary and a normative section differ,
the normative section wins and the task is corrected before implementation.

---

## 1. Why Stage 2 exists

The Stage 1 audit proved that the trust substrate can record a versioned capability, replay its
validity window, reject inadmissible sources, trace provenance, invalidate dependents, and account for
the hidden search. It also proved four limits that Stage 2 must address before any decision-replay
consumer is built:

1. **Validity is not knowledge.** `SourceCapabilityRegistry.as_of(source_id, 150)` returns a capability
   that was recorded at 200. The Stage 1 audit reproduced this exactly and pinned it with
   `tests_engine/test_omnivision_capabilities.py::test_as_of_replays_validity_time_only_and_ignores_recorded_at`.
   Stage 1 has no decision-replay consumer, so nothing downstream is currently wrong. The moment a
   consumer uses `as_of` to reconstruct what a decision could have known, the leak becomes look-ahead.
2. **Confidence is still a scalar input.** `WorldEvent.confidence` is a single `[0,1]` number. It does
   not say whether source, timing, entity resolution, transformation, model calibration, cross-source
   agreement, regime validity, or staleness produced it. A high scalar can hide a stale or duplicated
   source.
3. **Calibration is absent.** No prospective ledger pairs an OMNIVISION claim with a later settled
   outcome. A claim cannot distinguish "not yet measured" from "measured and miscalibrated."
4. **There is no staleness or abstention contract.** A capability can carry the free-text
   `freshness_policy="until_superseded"`, but nothing turns that label into an age bound, a half-life,
   or a decision to stop using the evidence. There is no first-class "I do not know" result.

Stage 2 does not add new sources or new discovery breadth. It makes the existing evidence answer five
questions: **when could ICARUS know this, how confident is each part of the claim, has that confidence
been empirically calibrated, how fast does it decay, and when must the system abstain?**

### 1.1 What Stage 2 must not become

- It is not a new provider adapter stage. No network call is added.
- It is not Stage 3 negative knowledge, a feature cemetery, or a stronger novelty statistic.
- It is not Stage 4 regime detection, changepoint estimation, or causal identification.
- It is not Stage 6 integration promotion. A `RESEARCH_READY` assessment is not an integration
  candidate and never an execution authorization.
- It is not a scalar "truth score." Every aggregate carries its decomposition and its policy.

---

## 2. Scope ruling

### 2.1 In scope

1. A bitemporal **knowledge-time contract**: `observed_at`, `available_at`, `known_at`, and
   `decision_at` are distinct; a fact may influence a decision only when all of them are consistent.
2. **Knowledge-time reads** for the capability registry and trial ledger, additive to the Stage 1
   APIs. `as_of` remains the validity-time read; `as_known_at` is the replay read.
3. A **decomposed confidence profile** over the eight dimensions named by the v2 design, with an
   explicit aggregation policy and a no-compensation guarantee.
4. A **prospective calibration ledger** and report for binary and interval claims, with sample
   minimums, non-overlap purging, knowledge-time cutoffs, drift diagnostics, and coverage.
5. A **staleness/half-life policy registry** keyed by the existing capability `freshness_policy`
   label, with domain-specific anchors, exponential decay, hard age bounds, and revision resets.
6. A **first-class abstention engine** with a closed reason set, deterministic ordering, fail-closed
   defaults, and a recorded decision rather than an exception.
7. An **epistemic assessment** that composes the above into `RESEARCH_READY` or `ABSTAINED`, always
   `research_only=True` and `execution_authorized=False`.

### 2.2 Explicitly out of scope

| Deferred item | Owning stage | Stage 2 treatment |
| --- | --- | --- |
| Negative knowledge, feature cemetery, resurrection gate | Stage 3 | Not implemented; no cemetery table or API |
| Stronger novelty, Deflated Sharpe, PBO, FDR, multiple-testing correction | Stage 3 | Only `TrialLedger.search_burden` is consumed; a required correction causes abstention |
| Regime detection, changepoint, regime models | Stage 4 | `regime_validity` is a declared dimension: absent a Stage 4 `RegimeSupport` artifact it is `DEFERRED_STAGE4`; if such an artifact is supplied, the dimension and abstention consume the same artifact. Stage 2 builds no model |
| Causal identification, counterfactual claims | Stage 4 | No causal claim kind, no treatment/outcome fields |
| Adaptive conformal recalibration | Later, after baseline calibration | Stage 2 establishes baseline calibration and drift diagnostics; it does not implement an adaptive coverage controller |
| Provider adapters and source onboarding | Stage 5 | No adapter, no provider probe, no credential |
| Proof-carrying candidate and integration governor | Stage 6 | No candidate promotion, no integration-ready status |
| Historical import and manifest verification | Later governed-ingest stage | Stage 2 accepts only live engine-stamped knowledge; it has no path for a past `known_at`, so a hash-only manifest cannot be mistaken for verification |
| Live execution authority | Never in v2 research | Refused and recorded as `execution_authority_requested` |

### 2.3 Execution gate

Stage 2 implementation may begin only when all of the following are true:

- the user explicitly authorizes Stage 2 execution;
- the Stage 1 matrix evidence in §Inputs is still the recorded authority;
- the worktree is clean at the selected branch head;
- the coordination bus has no collision on the Stage 2 paths in §5;
- `execution_authorized=false` is still the project invariant.

This plan-writing cycle does **not** satisfy the first condition. Do not start Task 1 from this
document alone.

---

## 3. Global constraints

- `execution_authorized=false` remains invariant. Every new frozen contract that carries an authority
  flag rejects any value other than exactly `False`.
- No Pulse rewrite; no change to `icarus_engine/strategy/pulse.py`; no change to `icarus_bridge/**`;
  no change to broker/order execution modules.
- No external provider call in Stage 2 product code or Stage 2 tests.
- No autonomous credential acquisition, secret storage, sandbox escape, access-control bypass, stealth
  persistence, unauthorized access, or prohibited scraping.
- No fabricated observations, publication times, receipt times, revisions, source availability, source
  independence, trial outcomes, calibration outcomes, or knowledge timestamps.
- Inputs must be public, licensed, connected, or explicitly user-authorized. Stage 2 adds no input.
- Observed, derived, latent/inferred, hypothesized, contradicted, stale, invalidated, and unknown
  states remain distinct. Staleness never becomes a truth verdict; a stale source is not a false fact.
- Inference never upgrades itself into an observation. A confidence profile is not a probability.
- Current data is never backfilled into a historical decision timestamp. Stage 2 accepts only live
  engine-stamped knowledge; a historical-import path requires a later governed-ingest manifest
  registry and is not implemented here.
- Two vendors that share an upstream source are one independent source. Adding the second vendor
  cannot raise confidence as if it were independent confirmation.
- A source outage, quota limit, entitlement failure, or policy block is a capability-state
  observation, not evidence that the underlying world fact is false.
- No trial disappears from family accounting because it failed, duplicated another trial, or was
  abandoned. Stage 2's knowledge-time trial reads preserve the same accounting.
- All deterministic identities use canonical JSON with `sort_keys=True`, compact separators,
  `allow_nan=False`, and SHA-256.
- Every new SQLite table is append-only after insert. `BEFORE UPDATE` and `BEFORE DELETE` triggers
  raise `ABORT`.
- Missing or unknown knowledge time, policy, calibration, or provenance fails **closed** (abstain), not
  open.
- No test may be weakened, deleted, skipped, or xfailed merely to obtain green.
- Do not modify `pyproject.toml`, `LICENSE.md`, root `README.md`, or `.github/workflows/test.yml`.
- Do not change the Stage 1 `as_of` semantics. The knowledge-time read is additive.

---

## 4. Locked design decisions

1. **Two clocks, one gate.** A capability has a validity window (`valid_from`, `valid_until`) and a
   knowledge time (`recorded_at`). A decision may use it only when both hold. A record that was
   recorded after the decision is not knowable at the decision, even if its validity window covers it.
2. **`as_of` stays validity-time.** Stage 1's pinned test remains valid. `as_known_at` is the new
   replay read. A decision-replay consumer that calls `as_of` is a defect, not an ambiguity.
3. **Latest knowledge wins, with a deterministic tie-break.** At a decision time, among known and
   valid records, choose the greatest `recorded_at`, then `version`, then `capability_id`. A late
   correction that describes an earlier validity window supersedes earlier knowledge at the moment it
   becomes known; it does not retroactively change what an earlier decision could have known.
4. **Confidence is a profile, never a scalar.** The aggregate is the minimum of the load-bearing
   dimension scores. The decomposition travels with the aggregate. No dimension can compensate for a
   weaker one.
5. **Dimension scores are ordinal policy inputs, not probabilities.** The scores encode declared,
   auditable engineering judgments. Only the calibration report makes an empirical probability claim.
6. **Calibration is prospective and engine-stamped.** A forecast must be recorded before its outcome
   is known. A forecast recorded at or after maturity is rejected, not silently accepted. Caller-
   supplied knowledge time is rejected for live ingest.
7. **Staleness is domain-specific.** There is no global timeout. Each `freshness_policy` label maps to
   a registered policy with a half-life and/or a hard age bound, an anchor, and a rationale. Unknown
   labels abstain.
8. **Abstention is a successful safety result.** It is recorded as a decision with explicit reasons,
   not raised as an exception and not treated as a model failure. Policy failures return
   `abstained=True`; only malformed inputs raise.
9. **Shared upstream is one source.** Capability-declared `upstream_source_ids` and provenance-proven
   shared ancestors are two independent collapse checks; either one collapses the independence group.
10. **Regime validity is one consumed artifact.** Stage 2 builds no regime model. If a Stage 4
    `RegimeSupport` artifact is supplied, the `regime_validity` dimension and the
    `regime_outside_support` abstention consume that same artifact; absent it, the dimension is
    `DEFERRED_STAGE4` and no regime abstention is emitted.
11. **No Stage 2 artifact can authorize execution.** `intended_use="live_execution"` produces an
   abstention with `execution_authority_requested`; it never raises into a caller that might treat the
   refusal as a transient error.
12. **Existing Stage 1 behavior is preserved.** The calibration-metrics extraction in Task 4 is the
    only edit to an existing non-OMNIVISION module; it must be behavior-preserving and proved by the
    existing `tests_engine/test_intuition_omega.py` suite plus a parity test.

---

## 5. Architecture, file map, and dependency order

### 5.1 Create

- `icarus_engine/omnivision/knowledge.py` — bitemporal stamps, engine clock, clock decision,
  `KnownNodeStore`.
- `icarus_engine/omnivision/confidence.py` — dimension scores, confidence policy, profile,
  no-compensation aggregation, and the source/timing/entity/regime scorers.
- `icarus_engine/omnivision/calibration.py` — prospective claim forecasts/resolutions, append-only
  ledger, calibration policy/report.
- `icarus_engine/omnivision/staleness.py` — freshness policy, registry, half-life assessment.
- `icarus_engine/omnivision/abstention.py` — closed reasons, `RegimeSupport`, abstention
  policy/evidence/decision.
- `icarus_engine/omnivision/assessment.py` — `PolicyRegistry`, `TrustedAssessmentContext`,
  `TrustedIngest`, `KnownObservation`, `EvidencePackage`, `ClaimRequest`, `AssessmentLedger`,
  `EpistemicAssessment`, and `assess_claim`.
- `icarus_engine/calibration_metrics.py` — extracted pure Brier/log-loss/ECE/coverage/drift metrics.
- `tests_engine/test_omnivision_knowledge_time.py`
- `tests_engine/test_omnivision_confidence.py`
- `tests_engine/test_omnivision_provenance_completeness.py`
- `tests_engine/test_omnivision_calibration.py`
- `tests_engine/test_omnivision_staleness.py`
- `tests_engine/test_omnivision_abstention.py`
- `tests_engine/test_omnivision_stage2_integration.py`
- `tests_engine/test_calibration_metrics.py`
- `scripts/audit_omnivision_stage2_perf.py` — fixed-shape, environment-specific performance guard.
- `docs/audits/2026-09-24-omnivision-v2-stage2-epistemic-limits-audit.md`

### 5.2 Modify

- `icarus_engine/omnivision/capabilities.py` — add `CapabilityKnowledge`, `knowledge_of`,
  `as_known_at`, `knowledge_history`, `eligible_known`, `register_engine_stamped`, and a supporting
  index. Do not change `as_of` or the legacy `register` signature.
- `icarus_engine/omnivision/trials.py` — add `family_known_at`, `family_summary_known_at`,
  `search_burden_known_at`, `record_engine_stamped`; refactor shared summary/burden helpers without
  changing existing results.
- `icarus_engine/omnivision/provenance.py` — add temporal views, `ancestors_at`,
  `shared_ancestors_at`, `ProvenanceAudit` with binding fields, `audit_provenance`,
  `independence_groups`, and `score_transformation`; preserve all existing traversal semantics.
- `icarus_engine/omnivision/__init__.py` — export only stable Stage 2 public types after their tests
  pass.
- `icarus_engine/intuition_omega/calibration.py` — replace the private metric bodies with calls to
  `icarus_engine/calibration_metrics.py`; no behavior change.
- `.github/workflows/omnivision-stage0.yml` — add the Stage 2 test paths to the focused regression
  step; keep the Python 3.10–3.13 matrix, 30-minute bound, and single full-suite run.
- `.icarus_loop/state.json` — Stage 2 checkpoint only after execution; this cycle adds only the
  plan pointer and keeps `execution_authorized=false`.

### 5.3 Do not modify

- `icarus_engine/strategy/pulse.py`
- `icarus_bridge/**`
- broker/order execution modules
- `AdvisoryLedger` mutation semantics
- `WorldStateGraph` inference mathematics
- existing candidate promotion semantics
- `.github/workflows/test.yml`
- `pyproject.toml`, `LICENSE.md`, root `README.md`
- Stage 1 `as_of` behavior or the pinned `S1-CAP-003` test

### 5.4 Dependency order

```text
Task 1 knowledge time ── Task 2 confidence contract
                              ├── Task 3 provenance audit
                              ├── Task 4 calibration
                              └── Task 5 staleness
                                        │
                    Task 6 abstention ◄──┘
                              │
                     Task 7 assessment
                              │
                Task 8 CI/perf ── Task 9 audit
```

Task 2 defines `DimensionScore` and the base contract. Tasks 3–5 add the transformation, calibration,
and staleness scorers in their own modules; they depend on Task 2, not on each other, and may be
developed in parallel by separate workers provided no worker edits a file owned by another. Task 6
depends on Tasks 2–5. Task 7 is the only integration point.

---

## 6. Stage 2 vocabulary

### 6.1 Knowledge time

```python
CLOCK_REASONS = frozenset({
    "known_in_time",
    "not_yet_observed",
    "not_yet_available",
    "not_yet_known",
    "unknown_knowledge_time",
})
```

Stage 2 has exactly one knowledge basis: `live_ingest`, stamped by the engine clock at durable
commit. Historical import is deferred. A `KnowledgeStamp` cannot carry a caller-supplied past
`known_at`; there is no hash-only manifest path in Stage 2. A later governed-ingest stage must add a
manifest registry before any historical time can enter.

### 6.2 Confidence

```python
CONFIDENCE_DIMENSIONS = (
    "source",
    "timing",
    "entity_resolution",
    "transformation",
    "model_calibration",
    "cross_source_agreement",
    "regime_validity",
    "staleness",
)

DIMENSION_STATUSES = frozenset({
    "MEASURED",
    "UNMEASURED",
    "DEFERRED_STAGE4",
    "NOT_APPLICABLE",
})

CONFIDENCE_STATUSES = frozenset({
    "MEASURED",
    "PARTIAL",
    "UNMEASURED",
    "BELOW_FLOOR",
})

CLAIM_KINDS = frozenset({"observation", "forecast"})
```

### 6.3 Calibration

```python
CALIBRATION_STATUSES = frozenset({
    "UNMEASURED",
    "INSUFFICIENT_SAMPLE",
    "CALIBRATED",
    "DRIFT",
    "OUT_OF_TOLERANCE",
})
```

### 6.4 Staleness

```python
FRESHNESS_ANCHORS = frozenset({"observed_at", "available_at", "known_at", "valid_from"})

STALENESS_STATES = frozenset({"fresh", "aging", "stale", "expired", "unknown"})
```

### 6.5 Abstention

```python
ABSTENTION_REASONS = (
    "execution_authority_requested",
    "unsupported_intended_use",
    "capability_not_admitted",
    "knowledge_time_violation",
    "provenance_incomplete",
    "freshness_policy_unknown",
    "stale_evidence",
    "confidence_unmeasured",
    "confidence_below_floor",
    "insufficient_independent_sources",
    "shared_upstream_only",
    "contradiction_budget_exceeded",
    "calibration_unmeasured",
    "calibration_insufficient_sample",
    "calibration_out_of_tolerance",
    "calibration_drift",
    "search_burden_unmeasured",
    "search_correction_required",
    "missing_required_variable",
    "regime_outside_support",
)

ABSTENTION_REASON_SET = frozenset(ABSTENTION_REASONS)
```

The tuple order is the deterministic tie-break order for `primary_reason` and `reasons`.

---

## 7. Knowledge-time contract in detail

### 7.1 Three timestamps and one decision

| Clock | Meaning | Owner |
| --- | --- | --- |
| `observed_at` | When the fact happened or the source state began in the world | Source |
| `available_at` | When the source made the fact available to a consumer (`max(published_at, received_at)`) | Source + transport |
| `known_at` | When ICARUS durably recorded the fact in its own store | Engine clock (Stage 2 live ingest only) |
| `decision_at` | The past instant being reconstructed | Decision replay caller |

A fact may influence a decision at `T` only when:

```text
observed_at <= available_at <= known_at <= T
```

The gate returns a reason rather than a boolean so a caller can record exactly which clock failed.

### 7.2 `KnowledgeStamp`

```python
_LIVE_STAMP_SEAL = object()

@dataclass(frozen=True)
class KnowledgeStamp:
    observed_at: int
    available_at: int
    known_at: int
    _seal: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._seal is not _LIVE_STAMP_SEAL:
            raise ValueError("KnowledgeStamp must be created by stamp_live")
        _time(self.observed_at, "observed_at")
        _time(self.available_at, "available_at")
        _time(self.known_at, "known_at")
        if not (self.observed_at <= self.available_at <= self.known_at):
            raise ValueError("knowledge clocks must satisfy observed_at <= available_at <= known_at")
```

The module holds the only construction seal. `stamp_live` is the sole constructor; direct construction
raises. This is a design boundary, not a Python security boundary: code that imports the private seal
can still forge a value, which is why the production API does not export it and why the knowledge
limitation is recorded rather than claimed as cryptographic proof. A `KnowledgeStamp` carries no
execution authority.

### 7.3 Engine clock and stamping

```python
class Clock(Protocol):
    def now(self) -> int: ...

class SystemClock:
    def now(self) -> int:
        return int(time.time())

def stamp_live(*, observed_at: int, available_at: int, clock: Clock) -> KnowledgeStamp:
    """Stamp a live record at durable ingest. Refuse clock skew rather than fabricate."""
    now = clock.now()
    _time(now, "clock.now")
    if now < available_at:
        raise ValueError("engine clock precedes source availability")
    return KnowledgeStamp(
        observed_at=observed_at,
        available_at=available_at,
        known_at=now,
        _seal=_LIVE_STAMP_SEAL,
    )
```

`stamp_live` is the only constructor. A caller cannot pass `known_at` to it. Tests inject a
`FixedClock` through the same `Clock` protocol; no production code imports the test clock. Stage 2 has
no `stamp_historical`; historical knowledge is deferred until a manifest registry exists.

`KnownNodeStore` is the trusted per-node knowledge read used by provenance:

```python
class KnownNodeStore:
    def __init__(self, db_path: str | Path, *, clock: Clock) -> None: ...
    def record(self, node_id: str) -> int: ...          # engine-stamped, idempotent
    def known_set_at(self, decision_at: int) -> frozenset[str]: ...
```

```sql
CREATE TABLE IF NOT EXISTS omnivision_known_nodes (
    node_id TEXT PRIMARY KEY,
    known_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_omnivision_known_node_at
ON omnivision_known_nodes(known_at);
```

`known_set_at(T)` returns only nodes with `known_at <= T`; `record` uses the store's clock and is
idempotent. `BEFORE UPDATE`/`BEFORE DELETE` triggers raise `ABORT`. The assessment passes this set to
`audit_provenance`; it never accepts a caller-supplied set.

### 7.4 `evaluate_clock`

```python
@dataclass(frozen=True)
class ClockDecision:
    admitted: bool
    reason_code: str
    decision_at: int
    known_at: int | None

def evaluate_clock(stamp: KnowledgeStamp | None, *, decision_at: int) -> ClockDecision:
    _time(decision_at, "decision_at")
    if stamp is None:
        return ClockDecision(False, "unknown_knowledge_time", decision_at, None)
    if decision_at < stamp.observed_at:
        return ClockDecision(False, "not_yet_observed", decision_at, stamp.known_at)
    if decision_at < stamp.available_at:
        return ClockDecision(False, "not_yet_available", decision_at, stamp.known_at)
    if decision_at < stamp.known_at:
        return ClockDecision(False, "not_yet_known", decision_at, stamp.known_at)
    return ClockDecision(True, "known_in_time", decision_at, stamp.known_at)
```

`reason_code` is always in `CLOCK_REASONS`. A `None` stamp is not an error; it is an explicit
"knowledge time unknown" and must abstain downstream.

### 7.5 Capability registry knowledge read

**Files:** `icarus_engine/omnivision/capabilities.py`, `tests_engine/test_omnivision_knowledge_time.py`

**Interfaces (additive; `as_of` and `history` unchanged):**

```python
@dataclass(frozen=True)
class CapabilityKnowledge:
    capability: SourceCapability
    recorded_at: int

    def __post_init__(self) -> None:
        _time(self.recorded_at, "recorded_at")
        if self.recorded_at < self.capability.valid_from:
            raise ValueError("recorded_at must not precede valid_from")

class SourceCapabilityRegistry:
    def __init__(self, db_path: str | Path, *, clock: Clock | None = None) -> None: ...
    def register_engine_stamped(self, capability: SourceCapability) -> None: ...
    def knowledge_of(self, source_id: str, decision_at: int) -> CapabilityKnowledge | None: ...
    def as_known_at(self, source_id: str, decision_at: int) -> SourceCapability | None: ...
    def knowledge_history(self, source_id: str) -> tuple[tuple[int, SourceCapability], ...]: ...
    def eligible_known(
        self, *, decision_at: int, domain: str | None = None
    ) -> tuple[SourceCapability, ...]: ...
```

Selection SQL:

```sql
SELECT payload_json, recorded_at
FROM source_capabilities
WHERE source_id = ?
  AND valid_from <= ?
  AND (valid_until IS NULL OR ? < valid_until)
  AND recorded_at <= ?
ORDER BY recorded_at DESC, version DESC, capability_id DESC
LIMIT 1;
```

Supporting index, created with `CREATE INDEX IF NOT EXISTS` in `__init__`:

```sql
CREATE INDEX IF NOT EXISTS idx_source_capability_known
ON source_capabilities(source_id, recorded_at, valid_from, version);
```

The existing `idx_source_capability_asof` stays. The new index is additive and does not rewrite rows.

A capability record has no separate `observed_at`/`available_at` columns. Its `recorded_at` is its
knowledge time; `valid_from`/`valid_until` are its validity window. `KnowledgeStamp` applies to
observations and claims that carry all three clocks. The assessment gates each observation with its
`KnowledgeStamp`; it gates the capability with `knowledge_of`, which returns the selected record and
the stored `recorded_at` in one read. `as_known_at` delegates to `knowledge_of` and returns only the
capability; the assessment uses `knowledge_of` so the capability's knowledge time is auditable.

**Known limitation and write residual:** Stage 1 `register` accepts a caller-supplied `recorded_at`,
so `as_known_at` cannot make a deliberately backdated registration honest. Stage 2 adds
`register_engine_stamped(capability)` and uses it from `TrustedIngest`; the Stage 1
`register(..., recorded_at=...)` path remains for compatibility. `SourceCapabilityRegistry` owns one
clock injected at construction; `register_engine_stamped` accepts no clock. `S1-CAP-003` closure is therefore a
**read-side** closure; `S2-WRITE-001` records the legacy write-side residual. A test pins that
`as_known_at` uses the stored value exactly and does not silently re-stamp it. Do not mark the write
residual fixed merely because the trusted ingest path exists.

**Semantics to pin:**

- `as_of("s", 150)` still returns a record with `valid_from=100, recorded_at=200`. This is the Stage 1
  validity-time contract and its pinned test stays green.
- `as_known_at("s", 150)` returns `None` for that same record; `as_known_at("s", 200)` returns it.
- `knowledge_of("s", 200)` returns a `CapabilityKnowledge` whose `capability.capability_id` matches
  the record and whose `recorded_at` is exactly `200`.
- For two records valid at `T`, the one with the greater `recorded_at` wins. A late correction that
  describes an earlier validity window supersedes earlier knowledge only from the moment it is known.
- `knowledge_history` returns every stored `(recorded_at, capability)` pair sorted by
  `(recorded_at, version, capability_id)`; it does not filter by validity or decision time. It is the
  audit read, not the decision read.
- `eligible_known` is the knowledge-time counterpart of `eligible`; it must not call `as_of`. It
  inherits `eligible`'s N+1 pattern (`S1-PERF-002`) and is test-only in Stage 2; `as_known_at` is the
  indexed single-source read. A future product caller should add a set-based query, not loop
  `eligible_known`.
- Registration semantics are unchanged: `recorded_at >= valid_from` is still required, and a future
  `valid_from` record is still rejected. Scheduled future policy is **not** represented as a
  future-dated record; the current record can carry `review_after`/`valid_until` to force review or
  expiry. Representing an announced future state explicitly would require a separate announced-policy
  contract, which Stage 2 does not add. This is a deliberate scope ruling.

### 7.6 Trial ledger knowledge reads

**Files:** `icarus_engine/omnivision/trials.py`, `tests_engine/test_omnivision_knowledge_time.py`

**Interfaces (additive):**

```python
class TrialLedger:
    def __init__(self, db_path: str | Path, *, clock: Clock | None = None) -> None: ...
    def record_engine_stamped(self, trial: TrialRecord) -> None: ...
    def family_known_at(
        self, hypothesis_family_id: str, decision_at: int
    ) -> tuple[TrialRecord, ...]: ...
    def family_summary_known_at(
        self, hypothesis_family_id: str, decision_at: int
    ) -> dict: ...
    def search_burden_known_at(
        self, hypothesis_family_id: str, decision_at: int
    ) -> dict: ...
```

Filter: `decision_at <= ? AND recorded_at <= ?`. Order: `decision_at ASC, trial_id ASC`. The existing
`family`, `family_summary`, and `search_burden` keep their current unfiltered semantics for
compatibility. Add `record_engine_stamped(trial)`; `TrialLedger` owns one clock injected at
construction and the method accepts no clock. The existing `record(..., recorded_at=...)` path remains
the `S2-WRITE-001` residual. Refactor their shared counting into `_summarize(items)` and
`_burden(items)` so the known-at variants cannot drift from the unfiltered variants. Existing trial
tests are the regression gate.

Why both `decision_at` and `recorded_at` filters: a trial decided before `T` but recorded after `T` was
not knowable at `T`; a trial recorded before `T` but decided after `T` describes a future decision and
must not be treated as current knowledge either. Both conditions are required.

### 7.7 Clock inventory

Stage 2 must not fix one surface and leave another leaking. The implementation task adds a table-driven
test that asserts the declared clock for every replay surface in scope:

| Surface | Existing read | Declared clock | Stage 2 action |
| --- | --- | --- | --- |
| `SourceCapabilityRegistry` | `as_of` | Validity time only | Keep; add `as_known_at` |
| `SourceCapabilityRegistry` | `eligible` | Validity time only | Keep; add `eligible_known` |
| `TrialLedger` | `family`, `family_summary`, `search_burden` | Unfiltered history | Keep; add known-at variants |
| `WorldStateGraph` | `as_of` | `available_at` (availability) | Do not change; a Stage 2 consumer must gate observations with `KnowledgeStamp` |
| `ProvenanceDAG` | traversal | No knowledge clock | Add temporal view + require `known_node_ids` from `KnownNodeStore` |
| `ForecastLedger` (Intuition Ω) | `rows` | `received_at` cutoff | Reuse as prior art; Stage 2 calibration ledger makes `known_at` explicit |
| `CalibrationLedger` (new) | `report` | `known_at <= as_of` | Implement in Task 4 |

`WorldStateGraph.as_of` is an availability-time read. It is not silently redefined. The trusted ingest
path creates a sealed `KnownObservation` with a `KnowledgeStamp`, and `assess_claim` gates it before
building the world state. A future stage may add a governed observation store with a knowledge column;
Stage 2 records the gap rather than pretending `available_at` is `known_at`.

`ProvenanceNode.as_of` is a temporal claim, not a knowledge timestamp. `ProvenanceEdge.created_at` is a
creation time. Stage 2 therefore does not infer that a node was known at `as_of`. `audit_provenance`
takes `known_node_ids` from `KnownNodeStore.known_set_at(decision_at)`; a node absent from that set
fails closed with `unknown_knowledge_time`.

### 7.8 `S1-CAP-003` disposition

`S1-CAP-003` is closed **only when all of the following are true**:

1. `knowledge_of` and `as_known_at` exist and their tests prove the late-record case
   (`recorded_at=200`, `decision_at=150` returns `None`; `decision_at=200` returns the record, with
   `knowledge_of(...).recorded_at == 200`).
2. `as_of` still returns the record at 150; the Stage 1 pinned test is unchanged and green.
3. `eligible_known` and the trial known-at reads are tested for the same late-record case.
4. The Stage 2 assessment resolves the capability with `knowledge_of` and refuses a claim whose
   capability is not known at `decision_at`; a test proves the assessment, not only the registry.
5. The audit records that `as_of` is not a decision-replay API.
6. The audit records `S2-WRITE-001`: the legacy `register`/`record` caller-asserted `recorded_at` path
   remains; `register_engine_stamped`/`record_engine_stamped` use the class-owned clock and are the
   trusted path, not a retrofit.

When conditions 1–5 hold, `S1-CAP-003` is `FIXED_READ_SIDE`; condition 6 records `S2-WRITE-001` as the
remaining write-side residual. It must never be marked `FIXED` because a new method exists while a
consumer can still call `as_of` for replay, and it must not be marked fully fixed while the legacy
write path remains.

---

## 8. Decomposed confidence in detail

### 8.1 Dimension semantics

| Dimension | What it answers | Primary evidence |
| --- | --- | --- |
| `source` | Is the anchor source's epistemic role adequate for this claim? | Stage 1 `SourceCapability.epistemic_role` + `evaluate_admission` |
| `timing` | Does the source's timing semantics match the claim's required precision? | `timing_semantics` + a declared `TimingRequirement` |
| `entity_resolution` | Is the claim's entity exactly resolved, wildcarded, or unresolved? | `AdmissionRequest.entity` + `allowed_entities` |
| `transformation` | Is the path from raw evidence to claim bound by code/config hashes? | `ProvenanceAudit` |
| `model_calibration` | Has this claim family been prospectively calibrated? | `CalibrationReport` |
| `cross_source_agreement` | Do independent sources agree, after shared-upstream collapse? | independence groups + contradiction summary |
| `regime_validity` | Is the current regime inside validated support? | Stage 4; `DEFERRED_STAGE4` |
| `staleness` | How much of the evidence's half-life remains? | `StalenessAssessment` |

### 8.2 Contracts

```python
BASIS_IDS = frozenset({
    "role_ordinal_v1", "timing_match_v1", "entity_match_v1", "provenance_binding_v1",
    "independent_groups_v1", "calibration_status_v1", "freshness_bp_v1",
    "regime_support_v1", "stage4_deferred", "not_applicable",
})

@dataclass(frozen=True)
class DimensionScore:
    dimension: str
    score_bp: int | None
    status: str
    basis: str
    evidence_ids: tuple[str, ...]
    measured_at: int

    def __post_init__(self) -> None:
        if self.dimension not in CONFIDENCE_DIMENSIONS:
            raise ValueError("unsupported confidence dimension")
        if self.status not in DIMENSION_STATUSES:
            raise ValueError("unsupported dimension status")
        if self.status == "MEASURED":
            if type(self.score_bp) is not int or not 0 <= self.score_bp <= 10_000:
                raise ValueError("measured score must be integer basis points")
        elif self.score_bp is not None:
            raise ValueError("unmeasured/deferred dimension must not carry a score")
        if self.basis not in BASIS_IDS:
            raise ValueError("unsupported scoring basis")
        _hash_tuple(self.evidence_ids, "evidence_ids", required=False)
        _time(self.measured_at, "measured_at")
```

```python
@dataclass(frozen=True)
class ConfidencePolicy:
    policy_id: str
    version: int
    claim_kind: str
    required_dimensions: tuple[str, ...]
    minimum_bp: int = 7_000
    aggregation: str = "min_load_bearing_v1"
    agreement_tolerance: float = 0.05

    def __post_init__(self) -> None:
        # required_dimensions must contain every core dimension for the claim kind;
        # a policy cannot drop a core dimension to raise an aggregate.
```

Rules:

- `claim_kind` is `observation` or `forecast`.
- `observation` requires `source`, `timing`, `entity_resolution`, `transformation`,
  `cross_source_agreement`, and `staleness`.
- `forecast` requires the same plus `model_calibration`.
- `regime_validity` is optional in both; when supplied it is reported but not load-bearing until a
  Stage 4 policy explicitly promotes it.
- `minimum_bp` is a policy choice in `[0, 10_000]`; the initial policies use `7_000`.
- `aggregation` is exactly `min_load_bearing_v1` in Stage 2. No other aggregator is accepted, so a
  caller cannot select a compensating formula.
- `agreement_tolerance` is in `(0, 1)`; it is the maximum relative range allowed between independent
  source values for the same entity/variable before the agreement dimension falls to 0.
- Initial policies are `observation_v1` (no `model_calibration`) and `forecast_v1` (includes
  `model_calibration`). A policy cannot drop a core dimension for its claim kind.
- Task 2 tests each rejected policy/shape in `__post_init__`, including a missing core dimension, a
  duplicate required dimension, an out-of-range `minimum_bp`, and an unknown aggregator; these are
  validators, not comments.

```python
@dataclass(frozen=True)
class ConfidenceProfile:
    profile_id: str
    claim_id: str
    decision_at: int
    policy_id: str
    policy_version: int
    minimum_bp: int
    aggregate_bp: int | None
    status: str
    dimensions: tuple[DimensionScore, ...]
    missing_dimensions: tuple[str, ...]
    deferred_dimensions: tuple[str, ...]
    execution_authorized: bool = False
```

`profile_id` is `_digest` over the body with dimensions sorted by `dimension`; insertion order cannot
change identity. `execution_authorized` must be exactly `False`.

### 8.3 Aggregation

`build_confidence_profile(claim_id, decision_at, policy, dimensions)`:

1. Reject duplicate dimensions.
2. Reject a `measured_at > decision_at` score (`future_dimension_measurement`).
3. Require every dimension in `policy.required_dimensions`.
4. Compute `aggregate_bp = min(score_bp for required dimensions)`.
5. If any required dimension has `score_bp is None` or status != `MEASURED`, `aggregate_bp = None` and
   `status = "UNMEASURED"`; record every unmeasured dimension in `missing_dimensions`.
6. Else if `aggregate_bp < policy.minimum_bp`, `status = "BELOW_FLOOR"`.
7. Else if any optional dimension is `UNMEASURED` (not deferred, not `NOT_APPLICABLE`),
   `status = "PARTIAL"`; record it in `missing_dimensions`.
8. Else `status = "MEASURED"`.

`deferred_dimensions` records `DEFERRED_STAGE4` dimensions. A deferred dimension does not make the
profile `PARTIAL`; it is an explicit later-stage interface, not missing evidence. `build_confidence_profile`
allows optional omissions for unit tests; `assess_claim` supplies exactly one score for every dimension
in `CONFIDENCE_DIMENSIONS`, using `NOT_APPLICABLE` or `DEFERRED_STAGE4` explicitly.

### 8.4 No-compensation tests

The tests must prove all of the following:

- lowering any load-bearing dimension lowers or leaves the aggregate;
- raising a non-load-bearing dimension cannot raise the aggregate;
- a perfect source score cannot compensate for a stale timing score;
- two same-sign independent values whose relative range exceeds `agreement_tolerance` score 0, not
  10,000;
- a high cross-source score cannot compensate for an unmeasured calibration dimension in a forecast;
- reordering the dimension tuple produces the same aggregate and the same `profile_id`;
- dropping a required dimension produces `UNMEASURED`, never a higher aggregate;
- `score_bp=None` is never coerced to 0 or 10,000.

### 8.5 Dimension scorers

Each scorer is a pure function returning a `DimensionScore` with a named `basis`. The basis string is
part of the audit trail; it is not free-form marketing text.

| Scorer | Score rule (basis points) | Basis |
| --- | --- | --- |
| `score_source` | primary observation 9,000; derived market data 8,000; aggregator 6,000; analyst opinion/media 4,000; negative control 0 | `role_ordinal_v1` |
| `score_timing` | exact required semantics 10,000; in the claim's declared `accepted_semantics` 7,000; otherwise 3,000; unknown 0 | `timing_match_v1` |
| `score_entity_resolution` | exact allowed entity 10,000; `*` wildcard 7,000; unresolved 0 | `entity_match_v1` |
| `score_transformation` | complete path with code+config on every transform 10,000; `missing_binding_count == 1` 7,000; two or more missing bindings or incomplete 0; direct raw evidence 9,000 | `provenance_binding_v1` |
| `score_agreement` | ≥2 independent groups with no contradiction and no dispersion 10,000; ≥2 groups with only resolved contradictions 8,000; 1 group 6,000; 0 groups 0; any unresolved contradiction or material dispersion 0 | `independent_groups_v1` |
| `score_calibration` | `CALIBRATED` 10,000; `DRIFT` 0; `OUT_OF_TOLERANCE` 0; `UNMEASURED`/`INSUFFICIENT_SAMPLE` `None` | `calibration_status_v1` |
| `score_staleness` | the `freshness_bp` from the staleness assessment; `unknown` `None`; `expired` 0 | `freshness_bp_v1` |
| `score_regime` | absent `None` → `score_bp=None`, `status="DEFERRED_STAGE4"`; `supported=True` 10,000; `supported=False` 0 | `regime_support_v1` |

`score_source` evaluates the request's anchor capability. The remaining admitted sources contribute
only through independence and agreement, never by raising the anchor's source score.

`score_timing` takes a `TimingRequirement` with a non-empty, unique `accepted_semantics` tuple. The
claim declares the timing semantics it can use; there is no universal compatibility table. A timing
semantic outside that tuple scores 3,000, which is reported as a mismatch rather than silently
accepted.

```python
@dataclass(frozen=True)
class TimingRequirement:
    accepted_semantics: tuple[str, ...]

    def __post_init__(self) -> None:
        _text_tuple(self.accepted_semantics, "accepted_semantics", required=True)
```

`score_transformation` is defined in `provenance.py`, `score_calibration` in `calibration.py`, and
`score_staleness` in `staleness.py`; each imports only `DimensionScore` from `confidence.py`. This
keeps the dependency order acyclic and lets each module own the evidence it scores.

`score_regime` consumes the optional Stage 4 `RegimeSupport` artifact. Stage 2 does not validate a
regime model; it only refuses to let an absent artifact mean support. An artifact whose `known_at`
is after `decision_at` is rejected by `ClaimRequest` validation, not silently treated as deferred.

Scorer signatures are fixed:

```python
def score_source(capability: SourceCapability) -> DimensionScore: ...
def score_timing(timing_semantic: str, requirement: TimingRequirement) -> DimensionScore: ...
def score_entity_resolution(entity: str | None, allowed_entities: tuple[str, ...]) -> DimensionScore: ...
def score_transformation(audit: ProvenanceAudit) -> DimensionScore: ...
def score_agreement(
    groups: tuple[tuple[str, ...], ...],
    *, contradiction_count: int, unresolved_contradiction_count: int,
    dispersion_count: int,
) -> DimensionScore: ...
def score_calibration(report: CalibrationReport | None, claim_kind: str) -> DimensionScore: ...
def score_staleness(assessment: StalenessAssessment | None) -> DimensionScore: ...
def score_regime(regime_support: RegimeSupport | None, *, decision_at: int) -> DimensionScore: ...
```

`score_timing` treats `accepted_semantics[0]` as the exact required semantic: 10,000 for an exact
match, 7,000 for another accepted semantic, 3,000 for a declared but unaccepted semantic, and 0 for an
empty/unknown semantic. `score_entity_resolution(request_entity, allowed_entities)` scores
`request_entity is None` as 10,000 because the claim has no entity requirement; an exact allowed
entity is 10,000, a `*` wildcard is 7,000, and any other request is 0.
`score_agreement` counts the groups, returns 0 on any unresolved contradiction or any material
dispersion, 8,000 when the only contradictions are resolved, and otherwise applies the ≥2/1/0 table.
Stage 2's `WorldStateGraph` reports every detected contradiction as unresolved, so the 8,000 branch is
covered by a direct pure-function test and becomes reachable only when a contradiction-resolution
ledger is added. `agreement_dispersion(sources, groups, *, tolerance)` is a pure function in
`assessment.py`: for each entity/variable with observations from at least two independent groups, it
compares the latest value per group, ordered by
`(observed_at, available_at, known_at, observation.id)` so ties are deterministic, and counts a
relative range above `tolerance` as one disagreement. It catches same-sign 1.0-vs-100.0 divergence
that the opposite-sign contradiction check misses. `score_calibration` returns
`NOT_APPLICABLE` for an observation and maps the report status for a forecast. `score_staleness`
maps `None` to `UNMEASURED` and `expired` to 0. `score_regime` returns `DEFERRED_STAGE4` when the
artifact is absent, 10,000 when supported, and 0 when not supported.

For an `observation` claim, supply `model_calibration` with `status="NOT_APPLICABLE"` and
`score_bp=None`; it is not required and does not make the profile `PARTIAL`. For a `forecast` claim,
supply `model_calibration` from the `CalibrationReport`.

These are **ordinal engineering priors**, not probabilities. They are deliberately conservative and
must be validated by the calibration/abstention evidence, not by assertion. A claim with two
independent calibrated fresh sources has an aggregate of at least 9,000 (source-capped); a single-source
claim is capped at 6,000 and cannot meet the 7,000 floor.

---

## 9. Calibration in detail

### 9.1 Why a separate ledger

`icarus_engine/intuition_omega/calibration.py` already implements a prospective forecast ledger for
Intuition Ω. It is good prior art: it separates issuance from settlement, requires evidence, filters by
`received_at`, purges overlapping horizons, and reports Brier, log loss, ECE, drift, and a locked
baseline skill score. Stage 2 must not fork that math. It extracts the pure metric functions into
`icarus_engine/calibration_metrics.py` and adds an OMNIVISION claim ledger with an explicit
`known_at` clock and claim-family fields.

The extraction is behavior-preserving:

- `_ece` keeps its tie-preserving, approximately equal-population binning.
- `log_loss` keeps `max(1e-12, p)`.
- Brier stays the mean squared error.
- The existing `tests_engine/test_intuition_omega.py` suite remains the regression gate.
- `tests_engine/test_calibration_metrics.py` adds a parity test on a fixed row set.

### 9.2 Contracts

```python
@dataclass(frozen=True)
class ClaimForecastDraft:
    claim_id: str
    hypothesis_family_id: str
    episode_id: str
    forecast_kind: str                  # "binary" | "interval"
    probability: float | None          # binary only
    lower: float | None                # interval only
    upper: float | None                # interval only
    nominal_coverage: float | None     # interval only
    issued_at: int
    maturity_at: int
    evidence_ids: tuple[str, ...]
    policy_id: str
    regime_id: str | None
    execution_authorized: bool = False

@dataclass(frozen=True)
class ClaimForecast:
    forecast_id: str
    claim_id: str
    hypothesis_family_id: str
    episode_id: str
    forecast_kind: str
    probability: float | None
    lower: float | None
    upper: float | None
    nominal_coverage: float | None
    issued_at: int
    maturity_at: int
    known_at: int                      # engine-stamped at durable insert
    evidence_ids: tuple[str, ...]
    policy_id: str
    regime_id: str | None
    execution_authorized: bool = False
```

`ClaimForecast._build` is the private record constructor used by `record_forecast`:

```python
@classmethod
def _build(
    cls, *, claim_id: str, hypothesis_family_id: str, episode_id: str, forecast_kind: str,
    probability: float | None, lower: float | None, upper: float | None,
    nominal_coverage: float | None, issued_at: int, maturity_at: int, known_at: int,
    evidence_ids: tuple[str, ...], policy_id: str, regime_id: str | None,
) -> "ClaimForecast": ...
```

`draft_fields(draft)` and `resolution_fields(draft)` are private mappings from a draft to the recorded
field set; `_insert_forecast`, `_insert_resolution`, and `_require_forecast` are private SQL helpers.
`ClaimResolution._build` is the private resolution constructor used by `record_resolution`. None of
these helpers is a public interface, and no public method accepts a caller-supplied `known_at`.

Validation highlights:

- `ClaimForecastDraft` has no `known_at`. A live caller cannot supply a knowledge time, so it cannot
  backdate one. `ClaimForecast` is created only by `record_forecast`; Stage 2 has no historical
  forecast path.
- `forecast_kind` in `{"binary","interval"}`; binary has exactly `probability` and no interval fields;
  interval has `lower <= upper`, `0 <= lower <= upper <= 1`, `0 < nominal_coverage < 1`, and no
  `probability`.
- `hypothesis_family_id` and `episode_id` are non-empty. An episode is one independent
  decision/outcome unit; multiple forecasts that share an `episode_id` count once toward
  `minimum_independent_episodes`, even if their horizons differ.
- `issued_at < maturity_at`; `known_at < maturity_at` (a forecast known at or after maturity is
  retrospective and rejected); `known_at >= issued_at`.
- `evidence_ids` non-empty and unique; `policy_id` non-empty; `regime_id` optional but non-empty when
  present.
- `execution_authorized is False`.
- `forecast_id` is `_digest` of the recorded body excluding `forecast_id`.

```python
@dataclass(frozen=True)
class ClaimResolutionDraft:
    forecast_id: str
    observed_at: int
    label: int | None          # binary: 0 or 1
    value: float | None        # interval: observed value
    evidence_ids: tuple[str, ...]
    execution_authorized: bool = False

@dataclass(frozen=True)
class ClaimResolution:
    forecast_id: str
    observed_at: int
    known_at: int
    label: int | None
    value: float | None
    evidence_ids: tuple[str, ...]
    execution_authorized: bool = False
```

A directly constructed `ClaimForecast` or `ClaimResolution` is inert: the ledger's insert helpers are
private and accept only records produced by `record_forecast`/`record_resolution`, so a forged
`known_at` cannot enter the calibration report.

`ClaimResolution._build(*, forecast_id, observed_at, known_at, label, value, evidence_ids)` is private
to `record_resolution` and computes the frozen record. Validation: `observed_at >=
forecast.maturity_at` (checked at record time against the stored forecast), `known_at >= observed_at`,
binary has `label in (0,1)`, interval has a finite `value`, evidence non-empty, and authority false. `record_resolution` also checks the resolution shape against the stored
forecast's `forecast_kind`: a binary forecast rejects an interval value, and an interval forecast
rejects a label.

The ledger enforces prospective ordering against the declared maturity and the engine-stamped
knowledge time. It cannot prove the semantic issuance time if a caller lies about `issued_at`;
authenticated issuance belongs to a later governed-ingest adapter. That limitation is recorded, not
hidden.

### 9.3 Ledger

**Tables:**

```sql
CREATE TABLE IF NOT EXISTS omnivision_calibration_forecasts (
    forecast_id TEXT PRIMARY KEY,
    claim_id TEXT NOT NULL,
    hypothesis_family_id TEXT NOT NULL,
    episode_id TEXT NOT NULL,
    forecast_kind TEXT NOT NULL,
    issued_at INTEGER NOT NULL,
    maturity_at INTEGER NOT NULL,
    known_at INTEGER NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_omnivision_calibration_known
ON omnivision_calibration_forecasts(hypothesis_family_id, known_at, maturity_at);
CREATE INDEX IF NOT EXISTS idx_omnivision_calibration_episode
ON omnivision_calibration_forecasts(hypothesis_family_id, episode_id);

CREATE TABLE IF NOT EXISTS omnivision_calibration_resolutions (
    forecast_id TEXT PRIMARY KEY,
    observed_at INTEGER NOT NULL,
    known_at INTEGER NOT NULL,
    payload_json TEXT NOT NULL
);
```

Both tables get `BEFORE UPDATE`/`BEFORE DELETE` triggers that `RAISE(ABORT, ...)`. A resolution is
inserted once; a second resolution for the same forecast with a different payload is rejected. The
live forecast insert is idempotent for a byte-equivalent payload and rejects a differing payload for
the same `forecast_id`. Stage 2 has no historical insert path.

**Engine stamping:** `CalibrationLedger(db_path, *, clock)` owns its clock; no method accepts a
caller clock.

```python
def record_forecast(self, draft: ClaimForecastDraft) -> ClaimForecast:
    now = self.clock.now()
    _time(now, "clock.now")
    if not (draft.issued_at <= now < draft.maturity_at):
        raise ValueError("retrospective_forecast")
    recorded = ClaimForecast._build(
        **draft_fields(draft),
        known_at=now,
    )
    self._insert_forecast(recorded)
    return recorded

def record_resolution(self, draft: ClaimResolutionDraft) -> ClaimResolution:
    forecast = self._require_forecast(draft.forecast_id)
    if draft.observed_at < forecast.maturity_at:
        raise ValueError("premature_resolution")
    now = self.clock.now()
    if now < draft.observed_at:
        raise ValueError("resolution knowledge precedes observation")
    recorded = ClaimResolution._build(
        **resolution_fields(draft),
        known_at=now,
    )
    self._insert_resolution(recorded)
    return recorded
```

A live draft never carries a knowledge time. `record_forecast` stamps `known_at` with the ledger's
own clock at the durable insert and rejects a draft whose declared maturity has already passed. Stage
2 has no path that accepts a past `known_at`; backdating is a test failure, not a convention. A caller
can construct a ledger with a different clock only by constructing a different trusted context; the
assessment does not accept one from the claim caller.

### 9.4 `CalibrationPolicy`

```python
@dataclass(frozen=True)
class CalibrationPolicy:
    policy_id: str
    version: int
    minimum_resolved: int = 60
    minimum_independent_episodes: int = 20
    ece_tolerance: float = 0.05
    coverage_tolerance: float = 0.05
    drift_delta: float = 0.05
    minimum_brier_skill: float = 0.0
    baseline_probability: float | None = None
```

Validation: `minimum_resolved >= 1`, `minimum_independent_episodes >= 1`, tolerances in `(0,1)`,
`minimum_brier_skill` finite, and baseline probability in `[0,1]` when present. These defaults are
initial engineering thresholds, not universal truths. The audit must include a sensitivity check at
0.03/0.05/0.10; a policy whose abstention decision flips across that range is recorded as brittle.

### 9.5 Report

```python
@dataclass(frozen=True)
class RegimeCalibration:
    regime_id: str
    sample_count: int
    independent_episode_count: int
    status: str
    reason: str
    brier: float | None
    log_loss: float | None
    ece: float | None
    realized_coverage: float | None
    coverage_error: float | None
    execution_authorized: bool = False

@dataclass(frozen=True)
class CalibrationReport:
    report_id: str
    policy_id: str
    policy_version: int
    hypothesis_family_id: str
    forecast_kind: str
    as_of: int
    sample_count: int
    independent_episode_count: int
    purged_overlaps: int
    brier: float | None
    log_loss: float | None
    ece: float | None
    brier_skill: float | None
    nominal_coverage: float | None
    realized_coverage: float | None
    coverage_error: float | None
    mean_interval_width: float | None
    drift_delta: float | None
    abstention_count: int | None
    opportunity_count: int | None
    abstention_since: int | None
    abstention_rate: float | None
    regime_breakdown: tuple[tuple[str, "RegimeCalibration"], ...]
    status: str
    reason: str
    execution_authorized: bool = False
```

`abstention_count` and `opportunity_count` are both `None` or both non-negative integers with
`abstention_count <= opportunity_count`; `abstention_since` is `None` or in `[0, as_of]` and is part
of the report identity; `abstention_rate` is derived and never a separate input.
`CalibrationReport.__post_init__` rejects inconsistent counts or a rate that is not
`abstention_count / opportunity_count` (exact within `1e-12`). The report's
`hypothesis_family_id` is part of its identity; a report cannot certify a different family.

`calibration_report(ledger, *, hypothesis_family_id, as_of, policy, forecast_kind, regime_id=None,
abstention_stats: tuple[int, int] | None = None, abstention_since: int | None = None)`:

1. Read forecasts for `hypothesis_family_id` with `known_at <= as_of` and `maturity_at <= as_of`; read
   their resolutions with `known_at <= as_of`. A different family is never included.
2. Require `resolution.known_at > forecast.known_at`; a forecast and its outcome recorded at the same
   instant have no prospective lead and are rejected.
3. Sort by `(issued_at, forecast_id)`; purge an observation whose `issued_at` is before the previous
   selected forecast's `maturity_at`. Count purged overlaps. Purge within the family only.
4. `independent_episode_count = len({forecast.episode_id for forecast in selected})`. If fewer than
   `minimum_resolved` or `minimum_independent_episodes`, return `status="INSUFFICIENT_SAMPLE"` with the
   available metrics as diagnostics (never `CALIBRATED`).
5. Compute the metrics for the forecast kind. Binary: Brier, log loss, ECE, Brier skill. Interval:
   realized coverage, coverage error, mean width.
6. Drift: split the selected rows in half by issuance order; compute the metric delta (Brier for
   binary, coverage error for interval). If `drift_delta > policy.drift_delta`, `status="DRIFT"`.
7. Attach `abstention_since` unchanged from the caller; it is the lower bound used for
   `abstention_count/opportunity_count`, so the denominator window is reconstructible from the report.
8. Apply only the gates that exist for the forecast kind. Binary: if `ece > ece_tolerance`, or if
   `brier_skill is not None` and `brier_skill < minimum_brier_skill`, `status="OUT_OF_TOLERANCE"`.
   Interval: if `abs(coverage_error) > coverage_tolerance`, `status="OUT_OF_TOLERANCE"`.
9. Else `status="CALIBRATED"`.
10. `regime_id` restricts the top-level metrics to that regime and is recorded in the report;
   `regime_breakdown` always recomputes the same report for every `regime_id` present. A regime with
   too few rows is `INSUFFICIENT_SAMPLE` without downgrading the overall report.
11. `abstention_stats` is `(abstained, total)` from `AssessmentLedger.abstention_stats` (or `None`).
    The report records both counts; `abstention_rate` is `abstained / total` when `total > 0`,
    otherwise `None`. It is never inferred from the calibration ledger and never accepted as a bare
    float.

The report is immutable. Changing a threshold creates a new `policy_id`/`version` and a new report; it
never edits an existing report.

### 9.6 Calibration tests

- A live draft recorded at or after its declared maturity is rejected (`retrospective_forecast`).
- A live draft has no `known_at`; the recorded forecast's `known_at` equals the ledger's injected
  clock, and no public method accepts a different clock.
- A `ClaimForecast` cannot be built by a caller with a past `known_at`; only `record_forecast` exists.
- A resolution recorded before maturity is rejected.
- A resolution known after `as_of` is excluded.
- A forecast known after `as_of` is excluded even if its `issued_at` is earlier.
- Fewer than the minimum resolved or independent count returns `INSUFFICIENT_SAMPLE`.
- `score_calibration` returns 10,000 for `CALIBRATED`, 0 for `DRIFT`/`OUT_OF_TOLERANCE`, and `None`
  for `UNMEASURED`/`INSUFFICIENT_SAMPLE`.
- `abstention_stats` produces a report whose `abstention_count`, `opportunity_count`, and
  `abstention_rate` agree; a bare float is not accepted.
- A perfectly calibrated binary set returns `CALIBRATED`; a deliberately miscalibrated set returns
  `OUT_OF_TOLERANCE`.
- A calibrated family does not certify an unrelated family; the latter returns
  `INSUFFICIENT_SAMPLE`.
- 60 resolved forecasts across 20 episodes meets the sample minimums; the same rows across 19
  episodes return `INSUFFICIENT_SAMPLE`.
- Two forecasts sharing an `episode_id` count once toward `independent_episode_count`.
- A drift set returns `DRIFT`, not `CALIBRATED`.
- An interval set with realized coverage inside tolerance returns `CALIBRATED`; outside tolerance
  returns `OUT_OF_TOLERANCE`.
- Overlapping horizons are purged and counted.
- A regime breakdown with too few rows is `INSUFFICIENT_SAMPLE` for that regime and does not downgrade
  the overall report.
- `execution_authorized=True` is rejected.
- The extracted `_ece` parity test passes.

---

## 10. Staleness and half-life in detail

### 10.1 Why a policy registry

Stage 1 stores `freshness_policy` as free text (`S1-CAP-004`). Stage 2 does not change the Stage 1
field; it maps the label to a registered policy. An unknown label resolves to `None` and the assessment
abstains with `freshness_policy_unknown`. This is the fail-closed mitigation for the free-text residual.
It does not close `S1-CAP-004`; the field remains free text and is still not a closed vocabulary.

### 10.2 Contracts

```python
@dataclass(frozen=True)
class FreshnessPolicy:
    policy_id: str
    version: int
    half_life_seconds: int | None
    max_age_seconds: int | None
    anchor: str
    revision_resets: bool
    durable_until_superseded: bool = False
    rationale: str = ""

    def __post_init__(self) -> None:
        _text(self.policy_id, "policy_id")
        if type(self.version) is not int or self.version <= 0:
            raise ValueError("version must be positive")
        if self.half_life_seconds is not None:
            _positive_int(self.half_life_seconds, "half_life_seconds")
        if self.max_age_seconds is not None:
            _positive_int(self.max_age_seconds, "max_age_seconds")
        if self.anchor not in FRESHNESS_ANCHORS:
            raise ValueError("unsupported freshness anchor")
        if type(self.revision_resets) is not bool:
            raise ValueError("revision_resets must be boolean")
        if type(self.durable_until_superseded) is not bool:
            raise ValueError("durable_until_superseded must be boolean")
        if self.half_life_seconds is None and self.max_age_seconds is None:
            if not self.durable_until_superseded:
                raise ValueError("an unbounded policy must be durable_until_superseded")
        elif self.durable_until_superseded:
            raise ValueError("a bounded policy cannot claim durable_until_superseded")
        _text(self.rationale, "rationale")
```

`half_life_seconds=None` means no exponential decay; the evidence remains fresh until a revision or a
hard age bound. `max_age_seconds=None` means no age expiry for a durable, revision-aware fact. Both
`None` is legal only when `durable_until_superseded=True`; the flag makes the prose rule executable and
testable.

```python
@dataclass(frozen=True)
class StalenessAssessment:
    assessment_id: str
    policy_id: str | None
    anchor_at: int
    decision_at: int
    age_seconds: int
    freshness_bp: int | None
    state: str
    execution_authorized: bool = False
```

`assess_staleness(policy: FreshnessPolicy | None, *, anchor_at: int, decision_at: int,
revised_at: int | None = None) -> StalenessAssessment`:

1. If `policy is None`, return `state="unknown"`, `freshness_bp=None`, `policy_id=None`.
2. Reject `decision_at < anchor_at` (`negative_age`).
3. If `policy.revision_resets` and `revised_at is not None`, `anchor_at = max(anchor_at, revised_at)`.
4. `age = decision_at - anchor_at`.
5. If `max_age_seconds is not None` and `age >= max_age_seconds`, return `state="expired"`,
   `freshness_bp=0` (hard bound overrides half-life).
6. If `half_life_seconds is None`, `freshness_bp=10_000` and `state="fresh"`.
7. Else `freshness_bp = round(10_000 * 0.5 ** (age / half_life_seconds))`; state:
   `fresh` if `>= 8_000`, `aging` if `>= 2_500`, `stale` if `> 0`, `expired` if `0`.

The state is derived only from freshness and the hard bound, not from a second independent timeout.

`select_freshness_anchor(policy, *, valid_from, recorded_at, observed_at, available_at, known_at)` is the
single anchor-selection rule:

- `valid_from` → `capability.valid_from`;
- `known_at` → the latest observation's `stamp.known_at`, or `capability.recorded_at` if there is no
  observation;
- `observed_at` → the latest observation's `observed_at`;
- `available_at` → the latest observation's `available_at`;
- a selected observation anchor of `None` raises `no_anchor_observation`; it never silently falls back
  to `valid_from`.

The "latest observation" is deterministic: order by
`(observed_at, available_at, known_at, observation.id)` and take the last. The assessment passes the
anchor source's observations; a policy's declared anchor is therefore honored, not merely validated.

### 10.3 Registry

```python
class FreshnessPolicyRegistry:
    def register(self, policy: FreshnessPolicy) -> str: ...
    def resolve(self, policy_id: str) -> FreshnessPolicy | None: ...
    def labels(self) -> tuple[str, ...]: ...
```

- Duplicate `policy_id` with a different fingerprint rejects; an identical re-registration is
  idempotent.
- `labels()` is sorted and deterministic.
- `FreshnessPolicyRegistry.default()` registers the reference policies below. They are explicit
  engineering examples with rationales, not provider claims and not silent defaults. `until_superseded`
  is the only Stage 1 label Stage 2 maps automatically; a Stage 5 adapter may map a domain label to one
  of the other exact ids.

| `policy_id` | Half-life | Max age | Anchor | Revision resets | Durable | Rationale |
| --- | --- | --- | --- | --- | --- | --- |
| `until_superseded` | none | none | `valid_from` | yes | yes | A source-asserted capability state remains usable until a newer version or explicit expiry; a wall-clock timeout would fabricate a capability change |
| `intraday_quote` | 10 s | 60 s | `available_at` | yes | no | A quote is superseded by the next print or a revision; beyond a minute it is not decision-grade |
| `scheduled_release` | none | none | `available_at` | yes | yes | A scheduled release is durable until a correction or revision; the release time is the anchor |
| `filing_revision` | none | none | `valid_from` | yes | yes | A filing remains authoritative until a restatement; its effective date is the anchor |
| `analyst_opinion` | 30 d | 90 d | `available_at` | yes | no | An opinion decays as the analyst's information set ages; three months is a hard review bound |
| `forecast_horizon` | 14 d | 60 d | `valid_from` | no | no | A forecast's evidence ages with its horizon; the policy is a conservative default, not a horizon formula |
| `chain_state` | 12 s | 60 s | `observed_at` | yes | no | Chain state changes block by block; a minute-old view is stale for a decision |
| `session_bar` | 1 d | 2 d | `valid_from` | yes | no | A completed session bar is usable through the next session; two sessions is a hard bound |

- Every reference policy is covered by a table-driven test that pins its exact values and anchor.
- `until_superseded` stays fresh at a very large age, but only because `durable_until_superseded=True`;
  a fabricated unbounded policy without that flag is rejected.
- The audit may add more policies, but they must be registered with rationales and tested; they are not
  silent defaults.

### 10.4 Staleness tests

- `score_staleness` returns the assessment's `freshness_bp`, `None` for `unknown`, and 0 for
  `expired`.
- `age=0` → 10,000; `age=half_life` → 5,000; `age=2*half_life` → 2,500.
- `age=max_age` → `expired`, 0, even with a long half-life.
- `age=max_age-1` is not expired.
- A revision reset moves the anchor forward and increases freshness.
- `until_superseded` stays fresh at a very large age.
- An unknown policy returns `unknown`, not `fresh`.
- Negative age raises.
- A stale assessment never labels the underlying fact false; it only labels the evidence unusable for
  the current decision.
- Duplicate registry registration with a different rationale rejects.

---

## 11. Abstention in detail

### 11.1 Contracts

```python
@dataclass(frozen=True)
class SearchBurdenSummary:
    attempts_total: int
    distinct_configs: int
    correction_required: bool

@dataclass(frozen=True)
class RegimeSupport:
    regime_id: str
    policy_id: str
    as_of: int
    known_at: int
    supported: bool
    source_commit: str
    execution_authorized: bool = False

@dataclass(frozen=True)
class AbstentionPolicy:
    policy_id: str
    version: int
    minimum_independent_sources: int
    maximum_contradictions: int
    maximum_unresolved_contradictions: int
    require_calibrated: bool
    allow_staleness_states: tuple[str, ...]
    require_provenance_complete: bool
    require_search_correction_clear: bool
    allowed_intended_uses: tuple[str, ...]

@dataclass(frozen=True)
class AbstentionEvidence:
    decision_at: int
    intended_use: str
    admission_admitted: bool | None
    clock_admitted: bool | None
    confidence: ConfidenceProfile | None
    calibration: CalibrationReport | None
    staleness: StalenessAssessment | None
    provenance: ProvenanceAudit | None
    source_count: int
    independent_source_count: int
    contradiction_count: int
    unresolved_contradiction_count: int
    required_variables_present: bool | None
    regime_support: RegimeSupport | None
    search_burden: SearchBurdenSummary | None

@dataclass(frozen=True)
class AbstentionDecision:
    decision_id: str
    abstained: bool
    reasons: tuple[str, ...]
    primary_reason: str | None
    policy_id: str
    decision_at: int
    execution_authorized: bool = False
```

### 11.2 Evaluation order

`evaluate_abstention(evidence, policy)` checks, in the fixed `ABSTENTION_REASONS` order:

| Reason | Trigger |
| --- | --- |
| `execution_authority_requested` | `intended_use == "live_execution"` or any component authority flag is not `False` |
| `unsupported_intended_use` | `intended_use` not in `allowed_intended_uses` |
| `capability_not_admitted` | `admission_admitted is False` |
| `knowledge_time_violation` | `clock_admitted is not True` |
| `provenance_incomplete` | policy requires completeness and audit is `None` or not complete |
| `freshness_policy_unknown` | staleness is `None` or `state == "unknown"` |
| `stale_evidence` | staleness is not `None` and its state is not in `allow_staleness_states` |
| `confidence_unmeasured` | confidence is `None` or `status == "UNMEASURED"` |
| `confidence_below_floor` | confidence is not `None` and (its aggregate is `< confidence.minimum_bp` or its status is `BELOW_FLOOR`) |
| `insufficient_independent_sources` | `source_count < 2` and `independent_source_count < minimum` |
| `shared_upstream_only` | `source_count >= 2` but `independent_source_count < minimum` |
| `contradiction_budget_exceeded` | either contradiction count exceeds its maximum |
| `calibration_unmeasured` | policy requires calibration and report is `None` or `UNMEASURED` |
| `calibration_insufficient_sample` | report status `INSUFFICIENT_SAMPLE` |
| `calibration_out_of_tolerance` | report status `OUT_OF_TOLERANCE` |
| `calibration_drift` | report status `DRIFT` |
| `search_burden_unmeasured` | policy requires a correction check and burden is `None` |
| `search_correction_required` | burden is not `None` and `correction_required` is true |
| `missing_required_variable` | `required_variables_present is False` |
| `regime_outside_support` | `regime_support is not None` and `regime_support.supported is False` |

`abstained = bool(reasons)`; `primary_reason = reasons[0] if reasons else None`; `reasons` is sorted by
the tuple order, not by detection order. `decision_id` is `_digest` over the sorted body. A policy
failure returns a decision; only malformed types/values raise.

### 11.3 Fail-closed defaults

`DEFAULT_ABSTENTION_POLICY` (the forecast default; `research_strict_v1`):

```python
AbstentionPolicy(
    policy_id="research_strict_v1",
    version=1,
    minimum_independent_sources=2,
    maximum_contradictions=0,
    maximum_unresolved_contradictions=0,
    require_calibrated=True,
    allow_staleness_states=("fresh",),
    require_provenance_complete=True,
    require_search_correction_clear=True,
    allowed_intended_uses=("research_evidence", "research_note"),
)
```

`DEFAULT_OBSERVATION_ABSTENTION_POLICY` is `research_strict_observation_v1`, version 1: the same
values as `research_strict_v1` except `require_calibrated=False`. It exists because an observation has
no forecast calibration to measure; without it, every observation claim would abstain on a component
that does not apply. It does not relax any other gate.

`PolicyRegistry.approved_defaults()` registers exactly this closed table; any other id/version is
unknown and raises:

| Kind | Policy id | Version | Values |
| --- | --- | --- | --- |
| confidence | `observation_v1` | 1 | `claim_kind="observation"`; required dimensions `source`, `timing`, `entity_resolution`, `transformation`, `cross_source_agreement`, `staleness`; `minimum_bp=7000`; `aggregation="min_load_bearing_v1"`; `agreement_tolerance=0.05` |
| confidence | `forecast_v1` | 1 | the observation tuple plus `model_calibration`; otherwise identical |
| abstention | `research_strict_v1` | 1 | the `DEFAULT_ABSTENTION_POLICY` value above |
| abstention | `research_strict_observation_v1` | 1 | the same, `require_calibrated=False` |
| calibration | `calibration_v1` | 1 | `minimum_resolved=60`, `minimum_independent_episodes=20`, `ece_tolerance=0.05`, `coverage_tolerance=0.05`, `drift_delta=0.05`, `minimum_brier_skill=0.0`, `baseline_probability=None` |

A policy is data, not a claim-controlled override: `EpistemicAssessment` records the abstention and
confidence policy id/version actually selected. `PolicyRegistry` selects by the exact `(id, version)`
pair; it does not silently take the latest version, and a permissive test policy is never in
`approved_defaults()`.

`ConfidencePolicy.minimum_bp` is the **sole** confidence-floor owner. The abstention engine consumes
`confidence.status` and `confidence.aggregate_bp`; it does not keep a second floor that could drift.
The strict default allows only `fresh` evidence; a policy that allows `aging` must also explain why
its lower freshness score still clears the confidence floor.

Stage 2's default research policy requires two independent sources. A single primary source can be
admissible evidence, but it abstains from `RESEARCH_READY` under `research_strict_v1`; a later policy
may relax that only with evidence. This is a deliberate conservative choice, not an accident of the
agreement score.

`AbstentionPolicy.__post_init__` requires non-empty `policy_id`/`allowed_intended_uses`, a positive
`version`, non-negative `minimum_independent_sources` and contradiction maxima, and
`allow_staleness_states` to be a non-empty subset of `STALENESS_STATES`. `AbstentionEvidence`
requires non-negative counts with `independent_source_count <= source_count`; malformed values raise,
while a valid but unhealthy package returns a decision.

`RegimeSupport.__post_init__` requires non-empty `regime_id`/`policy_id`/`source_commit`, non-negative
`as_of`/`known_at`, `as_of <= known_at`, and `execution_authorized is False`. `ClaimRequest` additionally
requires `known_at <= decision_at`; a future regime artifact is a malformed request, not silent
support.

### 11.4 Abstention tests

One test per reason, each with all other inputs healthy, asserting the exact reason and
`primary_reason`. Additional tests:

- multiple reasons produce the declared order, not insertion order;
- no reasons produce `abstained=False`, `primary_reason=None`;
- `intended_use="live_execution"` abstains without raising;
- an unmeasured policy component abstains rather than defaulting to healthy;
- `PolicyRegistry.approved_defaults()` contains exactly the five rows above, rejects an unknown
  `(policy_id, version)`, and selects `research_strict_observation_v1` only for an observation claim;
- an otherwise healthy observation with `research_strict_observation_v1` reaches `RESEARCH_READY`
  without a calibration report, while the same evidence under `research_strict_v1` abstains with
  `calibration_unmeasured`;
- `AbstentionDecision(execution_authorized=True)` raises;
- the decision is immutable and `decision_id` is deterministic across reordered inputs.

---

## 12. Assessment composition

### 12.1 Request and result

The assessment does not accept a caller-assembled confidence profile or a caller-supplied substrate
handle set. It accepts one sealed trusted context and a claim request, then derives the profile,
independence, provenance audit, staleness, calibration, search burden, coverage, and contradictions
itself. There is no `dimensions` argument to forge, no caller-supplied `complete=True` audit, and no
clock, registry, ledger, known-node set, or policy object in the request.

```python
@dataclass(frozen=True)
class PolicyRegistry:
    """Approved policies only; production callers select ids, not policy objects."""
    def confidence(self, policy_id: str, version: int) -> ConfidencePolicy: ...
    def abstention(self, policy_id: str, version: int) -> AbstentionPolicy: ...
    def calibration(self, policy_id: str = "calibration_v1", version: int = 1) -> CalibrationPolicy: ...
    @classmethod
    def approved_defaults(cls) -> "PolicyRegistry": ...

@dataclass(frozen=True)
class TrustedAssessmentContext:
    clock: Clock
    capabilities: SourceCapabilityRegistry
    trials: TrialLedger
    provenance: ProvenanceDAG
    known_nodes: KnownNodeStore
    calibration: CalibrationLedger
    assessments: AssessmentLedger
    freshness: FreshnessPolicyRegistry
    policies: PolicyRegistry
    _seal: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._seal is not _CONTEXT_SEAL:
            raise ValueError("TrustedAssessmentContext must be built by build_context")

def build_context(db_dir: str | Path) -> TrustedAssessmentContext:
    """Production entry point: SystemClock, approved policies, one assessment boundary."""
    ...

def _build_test_context(db_dir: str | Path, *, clock: Clock) -> TrustedAssessmentContext:
    """Private test-only builder; not exported from the package."""
    ...

class TrustedIngest:
    """The only writer used by production ingest; tests use the same API with a FixedClock context."""
    def __init__(self, context: TrustedAssessmentContext) -> None: ...
    def observe(self, observation: Observation) -> "KnownObservation": ...
    def record_node(self, node_id: str) -> int: ...
    def register_capability(self, capability: SourceCapability) -> None: ...
    def record_trial(self, trial) -> None: ...
    def record_forecast(self, draft: ClaimForecastDraft) -> ClaimForecast: ...
    def record_resolution(self, draft: ClaimResolutionDraft) -> ClaimResolution: ...

Production code calls `build_context`; tests call the private `_build_test_context` with a
`FixedClock`. No public function accepts a clock, and `assess_claim` has no clock, registry, ledger,
known-node set, or policy-object parameter. The test builder is not exported from the package.

@dataclass(frozen=True)
class KnownObservation:
    observation: Observation
    stamp: KnowledgeStamp
    _seal: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._seal is not _KNOWN_OBSERVATION_SEAL:
            raise ValueError("KnownObservation must be created by TrustedIngest.observe")
        if self.stamp.observed_at != self.observation.observed_at:
            raise ValueError("observation/stamp observed_at mismatch")
        if self.stamp.available_at != self.observation.available_at:
            raise ValueError("observation/stamp available_at mismatch")

@dataclass(frozen=True)
class EvidenceSource:
    capability: SourceCapability
    provenance_node_id: str
    observations: tuple[KnownObservation, ...]

@dataclass(frozen=True)
class EvidencePackage:
    claim_entity: str | None
    required_variables: tuple[str, ...]
    anchor_source_id: str
    sources: tuple[EvidenceSource, ...]

class TrustedEvidenceBuilder:
    """Builds an admitted, claim-relevant package; assess_claim re-validates it."""
    def __init__(self, context: TrustedAssessmentContext) -> None: ...
    def build(
        self, *, claim_entity: str | None, required_variables: tuple[str, ...],
        anchor_source_id: str, source_ids: tuple[str, ...],
        source_nodes: tuple[tuple[str, str], ...],
        admission_request: AdmissionRequest, decision_at: int,
    ) -> EvidencePackage: ...

@dataclass(frozen=True)
class ClaimRequest:
    claim_id: str
    claim_kind: str
    forecast_kind: str | None
    decision_at: int
    intended_use: str
    admission_request: AdmissionRequest
    timing_semantic: str
    timing_requirement: TimingRequirement
    evidence: EvidencePackage
    trial_family_id: str
    hypothesis_family_id: str | None
    provenance_claim_node_id: str
    confidence_policy_id: str
    confidence_policy_version: int
    abstention_policy_id: str
    abstention_policy_version: int
    abstention_since: int | None = None
    regime_support: RegimeSupport | None = None
```

Validation:

- `claim_kind` is in `CLAIM_KINDS`; a forecast has `forecast_kind` in `{"binary","interval"}` and a
  non-empty `hypothesis_family_id`; an observation has `forecast_kind=None` and
  `hypothesis_family_id=None`; `decision_at` is non-negative; `intended_use` matches
  `admission_request.intended_use`;
- `evidence` is non-empty; its anchor is one of its sources; source ids are unique; every source has
  a non-empty `provenance_node_id` and observations; every observation entity matches
  `evidence.claim_entity` when that is not `None`; every observation variable is in
  `required_variables`; `admission_request.entity` equals
  `evidence.claim_entity` (both `None` or both the same non-empty entity);
- `required_variables` is non-empty and unique; `provenance_claim_node_id` is non-empty;
- `confidence_policy_id` and `abstention_policy_id` are non-empty and `*_policy_version` is positive;
  `assess_claim` resolves the `(id, version)` pair in `context.policies` and raises on an unknown
  pair before evaluation. A claim cannot pass a policy object;
- `abstention_since` is absent or in `[0, decision_at]`; it bounds the calibration report's
  abstention-rate window;
- `regime_support` is absent, or satisfies `as_of <= known_at <= decision_at`;
- every authority flag is exactly `False`.

A caller can construct `ClaimRequest` directly, but it carries no clock, registry, ledger, known-node
set, or policy object. The only trust-bearing input it carries is `EvidencePackage`; `assess_claim`
re-resolves every source capability with `knowledge_of`, re-evaluates admission for every source, and
re-gates every observation. A directly built package is therefore checked, not trusted.

`TrustedEvidenceBuilder.build` takes one `(source_id, provenance_node_id)` pair per source, rejects a
missing or duplicate source/node, and refuses a node that is not known and visible at `decision_at`
or is not the claim node or its ancestor. `assess_claim` repeats that binding check rather than
trusting the builder; a direct `EvidencePackage` with an unbound source is rejected.

`assess_claim(context, request)`:

1. Validate the context seal/authority and the request. Select `confidence_policy =
   context.policies.confidence(request.confidence_policy_id, request.confidence_policy_version)` and
   `abstention_policy = context.policies.abstention(request.abstention_policy_id,
   request.abstention_policy_version)`; an unknown pair raises before any evaluation.
2. Resolve the anchor and every evidence source with
   `context.capabilities.knowledge_of(source.capability.source_id, request.decision_at)`. If any is
   `None`, `capability_missing = True`; if a resolved `capability_id` differs from the package's id,
   the request is a knowledge-time violation. The anchor's resolved record supplies its capability and
   `recorded_at`.
3. Gate every `KnownObservation` with `evaluate_clock`; collect `evidence_clocks` and
   `evidence_known = all(clock.admitted)`. `clock_admitted = not capability_missing and evidence_known`.
4. Re-evaluate `evaluate_admission` for **every** known evidence source with
   `request.admission_request`. Start with `source_binding_missing=False`. Only admitted sources count toward `source_count`, independence,
   agreement, and coverage. If the anchor is known, its decision is `admission`; if any known source
   is unadmitted, `admission_admitted=False`. If the anchor is unknown, `admission=None` and
   `admission_admitted=None`, so `knowledge_time_violation` is the primary reason rather than a
   spurious admission failure.
   Bind every source to the claim: `source.provenance_node_id` must be in
   `context.known_nodes.known_set_at(decision_at)`, visible in
   `context.provenance.view_at(decision_at)`, and either equal to `provenance_claim_node_id` or its
   ancestor in `context.provenance.ancestors_at(provenance_claim_node_id, decision_at)` (or carry raw
   evidence). A source that fails this check is not admitted and
   sets `source_binding_missing=True`.
5. `provenance = audit_provenance(context.provenance, request.provenance_claim_node_id,
   decision_at=request.decision_at,
   known_node_ids=context.known_nodes.known_set_at(request.decision_at))`.
   If `source_binding_missing`, replace it with `complete=False` and
   `blocking_reasons=provenance.blocking_reasons + ("source_not_on_claim_path",)`.
6. `search_burden = context.trials.search_burden_known_at(request.trial_family_id,
   request.decision_at)`; convert the dict to `SearchBurdenSummary`.
7. For a forecast, `calibration = calibration_report(context.calibration, *,
   hypothesis_family_id=request.hypothesis_family_id, as_of=request.decision_at,
   policy=context.policies.calibration(), forecast_kind=request.forecast_kind,
   abstention_stats=context.assessments.abstention_stats(
       as_of=request.decision_at, claim_kind="forecast",
       hypothesis_family_id=request.hypothesis_family_id,
       since=request.abstention_since),
   abstention_since=request.abstention_since)`. For an observation, `calibration = None`.
8. If the anchor capability is known, resolve `freshness_policy =
   context.freshness.resolve(anchor.freshness_policy)`. If it is `None`, `staleness =
   assess_staleness(None, anchor_at=request.decision_at, decision_at=request.decision_at)` (state
   `unknown`). Otherwise set `anchor_at = select_freshness_anchor(freshness_policy,
   capability=anchor, observations=anchor_source.observations)` and `staleness =
   assess_staleness(freshness_policy, anchor_at=anchor_at, decision_at=request.decision_at)`. The
   policy's declared `anchor` selects `valid_from`, `known_at`, `observed_at`, or `available_at`;
   `assess_claim` never hardcodes `valid_from`.
9. `groups = independence_groups(tuple(source.capability for source in admitted_sources),
   context.provenance, request.provenance_claim_node_id, decision_at=request.decision_at)`;
   `source_count = len(admitted_sources)`; `independent_source_count = len(groups)`.
10. Build `world_state = WorldStateGraph(admitted observations)`. `coverage =
    world_state.coverage(request.evidence.required_variables, request.decision_at)`;
    `required_variables_present = not coverage["missing"]`. `contradictions =
    world_state.contradictions(request.decision_at)`; `contradiction_count = len(contradictions)`;
    `unresolved_contradiction_count = len(contradictions)` because Stage 2 has no
    contradiction-resolution ledger. `dispersion_count = agreement_dispersion(admitted_sources,
    groups, tolerance=confidence_policy.agreement_tolerance)`.
11. Build the eight `DimensionScore`s with the scorers from the derived evidence;
    `score_agreement` receives `contradiction_count`, `unresolved_contradiction_count`, and
    `dispersion_count`. If the anchor capability is missing, do not fabricate a profile:
    `confidence = None`. Otherwise `confidence = build_confidence_profile(...)`.
12. `evaluate_abstention(...)` with the derived evidence, counts, staleness, calibration, provenance,
    search burden, required variables, regime artifact, and `clock_admitted`.
13. `status = "ABSTAINED" if abstention.abstained else "RESEARCH_READY"`.
14. Build `EpistemicAssessment`; `context.assessments.record(assessment)`; return it.

```python
@dataclass(frozen=True)
class EpistemicAssessment:
    assessment_id: str
    claim_id: str
    claim_kind: str
    hypothesis_family_id: str | None
    decision_at: int
    intended_use: str
    capability_id: str | None
    capability_known_at: int | None
    admission: AdmissionDecision | None
    capability_clock: ClockDecision
    evidence_clocks: tuple[ClockDecision, ...]
    confidence: ConfidenceProfile | None
    staleness: StalenessAssessment | None
    calibration: CalibrationReport | None
    provenance: ProvenanceAudit | None
    search_burden: SearchBurdenSummary | None
    abstention: AbstentionDecision
    status: str                  # "RESEARCH_READY" | "ABSTAINED"
    confidence_policy_id: str
    confidence_policy_version: int
    abstention_policy_id: str
    abstention_policy_version: int
    research_only: bool = True
    execution_authorized: bool = False
```

`assessment_id` is `_digest` over the body excluding `assessment_id`. The assessment embeds both policy
ids and versions, so a later policy change is visible and does not rewrite history. `RESEARCH_READY` is
**research-only**; it is not integration-ready and never authorizes execution.

### 12.2 Assessment ledger

The assessment is a recorded result, not only a return value. `AssessmentLedger` is append-only:

```sql
CREATE TABLE IF NOT EXISTS omnivision_assessments (
    assessment_id TEXT PRIMARY KEY,
    claim_id TEXT NOT NULL,
    claim_kind TEXT NOT NULL,
    hypothesis_family_id TEXT,
    decision_at INTEGER NOT NULL,
    known_at INTEGER NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_omnivision_assessment_known
ON omnivision_assessments(known_at, claim_kind, hypothesis_family_id, status);
```

```python
class AssessmentLedger:
    def __init__(self, db_path: str | Path, *, clock: Clock) -> None: ...
    def record(self, assessment: EpistemicAssessment) -> None: ...
    def get(self, assessment_id: str) -> EpistemicAssessment | None: ...
    def abstention_stats(
        self, *, as_of: int, claim_kind: str, hypothesis_family_id: str | None = None,
        since: int | None = None,
    ) -> tuple[int, int]: ...
```

`AssessmentLedger(clock)`:

- `record(assessment)` stamps `known_at` with the engine clock, requires
  `known_at >= assessment.decision_at`, writes once, and is idempotent for a byte-equivalent payload;
  a differing payload for the same `assessment_id` is rejected;
- `get(assessment_id)` returns the stored assessment or `None`;
- `abstention_stats(*, as_of, claim_kind, hypothesis_family_id=None, since=None)` returns
  `(abstained, total)` using `known_at <= as_of`, an optional `hypothesis_family_id` filter, and an
  optional `decision_at >= since`; it is the only source of the `CalibrationReport.abstention_rate`
  numerator and denominator;
- `BEFORE UPDATE`/`BEFORE DELETE` triggers raise `ABORT`.

The ledger stores the canonical payload, including the confidence profile and all optional components.
Reopening the same database reproduces the same assessment by `assessment_id`; it is not a cache.

### 12.3 Calibration abstention rate

`calibration_report(...)` does not accept a bare `abstention_rate`. It accepts
`abstention_stats: tuple[int, int] | None`, the counts returned by `AssessmentLedger.abstention_stats`.
The report records `abstention_count` and `opportunity_count`; the rate is `abstained / total` when
total is positive, otherwise `None`. A caller cannot pass a plausible float with no denominator. The
report's `as_of` bounds the upper end of the window, and the caller records the optional `since` bound
in the report's `reason` when one is used.

---

## 13. Tasks

### Task 0: Preconditions and execution gate

**Files:** none (verification only)

- [ ] **Step 1: Confirm the Stage 1 authority.** Read `docs/audits/2026-09-24-omnivision-v2-stage1-trust-substrate-audit.md` §2.3 and §9; confirm `verdict=GO_STAGE2_PLAN`, `verdict_source_run=47250869927`, `stage1_code_head=4e69d1d8`, `last_matrix_verified_head=8e75a807`.
- [ ] **Step 2: Confirm the worktree.** `git status --porcelain` must be empty. If this plan and the `.icarus_loop/state.json` pointer are still uncommitted, commit exactly those two paths as the plan checkpoint and record the commit; do not start Task 1 with unrelated changes.
- [ ] **Step 3: Confirm the execution gate.** The user must explicitly authorize Stage 2. Without that authorization, stop after the plan; do not create Task 1 files.
- [ ] **Step 4: Confirm no collision.** Check the coordination bus `coordination/collisions.json` and the Stage 2 target paths in §5.
- [ ] **Step 5: Baseline.** Run the Stage 1 focused suite from `state.json.tests.stage1_focused` and record the count. This is the regression baseline, not a Stage 2 pass.

**Stop rule:** Task 0 does not authorize implementation. It only proves the starting state.

---

### Task 1: Bitemporal knowledge-time contract

**Files:**
- Create: `icarus_engine/omnivision/knowledge.py`
- Modify: `icarus_engine/omnivision/capabilities.py`
- Modify: `icarus_engine/omnivision/trials.py`
- Create: `tests_engine/test_omnivision_knowledge_time.py`

**Interfaces:**
- Produces `KnowledgeStamp`, `ClockDecision`, `Clock`, `SystemClock`, `stamp_live`, `evaluate_clock`,
  and `KnownNodeStore` (`record`, `known_set_at`). There is no `stamp_historical`; direct
  `KnowledgeStamp` construction is rejected.
- Produces `CapabilityKnowledge`, `SourceCapabilityRegistry.knowledge_of`, `as_known_at`,
  `knowledge_history`, `eligible_known`, and `register_engine_stamped`.
- Produces `TrialLedger.family_known_at`, `family_summary_known_at`, `search_burden_known_at`, and
  `record_engine_stamped`.
- Records `S2-WRITE-001`: the legacy `register`/`record(..., recorded_at=...)` paths remain
  caller-asserted; the engine-stamped methods are the trusted path.

- [ ] **Step 1: Write RED tests**

Required cases:

```python
def test_as_of_remains_validity_time_and_as_known_at_gates_knowledge(tmp_path):
    registry = SourceCapabilityRegistry(tmp_path / "capabilities.sqlite3")
    late = capability(version=1, valid_from=100)
    registry.register(late, recorded_at=200)
    assert registry.as_of("fmp-treasury", 150) == late          # Stage 1 contract
    assert registry.as_known_at("fmp-treasury", 150) is None      # knowledge gate
    assert registry.as_known_at("fmp-treasury", 200) == late
    assert registry.knowledge_of("fmp-treasury", 150) is None
    assert registry.knowledge_of("fmp-treasury", 200).recorded_at == 200
    assert registry.knowledge_of("fmp-treasury", 200).capability == late
```

Also cover:
- late correction wins from the moment it is known, not earlier;
- same-source ordering is deterministic by `(recorded_at, version, capability_id)`;
- `knowledge_history` is unfiltered and ordered;
- `eligible_known` excludes a late-recorded source;
- a trial decided at 100 but recorded at 300 is excluded at 250 and included at 300;
- a trial decided at 300 but recorded at 300 is excluded at 250;
- `stamp_live` refuses an engine clock behind availability;
- direct `KnowledgeStamp` construction is rejected; only `stamp_live` exists;
- `SourceCapabilityRegistry` and `TrialLedger` own their injected clocks;
  `register_engine_stamped`/`record_engine_stamped` accept neither a clock nor a `recorded_at`, and no
  public write method on either class accepts a clock;
- the legacy `register(..., recorded_at=...)` path still records the supplied value and is asserted as
  the `S2-WRITE-001` residual, not silently re-stamped;
- `KnownNodeStore.known_set_at(T)` excludes a node recorded after `T` and includes one recorded at or
  before `T`;
- `KnowledgeStamp` rejects an inverted clock;
- `evaluate_clock(None, ...)` returns `unknown_knowledge_time`, not `known_in_time`;
- every `reason_code` is in `CLOCK_REASONS`.

- [ ] **Step 2: Run RED**

```bash
python -m pytest tests_engine/test_omnivision_knowledge_time.py -o addopts="" -q
```

Expected: import failure for `knowledge.py` and missing methods.

- [ ] **Step 3: Implement**

Implement the contracts in §7 with the exact SQL and index. Add the `omnivision_known_nodes` table and
`KnownNodeStore`. Add engine-stamped write methods without changing the existing `register`/`record`
signatures or their test-visible behavior. Do not change `as_of`, `history`, `eligible`, `family`,
`family_summary`, or `search_burden` behavior. Refactor shared summary/burden helpers only after the
existing trial tests pass.

- [ ] **Step 4: Run GREEN + Stage 1 regression**

```bash
python -m pytest \
  tests_engine/test_omnivision_knowledge_time.py \
  tests_engine/test_omnivision_capabilities.py \
  tests_engine/test_omnivision_trials.py \
  tests_engine/test_omnivision_stage1_integration.py \
  -o addopts="" -q
```

Expected: PASS, including the unchanged `S1-CAP-003` validity-time test.

- [ ] **Step 5: Commit**

```bash
git add icarus_engine/omnivision/knowledge.py icarus_engine/omnivision/capabilities.py \
  icarus_engine/omnivision/trials.py tests_engine/test_omnivision_knowledge_time.py
git commit -m "feat: add bitemporal knowledge-time reads to OMNIVISION"
```

---

### Task 2: Decomposed confidence contract

**Files:**
- Create: `icarus_engine/omnivision/confidence.py`
- Create: `tests_engine/test_omnivision_confidence.py`

**Interfaces:**
- Produces `DimensionScore`, `TimingRequirement`, `ConfidencePolicy`, `ConfidenceProfile`,
  `build_confidence_profile`.
- Produces `score_source`, `score_timing`, `score_entity_resolution`, `score_agreement`, `score_regime`.
- Consumes no other Stage 2 module. The transformation, calibration, and staleness scorers are added
  by Tasks 3–5 in their owning modules.

- [ ] **Step 1: Write RED tests**

Cover §8.4 and the source/timing/entity/agreement/regime scorers. Include a test that constructs a
stale-timing score of 3,000 and a perfect source score of 10,000 and asserts the aggregate is 3,000,
not an average or product. Include a forecast profile with `model_calibration` `UNMEASURED` and assert
`status="UNMEASURED"`, `aggregate_bp is None`. Include a deferred `regime_validity` and assert it does
not make the profile `PARTIAL`. The transformation, calibration, and staleness scorers are tested in
Tasks 3–5.

- [ ] **Step 2: Run RED**

```bash
python -m pytest tests_engine/test_omnivision_confidence.py -o addopts="" -q
```

- [ ] **Step 3: Implement**

Implement the exact contracts and aggregation in §8. All scorers return a `DimensionScore`; no scorer
returns a bare float. Reject a `ConfidencePolicy` that omits a core dimension for its claim kind.

- [ ] **Step 4: Run GREEN**

```bash
python -m pytest tests_engine/test_omnivision_confidence.py -o addopts="" -q
```

- [ ] **Step 5: Commit**

```bash
git add icarus_engine/omnivision/confidence.py tests_engine/test_omnivision_confidence.py
git commit -m "feat: add decomposed OMNIVISION confidence profiles"
```

---

### Task 3: Provenance completeness and independence

**Files:**
- Modify: `icarus_engine/omnivision/provenance.py`
- Create: `tests_engine/test_omnivision_provenance_completeness.py`

**Interfaces:**
- Produces `ProvenanceView`, `ProvenanceAudit`, `ProvenanceDAG.view_at`, `ancestors_at`,
  `shared_ancestors_at`, `audit_provenance`, `independence_groups`, `score_transformation`.
- Preserves `ancestors`, `descendants`, `shared_ancestors`, `invalidation_closure`, `snapshot_hash`.

```python
@dataclass(frozen=True)
class ProvenanceAudit:
    node_id: str
    decision_at: int
    complete: bool
    blocking_reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    raw_evidence_ids: tuple[str, ...]
    known_ancestor_ids: tuple[str, ...]
    code_config_complete: bool
    missing_binding_count: int
    direct_raw_evidence: bool
    execution_authorized: bool = False
```

- [ ] **Step 1: Write RED tests**

Create `tests_engine/test_omnivision_provenance_completeness.py`; do not edit the Stage 1 provenance
test module.

Required cases:
- a claim with one visible `raw_evidence` ancestor and complete code/config bindings is complete
  (`code_config_complete=True`, `direct_raw_evidence=False`);
- a claim with no raw-evidence ancestor is incomplete (`missing_raw_evidence`);
- `missing_binding_count` is required and non-negative; `complete=True` requires
  `missing_binding_count == 0` and no blocking reason;
- a node with `as_of > decision_at` is not visible (`future_node`);
- an edge with `created_at > decision_at` is not traversable (`missing_temporal_path`);
- a node absent from `known_node_ids` yields `unknown_knowledge_time`, even if `as_of <= decision_at`;
- a transform edge with a missing `code_hash` is a warning, not a hard failure;
- `score_transformation` returns 10,000 for a complete code+config path
  (`missing_binding_count=0`), 7,000 for exactly one missing binding, 0 for two or more missing
  bindings or an incomplete path, and 9,000 for direct raw evidence (`direct_raw_evidence=True`);
- two vendor nodes with a shared `source_capability` ancestor collapse to one independence group;
- two genuinely separate roots produce two groups;
- a contradiction edge does not create a dependency cycle or change ancestry;
- all existing provenance tests remain green.

- [ ] **Step 2: Run RED**

```bash
python -m pytest tests_engine/test_omnivision_provenance.py tests_engine/test_omnivision_provenance_completeness.py -o addopts="" -q
```

- [ ] **Step 3: Implement**

Add the temporal view and audit without changing the existing traversal methods. `view_at` filters
nodes by `as_of <= decision_at` and edges by `created_at <= decision_at` with both endpoints visible.
`audit_provenance` requires `known_node_ids`; it never assumes a node is known from `as_of`.
`independence_groups` unions source ids that share an `upstream_source_id` and unions provenance nodes
that share a visible ancestor.

- [ ] **Step 4: Run GREEN + Stage 1 provenance regression**

```bash
python -m pytest tests_engine/test_omnivision_provenance.py \
  tests_engine/test_omnivision_provenance_completeness.py \
  tests_engine/test_omnivision_stage1_integration.py -o addopts="" -q
```

- [ ] **Step 5: Commit**

```bash
git add icarus_engine/omnivision/provenance.py tests_engine/test_omnivision_provenance_completeness.py
git commit -m "feat: audit OMNIVISION provenance completeness and independence"
```

---

### Task 4: Calibration metrics and prospective claim ledger

**Files:**
- Create: `icarus_engine/calibration_metrics.py`
- Create: `icarus_engine/omnivision/calibration.py`
- Modify: `icarus_engine/intuition_omega/calibration.py`
- Create: `tests_engine/test_calibration_metrics.py`
- Create: `tests_engine/test_omnivision_calibration.py`

**Interfaces:**
- Produces `brier_score`, `log_loss`, `expected_calibration_error`, `brier_skill`, `coverage_error`,
  `drift_delta`.
- Produces `ClaimForecastDraft`, `ClaimForecast`, `ClaimResolutionDraft`, `ClaimResolution`,
  `CalibrationLedger(db_path, *, clock)`, `CalibrationPolicy`, `CalibrationReport`,
  `calibration_report`, `score_calibration`. The ledger owns its clock; its record methods accept no
  clock parameter.
- `intuition_omega.calibration` keeps its public API and output; only its private metric bodies move.

- [ ] **Step 1: Write RED tests**

Cover §9.6. Include a fixed-row ECE parity test against the current
`intuition_omega.calibration._ece`. Include a test that a live draft received at or after its declared
maturity is rejected, and a test that no historical insert path exists. Include an `as_of` cutoff test
where a forecast is issued before the cutoff but recorded after it; it must be excluded. Include an
interval coverage test, a family-isolation test, a 20-vs-19-episode test, and an episode-deduplication
test.

- [ ] **Step 2: Run RED**

```bash
python -m pytest tests_engine/test_calibration_metrics.py tests_engine/test_omnivision_calibration.py -o addopts="" -q
```

- [ ] **Step 3: Extract metrics verbatim**

Move the pure bodies of `_ece`, Brier, log loss, and the drift split into `calibration_metrics.py`.
`intuition_omega/calibration.py` imports them. Do not change the public `calibration_report` signature
or output keys.

- [ ] **Step 4: Implement the ledger and report**

Use the tables, triggers, engine-stamping, purge, and status rules in §9. `known_at` is part of the
payload and identity; a report is immutable and policy-versioned.

- [ ] **Step 5: Run GREEN + Intuition Ω regression**

```bash
python -m pytest tests_engine/test_calibration_metrics.py \
  tests_engine/test_omnivision_calibration.py \
  tests_engine/test_intuition_omega.py -o addopts="" -q
```

Expected: PASS, with the Intuition Ω suite unchanged.

- [ ] **Step 6: Commit**

```bash
git add icarus_engine/calibration_metrics.py icarus_engine/omnivision/calibration.py \
  icarus_engine/intuition_omega/calibration.py \
  tests_engine/test_calibration_metrics.py tests_engine/test_omnivision_calibration.py
git commit -m "feat: add prospective OMNIVISION calibration ledger"
```

---

### Task 5: Staleness and half-life

**Files:**
- Create: `icarus_engine/omnivision/staleness.py`
- Create: `tests_engine/test_omnivision_staleness.py`

**Interfaces:**
- Produces `FreshnessPolicy`, `FreshnessPolicyRegistry`, `StalenessAssessment`, `assess_staleness`,
  `select_freshness_anchor`, `score_staleness`.
- Consumes `SourceCapability.freshness_policy` as a label only; it does not change the Stage 1 field.

- [ ] **Step 1: Write RED tests**

Cover §10.4. Use `FreshnessPolicyRegistry.default()` and a table-driven test for every reference
policy, including `until_superseded`. For `intraday_quote` assert the exact freshness values at 0, 10,
20, 59, and 60 and `state` transitions. Add a table-driven `select_freshness_anchor` test proving
`valid_from`, `known_at`, `observed_at`, and `available_at` are each honored, plus a
`no_anchor_observation` case. Include a revision-reset case, an unknown-label case, and two rejected
constructions: unbounded with `durable_until_superseded=False`, and bounded with
`durable_until_superseded=True`.

- [ ] **Step 2: Run RED**

```bash
python -m pytest tests_engine/test_omnivision_staleness.py -o addopts="" -q
```

- [ ] **Step 3: Implement**

Implement §10 exactly. `assess_staleness(None, ...)` returns `unknown`; it never invents a default
policy. The registry rejects a duplicate id with a different fingerprint.

- [ ] **Step 4: Run GREEN**

```bash
python -m pytest tests_engine/test_omnivision_staleness.py -o addopts="" -q
```

- [ ] **Step 5: Commit**

```bash
git add icarus_engine/omnivision/staleness.py tests_engine/test_omnivision_staleness.py
git commit -m "feat: add domain-specific OMNIVISION staleness policies"
```

---

### Task 6: Abstention engine

**Files:**
- Create: `icarus_engine/omnivision/abstention.py`
- Create: `tests_engine/test_omnivision_abstention.py`

**Interfaces:**
- Produces `ABSTENTION_REASONS`, `AbstentionPolicy`, `AbstentionEvidence`, `AbstentionDecision`,
  `SearchBurdenSummary`, `evaluate_abstention`.
- Consumes `ConfidenceProfile`, `CalibrationReport`, `StalenessAssessment`, `ProvenanceAudit` as
  read-only values.

- [ ] **Step 1: Write RED tests**

One test per reason in §11.2, plus the multiple-reason ordering, no-reason, live-execution, and
authority-flag tests. Include the regime artifact cases (absent, supported, not supported), a malformed
negative count, an `independent_source_count > source_count`, and an invalid staleness-state tuple;
these raise, while a valid unhealthy package returns a decision. Use a helper that starts from a fully
healthy evidence package and changes one field at a time.

- [ ] **Step 2: Run RED**

```bash
python -m pytest tests_engine/test_omnivision_abstention.py -o addopts="" -q
```

- [ ] **Step 3: Implement**

Implement §11. A policy failure returns `AbstentionDecision(abstained=True, ...)`. Only malformed
types/values raise. `reasons` is sorted by `ABSTENTION_REASONS`, not detection order.

- [ ] **Step 4: Run GREEN**

```bash
python -m pytest tests_engine/test_omnivision_abstention.py -o addopts="" -q
```

- [ ] **Step 5: Commit**

```bash
git add icarus_engine/omnivision/abstention.py tests_engine/test_omnivision_abstention.py
git commit -m "feat: add first-class OMNIVISION abstention"
```

---

### Task 7: Epistemic assessment integration

**Files:**
- Create: `icarus_engine/omnivision/assessment.py`
- Modify: `icarus_engine/omnivision/__init__.py`
- Create: `tests_engine/test_omnivision_stage2_integration.py`

**Interfaces:**
- Produces `PolicyRegistry`, `TrustedAssessmentContext`, `TrustedIngest`, `EvidenceSource`,
  `EvidencePackage`, `TrustedEvidenceBuilder`, `ClaimRequest`, `AssessmentLedger`,
  `EpistemicAssessment`, `assess_claim`.
- Exports `KnowledgeStamp`, `KnownNodeStore`, `TrustedAssessmentContext`, `TrustedIngest`,
  `PolicyRegistry`, `EvidencePackage`, `EvidenceSource`, `TrustedEvidenceBuilder`, `ClaimRequest`,
  `KnownObservation`, `AssessmentLedger`, `ConfidencePolicy`, `ConfidenceProfile`, `CalibrationLedger`,
  `CalibrationPolicy`, `CalibrationReport`, `FreshnessPolicy`, `FreshnessPolicyRegistry`,
  `AbstentionPolicy`, `AbstentionDecision`, `EpistemicAssessment`, `assess_claim` after their tests
  pass.
- Does not export internal scorers or SQL helpers. `EvidencePackage` is exported for tests and trusted
  builders; `assess_claim` re-resolves and re-admits every source and re-gates every observation, so a
  directly built package is checked, not trusted.

- [ ] **Step 1: Write RED integration tests**

Use the private `_build_test_context(tmp_path, clock=FixedClock(...))` fixture; no test passes a fake
clock to `build_context` or to `assess_claim`.

1. A capability recorded at 200 is not available at 150; `knowledge_of` returns `None`, the
   assessment's `capability_id` is `None`, and it abstains with `knowledge_time_violation`.
2. Two vendors sharing an upstream source include `shared_upstream_only` and do not count as
   independent agreement.
3. An unmeasured calibration report includes `calibration_unmeasured`.
4. A stale evidence package includes `stale_evidence`.
5. A family with `correction_required=True` includes `search_correction_required`.
6. `intended_use="live_execution"` produces `execution_authority_requested` and never raises.
7. Two independent, calibrated, fresh sources produce `RESEARCH_READY`, with
   `research_only=True` and `execution_authorized=False`.
8. Every frozen contract that carries an authority flag rejects `execution_authorized=True`; the
   trusted context has no authority field and cannot authorize execution.
9. A `ClaimRequest` with a mismatched observation/stamp clock, a future `RegimeSupport`, or a
   forecast without `hypothesis_family_id` raises; there is no `dimensions`/`provenance`/`complete`
   argument or policy object to forge.
10. `AssessmentLedger` restart: record, reopen the database, `get` the identical payload, and
    `abstention_stats` returns the expected `(abstained, total)`; a `calibration_report` fed those
    counts records the same numerator/denominator and rate.
11. `regime_support.supported=False` produces `regime_outside_support`; an absent artifact produces no
    regime reason; `supported=True` scores the dimension 10,000 without raising.
12. An observation with `require_calibrated=False` and no calibration ledger does not produce
    `calibration_unmeasured`.
13. An unadmitted second source (wrong domain, unhealthy, or negative control) is rejected by
    `assess_claim` and cannot raise `source_count`, agreement, or independence; an admitted source
    with no visible, known provenance path to the claim node is also rejected and cannot count.
14. An observation whose entity does not match the claim entity, or an admission request whose entity
    differs from `evidence.claim_entity`, is rejected by the `ClaimRequest` validator and cannot
    satisfy coverage.
15. Two independent same-sign values 1.0 and 100.0 do not score as full agreement; the assessment
    includes the low-agreement path and does not become `RESEARCH_READY`.
16. An unknown `(policy_id, version)` pair for confidence or abstention raises before evaluation; a
    test-only permissive policy is selectable only through the test registry, never through
    `approved_defaults()`.
17. A calibrated family does not certify an unrelated `hypothesis_family_id`; a 60-row/20-episode
    fixture passes while 19 episodes returns `INSUFFICIENT_SAMPLE`.
18. A reference `intraday_quote` assessment ages from `available_at`, while `until_superseded` ages
    from `valid_from`; the policy anchor is observable in the assessment.

Use a synthetic calibration ledger with at least 60 resolved, non-overlapping binary forecasts across
at least 20 distinct `episode_id`s for the ready case. A different family must not certify it. No
provider is called.

- [ ] **Step 2: Run RED**

```bash
python -m pytest tests_engine/test_omnivision_stage2_integration.py -o addopts="" -q
```

- [ ] **Step 3: Implement composition**

Implement §12. Build the sealed `TrustedAssessmentContext` and `TrustedIngest`; make `assess_claim`
take the context and a request, not clocks, registries, ledgers, known-node sets, or policy objects.
Resolve every evidence source with `knowledge_of`, re-admit every source, and re-gate every
observation. Derive all dimensions, independence, provenance, staleness, calibration, search burden,
coverage, contradictions, and dispersion inside `assess_claim`; do not accept a caller-assembled
profile or audit. Record every assessment in `AssessmentLedger` and return the same immutable
payload. Map `status` to `RESEARCH_READY` only when `abstention.abstained is False`.

- [ ] **Step 4: Run GREEN + full Stage 2 focused suite**

```bash
python -m pytest \
  tests_engine/test_omnivision_knowledge_time.py \
  tests_engine/test_omnivision_confidence.py \
  tests_engine/test_omnivision_provenance_completeness.py \
  tests_engine/test_omnivision_calibration.py \
  tests_engine/test_omnivision_staleness.py \
  tests_engine/test_omnivision_abstention.py \
  tests_engine/test_omnivision_stage2_integration.py \
  tests_engine/test_calibration_metrics.py \
  -o addopts="" -q
```

- [ ] **Step 5: Commit**

```bash
git add icarus_engine/omnivision/assessment.py icarus_engine/omnivision/__init__.py \
  tests_engine/test_omnivision_stage2_integration.py
git commit -m "feat: compose OMNIVISION epistemic assessments"
```

---

### Task 8: CI, performance guard, and regression

**Files:**
- Create: `scripts/audit_omnivision_stage2_perf.py`
- Modify: `.github/workflows/omnivision-stage0.yml`

Do not modify any Stage 1 test. If a Stage 2 case needs a Stage 1 fixture, import or copy the
fixture into the Stage 2 test, or add a new helper in the Stage 2 test file.

**Interfaces:**
- Keeps the Python 3.10–3.13 matrix, the 30-minute bound, and one full-suite run with
  `--durations=20`.
- Adds the Stage 2 test paths to the focused OMNIVISION regression step. Do not remove any existing
  path.
- Adds no new dependency.

- [ ] **Step 1: Add the tests to the focused step**

Append the seven Stage 2 test files and `test_calibration_metrics.py` to the existing `pytest`
invocation. Keep the Stage 1 paths unchanged.

- [ ] **Step 2: Add the performance guard**

`scripts/audit_omnivision_stage2_perf.py` runs fixed-shape, seeded, local-only measurements:

- 1,000 capability versions, 100 `as_known_at` queries;
- 10,000 trials, one `family_summary_known_at` and one `search_burden_known_at`;
- 10,000 resolved forecasts, one `calibration_report`;
- 10,000-node sparse provenance DAG, one `ancestors_at` and one `audit_provenance`;
- 1,000 synthetic assessments, each recorded in `AssessmentLedger`, plus 100 `abstention_stats` reads.

It must pin `sys.path` to its own checkout, like the Stage 1 perf guard, and report wall-clock
observations as environment-specific. It must not import an ambient `icarus_engine`.

- [ ] **Step 3: Run the guard and record**

```bash
python scripts/audit_omnivision_stage2_perf.py
```

Compare each Stage 2 shape to the same-host Stage 1 baseline in the audit §5.2:
`as_of` 2.4 ms/1,000 versions; family summary 1.02 s/10,000; provenance descendants 12.3 ms.
The acceptance gate is a 2× same-host bound for the directly comparable shapes; any unexplained
2× regression is a finding, not a note.

- [ ] **Step 4: Run the full local Stage 2 + Stage 1 focused suites**

```bash
python -m compileall -q icarus_engine tests_engine
python -m pytest \
  tests_engine/test_omnivision_knowledge_time.py \
  tests_engine/test_omnivision_confidence.py \
  tests_engine/test_omnivision_provenance.py \
  tests_engine/test_omnivision_provenance_completeness.py \
  tests_engine/test_omnivision_calibration.py \
  tests_engine/test_omnivision_staleness.py \
  tests_engine/test_omnivision_abstention.py \
  tests_engine/test_omnivision_stage2_integration.py \
  tests_engine/test_calibration_metrics.py \
  tests_engine/test_omnivision_capabilities.py \
  tests_engine/test_omnivision_trials.py \
  tests_engine/test_omnivision_admissibility.py \
  tests_engine/test_omnivision_stage1_integration.py \
  -o addopts="" -q
```

- [ ] **Step 5: Commit**

```bash
git add .github/workflows/omnivision-stage0.yml scripts/audit_omnivision_stage2_perf.py
git commit -m "ci: extend OMNIVISION verification through Stage 2"
```

---

### Task 9: Stage 2 extreme audit and checkpoint

**Files:**
- Create: `docs/audits/2026-09-24-omnivision-v2-stage2-epistemic-limits-audit.md`
- Modify: `.icarus_loop/state.json`

**Interfaces:**
- Consumes all Stage 2 code/tests/CI evidence.
- Produces binary `GO_STAGE3_PLAN` or `NO_GO_STAGE2_REMEDIATION`.

- [ ] **Step 1: Audit the 18 Stage 2 lanes** (see §17).
- [ ] **Step 2: Run the boundary and security scans**

```bash
python -m pytest tests_engine/test_omnivision_stage0_boundaries.py -o addopts="" -q
git diff 4e69d1d885d369aecfdba5efa566fd9bba3cf26c..HEAD -- icarus_engine/strategy/pulse.py icarus_bridge
```

- [ ] **Step 3: Run the final matrix**

Push the exact head and observe every Python 3.10–3.13 job. Record run and job IDs. A green focused
step is not a green matrix. The workflow's push filter names `codex/exotic-research-loop`; for a
different branch, dispatch it explicitly with
`gh workflow run omnivision-stage0.yml --ref "$(git branch --show-current)"` and record the branch
and run ID. Do not change the push filter as part of Stage 2.

- [ ] **Step 4: Independent review**

Use the available reviewer lifecycle; otherwise record the limitation and perform the approved
fallback: whole-delta reread, plan comparison, every changed production file, every new test, CI job
states, and Critical/Important/Minor classification. Model review is not human sign-off.

- [ ] **Step 5: Compute the verdict**

`GO_STAGE3_PLAN` only when:

- all Stage 2 focused tests pass;
- full `tests_engine` passes on 3.10–3.13;
- `as_of` remains validity-time and `knowledge_of`/`as_known_at` prove the late-record exclusion in
  both the registry and the assessment;
- trial known-at accounting preserves failed/rejected/duplicate trials;
- no confidence path emits a scalar without its decomposition;
- no caller can supply a dimension/provenance/count, clock, policy object, or known-node set directly
  to `assess_claim`; only a sealed `TrustedAssessmentContext` is accepted;
- every evidence source is re-resolved and re-admitted; an unadmitted or entity-mismatched source
  cannot count toward independence or coverage;
- no compensating aggregation passes; same-sign dispersion cannot earn full agreement;
- calibration reports are family-scoped and episode-counted; an unrelated family cannot certify a
  claim;
- each reference freshness policy's declared anchor is exercised through the assessment;
- the assessment ledger reopens with identical payloads and its `abstention_stats` drives the
  calibration report's counts;
- shared upstream cannot raise confidence as independent;
- calibration rejects retrospective/backdated forecasts and requires minimums;
- staleness is policy-specific, half-life-exact, and hard-bounded;
- every abstention reason is tested and deterministic;
- `execution_authorized=false` holds in every artifact;
- `S1-CAP-003` is recorded as a read-side closure and `S2-WRITE-001` is recorded as the legacy
  write-side residual;
- no blocking finding remains.

Otherwise: `NO_GO_STAGE2_REMEDIATION`.

- [ ] **Step 6: Update state**

Persist: Stage 2 code head, matrix run/job IDs, test commands/results, audit path, stable interfaces,
residuals, review record, and `execution_authorized=false`. Set:

```json
{
  "active_build": {
    "phase": "v2_stage2_verified",
    "status": "ready_for_stage3_plan"
  }
}
```

- [ ] **Step 7: Commit**

```bash
git add docs/audits/2026-09-24-omnivision-v2-stage2-epistemic-limits-audit.md .icarus_loop/state.json
git commit -m "docs: checkpoint OMNIVISION v2 Stage 2 epistemic limits"
```

- [ ] **Step 8: Stop**

Stage 3 planning is the next cycle. Do not implement Stage 3 inside this plan. Do not change
`execution_authorized=false`.

---

## 14. Test matrix

| Module | Minimum tests | What it must prove |
| --- | --- | --- |
| `test_omnivision_knowledge_time.py` | 17 | clocks, late records, late trials, `knowledge_of`, known nodes, engine-stamped writes, unknown stamp |
| `test_omnivision_confidence.py` | 18 | dimension contracts, min aggregation, no compensation, order independence, closed basis ids, dispersion |
| `test_omnivision_provenance_completeness.py` | 11 | temporal view, raw-evidence path, known-node gate, independence groups, binding score |
| `test_omnivision_calibration.py` | 22 | prospective gate, cutoffs, family/episode scope, sample minimums, drift, coverage, abstention counts |
| `test_omnivision_staleness.py` | 18 | half-life exactness, hard bound, revision reset, anchor selection, reference policy table |
| `test_omnivision_abstention.py` | 24 | every reason, ordering, fail-closed, live-execution refusal, regime artifact, validation |
| `test_omnivision_stage2_integration.py` | 18 | trusted context, capability gate, evidence admission, composition, ledger restart, research-ready case |
| `test_calibration_metrics.py` | 8 | metric units, edge cases, Intuition Ω parity |

Counts are minimums, not targets to pad. Every test must fail for the intended reason before its
implementation.

---

## 15. Performance and evidence requirements

Stage 2's assessment path is read-heavy. It must not introduce an N+1 read. The calibration ledger
intentionally keeps the Stage 1 per-record durable commit; bulk batching remains deferred
(`S1-PERF-003`), and Stage 2 does not change that durability contract.

- `as_known_at` uses the `(source_id, recorded_at, valid_from, version)` index; one indexed read per
  source.
- `family_summary_known_at` and `search_burden_known_at` use the existing family index plus a
  `recorded_at` filter; no per-trial connection.
- `calibration_report` is O(N log N) for the sort/purge and O(N) for metrics; it opens one connection
  and loads the selected rows.
- `audit_provenance` is O(V+E) for the visible subgraph; it does not recompute the full DAG for each
  dimension.
- `assess_claim` is O(dimensions + provenance view); it does not call a provider or read/write per
  dimension. It writes exactly one append-only `omnivision_assessments` row per assessment, so the
  performance guard includes 1,000 recorded assessments and 100 `abstention_stats` reads.

Record the fixed-shape observations in the audit §Performance. Do not claim a speedup without a
measurement. Do not add a performance dependency.

Evidence required before `GO_STAGE3_PLAN`:

- exact local commands and counts;
- exact CI run and job IDs for Python 3.10, 3.11, 3.12, 3.13; if the workflow was dispatched rather
  than triggered by push, record the dispatch command and ref;
- full `tests_engine` success in each matrix job;
- the Stage 1 focused suite still green;
- the boundary test green;
- the performance guard's fixed-shape output;
- the audit document and the state checkpoint.

---

## 16. Stable Stage 2 finding IDs

- `S2-KNOW-001` — validity/knowledge clock conflation or look-ahead in a replay read.
- `S2-KNOW-002` — caller-asserted or backdated knowledge time; unverified historical import.
- `S2-CONF-001` — scalar-only confidence, missing decomposition, or compensating aggregation.
- `S2-CONF-002` — shared-upstream duplication counted as independent confirmation.
- `S2-CAL-001` — retrospective, overlapping, or backdated calibration evidence.
- `S2-CAL-002` — calibration metric, sample-minimum, coverage, or status-gate defect.
- `S2-STALE-001` — global timeout, wrong anchor, or missing half-life/revision semantics.
- `S2-ABST-001` — missing or unreachable abstention trigger; fail-open default.
- `S2-ABST-002` — abstention treated as an exception/failure or mutated after the fact.
- `S2-BOUNDARY-001` — execution-authority or forbidden-dependency regression.
- `S2-WRITE-001` — legacy Stage 1 caller-asserted `recorded_at` write path; not closed by the read gate.
  The Stage 2 `register_engine_stamped`/`record_engine_stamped` path owns its clock and accepts no
  caller clock, so the new trusted write path is not part of this residual.
- `S2-PERF-001` — material Stage 2 performance regression.
- `S2-DOC-001` — resumability/evidence gap.

These IDs are for findings, not for planned work. Do not use an ID as a claim that a defect exists.

---

## 17. Stage 2 audit program (18 lanes)

| # | Lane | Pass condition |
| --- | --- | --- |
| 1 | Knowledge-time contract | `observed <= available <= known <= decision_at`; unknown fails closed |
| 2 | Validity/knowledge separation | `as_of` unchanged; `knowledge_of`/`as_known_at` exclude late records |
| 3 | Trial knowledge accounting | Late trials excluded; failed/rejected/duplicate trials preserved |
| 4 | Confidence decomposition | All eight dimensions represented; aggregate always carries decomposition |
| 5 | Aggregation non-compensation | Weakest load-bearing dimension dominates; no average/product; same-sign dispersion cannot earn full agreement |
| 6 | Cross-source independence | Capability and provenance collapse agree; shared upstream cannot raise confidence |
| 7 | Provenance completeness | Raw-evidence path, temporal view, known-node gate, code/config bindings |
| 8 | Calibration prospective integrity | No forecast known at/after maturity; no historical insert path |
| 9 | Calibration statistics | Brier/log-loss/ECE/coverage/drift match the extracted metrics; family/episode scope and sample minimums enforced |
| 10 | Staleness semantics | Domain policy, exact half-life, hard bound, revision reset, stale ≠ false |
| 11 | Abstention completeness | Every reason reachable; no unhandled policy failure |
| 12 | Fail-closed defaults | Unknown policy/clock/provenance/calibration/staleness abstains |
| 13 | Execution separation | Every artifact rejects `execution_authorized=True`; boundary test passes |
| 14 | Restart determinism | Reopening the calibration, trial, and assessment ledgers reproduces identical reports and assessments |
| 15 | Performance/resumability | Fixed-shape guard within the 2× same-host bound; no new dependency |
| 16 | Backwards compatibility | All Stage 1 tests and interfaces unchanged |
| 17 | Stage boundary | No Stage 3 negative knowledge, Stage 4 regime model, Stage 5 adapter, or Stage 6 promotion |
| 18 | Documentation/evidence | Plan, audit, state, commands, run IDs, and limitations are reproducible |

Verdict vocabulary is exact: `PASS`, `FIXED_AND_PASS`, `RESIDUAL_LATER_STAGE_REQUIRED`,
`BLOCKING_FAIL`, `NOT_APPLICABLE_STAGE2`.

---

## 18. Acceptance criteria

Stage 2 is complete only when all of the following are true:

1. `S1-CAP-003` is closed by additive `knowledge_of`/`as_known_at` reads, with `as_of` unchanged and
   the Stage 1 pinned test still green.
2. A late-recorded capability and a late-recorded trial are both excluded from their respective
   decision-time reads; `assess_claim` refuses a claim whose capability is not known.
3. Every assessment's confidence profile carries all eight dimensions (or an explicit
   `DEFERRED_STAGE4` / `NOT_APPLICABLE`) and an aggregate equal to the weakest load-bearing score;
   when the capability is unknown, the assessment carries `confidence=None`, not a fabricated profile.
4. No test can make a high dimension compensate for a low one, and no caller can pass a dimension,
   provenance audit, independence count, clock, policy object, or known-node set directly to
   `assess_claim`; same-sign 1.0-vs-100.0 values do not earn full agreement.
5. Two vendors sharing an upstream source cannot produce independent-source confidence.
6. Calibration is prospective, uses a knowledge-time cutoff, is scoped to one
   `hypothesis_family_id`, purges overlaps, counts distinct episodes, enforces sample minimums, and
   never returns `CALIBRATED` from insufficient, unrelated-family, or retrospective data.
7. Staleness uses a registered domain policy, is exact at the half-life, hard-bounds at `max_age`, and
   resets on revision when declared; the reference registry covers the named domains and the
   `durable_until_superseded` flag is enforced.
8. Every abstention reason has a test; `reasons` order is deterministic; a policy failure is recorded,
   not raised.
9. A fully supported synthetic claim returns `RESEARCH_READY` with `research_only=True` and
   `execution_authorized=False`.
10. A stale, uncalibrated, shared-upstream, unknown-knowledge, or search-corrected claim abstains with
    the correct reason.
11. Every assessment is persisted in the append-only assessment ledger; reopening the database
    reproduces it, and `abstention_stats` is the only source of the calibration abstention rate.
12. Stage 2 has no historical-import path; a caller cannot submit a past `known_at` or a hash-only
    manifest.
13. `assess_claim` runs only from a sealed `TrustedAssessmentContext`; every evidence source is
    re-resolved and re-admitted, and an unknown policy id raises before evaluation.
14. Calibration reports are scoped to one `hypothesis_family_id`; an unrelated family cannot
    certify a claim, and `minimum_independent_episodes` is computed from distinct episode ids.
15. The Python 3.10–3.13 matrix passes with the full `tests_engine` suite and the Stage 2 focused step.
16. The Stage 2 audit issues `GO_STAGE3_PLAN` with no blocking finding.

---

## 19. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Knowledge time is caller-asserted and backdated | `stamp_live` is the sole constructor and seals `KnowledgeStamp`; Stage 2 has no historical-import path; a direct construction and a past `known_at` are test failures |
| `as_of` is still used for decision replay | `as_known_at` is the documented replay API; the assessment only accepts a `ClockDecision`; the audit lane checks consumers |
| Confidence scores are arbitrary and look like probabilities | Label them ordinal priors, carry the basis string, and keep the empirical probability claim in the calibration report |
| Min aggregation makes everything abstain | That is the intended fail-closed behavior; measure the abstention rate and tune policy thresholds only with out-of-sample evidence |
| Calibration samples are scarce | Return `UNMEASURED`/`INSUFFICIENT_SAMPLE`; never substitute a prior for an empirical calibration |
| Staleness policies are gamed with long half-lives | A policy requires a rationale, a version, and an audit; unknown labels abstain; no per-claim override |
| Two vendors are counted twice | Two independent collapse checks: declared `upstream_source_ids` and provenance `shared_ancestors_at` |
| Stage 2 drifts into Stage 3/4 | The out-of-scope table and audit lane 17; no cemetery, novelty, regime model, or causal fields |
| The metrics extraction changes Intuition Ω behavior | Verbatim extraction, parity test, and the existing `test_intuition_omega.py` suite |
| An execution flag leaks through a new contract | Every frozen contract rejects `execution_authorized=True`; the assessment records `execution_authority_requested` for live intent |
| A caller forges a confidence profile or provenance audit | `assess_claim` accepts a sealed context and re-derived evidence, not scores; there is no `dimensions`/`complete` argument, and the capability is resolved with `knowledge_of` |
| A fake clock or caller-supplied ledger clock backdates evidence | `TrustedAssessmentContext` owns one clock; `SourceCapabilityRegistry`/`TrialLedger` own their clocks; `register_engine_stamped`/`record_engine_stamped` accept no clock; `assess_claim` accepts no clock; `S2-WRITE-001` records the legacy direct write path |
| An unadmitted, wrong-domain, negative-control, entity-mismatched, or provenance-unbound source counts as independent | `TrustedEvidenceBuilder` filters to admitted, claim-path-bound observations; `assess_claim` re-resolves, re-admits, and re-binds every source and re-gates every observation |
| Calibration from an unrelated family certifies a claim | `CalibrationReport` is scoped to one `hypothesis_family_id`; `minimum_independent_episodes` uses distinct episode ids; a cross-family test is required |
| An assessment is computed but never recorded | `assess_claim` records it in the append-only `AssessmentLedger` before returning; a restart test proves the record |
| A hash-only historical manifest is mistaken for verification | Historical import is out of scope for Stage 2 and fails closed; a later governed-ingest stage must add the registry |

---

## 20. Plan self-review

### 20.1 Spec coverage

| Spec requirement | Stage 2 task |
| --- | --- |
| Knowledge/validity separation (`S1-CAP-003`) | Task 1 |
| Confidence decomposition (§4) | Task 2 |
| Source/timing/entity/transformation/agreement dimensions | Tasks 2–3 |
| Capability knowledge gate inside the assessment | Tasks 1 and 7 |
| Trusted context and evidence admission | Task 7 |
| Calibration family/episode scope | Task 4 |
| Policy anchor selection | Task 5 |
| Assessment persistence and abstention counts | Task 7 |
| Baseline calibration and drift (§9); adaptive conformal remains later | Task 4 |
| Staleness and half-life (§5) | Task 5 |
| Reference domain freshness policies | Task 5 |
| Abstention (§4) | Task 6 |
| Assessment composition | Task 7 |
| CI and performance evidence | Task 8 |
| Extreme audit and checkpoint | Task 9 |
| No execution authority | Global constraint + every contract |
| No Stage 3/4/5/6 work | §2.2 + audit lane 17 |

### 20.2 Type consistency

- `KnowledgeStamp.known_at` is an `int`; an unknown clock is represented by `None` at the
  `evaluate_clock` boundary, not by a sentinel timestamp. `KnowledgeStamp` is sealed and only
  `stamp_live` constructs it.
- `SourceCapabilityRegistry.knowledge_of` returns `CapabilityKnowledge | None`;
  `as_known_at` returns `SourceCapability | None` and delegates to `knowledge_of`.
- `TrialLedger.family_known_at` returns `tuple[TrialRecord, ...]`.
- `ClaimRequest` holds a claim id, decision time, evidence package, and policy **ids**; it holds no
  clock, registry, ledger, known-node set, or policy object. `EpistemicAssessment.confidence`,
  `staleness`, `calibration`, and `provenance` are optional because an unknown capability cannot
  produce them.
- `TrustedAssessmentContext` owns the clock, capability/trial/provenance stores, known-node store,
  calibration/assessment ledgers, freshness registry, and policy registry. `KnownObservation` and
  `KnowledgeStamp` are sealed; `TrustedIngest` is the only writer.
- `AssessmentLedger.record` stamps `known_at` with its engine clock; the assessment stores
  `capability_known_at` and the policy ids/versions separately from the ledger row's `known_at`.
- `ConfidenceProfile.aggregate_bp` is `int | None`; `None` means unmeasured, never zero.
- `CalibrationReport.hypothesis_family_id` is required; `status` is one of the five declared statuses;
  `abstention_count` and `opportunity_count` are `int | None`, and `abstention_rate` is derived from
  them.
- `StalenessAssessment.freshness_bp` is `int | None`; `None` means unknown policy, never fresh.
- `AbstentionDecision.reasons` is a tuple of declared reason strings; `RegimeSupport` is the single
  regime representation.
- `EpistemicAssessment.status` is `RESEARCH_READY` or `ABSTAINED`.
- Every authority flag is exactly `False`.

### 20.3 Placeholder scan

No unresolved placeholder marker or unspecified default remains. `TrustedAssessmentContext`,
`TrustedIngest`, `PolicyRegistry`, `KnownNodeStore`, `TrustedEvidenceBuilder`, and
`select_freshness_anchor` have concrete signatures in §7.3/§10.2/§12.1; `build_context` is the only
production constructor. `ClaimForecast._build` and `ClaimResolution._build` are private classmethods
that take the recorded fields, validate them, compute the canonical digest, and return the frozen
record; `draft_fields` and `resolution_fields` are private field-mapping helpers, and
`_insert_forecast`/`_insert_resolution`/`_require_forecast` are private SQL helpers. The public
calibration interface is `ClaimForecastDraft`/`ClaimForecast`/`CalibrationLedger`, not those helpers.
The assessment ledger SQL is specified in §12.2; the assessment reuses
`Observation`/`WorldStateGraph` instead of inventing a second world-state type. The only open
decisions are explicitly deferred to their owning stages in §2.2.

### 20.4 Scope ruling

Stage 2 remains one plan because the five concerns form one assessment pipeline: knowledge time gates
the inputs, confidence decomposes them, calibration qualifies the probabilistic claim, staleness decays
it, and abstention decides whether it may be used. Splitting them into separate plans would create
circular dependencies (calibration needs the knowledge gate; abstention needs confidence and
staleness) without reducing implementation risk. Stage 2 adds zero providers, zero execution paths,
and zero Stage 3/4 models.

### 20.5 Final plan ruling

Stage 2 turns the trust substrate's recorded facts into a defensible research assessment. It does not
make ICARUS more capable of finding signals; it makes ICARUS less able to overstate what it knows. A
`RESEARCH_READY` result is evidence that the assessment pipeline held, not proof that the claim is
true, profitable, or executable.

---

## 21. Execution policy

The user's standing preference is the higher-scrutiny route. Stage 2 execution must use the available
independent-review lifecycle where present; otherwise it must record the limitation and use the native
fallback in Task 9 Step 4. Do not claim an unavailable reviewer ran.

Required execution skills:

- `superpowers/using-superpowers`
- `superpowers/executing-plans` when no worker lifecycle exists
- `superpowers/test-driven-development`
- `superpowers/systematic-debugging` on every unexpected failure before proposing a fix
- `superpowers/requesting-code-review` before the final verdict
- `superpowers/verification-before-completion`

Coordination requirements:

- publish a `PLAN` or `CLAIM` before modifying the Stage 2 paths;
- publish `WAITING` while CI/review is pending;
- publish `COMPLETE` only with fresh evidence (head, run/job IDs, test counts, audit path);
- never place credentials, tokens, or licensed raw payloads in coordination records;
- keep live broker arming disabled.

**Stop condition:** Stage 2 planning ends with this document. Stage 2 implementation begins only after
explicit user authorization, and every implementation artifact keeps `execution_authorized=false`.
Stage 3 planning is the next cycle; do not implement Stage 3 inside this plan.
