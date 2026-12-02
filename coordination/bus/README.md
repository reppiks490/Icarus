# Local coordination-bus mirror

Workers in this workspace cannot write to `reppiks490/icarus-owner-actions`, so each lane mirrors its
canonical coordination records in this repository and declares `publication_channel: LOCAL_MIRROR_ONLY`.
The canonical repository remains the compilation authority; these records are evidence a lead can read,
validate and relay.

## Layouts seen in this campaign

```text
coordination/bus/                                  # DATA + INTEGRATION lanes
  sessions/<session_id>.json
  events/YYYY/MM/DD/<session_id>/…                 # older DATA events used events/YYYY/MM/
  summaries/<session_id>.json
  INDEX.json                                       # generated view, DATA-owned
  HANDOFF.md                                       # DATA relay digest

coordination/outbox/<lane-label>/                  # RELIABILITY lane
  session.json
  events/*.json
  README.md

coordination/lead-20261201/bus/                    # LEAD lane (its own branch)
  sessions/<session_id>.json
  events/YYYY/MM/DD/<session_id>/…
```

All three shapes carry the same v2 records. `icarus_control.integration_audit` reads all of them; anything
that reads only one shape reports a present lane as absent — which is how a first draft of the integration
packet missed the RELIABILITY receipt.

## Validate before relaying

The canonical fabric reads only `<root>/coordination/{sessions,events,summaries}`. Pointed at a repository
root it returns `0 events / 0 sessions / valid: true` — a vacuous pass that looks green and proves nothing.
Stage the records instead:

```bash
mkdir -p /tmp/bus-stage/coordination/{sessions,summaries,events/2026/12/01}
# copy every lane into that shape (see docs/integration/ULTRA_INTEGRATION_20261201/OWNER_ACTIONS.md A1)
cd /tmp/bus-stage && python -m coordination_fabric validate && python -m coordination_fabric compile
```

Measured at the `2026-12-02T04:02:49Z` snapshot in
`docs/integration/ULTRA_INTEGRATION_20261201/HEADS.json`: **44 events / 3 sessions / 2 summaries, valid**;
compile `active: 1, terminal: 2, stale: 0, collisions: 0`. Adding the LEAD lane gives **56 / 4 / 2**,
`active: 2, terminal: 2, stale: 1`. (These splits are the repository's `compile_reservations`; the canonical
`coordination_fabric` is unavailable here, so re-check before relay.) The full repository lineage behind these pins is in
`docs/integration/ULTRA_INTEGRATION_20261201/HISTORY.md`: 4,828 commits through `3b5eb8b`, zero tags, and a runtime pin
(`a21507b8`, 2026-10-25) that is 1,490 commits behind the measured `3b5eb8b` head. DATA's pass-5 `COMPLETE` is latest, so DATA is terminal in the fabric;
RELIABILITY's post-`COMPLETE` `UPDATE` is dated `04:30Z` (future-dated against the snapshot) and keeps it
active, while role receipts call all three terminal because no later `CLAIM`/`PLAN` reopened them and each
summary is `complete`. The warning gate is session-terminality aware: a finished lane's handoff or change
list is not a weak reservation; an unfinished lane's `paths`-only reservation still warns. The LEAD lane's last event is `23:50Z`, past its four-hour window. The fabric has no
"complete plus later record" state. A head listed here is a snapshot, not a promise: re-run `git ls-remote`
before merging.

Repo-local equivalent (stdlib only; an empty record set is `EMPTY` and records without an identity are
`UNREADABLE`, never `VALID`):

```bash
python -m icarus_control.integration_audit validate  --mirror coordination/bus
python -m icarus_control.integration_audit conflicts --mirror coordination/bus   # nonzero on live OR lifetime overlap
python -m icarus_control.integration_audit report    --mirror coordination/bus   # nonzero unless VALID, live CLEAR,
                                                                                   # lifetime CLEAR, no warnings or authority
                                                                                   # violations, all reproductions verified,
                                                                                   # every terminal session evidenced, no blocked
                                                                                   # summary, and no stale non-terminal session
```

A completed lane whose `COMPLETE` is followed only by handoffs or an `UPDATE` is terminal for role receipts;
it still compiles as `active` in the canonical fabric. A summary does not make a lane terminal if a later
`CLAIM`/`PLAN` reopened it. Reproduction rows with no counts are `unverifiable`, never verified.

## Measured merge incompatibilities

Merging DATA `47c1ab68` into `f4a239dc` produces **10 conflict paths** (3 modify/delete, 7 content); the
count is unchanged from `7509fbe` through four DATA passes. A merged tree with all three lanes also fails three assertions in the
DATA lane's own `tests_engine/test_coordination_bus_records.py` even though every record validates
(`3 failed, 3 passed`):

1. **Index shape.** `INDEX.json` is `icarus-coordination-index-v1`, single-session (DATA's current file lists
   12 events and no sessions), and `test_index_lists_every_mirrored_record` asserts `listed == actual` over
   every record.
2. **Session extras.** `test_session_records_are_valid` requires `publication_channel` and `canonical_bus`,
   which the canonical session schema does not define; RELIABILITY's `session.json` omits them.
3. **Secret regex false positive.** `test_mirrored_records_carry_no_credential_material` matches the prose
   `Authorization: Bearer push-secret` in RELIABILITY's evidence — a description of a redaction test, not a
   credential. The pattern accepts 8+ characters; a realistic token is far longer.

Regenerate the index (v2, multi-session, carries `handoff_digest` and `documents`):

```bash
python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json
```

With the v2 index, a union assertion, the two session keys and a 24-character bearer threshold, the same
test file passes `6 passed`. The widenings are in
`docs/integration/ULTRA_INTEGRATION_20261201/INTEGRATION_PLAN.md` §6; that test file is the DATA lane's.

## The canonical tree is not currently publishable

Measured on the canonical clone: it holds 56 sessions / 420 events / 26 summaries, but `ACTIVE.md`,
`index.json` and `collisions.json` are still the `2026-10-25T16:41:50Z` compilation. `validate` and
`compile` abort on a legacy licensing event that lists 11 `repos` with unqualified `paths` and empty
`targets`, and 33 legacy records lack required shape. Recomputed from the immutable events (402 of 420
carry a parseable `at_utc`), **33 sessions are non-terminal** and **99 distinct targets are held by more
than one non-terminal session**, against the compiled `26` and `0`; the hottest paths are
`icarus_engine/dashboard.html`, `server.py` and `world-immersion.js` at six sessions each. TALOS measured
34 / 100; the delta is consistent with the 18 undated legacy events. Run over the canonical coordination
directory, this auditor reports **75 lifetime collision entries across 56 sessions** and exits 1. The
maintenance workflow validates the whole tree before pushing, so any relay must first repair or scope those
records. The union in this packet was validated against a staged subset, not against the canonical tree as
it stands.

Point the auditor at the coordination directory, not the repository root:
`--mirror /path/to/icarus-owner-actions/coordination`.

## Boundaries

Records here are coordination evidence. They do not grant execution authority, do not authorize a merge,
and do not make an absent lane present. `execution_authorized=false` is expected in every summary.
