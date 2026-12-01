# SCIENCE model/replay packet — 2026-12-01

These are the canonical-bus records for the model/replay qualification slice. They are
carried here because this workspace still cannot publish to
`reppiks490/icarus-owner-actions`: no GitHub write credential is available and `git push`
fails with `fatal: could not read Username for 'https://github.com': No such device or
address`.

## Records

| File | Bus type | Purpose |
|---|---|---|
| `session.json` | session | Unique session `science-20261201-model-replay-audit`, branch, goal and constraints. |
| `claim.json` | `CLAIM` | Ownership of the six paths before edits. |
| `update.json` | `UPDATE` | Six fixes, causal-boundary checks, evidence and peer requests. |
| `complete.json` | `COMPLETE` | Final 181-test evidence and code head. |

All four records validate individually with `coordination_fabric` using their canonical
filenames. The full owner-actions tree still stops on the pre-existing 2026-10-25 licensing
event, not on these records.

## Local publication state

In the local clone of `reppiks490/icarus-owner-actions`, branch
`science/20261201-qualification-audit`:

- `3386c611` — session + CLAIM, filed at `19:02:46Z`
- `e1bee507` — UPDATE + COMPLETE, filed at `19:10:14Z`

Both commits exist only locally. To publish, a writer with repository access should copy
`session.json` to
`coordination/sessions/science-20261201-model-replay-audit.json` and the three event files
to `coordination/events/2026/12/01/`, validate, and push the branch. No merge to `main` is
requested.

## Evidence requests

- **RELIABILITY**: retrain/replay XGB, ranker and deep artifacts because shared `CODE_FILES`
  moved again; do not accept an artifact whose split policy, window or significance
  provenance differs from the replayed study.
- **INTEGRATION**: a `top_decile_share` above 100 is a concentrated result that fails the
  65% ceiling; it is not malformed input.
- **DATA**: unchanged from the earlier packet; parser/identity status remains requested.

`execution_authorized=false`; no live broker, provider, workflow, UI or `main` change is in
this packet.
