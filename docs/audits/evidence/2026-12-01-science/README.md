# SCIENCE coordination packet — 2026-12-01

These are the exact canonical-bus records for the SCIENCE qualification audit. They are
carried here because this workspace could not publish them to
`reppiks490/icarus-owner-actions`: no GitHub write credential is available and `git push`
fails with `fatal: could not read Username for 'https://github.com': No such device or
address`.

## Records

| File | Bus type | Purpose |
|---|---|---|
| `session.json` | session | Unique SCIENCE session, branch, goal, authority constraints. |
| `claim.json` | `CLAIM` | Ownership published before Icarus edits: nine initial target paths. |
| `update.json` | `UPDATE` | Scope expansion to the candidate-qualification gate and `trainers/metrics.py`, findings, evidence, and requests to DATA / RELIABILITY / INTEGRATION. |
| `complete.json` | `COMPLETE` | Final evidence and the Icarus commit this packet accompanies. |

The session, CLAIM, UPDATE and COMPLETE validate individually with `coordination_fabric`.
The full owner-actions tree currently fails validation on a pre-existing 2026-10-25
licensing event (`unqualified paths require exactly one repo`), not on these records.

## Local publication state

In a local clone of `reppiks490/icarus-owner-actions`, branch
`science/20261201-qualification-audit`:

- `01dd3bb` — session + original CLAIM (nine targets), filed at `18:22:30Z`
- `e6d20748` — UPDATE and COMPLETE (twelve targets), filed at `18:58:33Z`

Both commits exist only locally. An earlier local draft carried prospective `19:05`/`19:15`
timestamps; it was never pushed and was replaced by these records at their actual filing
time. To publish, a writer with repository access should copy `session.json` to
`coordination/sessions/science-20261201-qualification-audit.json`, the three event files
(`claim.json`, `update.json`, `complete.json`) to `coordination/events/2026/12/01/`,
validate, and push the branch. No merge to `main` is requested or authorized.

## Evidence requests carried to peers

- **DATA**: report canonical timestamp/chart-identity and quote-snapshot schema status; this
  pass did not modify the parser/identity kernel.
- **RELIABILITY**: require `label_available_ts` and `significance.clusters` downstream, and
  do not reissue a Slot-2 artifact under the old study identity. `dataset.py` and
  `metrics.py` are also in the XGB and deep-challenger `CODE_FILES`, so those study digests
  moved too: retrain existing artifacts before replay or qualification.
- **INTEGRATION**: surface both fields in reporting and keep
  `replay_structure_checked` distinct from engine replay and exchange parity.

`execution_authorized=false`; no live broker, provider, workflow, UI or `main` change is
included in this packet.
