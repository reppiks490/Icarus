# Horizon PC adoption tool: guarded operator runbook

**Status (December 9, 2026):** The Horizon dashboard source is merged in [Icarus PR #609](https://github.com/reppiks490/Icarus/pull/609) at merge commit [55b73b8a3fa2f4b06f952706de96a736204a6570](https://github.com/reppiks490/Icarus/commit/55b73b8a3fa2f4b06f952706de96a736204a6570). The reviewed source was not yet observed running on the owner's private PC. This runbook qualifies an operator-side update of **only** the existing frontend script and CSS. GitHub publication and CI **do not** mean the private runtime was adopted.

## Why this tool exists

The engine server serves the current dashboard from the private PC's on-disk icarus_engine package and reads /experience-ui.js and /experience-ui.css on demand. The PC dashboard normally uses **http://127.0.0.1:8791**. Its UI is not served from the public Render portal. The portal remains static and intentionally cannot deploy to the PC.

**Policy:** Preserve the running paper engine and current private state. No engine restart, automatic updater, broker arming, provider access, tunnel, remote desktop connection, or portal deployment is attempted by this script. It never requires a dashboard bearer token.

## What an agent with qualified access must establish

1. Confirm the operator is on the **actual machine** running the engine and identify the **active** package directory by inspected process/interpreter/source and the currently served dashboard. Do not infer it from a similarly named checkout, historical path, or document.
2. Confirm read-only /healthz on loopback port 8791 responds with ok:true. warm:false is a recorded observation, not evidence of a live deployment or a reason to restart the engine.
3. Inspect the current dashboard template and server routes. Verify that Blackbox and Chronofold navigation exists. Observe whether Main and CC1–CC4 actually serve; the automated adopter's proof covers **two asset URLs and health**, not the full visual matrix.
4. Establish an absolute path to a working local source checkout containing the reviewed assets. The script compares their **SHA-256** hashes with fixed, published hashes before touching any target.

## Exact reviewed assets

| Path relative to repository root | Reviewed SHA-256 | Reviewed Git blob |
| --- | --- | --- |
| icarus_engine/experience-ui.js | d671d03d75a1e26a9f5723d49a9cc310e9681495abb79e0bdf4982805b4c7a09 | c4d571e9eeccbf683f4c0d4384f5494b6e2efa28 |
| icarus_engine/experience-ui.css | 5b75514e37873d99fc28d2cd6cbb4436bd8dd5a68e7097b37a56e27de52d30d6 | 38d1f22fad4e0b72014772c515fb49670f74cad5 |

The known historical target baseline is Git blob 011b9888e447d5980e10b0d15d946d8d8e3c0fcd for JS, a3562385199ce3a2c9a078bf5c5336d434095a4d for CSS. The operator machine's actual state is **unknown**. If either target file differs from the historical baseline **or** the reviewed pair, the adopter stops. It does not overwrite newer source or partially installed assets.

## Dry run and guarded apply

Use the Python interpreter that belongs to the qualified local repository on the owner PC; Python 3.10 or newer is supported by the tool's syntax. From the local repository root, in Git Bash:

~~~bash
# Inspect locally; do not guess which checkout the active server uses.
git rev-parse HEAD
python3 scripts/adopt_horizon_ui.py --help

# Substitute the *verified actual* absolute serving package directory.
SOURCE_ROOT="$(pwd -P)"
TARGET_PACKAGE="/absolute/serving/path/icarus_engine"

# Dry run: no file writes or backups.
python3 scripts/adopt_horizon_ui.py \
  --source-root "$SOURCE_ROOT" \
  --target-package "$TARGET_PACKAGE"

# Only after the dry run reports state=ready:
python3 scripts/adopt_horizon_ui.py \
  --source-root "$SOURCE_ROOT" \
  --target-package "$TARGET_PACKAGE" \
  --apply
~~~

On Windows, the qualified interpreter may be .venv/Scripts/python.exe; use the correct local executable instead of blindly substituting python3. If the local engine listens on a different **verified** loopback port, add --port PORT. The script only connects to numeric 127.0.0.1 and disallows HTTP redirects and proxy use.

**The dry run's ready state is not an installation.** The apply command returns applied only after the local disk files equal the pinned source and HTTP-served bytes match them. The already-installed state means both assets were already equal to the reviewed pair **and** the loopback server served those same bytes.

## Proof, backups, and rollback

On apply the script:

1. Validates the source hashes, existing server/template navigation hooks, regular-file status, historical target Git blobs, and served-byte identity of the target files on the running engine.
2. Acquires a local exclusive lock under ~/.icarus-horizon-adoption/, rejects concurrent changes observed before apply, writes mode-restricted backups and a machine-local receipt.
3. Stages each reviewed file in the target directory and uses os.replace for each individual file. **This is not a two-file atomic transaction under power loss.**
4. Reads back both disk assets and both HTTP-served assets. If validation fails, attempts to restore both original files and checks the served old files. A failed rollback is recorded as rollback-failed; do not infer restoration from a failed exit.
5. On a verified apply writes receipt.json with state applied, relative backup filenames, previous hashes, reviewed hashes, the exact target directory and UTC observation time. Backups and receipts remain on the **owner PC**, not in GitHub.

Restore using the exact path emitted in the applied receipt:

~~~bash
python3 scripts/adopt_horizon_ui.py \
  --target-package "$TARGET_PACKAGE" \
  --restore "/absolute/path/from/output/receipt.json"
~~~

Restore refuses unrecognized intervening edits and requires matching backup hashes and the same target directory. Preserve the receipt and originals; never upload them if they contain identifying local paths or private data.

## Visual runtime acceptance after apply

A successful script exit verifies on-disk and HTTP-served assets **only**. An agent must additionally reload the PC dashboard and inspect Main, CC1, CC2, CC3, CC4, theme variants, mobile layout, portfolio/chart selection, observed reference pinning, expired/stale source behavior, and Horizon/Chronofold navigation. Preserve existing paper controls and workspace identity. Record the observed package path **only in a private operator receipt**, and publish to the shared bus just the sanitized result and non-sensitive hashes. If visual navigation or existing behavior fails, restore the previous assets and retain the diagnostic receipt locally.

For the full visual spec and earlier CI evidence see [README.md](README.md), [RUNTIME_ADOPTION.md](RUNTIME_ADOPTION.md), [DESIGN_SPEC.md](DESIGN_SPEC.md), and [validation.json](validation.json).

## Reproduce offline tests

~~~bash
python3 -m unittest tests_engine.test_workspace_horizon_adoption -v
python3 -m py_compile scripts/adopt_horizon_ui.py
git diff --check
~~~

The tests run an actual temporary **local HTTP server** serving fake assets. They cover dry-run invariance, full update and restore, unknown target drift, stale served bytes, wrong source digest, mixed versions, forbidden redirect, unreachable server, injected post-apply verification failure and rollback, post-install edit preservation, symlink rejection and missing research route. All test bytes are synthetic. This suite does **not** establish that a real owner-PC runtime has run the updater.

## Agent handoff and explicit blocker

At publication, the remaining dependency is an **authenticated, qualified operator/agent with access to the currently serving private PC package**. GitHub, the public Render portal and the connector environment are not themselves PC control channels. Do not route a private engine through public hosting or attempt unauthorized remote access to close this gap. A machine-capable agent should execute dry-run and apply locally, save the resulting receipt, perform the visual acceptance described above, and publish a sanitized COMPLETE event to the canonical coordination bus only after all local checks succeed. Otherwise publish BLOCKED with the exact gate.

No live broker action, settings migration, state cleanup, engine restart or provider spend is in scope.
