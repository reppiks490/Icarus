# Horizon runtime adoption

**Status: no live adoption observed.** GitHub integration and hosted tests do not establish that the owner's running dashboard serves these files. No owner-PC update, engine restart, portal deployment or rendered runtime readback was performed in this delivery.

## Where this UI runs

The dashboard belongs to the private PC engine, normally on loopback port 8791. The [hosting policy](https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/docs/HOSTING.md) describes Render as a static `portal/` release from a separate branch, with automatic deployment disabled. Updating that portal does not update the engine dashboard. The [phone guide](https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/docs/PHONE_ACCESS.md) uses a separate native client and observation gateway; this web component does not establish native mobile delivery.

The 48 workflows at reviewed main `85a069f6c45273c8a6c2ce350b23a9129d80eb76` contain no identified self-hosted or remote frontend deployment lane. [Portal verification](https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/.github/workflows/portal-release-verify.yml) tests a static artifact; it does not deploy it. This inventory is not proof of access to the owner's machine.

## Verified loading behavior

The reviewed [server](https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/server.py) reads `dashboard.html` and the allowed `experience-ui.js` and `experience-ui.css` files from its package directory on each request. Its common response helper sends `Cache-Control: no-store`. The [template](https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/dashboard.html) already loads those assets and invokes the experience `init`, `update` and `chart` hooks.

Consequently, a qualified update of these two static assets can take effect after browser reload without restarting Python. This is an inference from the server implementation, not an observed owner-PC deployment or an existing automatic installer.

## Historical pin is not current-machine identity

The [operator guide](https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/docs/recovery/PRIME_AS_IS_RESTART.md) names historical runtime release `a21507b8b9bb46ec418a0a9b89fae448fb3eae96`. Its experience assets are byte-identical to the reviewed main baseline:

| Baseline asset | Git blob identity |
| --- | --- |
| `icarus_engine/experience-ui.js` | `011b9888e447d5980e10b0d15d946d8d8e3c0fcd` |
| `icarus_engine/experience-ui.css` | `a3562385199ce3a2c9a078bf5c5336d434095a4d` |

That release also has the hooks and per-request loading. It predates the Blackbox laboratory route, however. Never infer current PC revision, source path or complete navigation support from this historical pin.

## Guarded adoption with the engine left running

An operator or agent with separately established PC access should:

1. Identify the running server's actual source/package directory and the dashboard it serves. Record revision, local modifications, asset hashes and a fresh read-only health observation. Do not assume a documented checkout is the active one.
2. Verify the served template has the experience hooks and native equity host. Check the existing Blackbox laboratory route used by the Horizon links and the Chronofold view. A missing route requires separate compatibility work; do not claim complete adoption or restart merely to obtain it.
3. Compare both current asset Git blob hashes (`git hash-object -- <file>`) with the qualified baseline above. Stop on divergence, another agent's edits, or an already-present Horizon marker; reconcile explicitly.
4. Stage both target files from the exact reviewed integration commit. Verify their bytes against that commit and its validation receipt before installation. Preserve backups and hashes of both current files outside the replacement paths.
5. Replace only the two qualified assets with complete staged files. Do not change Python, the active checkout revision, configuration or private state. Read the assets back through the existing dashboard route and verify their hashes.
6. Reload the browser. Verify Main/CC identity, observation selection, pinned-reference behavior, themes and research navigation; record the displayed result and served identities.

For rollback, restore both captured asset files, verify their hashes and reload. A source mismatch or failed check remains an explicit adoption blocker. Preserve the current engine process and the standing restart hold throughout.
