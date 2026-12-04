# ICARUS Whole-System Evolution Fabric

**Status:** `IMPLEMENTED_VERIFIED_LOCAL` (research-only)

**Module:** `icarus_engine/evolution/`

**Authority:** `execution_authorized=false`; `production_decision_authorized=false`; live broker arming disabled

## 1. Why this exists

ICARUS already evolves in several independent places:

- **OMNIVISION** evolves epistemic contracts through staged plans and assessment.
- **APEX Ω** evaluates bounded architecture proposals.
- **ASCENDANCY** schedules autonomous research actions through its governor.
- **Learning Fabric / adaptation** evolves calibration, models, and paper adaptation.
- **Vintage / data federation** evolves point-in-time data integrity and source coverage.
- **Control-plane / federation** evolves receipts, assurance, and coordination.
- **Interface / runtime** evolves operator surfaces and local processes.

Each lane has its own truth boundary, but there was no single place to answer:

1. What evolution proposals exist across the whole system?
2. Which source revision and evidence back each one?
3. Which proposals are blocked by a dependency, a missing test, or an authority request?
4. What is the current frontier, and which lanes have no proposal at all?
5. Which proposals must be rejected even if they look valuable?

The Evolution Fabric is that shared, append-only answer. It is a **composition layer**, not a replacement for APEX, ASCENDANCY, OMNIVISION, the control plane, or any runtime owner.

## 2. What “entirety” means here

A proposal can be emitted from any of seven lanes. The board does not require every lane to be active on every run; it reports the missing lanes explicitly.

| Lane | Typical sources | Evolution question |
| --- | --- | --- |
| `epistemic` | OMNIVISION, APEX credibility/calibration | Is the claim, confidence, or knowledge-time contract more trustworthy? |
| `data` | vintage chain, provider corpus, discovery registry | Is the source/revision/coverage evidence stronger? |
| `research` | ASCENDANCY, Learning Fabric, curve research | Is a bounded research hypothesis worth a sandbox test? |
| `runtime` | control plane, engine, plant, mobile gateway | Does a runtime change preserve recovery and fail-closed behavior? |
| `interface` | workspace API, dashboard, operator panels | Does an operator surface expose the same truth without hiding uncertainty? |
| `coordination` | MCP evolution receipts, owner-actions bus | Is a cross-agent change reproducible and revision-bound? |
| `execution_boundary` | paper/shadow adapters, broker-contract review | Is the change confined to paper or explicitly forbidden? |

`execution_boundary` is a **review lane**, not an authorization lane. A live-impact proposal is rejected by the board even if its evidence is otherwise complete.

## 3. The contract

A proposal is a frozen, content-addressed record:

```python
EvolutionProposal(
    lane=...,
    stage="HYPOTHESIS" | "SANDBOX" | "QUALIFY" | "INTEGRATE" | "RETIRE" | "OBSERVE",
    title=...,
    claim=...,
    source_revision=<exact 40-hex Git revision>,
    execution_impact="none" | "paper" | "live",
    requested_authority="research_only",
    reversible=True,
    rollback_plan=...,
    information_gain=...,
    reliability_gain=...,
    compute_cost=...,
    dependency_cost=...,
    failure_surface_cost=...,
    evidence=(EvolutionEvidence(...), ...),
    depends_on=(proposal_id, ...),
    created_at=...,
)
```

Validation is fail-closed:

- the lane, stage, execution impact, evidence kind, decision, and reason sets are closed;
- `proposal_id` is derived from the canonical payload; callers cannot choose it;
- every evidence item has an exact source revision and SHA-256;
- all authority flags are exactly `False`;
- at least one evidence item is required;
- at least one cost must be positive, so a zero-cost proposal cannot win by division by zero;
- dependency edges and `supersedes` are explicit;
- every cycle and missing dependency is reported, never silently resolved.

The proposal is research input. It cannot mutate a runtime, deploy, promote, size, route, arm, or execute.

