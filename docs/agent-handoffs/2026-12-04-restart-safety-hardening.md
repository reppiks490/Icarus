# Restart-safety hardening — Codex handoff (2026-12-04)

**Status:** implemented and locally verified; uncommitted work is now published as a
review branch. No engine restart, capture, apply, merge, or live arming was performed.
`execution_authorized=false` throughout.

**Why this work exists.** The PR #485 owner gate needs a *live* Main NQ capture
(`basis: captured_live_main_nq`) taken from the running paper engine, then applied and
verified after an owner-approved restart. A read-only review of #485's 149-file diff
found three restart-safety gaps in files #485 touches:

- **R1** `workspace_tools.restart` treated *any* `OSError` from its port probe as "port
  is free". On this Windows host a closed loopback port raises `TimeoutError`, and an
  unresponsive listener does too, so a second engine could be started over a live one.
- **R2** `restart_defaults.plan_defaults` could replace a fresh explicit capture with an
  older template baseline when inputs/chart/session matched, silently discarding live
  provenance.
- **R3** `docs/recovery/PRIME_AS_IS_RESTART.md` still named the stale canonical capture
  file, which was also the utility's default output name.

A further review found a fourth path: running `--prepare` after the engine stopped would
overwrite a live-basis capture with a saved-resolution one, downgrading the owner gate's
evidence without any warning.

## What changed

### `icarus_engine/restart_defaults.py`

- **Safe default filename.** New `CAPTURE_FILE = "current-nq-restart-capture-pc.json"`;
  both `capture_current` and `prepare_current` default to it. No default invocation can
  recreate `current-nq-restart-capture.json`.
- **Capture validity.** New `_MAX_CAPTURE_AGE_NS` (24 h) and a single owner of the rule,
  `_require_fresh_stamp`. `_require_fresh_capture` selects the live stamp
  (`baseline.captured_at_ns`) or the offline stamp (envelope `prepared_at_ns`), requires
  it to be present, rejects future stamps, and refuses captures older than 24 hours.
  Applied to every `--capture-file`, so the real stale file prepared
  `2026-10-28T04:12:41Z` can never be applied — regardless of filename, copy or rename,
  because the stamp travels with the envelope.
- **No provenance downgrade from a template.** The template-reuse shortcut now only
  applies when no `--capture-file` was supplied. An explicit capture always wins.
- **Apply-time re-check.** Plans carry `capture_stamp`. `apply_plan` re-validates it after
  `_verify_sources`; if the stamp key is absent but `capture_file` remains, it re-reads
  and re-validates that file. No single plan-key mutation removes the check.
- **No silent evidence loss.** `prepare_current(..., replace_live_capture=False)` refuses
  to overwrite an existing live-basis capture with saved settings, and refuses to
  overwrite an unreadable existing capture. `_capture_state` distinguishes
  absent / basis / `"unreadable"`. `--replace-live-capture` is the explicit opt-in and is
  rejected unless `--prepare`.
- **Accurate diagnostics.** A timed-out loopback probe whose exclusive-bind proof then
  fails reports the occupancy reason instead of a bare `TimeoutError`.

### `icarus_engine/workspace_tools.py`

- New `_port_is_proven_free`. An HTTP probe answering in any form means occupied; a
  failed or unanswered probe is *not* evidence. The only proof of freedom is a
  successful exclusive bind of `127.0.0.1:<port>` (SO_REUSEADDR on non-Windows, as in
  `restart_defaults.ensure_stopped`). Timeout/reset/unreadable response with a bound
  listener refuses the restart.
- Fixed the `finally` block that could reference an unbound `connection`.
- The PID/bind checks in `restart_defaults.ensure_stopped` are deliberately not reused:
  a separately running mobile gateway must not block an engine restart.

### `docs/recovery/PRIME_AS_IS_RESTART.md`

