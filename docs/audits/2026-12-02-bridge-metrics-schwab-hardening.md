# Bridge, metrics, and Schwab hardening — 2026-12-02

Scope: the failure-prone bridge money path, the paired-significance helper, and
Schwab credential files. Live broker execution remains disabled. No provider,
deployment, `main`, or merge change.

Code parent: `0b42dcaf`. The work is on the isolated
`freebuff/icarus-science-worker-audit-guidelines` branch. Local commit
`b0e12d07` contains the first slice; `58d15646` contains the final public
projection, private-file, and regression refinements.

## Findings and fixes

### Bridge authority and startup

- Live Alpaca cannot be reached through the bridge. `Settings` rejects
  `ALPACA_PAPER=false` outside `shadow`, `build_broker` refuses before importing
  the SDK, `ExecutionEngine` validates at construction, and `AlpacaBroker`
  rejects `paper=False` before importing or constructing a client.
- Bind and secret policy now fail closed: default host is loopback; non-loopback
  requires `ALLOW_REMOTE_BIND`; empty/default webhook and admin secrets are
  rejected at startup. `icarus-plant init` generates strong local values into
  `$ICARUS_HOME/.env` (0600 on POSIX), migrates exact legacy template
  placeholders, and preserves custom values.
- Admin token comparison uses `hmac.compare_digest`. Forwarding headers are
  trusted only from configured `TRUSTED_PROXY_IPS`; a forged header cannot
  satisfy an IP allowlist.

### Public dashboard exposure

- Request bodies are bounded to 64 KiB for both declared and chunked bodies.
- Parse failures log only source, exception type/message, and byte count, not
  the raw payload. The unauthenticated dashboard no longer receives journal
  logs, raw alert/order notes, raw alert payloads, or raw engine/broker
  exception strings. Authenticated `/admin/*` and `/status` retain diagnostics.
- `icarus_bridge/public_view.py` is the single owner of the public payload;
  both the FastAPI bridge and the demo preview call `build_public_status`.
  It strips raw/note/comment fields, collapses exception text to a safe presence
  string, and supplies one fixed log row. No historical or rotated secret is
  projected publicly.

### Paired significance

`icarus_engine/trainers/metrics.py` now computes the paired difference variance
with exact `statistics.pvariance` rather than a cancellation-prone running
formula. Constant differences produce a neutral result instead of a
floating-point `p=0` claim.

### Schwab credentials

Token writes are atomic with mode `0600`; the secrets directory is `0700`.
Writes use `tempfile.mkstemp` in the destination directory and clean up on
failure. `icarus-plant init` also forces an existing custom `.env` to `0600`
on POSIX, even when it has no legacy placeholders. Reading a token written by
an older release upgrades group/other permissions before returning it.

### CI coverage

`tests_engine/test_bridge.py` and `test_bridge_security.py` now run in the
Linux suite; the Linux suite also includes the shadow-broker and provider
archive tests. Bridge regressions run in the Windows matrix. The `dev` extra
now includes FastAPI and HTTPX so the bridge security suite is not silently
skipped for a developer installing only `.[dev]`.

## Verification

Passing on this host:

```text
py_compile: changed bridge, plant, and Schwab modules
pytest tests_engine/test_bridge.py tests_engine/test_bridge_security.py \
  tests_engine/test_status_public.py tests_engine/test_schwab_guard.py \
  tests_engine/test_plant.py::test_plant_cli_init \
  tests_engine/test_plant.py::test_plant_init_migrates_legacy_placeholder_bridge_env \
  tests_engine/test_plant.py::test_plant_init_privates_an_existing_custom_env_file
# all passed; two POSIX permission tests skipped on Windows

pytest tests_engine/test_slots_2_4.py tests_engine/test_review_fixes.py \
  tests_engine/test_metrics.py tests_engine/test_metrics_regressions.py \
  tests_engine/test_bridge.py tests_engine/test_bridge_security.py \
  tests_engine/test_schwab_guard.py tests/test_shadow_broker.py \
  tests/test_provider_archive.py
# passed (two environment-gated skips)
```

Broad `tests_engine` chunks covering roughly 3,000 collected cases passed
chunks 1–5. Chunk 6 initially failed two Python 3.10 restart rehearsals because
the `-S` interpreter on this Windows host has no IANA timezone data; the test
now skips that environment-only precondition. Chunk 6 and later full chunks
were not completed inside the 295-second local command window, so a clean
entire-suite run is **not** claimed. Optional browser, provider, and
interpreter-dependent cases remain environment-gated.

## Audit response

- Audit 1 demonstrated a rotated-secret public log leak, a legacy Schwab mode
  `0666` read, and a direct-adapter live bypass. All three were fixed and
  regressed.
- Audit 2 demonstrated raw `last_error`/`broker_error` exposure and an existing
  `.env` migration gap. Public errors are now safe presence strings, public
  alert/order/gap rows omit free text, and `init` migrates exact legacy
  placeholders without overwriting custom values.
- Audit 3 confirmed those leaks closed and found the remaining custom `.env`
  mode gap and duplicate public projections. Both are fixed: `init` chmods any
  existing `.env` to `0600` on POSIX, and `build_public_status` is now the only
  public projection. Its deduplicated payload passes the same error/secret
  regressions.

## Limits

- No live broker, provider credential, or production data was used.
- The full repository suite was not run to completion on this Windows host;
  the passing chunks and targeted suites above are the evidence.
- Coordination-bus publication remains unavailable from this checkout: the
  local owner-actions clone is substantially behind `origin/main` and no
  write-capable GitHub session was used.
