# Local coordination-bus mirror

Workers in this workspace cannot write to `reppiks490/icarus-owner-actions`, so each lane mirrors its
canonical coordination records here and declares `publication_channel: LOCAL_MIRROR_ONLY` in its session
record. The canonical repository stays the source of truth for compilation; this directory is evidence a
lead can read, validate and relay.

## Layout

```text
coordination/bus/
  sessions/<session_id>.json          # one stable identity per workstream
  events/YYYY/MM/DD/<session_id>/…    # immutable notes (older lanes used events/YYYY/MM/)
  summaries/<session_id>.json         # durable terminal summary
  INDEX.json                          # generated view — see "Known incompatibility"
```

Schemas are the canonical v2 records: `icarus-coordination-session-v2`, `icarus-coordination-event-v2`,
`icarus-coordination-summary-v2`. Extra keys (`publication_channel`, `canonical_bus`, `goal_result`,
`residual_blockers`, `execution_authorized`) are additive and are not read by the canonical validator.

## Validate before relaying

The canonical fabric only reads `<root>/coordination/{sessions,events,summaries}`. Pointing it at a
repository root therefore reports `0 events / 0 sessions / valid: true` — a vacuous pass that looks green
and proves nothing. Stage the mirror instead:

```bash
mkdir -p /tmp/bus-stage/coordination
cp -r coordination/bus/sessions coordination/bus/events coordination/bus/summaries /tmp/bus-stage/coordination/
cd /tmp/bus-stage && python -m coordination_fabric validate && python -m coordination_fabric compile
```

Repo-local equivalent (stdlib only, non-vacuous by construction — an empty record set is reported `EMPTY`,
never `VALID`):

```bash
python -m icarus_control.integration_audit validate  --mirror coordination/bus
python -m icarus_control.integration_audit conflicts --mirror coordination/bus
python -m icarus_control.integration_audit report    --mirror coordination/bus
```

## Known incompatibility

`INDEX.json` (`icarus-coordination-index-v1`) is single-session: it carries one `session_id`, one
`session_record` and one `summary_record`, and `tests_engine/test_coordination_bus_records.py` asserts that
the listed paths equal **every** record in the mirror. A second lane adding records therefore breaks that
test even though the records are valid. Regenerate at merge time:

```bash
python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json
```

and widen the assertion to a union over `sessions[]`, `events[]` and each `summary_record`. Details in
`docs/integration/ULTRA_INTEGRATION_20261201/INTEGRATION_PLAN.md` §3.2 and §6.

## Boundaries

Records here are coordination evidence. They do not grant execution authority, do not authorize a merge,
and do not make an absent lane present. `execution_authorized=false` is expected in every summary.
