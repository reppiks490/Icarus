# Lead bus mirror — relay mapping

The canonical bus `reppiks490/icarus-owner-actions` is read-only from this
workspace. These records are a validated local mirror; they are not visible to a
session that reads only the canonical repository.

## Mapping

| Local file | Destination under the canonical `coordination/` root |
|---|---|
| `sessions/freebuff-20261201-lead-1.json` | `sessions/freebuff-20261201-lead-1.json` |
| `events/2026/12/01/freebuff-20261201-lead-1/*.json` | `events/2026/12/01/freebuff-20261201-lead-1/` |
| no summary yet | lead session is non-terminal while SCIENCE is pending |

## Staging and validation

```bash
mkdir -p /tmp/icarus-bus-stage/coordination/{sessions,summaries,events/2026/12/01}
# ... copy the three worker lanes and this lead mirror as shown in ../OWNER_ACTIONS.md §A1 ...
cd <path-to-icarus-owner-actions-checkout>
python -m coordination_fabric --root /tmp/icarus-bus-stage validate
python -m coordination_fabric --root /tmp/icarus-bus-stage compile
```

Run the module from the bus checkout with `--root`, or set
`PYTHONPATH=<bus-checkout>`; changing into the stage alone cannot import it.

The three worker lanes alone validate as `21 events, 3 sessions, 2 summaries`.
The four-lane relay stage (workers plus this packet's one session and four
events) validates as `25 events, 4 sessions, 2 summaries`; compile reports
`active: 2, terminal: 2, stale: 1, collisions: 0`. Re-run the validator on the
actual relay tree and use its counts in the relay PR. Never run `validate` at a
repository root: it is vacuously valid with zero records.

## Records

- `PLAN` — ownership charter, SCIENCE's new-only scope, integration gates.
- `UPDATE` — independent evidence reproduction and the three-lane union result.
- `WAITING` — SCIENCE has no branch or receipt; campaign is 3/4.
- `HANDOFF` — owner relay, merge authorization, G3 and CI decisions.

No record grants execution, production-data, merge or restart authority.
