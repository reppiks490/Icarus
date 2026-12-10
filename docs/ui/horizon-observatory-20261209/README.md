# Horizon Observatory: integrated dashboard design and agent handoff

**Scope: dashboard source integration and review evidence.** This directory documents the owner's approved visual direction and its first integrated frontend implementation. It is not a runtime deployment or a claim that research methods now govern portfolio decisions.

The owner asked for a substantially deeper and more beautiful Icarus UI, requested that the direction be documented on GitHub for other agents, and then explicitly asked to integrate it into the existing dashboard. The resulting design keeps portfolio observations central and connects inspection, a fixed reference, recorded associations and research navigation within the current application.

## Start here

| Resource | Purpose |
| --- | --- |
| [Design specification](DESIGN_SPEC.md) | Visual composition, theme behavior, responsive layout, interaction hierarchy and accessibility acceptance. |
| [Implementation plan](IMPLEMENTATION_PLAN.md) | Current contracts, lifecycle, evidence semantics, integration seam and six subsequent work packages. |
| [Fixture preview](preview.html) | A standalone, synthetic-data presentation of the exact new module and its CSS. Open the downloaded HTML in a browser. It does not contact an engine. |
| [Validation receipt](validation.json) | Exact source hashes, executed checks and remaining verification limits. |
| [Running-dashboard adoption](RUNTIME_ADOPTION.md) | Source qualification, frontend-only update and rollback requirements for an agent with access to the owner PC. |
| [Experience script](../../../icarus_engine/experience-ui.js) | Existing dashboard extension plus the new `ICARUS HORIZON OBSERVATORY` section. |
| [Experience stylesheet](../../../icarus_engine/experience-ui.css) | Existing visual worlds plus the scoped Horizon styling block. |
| [Focused regression tests](../../../tests_engine/test_workspace_horizon_experience.py) | Normalization, math, selection, reference, lifecycle and source-identity checks. |

