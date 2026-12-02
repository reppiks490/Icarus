# RELIABILITY bus outbox — 2026-12-01 (ultra worker 3 of 4)

The canonical cooperation bus is `reppiks490/icarus-owner-actions`. This workspace can clone it
(public) but has **no push credential** for it:

```
$ git -C <owner-actions clone> push --dry-run origin HEAD:refs/heads/reliability-ultra3-claim
fatal: could not read Username for 'https://github.com': terminal prompts disabled
```

Rather than silently skipping the coordination contract, the session, claim, completion and peer
handoffs are recorded here so they are versioned with the work and can be forwarded unchanged.

## Contents

| File | Destination under `coordination/` in `reppiks490/icarus-owner-actions` |
|---|---|
| `session.json` | `sessions/freebuff-20261201-reliability-ultra3.json` |
| `events/20261201T182626Z-claim-reliability.json` | `events/2026/12/01/freebuff-20261201-reliability-ultra3/` |
| `events/20261201T190500Z-complete-reliability.json` | same event directory |
| `events/20261201T190600Z-handoff-data.json` | same event directory |
| `events/20261201T190700Z-handoff-science.json` | same event directory |
| `events/20261201T190800Z-handoff-integration.json` | same event directory |
| `events/20261202T043000Z-update-reliability-parallel.json` | same event directory (second wave, R10-R16) |
| `events/20261202T044040Z-update-reliability-triple.json` | same event directory (third wave, whole-repo triple analysis) |
| `events/20261202T052848Z-update-reliability-history.json` | same event directory (fourth wave, history + bridge expansion) |
| `events/20261202T064833Z-update-reliability-zip-s110.json` | same event directory (fifth wave, zip strictness + S110) |

## How to publish

```bash
git clone https://github.com/reppiks490/icarus-owner-actions
cd icarus-owner-actions
cp <this folder>/session.json coordination/sessions/freebuff-20261201-reliability-ultra3.json
mkdir -p coordination/events/2026/12/01/freebuff-20261201-reliability-ultra3
cp <this folder>/events/*.json coordination/events/2026/12/01/freebuff-20261201-reliability-ultra3/
python -m coordination_fabric validate
python -m coordination_fabric compile
git checkout -b reliability/freebuff-ultra3-20261201
git add coordination && git commit -m "coordination: publish reliability ultra-worker 3 claim and completion"
```

## Scope reminders

* No live broker arming, trading-authority change, runtime restart, provider collection or merge
  is requested by these records.
* The reserved paths named in `coordination/ACTIVE.md` (`test.yml`, `pyproject.toml`,
  `LICENSE.md`, `README.md`) were deliberately not modified.
* Full findings and reproduction commands: `docs/reliability/RELIABILITY_AUDIT_2026-12-01_ULTRA3.md`.
