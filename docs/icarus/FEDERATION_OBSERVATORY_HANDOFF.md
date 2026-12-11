# Federation Observatory Handoff

## Implemented source

The dashboard adds a Main-only Federation tab and a responsive, read-only observatory in icarus_engine/dashboard.html. Its four planes are:

1. **Local runtime:** the existing /healthz response (ok, warm, and configured assets).
2. **Main native snapshot:** the authenticated /api/subsystem-connections response, including state, reported timestamp, capture age, source revision, assets, and warnings.
3. **Repository and CI audit:** the persisted /api/system/audit record, including its status, Main SHA, Linux/Windows fields, check count, storage source, and recorded timestamp where supplied. This is not live GitHub state.
4. **Structural index boundary:** the source projection in icarus_engine/federation_index.py, shown as **not observed / structural only** because the running engine has no live whole-mesh index route.

Each live card separates browser panel observation from a timestamp reported by its source. A sample or source capture older than five minutes is marked stale. Request failures are unavailable; missing values remain unknown. The five-minute threshold is a display rule, not a provider SLO.

The tab and live snapshot route are restricted to the Main workspace. A command-center workspace asked to select this view is directed to the Main dashboard instead of presenting its own snapshot as Main evidence.

## Safety and ownership

- The module calls only the existing GET routes above, through IcarusClient.
- The view has no state-changing controls and produces no combined federation readiness verdict.
- No server endpoint, client transport, broker, provider, or runtime behavior changed.
- No process restart or deployment was performed. A source branch change does not prove the already-running engine serves this UI.
- The running engine's local health, subsystem capture, persisted repository audit, and the repository structural index remain separate evidence sources.

## Verification

Run the focused check with:

    node --test tests_engine/test_federation_observatory_ui.cjs

This check evaluates the embedded view module and checks separate evidence planes, Main-only availability, escaping, stale and unavailable states, structural-only disclosure, the three-route GET allowlist, and timer cleanup.

## Remaining federation evidence gap

There is still no live whole-federation health endpoint in this engine. A true end-to-end federation assessment needs independently timestamped provider/runtime observations and an explicit source contract for each participating system. The observatory does not fill those missing observations with repository structure or a local process response.

Local deployment remains a separate owner-PC operation. The restart gate is held, so this handoff does not authorize or claim a dashboard deployment.