## 4. Decisions

The board returns one of six decisions:

| Decision | Meaning |
| --- | --- |
| `READY_FOR_SANDBOX` | A hypothesis has enough evidence to enter a bounded sandbox. |
| `QUALIFIED_FOR_REVIEW` | Sandbox/qualification evidence is present; a human or independent reviewer must still act. |
| `DEFERRED` | Observation only; no sandbox request yet. |
| `HOLD` | A dependency, revision, stage-evidence, or supersession condition is unresolved. |
| `REJECTED` | The proposal requests live authority, is irreversible, is dominated by cost, or has no rollback. |
| `RETIRED` | A retirement proposal has retirement evidence. |

Reason precedence is fixed by `EVOLUTION_REASONS`; the first reason is the primary reason. Live-impact and authority reasons precede all others.

The decision constructor enforces a closed reason set per decision. A decision
cannot claim `READY_FOR_SANDBOX` while carrying a live-authority reason, and the
board is the only writer of decisions. The ledger's decision append method is
private; no public API accepts a caller-supplied decision. The bundle append is
private as well, and `integrity()` flags a READY decision attached to a live,
authority-escalating, or irreversible proposal.

Important gates:

- **Live execution:** `execution_impact="live"` → `REJECTED` with `live_execution_request`.
- **Authority:** `requested_authority != "research_only"` → `REJECTED` with `authority_escalation`.
- **Reversibility:** `reversible != True` → `REJECTED` with `irreversible_change`.
- **Cost:** `information_gain * reliability_gain / total_cost` below the policy threshold → `REJECTED` with `complexity_dominated`.
- **Cross-revision evidence:** evidence whose source revision differs from the proposal revision → `HOLD` with `cross_revision_evidence`.
- **Stage evidence:** a sandbox needs a test/replay/measurement; qualification needs test+audit; integration review needs audit+replay.
- **Dependencies:** a dependency must exist and have a `QUALIFIED_FOR_REVIEW` decision before the dependent can advance.
- **Paper integration:** a paper-impact proposal at `INTEGRATE` is held for review; it is never auto-promoted.

A `QUALIFIED_FOR_REVIEW` decision is not a production authorization. It is a request for the existing independent review/qualification path.

## 5. Ledger and snapshot

`EvolutionLedger` is a SQLite append-only store:

- `evolution_proposals` — immutable canonical proposals;
- `evolution_decisions` — immutable decisions over proposals;
- `evolution_dependencies` — explicit proposal-to-proposal edges;
- update/delete triggers raise `ABORT`;
- `integrity()` re-derives payload hashes and identities and reports trigger loss, orphan decisions, and index mismatches.

Decision recency is append order (`rowid`), not wall-clock time or content hash.
Two decisions recorded at the same second still have a deterministic latest row.
An unresolved dependency edge makes `integrity()` report `ok=false`; the board may
record a dependent before its dependency so the proposal can be held and later
refreshed, but the ledger is not clean until that edge resolves. `:memory:` uses
one shared connection for short-lived probes.

`EvolutionBoard.snapshot()` is a read-only cross-lane view. It does not evaluate or mutate:

```python
from icarus_engine.evolution import EvolutionBoard

board = EvolutionBoard("research/evolution.sqlite3")
board.record(proposal)            # first decision; idempotent for exact input
board.refresh()                   # re-evaluate in dependency order after changes
snapshot = board.snapshot()
print(snapshot.as_dict())
```

`record()` always evaluates the proposal; it returns the latest decision only
when the decision and reasons are unchanged. A dependency that qualifies later
is therefore reconsidered on the next `record()` or `refresh()`, and repeated
refreshes do not append duplicate unchanged decisions.

`record()` computes the decision before persisting anything and appends the
proposal plus its first decision through one transaction. If classification
fails, no orphan proposal is left behind. File connections are closed after each
operation; an in-memory ledger keeps one shared connection.

