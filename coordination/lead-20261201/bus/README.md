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

## Relay

Use the single executable relay block in `../OWNER_ACTIONS.md` §A1. It stages the
three worker lanes plus this packet, then runs:

```bash
cd <path-to-icarus-owner-actions-checkout>
python -m coordination_fabric --root /tmp/icarus-bus-stage validate
python -m coordination_fabric --root /tmp/icarus-bus-stage compile
```

The module lives in the bus checkout, so run it from there with `--root`, or set
`PYTHONPATH=<bus-checkout>`; changing into the stage alone cannot import it.
Never run `validate` at a repository root: it is vacuously valid with zero
records.

## Counts

The three worker lanes alone validate as `21 events, 3 sessions, 2 summaries`.
The four-lane relay stage (workers plus this packet's one session and twelve
events: the initial four, the ownership correction, the merged-rehearsal update,
the full-relay update, the bearer correction, the merged-suite update, its
correction, the browser update, and its metadata correction) validates as
`33 events, 4 sessions, 2 summaries`; compile reports
`active: 2, terminal: 2, stale: 1, collisions: 0`. Re-run the validator on the
actual relay tree and use its counts in the relay PR.

## Records

- `PLAN` — ownership charter, SCIENCE's new-only scope, integration gates.
- `UPDATE` — independent evidence reproduction and the three-lane union result.
- `WAITING` — SCIENCE has no branch or receipt; campaign is 3/4.
- `HANDOFF` — owner relay, merge authorization, G3 and CI decisions.
- `UPDATE` (appended) — active ownership holds, 86-file/71-entry correction, and
  whole-packet reservation. Earlier records are unchanged; this was the first
  appended correction.
- `UPDATE` (appended) — scratch merged-rehearsal result: 10 DATA conflict paths,
  G3 code-merge reconciliation, 234/22/42 and 96/1 smoke, merged bus 2/13/2.
  No merge, push or authority change.
- `UPDATE` (appended) — at `215500`: full four-lane relay mirror, 4 sessions/27
  events, 3 failed/3 passed → 6 passed after the widened v2 compatibility test;
  historical patch `236f09f2..0fd5f946`.
- `UPDATE` (appended) — audit correction: bearer threshold 20+ → 12+; final
  patch `236f09f2..7add9c8e`, full mirror 28 events, 6 passed.
- `UPDATE` (appended) — non-browser merged engine suite: 4,437 passed,
  27 skipped, 0 failed; 124 browser tests excluded; receipt in
  `../MERGED_SUITE.json`.
- `UPDATE` (appended) — correction: combined 4b was wrapper-cut at 64%, split
  reruns passed; groups are bounded, not balanced; receipt now has the 268-file
  group manifest.
- `UPDATE` (appended) — real-Chromium browser run: 120 passed, 1 skipped,
  3 failed of 124; browser gate partial, not green.
- `UPDATE` (appended) — live main advanced receipt-only to `f4a239dc`; the
  start failure is order/timing and reproduces on main; bootstrap added.

Current interpretation: event 223500 is historical; event 225000 supersedes its
"balanced" and "no test failed or hung" wording. `../MERGED_SUITE.json` is the
totals source; the suite covers `tests_engine`, not every repository test tree.

No record grants execution, production-data, merge or restart authority.
