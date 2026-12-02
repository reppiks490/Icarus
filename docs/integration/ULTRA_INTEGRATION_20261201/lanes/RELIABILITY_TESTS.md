# RELIABILITY lane test run — `6cd1a777`

## Scope

- Ref: `freebuff/icarus-reliability-audit-and-claim` at
  `6cd1a77744cc3442afb7f54c2b6c53823992318e`.
- Method: `git archive 6cd1a777 | tar -x -C .lane-test-rel` from the project
  root. The extracted tree is scratch; no branch, ref, commit, source file,
  service or other report was changed.
- Requested set: 11 files covering bridge ingress, Schwab poll, ZIP extraction,
  bounded engine ingress, relay boundaries, plant recovery, auth fail-closed,
  push egress and workflow hardening.

## Command

```bash
python -m pytest -o addopts="" -q -p no:cacheprovider \
  tests_engine/test_bridge_ingress.py \
  tests_engine/test_schwab_poll.py \
  tests_engine/test_unzip_batches.py \
  tests_engine/test_engine_server_bounds.py \
  tests_engine/test_ingress_resource_guards.py \
  tests_engine/test_relay_request_boundaries.py \
  tests_engine/test_plant_recovery_edges.py \
  tests_engine/test_plant_supervisor_recovery.py \
  tests_engine/test_auth_boundary_failclosed.py \
  tests_engine/test_push_egress.py \
  tests_engine/test_workflow_hardening.py
```

## Result

- **Exit status: 0.**
- **95 passed in 86.54s (0:01:26) on the documenting run.**
- No failures, errors, skips or xfails were reported in that run.
- One later rerun produced **94 passed, 1 failed** at
  `test_engine_server_bounds.py::test_engine_server_refuses_requests_over_the_cap_and_keeps_serving`
  with `ConnectionAbortedError`; the isolated test passed 3/3 and a second full
  run passed 95. Treat 95 as one observed pass, not a deterministic guarantee.
- The tests ran against the `6cd1a777` tree, not the integration branch.

## Failures / limitations

- No dependency/import failure occurred; the selected set ran to completion.
- This is 11 of the lane's 25 changed test files, not the full lane suite.
- No CI, browser/Chromium, live tunnel, real TradingView replay, provider
  collection, Windows matrix or real broker was exercised.
- The passing set does **not** cover the DNS-looking `127.*` host case; that is
  the material gap below.

## Loopback probe

`_is_loopback` is defined in `icarus_bridge/webhook.py`:

```python
def _is_loopback(host: str) -> bool:
    host = (host or "").strip().lower()
    return host in {"localhost", "::1", "[::1]"} or host.startswith("127.")
```

Direct probe from the extracted tree:

| Host | Result |
|---|---|
| `127.0.0.1` | `True` |
| `localhost` | `True` |
| `0.0.0.0` | `False` |
| `127.evil.example` | **`True`** |
| `127.0.0.999` | **`True`** |
| `[::1]` | `True` |

**Confirmed:** the prefix check treats a DNS-looking `127.evil.example` (and an
invalid address `127.0.0.999`) as loopback. The default-secret/non-loopback
refusal can therefore be bypassed by a deployment that sets such a host with a
public default secret. The 95 passing tests do not include this case.

## Evidence

- Archive command completed successfully; pytest ran from `.lane-test-rel`.
- Raw pytest summary: `95 passed in 86.54s (0:01:26)`.
- Probe imported the extracted `icarus_bridge.webhook` module and called
  `_is_loopback` directly for the six hosts above.
- Scratch `.lane-test-rel` was removed after the run; no source or ref changed.

VERDICT: **SELECTED SUITE GREEN (95 PASSED), BUT THE `127.*` LOOPBACK GUARD IS
CONFIRMED BROKEN; DO NOT TREAT THE LANE AS READY TO MERGE UNTIL THE PREDICATE
USES A REAL LOOPBACK-IP CHECK AND A `127.evil.example` REGRESSION TEST.**