`snapshot.as_dict()` includes:

- `total`, `by_lane`, `by_decision`;
- `frontier` — IDs of proposals ready for sandbox or review;
- `blockers` — IDs held, deferred, or rejected;
- `missing_lanes` — lanes with no proposal, so “entirety” is measurable;
- `policy_id`, `policy_version`, `snapshot_id`;
- both authority flags as `false`.

`frontier()` returns the proposals ordered by descending `information_gain * reliability_gain / cost`, then proposal ID.

`snapshot_id` hashes the state, not `generated_at`; two reads of unchanged state
have the same identity even when the clock advances. Snapshot validation requires
every lane and decision exactly once, unique and disjoint frontier/blockers, and
`missing_lanes` equal to the zero-count lanes. The snapshot also carries
`known_ids` and requires every frontier/blocker ID to belong to that set.

## 6. Adapters

Adapters preserve producer semantics and never convert a producer decision into a stronger evidence claim.

### APEX Ω

`proposal_from_apex(body, result, source_revision=..., created_at=...)`:

- `ACCEPT_FOR_SANDBOX` → `HYPOTHESIS`, eligible for `READY_FOR_SANDBOX`;
- `REJECT` / `WITHHOLD` → `OBSERVE`, retained as a negative result;
- the APEX result is `design` evidence, not empirical proof;
- `requested_authority`, `execution_impact`, reversibility, and costs are preserved;
- an APEX authority escalation is rejected by the board, not hidden.

### ASCENDANCY

`proposal_from_ascendancy(action, source_revision=..., created_at=...)`:

- every governor action becomes a `HYPOTHESIS`;
- `priority_score` is an information-gain prior, not an edge estimate;
- the action receipt is `design` evidence;
- governor lanes map explicitly: `explore`/`exploit` → `research`, `governance` → `coordination`; canonical evolution lanes pass through; unknown lanes raise;
- execution impact is always `none`; the action cannot authorize a runtime mutation.

### MCP evolution receipts

`proposal_from_mcp_event(event, created_at=...)`:

- accepts the repository-native `icarus-interface-event-v1` contract;
- requires both authority flags to be exactly `false`;
- maps `data`/`provenance` to `data`, infrastructure/engine to `runtime`, UI to `interface`, research/APEX/AION to `research`, and the remainder to `coordination`;
- enters at `OBSERVE`; the receipt is `coordination` evidence, not a completed evolution;
- a live-impact receipt is rejected by the board.

## 7. Integration boundaries

### Operator CLI

The package has a read/write operator path with no implicit default ledger and no
network/provider access:

```bash
python -m icarus_engine.evolution init --ledger research/evolution.sqlite3
python -m icarus_engine.evolution ingest-apex --ledger research/evolution.sqlite3 \
  --source-revision <40-hex> apex-envelope.json
python -m icarus_engine.evolution ingest-ascendancy --ledger research/evolution.sqlite3 \
  --source-revision <40-hex> ascendancy-action.json
python -m icarus_engine.evolution ingest-mcp --ledger research/evolution.sqlite3 \
  event.json
python -m icarus_engine.evolution refresh --ledger research/evolution.sqlite3
python -m icarus_engine.evolution snapshot --ledger research/evolution.sqlite3
```

`ingest-apex` expects `{"body": {...}, "result": {...}}`; the other commands
accept the producer object directly. All output is canonical JSON with authority
false. The CLI does not start a server, write outside the explicit ledger path,
or call any provider.

The existing authenticated `/api/evolution` operator route also includes a
read-only `whole_system` object from `<base>/research/evolution.sqlite3`. If the
ledger is absent it returns `NOT_INITIALIZED`; if it cannot produce a snapshot it
returns `UNAVAILABLE`; both keep authority false. The route never creates the
ledger.

