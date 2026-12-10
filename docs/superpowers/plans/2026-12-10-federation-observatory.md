# Federation Observatory Implementation Plan

> For agentic workers: Use this plan to implement or review the bounded dashboard work. Keep the source ownership boundary below.

**Goal:** Add a responsive, evidence-separated Federation Observatory view to the existing ICARUS dashboard.

**Architecture:** Embed the view module in icarus_engine/dashboard.html so the change needs no static-asset route. Use the existing IcarusClient for the three known GET sources. Represent repository structure as an explicit, unobserved boundary because no live whole-mesh route exists.

**Spec:** docs/superpowers/specs/2026-12-10-federation-observatory-design.md

## Scope and constraints

- Modify only icarus_engine/dashboard.html, tests_engine/test_federation_observatory_ui.cjs, this plan, the design spec, and docs/icarus/FEDERATION_OBSERVATORY_HANDOFF.md.
- Keep server.py, subsystem-connections-ui.js, experience-ui.js, experience-ui.css, and workspace-client.js untouched.
- Keep the Federation view and its source reads restricted to Main.
- Do not add mutations, restart/deploy controls, broker actions, or aggregate readiness.
- Treat the five-minute stale threshold as a display rule only.

## Tasks

### 1. Add the observatory view — complete

- [x] Add a Main-only Federation tab and route.
- [x] Add a responsive visual treatment with four distinct evidence cards.
- [x] Read /healthz, /api/subsystem-connections, and /api/system/audit through IcarusClient.
- [x] Preserve panel observation and source-reported timestamps separately.
- [x] Distinguish stale, unavailable, and unknown.
- [x] Mark the structural index as not observed and structural-only.
- [x] Abort pending reads and clear the polling timer on disposal.

### 2. Add focused UI checks — complete

- [x] Extract and evaluate the embedded module using Node's built-in test and VM APIs.
- [x] Check the separate planes, Main-only navigation, structural-only wording, escaping, stale/unavailable states, and GET-route allowlist.
- [x] Dispose timers in the mount test.
- [x] Run node --test tests_engine/test_federation_observatory_ui.cjs.

### 3. Document handoff and limits — complete

- [x] Record implementation boundaries and evidence meanings in the design spec.
- [x] Record allowed source files and non-goals in the handoff.
- [x] Keep deployment and live whole-federation health as separate unresolved gates.

## Review focus

- No aggregate status is derived from the cards.
- No hidden or invented whole-federation endpoint is requested.
- Main's authenticated snapshot uses the selected Main client identity.
- CC workspaces do not display a Main federation snapshot.
- bundled-default audit storage is visibly identified as fallback data.
- Endpoint-controlled values remain HTML-escaped.
- No server or active workbench ownership files are changed.