- Capture, apply, verify and re-verify all use `current-nq-restart-capture-pc.json`.
- New warning: the stale `2026-10-28` file must never be applied; older checklists that
  name it are superseded; a stopped-engine `--prepare` is saved settings, not live
  evidence; the verifier accepts only a capture younger than 24 hours.

### Tests

- `tests_engine/test_restart_defaults.py`: stale saved/live captures, missing stamp,
  fresh live provenance retained over a matching template, downgrade refusal + opt-in,
  unreadable-capture refusal, apply-time expiry, filename-key removal, nulled stamp,
  offline-prepare applicability.
- `tests_engine/test_workspace_tools.py`: silent-listener refusal and closed-port timeout
  with bind proof.

## Verification (reproduce these)

```bash
python -m pytest -rs -p no:cacheprovider \
  tests_engine/test_restart_defaults.py tests_engine/test_workspace_tools.py \
  -k "not actual_python310"
# 42 passed, 1 skipped — skip is the pre-existing
# "Runner cannot create an unprivileged Windows file symlink" contract.
```

`pyproject.toml` already supplies `-q`; a second `-q` would hide this summary line.

Real-data, read-only refusal on the owner PC:

```bash
python -m icarus_engine.restart_defaults \
  --root "C:/Users/tripl/Icarus" \
  --capture-file "C:/Users/tripl/Icarus/current-nq-restart-capture.json" --verify
# exit 1 (observed 2026-12-04; the age grows with time):
# NQ capture current-nq-restart-capture.json is 885 hours old;
# captures expire after 24 hours. Capture the current Main NQ again with the
# engine listening, then use the newer file.
```

CLI guard:

```bash
python -m icarus_engine.restart_defaults --root . --capture-current --replace-live-capture
# error: --replace-live-capture only applies to --prepare
```

Code diff: 5 files, +352/−25, CRLF preserved, `git diff --check` clean; this PR also adds
this handoff.

## Hosted CI and the Vercel status

All 12 GitHub Actions checks passed on the code head `c748357e` (`engine` ×2,
`engine-windows` ×2, `engine-windows-python310-restart-setup` ×2, `browser` ×2,
`contracts` Ubuntu/Windows, `mobile` ×2); later documentation commits re-run the
matrix, and the PR shows the current run. Vercel's status history on this PR is
environmental rather than a judgement on these changes:

- The failure at `abc05f4f` (deployment `dpl_C92WaUKuszcroYLAQ1ixAAViq5R1`,
  02:21:38Z) came from building a branch whose base predates the Vercel edge.
  `icarus_engine/server.py` is a standard-library `ThreadingHTTPServer`, not
  FastAPI, and that tree had no root `app.py`, `requirements.txt` or
  `vercel.json`. #518's `docs/VERCEL.md` records the resulting build error,
  "No FastAPI entrypoint found".
- #518 has since merged (`4849dda19f59e69dfb0dd61cbb8408154aa2a0cf`, 03:34:05Z).
  `main` now carries `app.py`, `requirements.txt` and `vercel.json`, and main's
  Vercel deployment succeeded at 04:35:11Z. This branch is 7 commits behind main
  and does not include #518, so its own preview tree still lacks the entrypoint;
  syncing main would add it.
- Vercel has since reported `success` on head `515a3331`, but as "Canceled by
  Ignored Build Step", not as a completed preview build. The project now skips
  deployments that do not touch the deployed edge, so the green status reflects
  project configuration rather than a preview of these changes.
