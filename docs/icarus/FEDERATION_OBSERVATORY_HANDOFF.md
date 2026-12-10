# Federation Observatory Handoff

## Implemented source

The dashboard adds a Main-only Federation tab and a responsive, read-only Observatory in `icarus_engine/dashboard.html`. Its sources are listed below.

1. **Local runtime** displays the response, runner warmup state, and configured assets from `/healthz`.
2. **Main native snapshot** displays the state, source timestamp, capture age, source revision, assets, and warnings from the authenticated `/api/subsystem-connections` response.
3. **Repository and CI audit** displays the persisted `/api/system/audit` record. It includes the recorded Git revision, check results, storage source, and timestamp where supplied.
4. **Sentinel data health** displays the counts by reported status, source generation time when supplied, Engine commit, and the pinned source file's SHA-256.
5. **CL delivery history** displays the source-reported watchdog verdict, reasons, check time, Engine commit, and the pinned report's SHA-256.
6. **Structural index boundary** identifies the source projection in `icarus_engine/federation_index.py`. The dashboard reports the structural index as **not observed**.

The current-observation cards separate browser sample time from source time. The five-minute stale threshold is a display rule. The historical cards keep their recorded status across refreshes. An unavailable or invalid CL report can appear alongside valid Sentinel counts.

The authenticated Main GET `/api/federation/engine-evidence` accepts only the configured Engine pin. It uses the same local Git evidence reader as the command-center panel and shows the narrower subset of evidence listed above. Set `ICARUS_ENGINE_EVIDENCE_ROOT` to the local peer checkout and `ICARUS_ENGINE_EVIDENCE_COMMIT` to the exact commit when qualifying a deployment. Missing configuration, failed validation, and request failures each surface explicitly.

## Safety and ownership

- The module uses four GET requests through `IcarusClient`. The new Main route requires authentication, rejects URL selectors, and follows the existing workspace context guard.
- The pinned reader uses local Git objects. The API projects the source identities and observations, with execution and production decision authority set to false.
- Full federation readiness still requires current, independently timestamped observations for the participating systems. The dashboard keeps process, repository, Engine history, and structure evidence separate.
- Local deployment remains subject to the owner-PC restart gate.

## Verification

    node --test tests_engine/test_federation_observatory_ui.cjs
    python -m pytest -q tests_engine/test_workspace_api.py -k main_engine_evidence

These checks cover the rendered evidence and provenance, independently missing or invalid records, escaping, the GET allowlist and refresh lifecycle, authentication, selector rejection and workspace isolation.
