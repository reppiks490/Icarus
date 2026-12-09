# ICARUS Operational Arsenal — isolated development vertical slice

This package adds **operational execution**, not another evidence-only dashboard. An owned loopback application is mutated by an explicitly scoped, durable mission runner. The package includes a versioned adapter, reusable workflow qualification, failure/repair demonstration, browser operation queue, Manifest V3 companion, and Python native-messaging host. A bounded agent decision loop, local command-gateway client, and declarative OpenAPI adapter compiler provide the next integration seams.

**Current maturity:** Development proof of concept. The test fixture is real and persists application objects to SQLite; a live owner application, installed browser native host, live model route, and canonical Icarus intelligence-gateway integration are **not claimed**. The agent loop is exercised with a deterministic scripted decision backend; the authenticated gateway client is exercised against a local contract fixture, not the owner gateway. The returned `execution_authorized=false` flag concerns Icarus trading/production authority; it does not negate the narrowly authorized fixture mutations.

## Run locally (no external account, no provider spend)

From the canonical repo root, on Python 3.10+:

```bash
python -m pytest tests_operational_arsenal -q
python -m icarus_operational_arsenal demo --state-dir /tmp/icarus-arsenal-demo
python -m icarus_operational_arsenal agent-demo --state-dir /tmp/icarus-arsenal-agent-demo
python -m icarus_operational_arsenal compile-adapter --spec /path/to/owned-openapi.json --adapter-id example --output /tmp/icarus-example-adapter.json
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
| `model_client.py` | Loopback-only, OpenAI-compatible chat-completions decision transport; tested against an owned mock HTTP model endpoint, not a deployed language model. |
| `agent_loop.py` | Bounded decision protocol for an injected model backend; only permitted workflow calls can execute and completion must reference an actual finished mission. |
| `gateway_bridge.py` | Authenticated development loopback client for the canonical `/v1/work` contract; separates coordination from operation grants. |
| `toolsmith.py` | Compiles explicitly bounded OpenAPI GET/POST operations into immutable versioned candidate manifests; does not execute remote specifications. |
| `__main__.py` | End-to-end application mutation, adapter repair and skill qualification demonstration, plus a scripted agent decision demonstration. |

### Bounded agent and gateway demonstration

The `LocalChatCompletionsBackend` can call an explicitly configured local model server at `127.0.0.1` with a single JSON decision protocol. Tests use a scripted **HTTP mock**, not an actual language model or paid inference. The `OperationalAgent` loop accepts an injected `DecisionBackend.next_action(context)` and allows only `run_workflow` and `finish` decisions. A proposed `finish` must refer to a mission already completed by the real workflow runner. The configured backend in `run_agent_demo` is scripted for offline verification; **a model provider is not connected or called**. Test against the real owned application:

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from icarus_operational_arsenal.__main__ import run_agent_demo
with TemporaryDirectory() as directory:
    receipt = run_agent_demo(Path(directory))
    print(receipt['result']['outputs']['output']['content'])  # AGENT BUILT
```

`OperationalWorkBridge` uses separate authenticated requester and worker client identities and the canonical work/delegation transition shape. Local tests exercise its contract and repeated mission ID stability with a purpose-built gateway mock. An actual running Icarus development gateway and its credential provisioning still require an integration run; no live account credential was used in these tests.

`compile_openapi_adapter(document, adapter_id=...)` turns permitted GET/POST local-target API paths into a versioned declarative adapter; `publish_candidate_manifest` publishes the candidate without overwriting different existing content. The compiler does not generate executable Python code, install dependencies, resolve remote `$ref` entries, or grant access to any endpoint. The published manifest must be paired with an explicitly scoped worker `Grant` and tested before use.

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
3. Wire the existing declarative OpenAPI compiler, bounded decision loop and authenticated gateway client to a real isolated development gateway. Add configured model/MCP/Playwright adapters behind existing grant checks; keep deterministic workflow replay for qualified procedures.
4. Register/test the native host on an owner-authorized development machine, harden lease fencing, support browser worker disconnect/reconnect, and add end-to-end extension tests.
5. Run the same acceptance mission against a selected real application. Only then report that connection as verified.

See `docs/icarus/OPERATIONAL_ARSENAL_HANDOFF.md` and `docs/superpowers/plans/2026-12-09-operational-arsenal.md` on this branch for ownership, verification, and pending work.