- Earlier heads were blocked by a 24-hour build rate limit ("Deployment rate
  limited — retry in 24 hours"); the quota and the entrypoint both belong to the
  project and `main`, not to this PR.
- This PR touches no app, runtime or deployment file. The Vercel status is not
  evidence about these changes and is not a correctness gate for this review.

## Owner gate state (unchanged by this work)

- `reppiks490/Icarus#485` remains an open **draft** at
  `5eed06594c3556f027ecdd5c50b3ec7ad297cd7c` (149 files, 41 hosted checks passed /
  1 skipped at last observation). It was not edited, un-drafted or merged.
- The live Main NQ capture is still blocked on the owner dashboard token; a placeholder
  returns HTTP 401 and writes no file.
- The native Windows symlink contract is 2 passed, 1 skipped; the skip needs an explicit
  owner decision (Developer Mode/privilege or accepted skip).
- The restart itself requires explicit owner approval. Last observed live engine:
  PID 14132, `127.0.0.1:8791`, `/healthz` `ok=true warm=true`, 35 assets. No stop,
  restart, apply, launch, bridge or phone pairing was performed.
- Candidate worktree: `C:\Users\tripl\Icarus-cloud-5eed06594c35`, Python 3.10.11,
  pytest 9.2.0, `start-as-is.sh --setup --help` exit 0.

### Remaining owner sequence

1. Supply the dashboard token locally (never in chat, commits, logs or screenshots).
2. Decide the symlink skip explicitly.
3. Approve a restart window.
4. `--prepare` with `--capture-output "$ICARUS_HOME/current-nq-restart-capture-pc.json"`;
   require `PREPARED`, `basis=captured_live_main_nq`, 64-hex `baseline_sha256`, intended
   overview.
5. Stop the launcher once, back up `C:\Users\tripl\Icarus`, apply and verify the same
   `-pc.json` capture.
6. Launch the candidate, require warm `/healthz`, then the rendered Main / public status /
   CC1–CC4 / Connections checks and sign-off.

## Prior work in this workstream (2026-12-03)

- `reppiks490/Icarus#508` — orbital command deck, merged
  `fce203485a176895a22dc5084a5b1fda9a739696` at 2026-12-03T08:30:13Z.
- Bus `reppiks490/icarus-owner-actions#105`, `#106`, `#107`, `#108` — PC evidence,
  handoff and checklist chain, merged 08:56–09:16Z. Canonical evidence:
  `coordination/handoffs/2026-12-03-pr485-pc-evidence.md`.
- Engine heartbeat recovery observed: workflow run `47043261660`
  (`reppiks490/Icarus-engine`, `interrepo-peer-intelligence`) succeeded at
  11:31:59Z, with peer-packet commits continuing afterwards.
- The read-only review of #485's 149-file diff, which produced R1–R3 above, was
  performed in this workstream; #485 itself was never edited.

## Related pull requests

- `reppiks490/icarus-owner-actions#112` — checklist steps 4/8/14 now use
  `-pc.json`, with the stale-file warning and 24-hour re-capture rule. Merged as
  `1a8d58e648546fde9941c0c6eccd1d725d24f6bc` in `reppiks490/icarus-owner-actions`
  at 2026-12-04T04:20:26Z; this PR (#516)
  itself is not merged.
- This PR — code, docs and tests above.

## Boundaries and accepted trade-offs

- #516 was un-drafted at the owner's request after the matrix passed. No live broker
  arming, execution-authority change, engine restart, capture, deployment, or merge of
  #516/#485 was performed.
- Strict 24-hour validity is enforced for `--verify` as well. A relaxed read-only verify
  was considered and rejected: it would be a ready-made stale-apply bypass.
- Port-proof logic remains duplicated between `ensure_stopped` (PID identity + bind) and
  `_port_is_proven_free` (bind only) by design; see the docstring.
- The two Python 3.10 `-S` rehearsal tests are excluded on this host because
  `ZoneInfoNotFoundError: America/New_York` occurs under `-S` (no tzdata). Pre-existing
  and environmental; Linux CI supplies system tzdata.

## Environment note

This work was produced on host `NQMoney_Machine` (Windows, Git Bash). Mid-session the
`C:` drive reached 0 bytes free and one patch write truncated
`icarus_engine/restart_defaults.py` to 0 bytes; it was restored from HEAD and the full
change set re-applied with atomic temp-file replaces. The published diff was verified to
contain no partial or duplicated hunks. The drive remains ~100% used (~4 GB free at
handoff), which is worth the owner's attention.
