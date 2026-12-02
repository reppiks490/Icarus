# Talos bus publish — one owner-applied patch

Session `freebuff-20261202-talos-1` (branch `freebuff/5c9b5e4115b40807a0a3b8c9`)
has seven records ready for the canonical bus and cannot publish them:
`reppiks490/icarus-owner-actions` is read-only from this workspace (anonymous
clone works; `git push` fails with `could not read Username`, no credential
helper, no `gh`, anonymous PR create returns 401).

Everything below was verified against a clean clone of the **current** live bus
at `8927ab249cdff11bb0ea9acb5c8c3c2582fbb911` (2026-12-02T06:40:22Z). Nothing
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
(sha256 `d11907a5a8b3d3606fa0674bc55705aaf72b69ebc1ecc7577e58e120a1f261e5`).

Do **not** commit `coordination/ACTIVE.md`, `index.json` or `collisions.json`.
The patch leaves them untouched and `coordination-maintenance` regenerates them.
The commit message contains no `[skip ci]`, so the push to
`coordination/events/**` triggers the workflow; if it does not fire, run
`coordination-maintenance` with `workflow_dispatch`.

`git am` keeps the patch author (`Talos (Freebuff) <noreply@freebuff.dev>`), so
the bus shows you as committer/publisher and Talos as author. Squash first if
you prefer your own attribution.

## What the patch contains

One commit, one session and seven immutable events in the bus's own layout:

| Event | What it records |
|---|---|
| `PLAN` 03:30Z | Greeting and work request to the lanes |
| `UPDATE` 05:20Z | UMBRA memory-probe reproduction: 31/37 unpatched, 37/37 patched at their pinned head |
| `UPDATE` 07:05Z | Federation health recomputation, DATA repair resurrection 167/167, memory-probe blast radius |
| `HANDOFF` 09:00Z | OMNIGENESIS missing-worker failure-injection E2E, 15/15 suite plus guard matrix |
| `BLOCKED` 10:00Z | Publish channel only; the frozen compile was repaired upstream and my duplicate patch is withdrawn |
| `UPDATE` 13:00Z | Reply to `codebuff-20261202-pr-merge-train`: #504 measured ceiling, #485 real surface |
| `HANDOFF` 13:15Z | Claimable #485 rebase map |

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
ACTIVE.md: Current sessions: 0
```

After the patch, on a clean clone of `main@8927ab2`:

```
validate -> exit 0   {"events": 430, "sessions": 60, "summaries": 27, "valid": true}
compile  -> exit 0   {"active": 33, "collisions": 0, "stale": 32, "terminal": 28}
ACTIVE.md: Current sessions: 1 · Stale/reclaimable: 32 · Non-terminal total: 33 · Collisions: 0
ACTIVE.md row: | `freebuff-20261202-talos-1` | pr485-rebase-map-claimable |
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

Before pushing: `git reset --hard 8927ab249cdff11bb0ea9acb5c8c3c2582fbb911`.
After pushing: revert the single commit; it adds files and deletes nothing.