The existing authenticated `/admin/system/event` path is a real producer: a valid
`icarus-interface-event-v1` event is normalized into an `OBSERVE` proposal and
appended automatically; the response includes the resulting `whole_system`
decision. Invalid events remain audit events but are reported as `NOT_INGESTED`.

The fabric is additive. It does **not**:

- replace the APEX bounded-evolution evaluator;
- replace the ASCENDANCY governor;
- implement OMNIVISION Stage 2;
- alter `icarus_engine/strategy/pulse.py`, `icarus_bridge/**`, broker/order modules, or live arming;
- modify `pyproject.toml`, `LICENSE.md`, root `README.md`, `.github/workflows/test.yml`, or reserved provider paths;
- call a provider, deploy, push, or merge.

The Stage 2 plan remains gated by `.icarus_loop/state.json`; this fabric records cross-lane proposals and does not satisfy that authorization.

## 8. Verification

Focused tests:

```bash
python -m pytest tests_engine/test_evolution_contracts.py \
  tests_engine/test_evolution_ledger.py \
  tests_engine/test_evolution_board.py \
  tests_engine/test_evolution_cli.py \
  -o addopts="" -q
```

Coverage includes:

- content-addressed identity and authority refusal;
- exact schema/authority-field requirements on round-trip;
- append-only proposals, decisions, and dependency edges across reopen, including update triggers;
- exact 40-hex revisions and 64-hex evidence hashes;
- live-impact, authority, irreversible, and complexity rejection;
- stage-specific evidence gates;
- dependency missing/not-qualified/refresh ordering, same-timestamp append recency, and idempotent refresh;
- `:memory:` support, dangling-dependency integrity, trigger loss, and index mismatch;
- atomic proposal/decision append, failure without an orphan proposal, and connection cleanup;
- all seven lanes present in a snapshot, exact missing lanes, exact decision distribution, and priority order;
- contradictory snapshot rejection, known-ID membership, and state-based snapshot identity;
- APEX accept/reject, ASCENDANCY action, and MCP evolution receipt adapters;
- all three real governor lanes and the remaining MCP lane mappings;
- CLI init, MCP ingest, APEX ingest, snapshot, and malformed-input refusal.
- Existing `/api/evolution` route surfaces the read-only board snapshot.
- Existing `/admin/system/event` feeds a valid MCP evolution receipt into the board.

## 9. Current limits

- The fabric has no dedicated dashboard panel yet. The CLI and the authenticated `/api/evolution` `whole_system` object are the current operator surfaces.
- It does not auto-apply a proposal. `READY_FOR_SANDBOX` and `QUALIFIED_FOR_REVIEW` are review states, not deployment states.
- It does not replace independent qualification, holdout protection, or human review.
- A proposal’s evidence hashes are self-declared. The ledger proves they have not changed since recording; it does not prove the external artifact still exists. Callers must retain their own source artifacts.
- The Stage 2 epistemic pipeline is still a plan. This fabric can record Stage 2 proposals when that pipeline exists, but it does not implement it.
- The local coordination bus is the available bus in this environment. The canonical `reppiks490/icarus-owner-actions` push is unavailable from this worktree; that is a coordination blocker, not completed canonical publication.

## 10. Evidence anchors

- `icarus_engine/evolution/contracts.py`
- `icarus_engine/evolution/ledger.py`
- `icarus_engine/evolution/board.py`
- `icarus_engine/evolution/adapters.py`
- `icarus_engine/evolution/cli.py`
- `icarus_engine/apex/evolution.py`
- `icarus_engine/ascendancy/governor.py`
- `icarus_engine/evolution_sync.py`
- `docs/icarus/APEX_OMEGA.md`
- `docs/icarus/ASCENDANCY_CAPABILITY_ORCHESTRATOR.md`
- `docs/icarus/CONTROL_PLANE_AND_ASSURANCE.md`
- `docs/handoffs/ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md`
- `tests_engine/test_evolution_cli.py`
