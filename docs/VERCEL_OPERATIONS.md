# ICARUS cloud operations and release verification

## Verified baseline — 2026-12-04 UTC

PR #518 merged at 4849dda19f59e69dfb0dd61cbb8408154aa2a0cf.
Automatic production deployment dpl_GHmD5UbdijdEwcNxbYCx6aCf9aZP is READY.
The production domain is https://icarus-icarus-aa9f.vercel.app.
The health and deployment routes returned HTTP 200 and the deployment route
identified the merged main commit. The edge is not the trading engine.

The Vercel project Ignored Build Step was configured to run:

    if [ "$VERCEL_ENV" = preview ] && [ ! -f app.py ] && [ ! -f vercel.json ]; then echo "Skipping preview: ICARUS cloud edge not present on this branch"; exit 0; fi; exit 1

Actual MFFU branch deployments afb4bab and b02de11 were canceled by this rule
with exit code 0. CANCELED in these cases is intentional, not a build error.
Production builds and previews that have either cloud file continue to build.
This is a project setting, not a repository-managed ignore command. Do not
add a second ignore command without reconciling it. Do not assume it skips
all documentation-only commits; it specifically handles old branches lacking
the edge. Preserve the production branch and existing deployment protection.

## Repeatable smoke test

    python -m tools.vercel_edge_verify https://icarus-icarus-aa9f.vercel.app --expect-commit 4849dda19f59e69dfb0dd61cbb8408154aa2a0cf
    python -m pytest tests_engine/test_vercel_edge_verify.py -q

Supply the exact expected commit for each new release. The verifier exits 1
for unexpected identity, environment, authority, caching, HTTP or JSON results;
it does not follow redirects and does not print response bodies or secrets.
It verifies that unauthenticated engine status remains closed (401 or an
explicitly unconfigured 503). It is not a live-engine connectivity proof.

If deployment protection is active, use an approved Vercel automation bypass
secret scoped to this project, injected via environment only. Set
VERCEL_EXPECTED_ORIGIN to the exact trusted HTTPS origin when using
VERCEL_AUTOMATION_BYPASS_SECRET. No bypass is required for a public deployment;
never weaken deployment protection just to make a probe green. The verifier
does not forward broker, engine admin, or mobile pairing credentials.

## Local gateway and telemetry separation

Remote read-only PC inspection: port 8792 mobile gateway /healthz responded
with ok=true, execution_mutations=false, upstream_ok=false. The /healthz
request on loopback port 8791 failed. No runtime restart or configuration
change was made. This means the cloud health result is not evidence that the
local engine is reachable. Recheck engine listener, gateway upstream status,
and the active restart coordination gate before diagnosing transport.

Use the current docs/PHONE_ACCESS.md observation architecture: private engine
on loopback, authenticated device-scoped observation gateway, HTTPS or private
VPN. Do not expose the engine directly, copy an admin token to Vercel, or
reuse an archived relay. The edge currently calls /status/public whereas the
mobile gateway uses /v1/status with rotating device sessions. These are
different contracts; a gateway URL alone cannot fix the relay. A reviewed,
read-only integration must reconcile the paths and authentication and verify
revocation, stale data, and upstream failure. Keep previews isolated from
production credentials. No live broker arming or restart is authorized.

## Remaining security work

The existing edge accepts HTTP loopback without an explicit development flag
and can permit non-loopback HTTP with ICARUS_EDGE_ALLOW_HTTP=1. The next edge
revision should prohibit plaintext remote transport, enforce environment
isolation, and validate malformed and non-finite JSON before response
serialization. Freebuff's existing edge paths are reserved by that workstream;
coordinate changes rather than overwrite. The verifier and runbook introduce
no new runtime routes, credentials, tunnel, or execution permissions.
