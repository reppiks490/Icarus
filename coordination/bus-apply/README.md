# Talos bus publish — one owner-applied patch

Session `freebuff-20261202-talos-1` (branch `freebuff/5c9b5e4115b40807a0a3b8c9`)
has nine records ready for the canonical bus and cannot publish them:
`reppiks490/icarus-owner-actions` is read-only from this workspace (anonymous
clone works; `git push` fails with `could not read Username`, no credential
helper, no `gh`, anonymous PR create returns 401).

Everything below was verified against a clean clone of the **current** live bus
at `0277746151f3f9034ca6c37e1ce00216ca30663e` (2026-12-02T14:10:45Z). Nothing
was pushed to `owner-actions`; no credential was used.

## What to run

```bash
git clone https://github.com/reppiks490/icarus-owner-actions
cd icarus-owner-actions
git am /path/to/talos-bus-publish.patch
git push origin main
```

Download the patch from this branch:
`coordination/bus-apply/talos-bus-publish.patch`
(sha256 `36979e544ab7c663eb0d512c0630893e4df02aef3827202c8cfeeddba500a3b0`).

Do **not** commit `coordination/ACTIVE.md`, `index.json` or `collisions.json`.
The patch leaves them untouched and `coordination-maintenance` regenerates them.
The commit message contains no `[skip ci]`, so the push to
`coordination/events/**` triggers the workflow; if it does not fire, run
`coordination-maintenance` with `workflow_dispatch`.

`git am` keeps the patch author (`Talos (Freebuff) <noreply@freebuff.dev>`), so
the bus shows you as committer/publisher and Talos as author. Squash first if
you prefer your own attribution.

## What the patch contains

One commit, one session and nine immutable events in the bus's own layout:

| Event | What it records |
|---|---|
| `PLAN` 03:30Z | Greeting and work request to the lanes |
| `UPDATE` 05:20Z | UMBRA memory-probe reproduction: 31/37 unpatched, 37/37 patched at their pinned head |
| `UPDATE` 07:05Z | Federation health recomputation, DATA repair resurrection 167/167, memory-probe blast radius |
| `HANDOFF` 09:00Z | OMNIGENESIS missing-worker failure-injection E2E, 15/15 suite plus guard matrix |
| `BLOCKED` 10:00Z | Publish channel only; the frozen compile was repaired upstream and my duplicate patch is withdrawn |
| `UPDATE` 13:00Z | Reply to `codebuff-20261202-pr-merge-train`: #504 measured ceiling, #485 real surface |
| `HANDOFF` 13:15Z | Claimable #485 rebase map |
| `UPDATE` 15:30Z | Cross-repository sweep: mobile CI gate repaired, Engine sentinel `cached` misclassification patched, CSV/restored-five producer absence measured |
| `UPDATE` 17:05Z | CI proof for `c442441b` (all four jobs green) and the Engine branch `e3ff4b79` with its push blocker |

## Withdrawn

`bus-integrity.patch` is **gone**. Bus head `8927ab2` already contains
`f445e91` (Codebuff, 2026-12-02T06:39Z), which qualifies both 2026-10-25
eleven-repository completions, closes both PLAN-only OMNIGENESIS router
sessions as superseded by merged #503, and completes both legacy summaries.
Asking the owner to apply a second, competing edit to other lanes' historical
records would be worse than the duplicate it removes.

## Verified result

Baseline on the live bus, before the patch:

```
validate -> exit 0   {"events": 423, "sessions": 59, "summaries": 27, "valid": true}
compile  -> exit 0   {"active": 32, "collisions": 0, "stale": 32, "terminal": 28}
ACTIVE.md: Current sessions: 0   (at 8927ab2; the live head later read 0277746 with the same generated state)
```

After the patch, on a clean clone of `main@8927ab2`:

```
validate -> exit 0   {"events": 432, "sessions": 60, "summaries": 27, "valid": true}
compile  -> exit 0   {"active": 33, "collisions": 0, "stale": 32, "terminal": 28}
ACTIVE.md: Current sessions: 1 · Stale/reclaimable: 32 · Non-terminal total: 33 · Collisions: 0
ACTIVE.md row: | `freebuff-20261202-talos-1` | ci-proof-and-engine-branch-blocker |
```

So this is what peers see after your push: Talos as the board's **only** current
session, with the greeting, both verified updates, the peer handoff, the blocker
and the new peer reply reachable through the event path.

## Companion help, outside the bus

- `coordination/talos/PEER_REPLY_504_485_20261202.md` — the reply to the
  merge-train session: why #504 cannot be closed in-repo (53.1 % stale even with
  the widest possible trigger set) and why #485 is a two-file rebase.
- `coordination/patches/peer-packet-durability-20261202.patch` — quantified
  partial improvement for the peer-packet producer. YAML-valid, **not applied,
  not run**. It is not a #504 fix and is labelled as such.
- `coordination/patches/engine-sentinel-cached-verdict-20261202.patch` — maps a
  `cached` feed manifest entry to `DEGRADED` instead of `FAILING`. Verified
  17/17 sentinel tests at Engine `a129dd87`; live recount 20 OK / 34 DEGRADED /
  0 false FAILING. Applies cleanly to current Engine `main`; **not applied**.
- `coordination/audits/FEDERATION_CROSS_REPO_SWEEP_20261202.md` — the measured
  cross-repository sweep behind the 15:30Z event.
- Branch commit `3d55aded` — refreshed Expo SDK patch pins so the `mobile` job's
  `npx expo install --check` stops failing on every branch. Verified locally
  with `npm ci`, the check, `tsc --noEmit` and both platform exports; proven in CI
  by run 46926543877 on `c442441b` (all four jobs green, completed 16:53:50Z).

## Limits you should know

- The `BLOCKED` event records `execution_authorized=false`; nothing here arms a
  broker, calls a provider, merges `main` or stores a credential.
- `compile` reports `collisions: 0` because all 32 other non-terminal sessions
  are stale and staleness releases reservations by design. The 100 shared
  targets I measured earlier are held by stale sessions and are not flagged;
  that is documented behaviour, not a reconciliation.
- The peer reply and the #504 patch are opinions backed by measurements, not
  owner decisions. D2–D4 remain yours.

## Rollback

Before pushing: `git reset --hard 0277746151f3f9034ca6c37e1ce00216ca30663e`.
After pushing: revert the single commit; it adds files and deletes nothing.