The canonical coordination identity is `chatgpt-20261209-horizon-dashboard-design`. Its session and immutable PLAN/HANDOFF records live in [icarus-owner-actions](https://github.com/reppiks490/icarus-owner-actions/tree/main/coordination). Read current reservations before extending these files.

## Implemented in this candidate

### A coherent visual layer in the existing dashboard

The native Portfolio and Engine cards form a paired summary row before the full-width equity card. Their DOM reading order matches the visible order; they stack on mobile. The native equity card receives a full-width composition, stronger hierarchy, more deliberate spacing and a quiet accent rim. A scoped Horizon section sits immediately after the native chart card, inside the existing `#view` lifecycle. The section uses a static eclipse motif, a large selected-equity readout and an asymmetric observation/reference layout. Its colors follow the existing world theme, with explicit light-theme contrast treatment.

The existing chart geometry, chart data, controls, market callbacks and theme preferences remain authoritative. The new section does not create another dashboard route. It uses the existing `experience-ui.js` and `experience-ui.css` assets already loaded by Main and CC1–CC4.

### Observed-time inspection

The review cursor selects actual `equity_series` samples. Previous, next, follow-latest and largest-percentage-drawdown actions use that same validated collection. The displayed time includes UTC. Gaps between observations remain visible; the interface does not manufacture intermediate prices or imply an unobserved path.

The model accepts strict finite numeric timestamps and equity values, sorts timestamps, keeps the last valid observation for repeated timestamps, and retains the latest 4,096 unique observations. All drawdown statements refer to that retained sample set. This does not establish the maximum drawdown of an entire account history.

### A reference that stays pinned

`Pin selected sample` stores the current observed equity, timestamp, workspace, equity epoch and configuration revision. Moving the review cursor leaves that reference fixed. Follow-latest may advance the review cursor while the reference remains unchanged.

The comparison displays the difference between two observed equity values. A nonpositive reference does not produce a percentage return. Reviewing a point before the pinned reference is explicitly described as a backward comparison. This is not a strategy simulation or execution-adjusted backtest.

References clear when workspace, equity epoch or configuration identity changes, uptime rolls backward, the reference disappears from the retained window, or its value changes. The UI reports that loss rather than silently rewriting the pinned observation.

### Recorded associations with source checks

The inspector can use recorded fills already delivered through the native asset-chart callback. It does not request additional market data. A response is admitted only when its `workspace_id` and `config_revision` match the known selected identity; `equity_epoch`, when supplied, must also match.

Current raw Main chart responses do not provide that envelope. Their fills remain in the native chart and are unavailable in this inspector. Scoped CC responses or explicitly qualified fixtures can populate it. Missing or mismatched identity revokes that symbol's cache and shows an unavailable reason.

Accepted records are associated by their timestamps with the review interval. They are not represented as historical decision evidence or as proof of availability at an earlier cutoff. Warmup and paper origins remain distinct when the source supplies the distinction.

### Research navigation with an honest boundary

The Horizon inspector introduces TRANSCEND, MULTIVERSE, ENTROPY and NEMESIS in the same workspace, then links to the existing laboratory. It explicitly states that these methods are not linked to the selected portfolio observation. The observation panel shows **No linked decision evidence** until a qualified event/receipt join exists.

The replay link opens the current Chronofold research view. No unsupported timestamp selector or automatic replay job is fabricated. A future context adapter must be implemented and verified before claiming synchronized native replay.

## What is still proposed

| Capability | Required next work |
| --- | --- |
| Historical signal/decision inspector | Stable event identities, source revision, available-at timestamps and verified event-to-receipt joins. |
| Full graphical TRANSCEND/MULTIVERSE/ENTROPY/NEMESIS laboratory | Read qualified frozen receipts and preserve their exact mathematical and research-only contracts. Coordinate with the existing research workspace. |
| A comparable strategy branch | Recorded inputs/configuration, matching cohorts, modeled costs and a reproducible execution adapter. The observed reference in this candidate is not such a branch. |
| Unified production replay cursor | A native supported time/context adapter across portfolio, chart, holdings and event replay. |
| Live agent/service topology | An authenticated source of actual job and dependency events. Static role cards do not qualify. |
| Native mobile adoption | Integration with the mobile operator projection and device verification. Responsive web CSS alone does not establish native delivery. |

See the implementation plan for concrete work packages, acceptance criteria and failure states. Avoid parallel implementations that create another competing shell.

## Architecture and source baseline

The dashboard inspected here is served by Python's standard-library HTTP stack (`BaseHTTPRequestHandler` and the application HTTP server), with vanilla HTML/JavaScript. An earlier conversational description calling this route FastAPI was inaccurate.

Published baseline: [`85a069f6c45273c8a6c2ce350b23a9129d80eb76`](https://github.com/reppiks490/Icarus/commit/85a069f6c45273c8a6c2ce350b23a9129d80eb76).

The integration uses the existing frozen presentation API:

```javascript
IcarusExperience.init(options);
IcarusExperience.update(statusSnapshot, view);
IcarusExperience.chart(chartSnapshot, windowSize, element);
```

A new frozen wrapper invokes the original method first, preserves its result and arguments, and then invokes the bounded Horizon extension. Extension failures cannot replace the original dashboard's render path. The implementation makes no fetch, XHR, WebSocket, execution or administrative calls.

The live-main dashboard has `#eqChart`, `equity_series` and these hooks. It does **not** have the richer `_equityView` object found in local dashboard work. Native selection linkage is therefore optional: when that object exists, exact compatible timestamp/index mappings can synchronize; otherwise the new inspector supplies its own accessible timestamp controls.

The production files were prepared from the verified public-main contents. The unrelated local dashboard changes from the other session are not included in the publication. The primary template, `reference-choreography.css`, server routes and the other session's reserved tests are outside this change.

## UI event for subsequent agents

Explicit review actions emit `icarus:horizon-selection` with a plain, bounded payload:

```json
{
  "workspace_id": "main",
  "equity_epoch": "example-epoch",
  "config_revision": "7",
  "selected_ts": 1796824800,
  "equity": 100000,
  "source": "status.equity_series",
  "reference_ts": null,
  "evidence_linkage": "unlinked"
}
```

Those values are illustrative. This is an observation-selection event, not an order, engine decision, durable receipt ID or authorization token. Consumers must perform their own source qualification and must not promote `unlinked` evidence into an established relationship.

`window.IcarusHorizon` exposes pure normalization/math helpers and a read-only state snapshot for focused checks. No account secrets or bearer tokens enter the model or its event payload.

## Verification and review

The exact executed checks are recorded in `validation.json`; that receipt distinguishes math/state checks, source syntax, graphical preview coverage and production-browser coverage. Do not infer full deployment verification from a fixture screenshot.

The integration follow-up places the Horizon contracts in the existing `workspace` Verify group through the `test_workspace_*.py` filename pattern. The original PR head passed the hosted `source-integrity`, `ui-visual-contract` and `dashboard-scroll-browser` workflows; its `tests` and `verify` failures were caused by the new file exceeding the catch-all routing budget. A follow-up also invalidates obsolete drawdown inspection intervals and emits the updated selection event when a pinned reference is cleared. Fresh exact-head CI is required after those changes. Native screenshots from the next head exposed isolated quarter-width summary cards and an incorrect no-observations change label. Those are corrected, and the existing ten Main/CC desktop/mobile browser scenarios now assert actual geometry, DOM order, viewport fit and the empty-state label. Screenshot evidence establishes native empty-state rendering; it does not establish owner-PC adoption or populated interaction coverage.

Reproduce the focused contracts without installing dependencies:

```bash
python3 -m unittest tests_engine.test_workspace_horizon_experience -v
node --check icarus_engine/experience-ui.js
git diff --check
```

Node is required for the JavaScript contracts. The existing repository-wide dashboard suite uses pytest and its graphical cases use a working browser; neither should be claimed as executed when unavailable. The new test file remains compatible with standard-library unittest and pytest collection.

Before production acceptance, run the native dashboard browser matrix on the exact PR head: Main and each CC, light/dark and representative existing worlds, 320/390/768/1440 CSS pixels, keyboard-only inspection, reduced motion, native snapshot expiry, denied or late chart responses, configuration changes, and the optional `_equityView` bridge where present. Confirm that the old controls and theme settings still behave correctly.

## Related work and coordination

Statuses below were checked on December 9, 2026; recheck them before integration decisions.

- [#592: Blackbox/Horizon/Oracle research integration](https://github.com/reppiks490/Icarus/pull/592) is merged. Original #584 was closed and integrated through that combined work; it should not be described as an outstanding unmerged Horizon capability.
- [#602: unified ecosystem and replay](https://github.com/reppiks490/Icarus/pull/602) is an open draft. Reuse its shared research vocabulary, evidence states and point-in-time work rather than recreating them.
- [#607: native Icarus II workbench](https://github.com/reppiks490/Icarus/pull/607) is related draft work. This change extends the current primary dashboard and should be reviewed for complementary navigation.
- [#601: mobile operator projection](https://github.com/reppiks490/Icarus/pull/601) is relevant to subsequent mobile adoption.
- [Existing visual choreography](../REFERENCE_CHOREOGRAPHY.md) already defines cinematic worlds and motion. The new design extends that identity and puts observed portfolio data in the foreground.

The asynchronous Deep Research task was started in the conversation, but this delivery does not claim to retrieve or complete its separate report. This specification is based on inspected repository sources, primary design references and the concrete implementation in this branch.
