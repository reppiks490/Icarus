# ICARUS Operational Arsenal — isolated development vertical slice

This package adds **operational execution**, not another evidence-only dashboard. An owned loopback application is mutated by an explicitly scoped, durable mission runner. The package includes a versioned adapter, reusable workflow qualification, failure/repair demonstration, browser operation queue, Manifest V3 companion, and Python native-messaging host.

**Current maturity:** Development proof of concept. The test fixture is real and persists application objects to SQLite; a live owner application, installed browser native host, model reasoning runtime, and canonical Icarus intelligence-gateway integration are **not claimed**. The returned `execution_authorized=false` flag concerns Icarus trading/production authority; it does not negate the narrowly authorized fixture mutations.

## Run locally (no external account, no provider spend)

From the canonical repo root, on Python 3.10+:

```bash
python -m pytest tests_operational_arsenal -q
python -m icarus_operational_arsenal demo --state-dir /tmp/icarus-arsenal-demo
```

The CLI starts `127.0.0.1` with an ephemeral port and an owned API key, creates a project, uploads content, runs a deterministic uppercase job, and retrieves the output. It first exercises an intentionally stale `/v1/jobs` route, then uses a corrected, versioned `/v2/jobs` adapter twice with changed parameters. The two successful runs qualify a reusable skill in the selected state directory. No installed owner engine, running dashboard, GitHub workflow, broker, or provider is invoked by the demo.

## Components

| File | Purpose |
|---|---|
| `contracts.py` | Finite JSON workflows; strict previous-step/input references; resource-, capability-, expiry-, and effect-bound grants. |
| `journal.py` | Durable SQLite mission/step transitions, idempotency identity and crash visibility. |
| `fixture_app.py` | Owned loopback application: persisted projects, uploads, jobs, outputs, mutation receipts. |
| `adapters.py` | Versioned declarative HTTP operations, localhost-only target, blocked redirects, bounded requests and receipt reconciliation. |
| `runner.py` | Preflight permission checks, sequential workflow execution, read replay, mutation reconciliation, unknown-state refusal. |
| `skills.py` | Qualification after two distinct successful mission receipts; retain exact workflow/adapter versions. |
| `browser_queue.py` | Exact-origin, grant-scoped browser jobs, idempotent queue entries and uncertain lease outcomes. |
| `native_host.py` | Chrome native-messaging framing; drives browser job queue when installed and explicitly connected. |
| `browser_extension/` | Manifest V3 action-bound tab binding, fixed `dom.read/fill/click/verify` commands; no remote code. |
| `__main__.py` | End-to-end application mutation, adapter repair and skill qualification demonstration. |

### Browser setup boundary

The extension is a **development bundle**, not an already connected owner-browser installation. It uses `chrome.runtime.connectNative('com.icarus.operational_arsenal')`. To operate it outside tests, a platform engineer must register a machine-local host manifest with that name, an executable Python launcher for `python -m icarus_operational_arsenal.native_host`, and the exact browser extension ID in `allowed_origins`. The native host needs the locally configured `ICARUS_BROWSER_QUEUE_DB` environment variable. The operator opens the extension popup and deliberately binds one active tab. Its browser service worker requires the page's origin to continue matching the selected binding.

The package currently tests the fixed DOM operations in real Chromium and the queue/native-message transport independently. It does **not** test a real Chrome browser with the registered operating-system native host. It does **not** supply a broker-approved or third-party application connector.

### Key constraints

- Only standard-library Python is used by the package; pytest and Playwright are test dependencies.
- No arbitrary shell or Python source evaluation is exposed as a workflow operation.
- Workflow grants are passed through trusted local code. A network-facing authorization issuer, worker identity verification and cryptographic receipts are **not implemented**. Do not expose the runner or queue as an untrusted remote endpoint.
- Browser queue state is protected only by local filesystem access and is suitable only for an owner-controlled development machine. There is no multi-process lease-fencing protocol or automatic startup recovery of abandoned leases yet; uncertain browser actions remain unexecuted until reconciled.
- The sample skill qualification is based on local observed receipts, not independently signed attestation. Do not use it for unrestricted production promotion.
- No broker arming, order entry, trading decision authority, credential copying, provider collection, deployment, or live Plant restart.

### Continuation path

1. Create a separate operational action issuer bound to authenticated Icarus identities, mission scopes and resources.
2. Attach worker lifecycle/state transitions to the canonical `intelligence_gateway.py` work identifiers in an isolated development database. Do not reinterpret research events as execution grants.
3. Add versioned API/MCP/Playwright application adapters and an actual configured model tool-call loop; keep the deterministic workflow runner as a qualified replay path.
4. Register/test the native host on an owner-authorized development machine, harden lease fencing, support browser worker disconnect/reconnect, and add end-to-end extension tests.
5. Run the same acceptance mission against a selected real application. Only then report that connection as verified.

See `docs/icarus/OPERATIONAL_ARSENAL_HANDOFF.md` and `docs/superpowers/plans/2026-12-09-operational-arsenal.md` on this branch for ownership, verification, and pending work.
