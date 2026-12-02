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

Measured for the three-lane union: `{"events": 29, "sessions": 3, "summaries": 2, "valid": true}`,
`active: 1, terminal: 2, collisions: 0`. The `active: 1` is RELIABILITY's post-`COMPLETE` handoffs.

Repo-local equivalent (stdlib only; an empty record set is `EMPTY` and records without an identity are
`UNREADABLE`, never `VALID`):

```bash
python -m icarus_control.integration_audit validate  --mirror coordination/bus
python -m icarus_control.integration_audit conflicts --mirror coordination/bus   # nonzero on live OR lifetime overlap
python -m icarus_control.integration_audit report    --mirror coordination/bus   # nonzero unless VALID, live CLEAR,
                                                                                   # lifetime CLEAR, all reproductions verified,
                                                                                   # every terminal session evidenced, no blocked
                                                                                   # summary, and no stale non-terminal session
```

A completed lane whose `COMPLETE` is followed only by handoffs is terminal for role receipts; it still
compiles as `active` in the canonical fabric. A summary does not make a lane terminal if a later
`CLAIM`/`PLAN` reopened it. Reproduction rows with no counts are `unverifiable`, never verified.

## Measured merge incompatibilities

A merged tree with all three lanes fails three assertions in the DATA lane's own
`tests_engine/test_coordination_bus_records.py` even though every record validates (`3 failed, 3 passed`):

1. **Index shape.** `INDEX.json` is `icarus-coordination-index-v1`, single-session, and
   `test_index_lists_every_mirrored_record` asserts `listed == actual` over every record.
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
`targets`, and 33 legacy records lack required shape. The maintenance workflow validates the whole tree
before pushing, so any relay must first repair or scope those records. The union in this packet was
validated against a staged subset, not against the canonical tree as it stands.

Point the auditor at the coordination directory, not the repository root:
`--mirror /path/to/icarus-owner-actions/coordination`.

## Boundaries

Records here are coordination evidence. They do not grant execution authority, do not authorize a merge,
and do not make an absent lane present. `execution_authorized=false` is expected in every summary.
