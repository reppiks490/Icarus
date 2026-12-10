# Horizon dashboard integration: implementation and continuation plan

This document separates the current front-end candidate from research and replay work that still needs backend contracts. The [README](README.md) is the release-status authority: it must identify the published source revision, actual verification, and whether any running engine has adopted the change. A source commit or pull request does not establish runtime deployment.

## 1. Verified architecture and source boundaries

The dashboard is vanilla HTML/JavaScript backed by a Python standard-library HTTP server. [server.py](../../../icarus_engine/server.py) uses `BaseHTTPRequestHandler` and `ThreadingHTTPServer`; the earlier conversational description of this dashboard route as FastAPI was inaccurate.

Both the reviewed main baseline and the local dashboard candidate load [experience-ui.js](../../../icarus_engine/experience-ui.js) and [experience-ui.css](../../../icarus_engine/experience-ui.css). The dashboard invokes `IcarusExperience.init()`, `update(data, view)`, and `chart(data, windowSize, element)`. These existing extension points provide real snapshots and chart payloads without a new network reader, route, or framework.

There is an important version distinction. The main baseline reviewed for this work has `equity_series`, `#eqChart`, and the experience hooks, but does not have the newer native `_equityView` inspector. The local dashboard candidate at `2d54d1a12a42ffbfea04583d3d22b8f0e038bcf6` adds native pinned equity inspection. The integration therefore owns its timestamp cursor and works without that private native state. Native inspector linkage is progressive enhancement only. The publication README records the exact main revision used in validation.

The source audit also corrected stale PR history: [Horizon #584](https://github.com/reppiks490/Icarus/pull/584) is closed, and [integration #592](https://github.com/reppiks490/Icarus/pull/592) was merged on December 9, 2026. This establishes source integration history, not runtime adoption or independent research validation.

The primary dashboard, reference choreography, and their reserved tests remain another session's boundary. This work attaches through the existing experience assets and its own documented verification scope. `workspace-dashboard.js` is not the current Main dashboard's loader and is not the integration seam.

## 2. Current front-end candidate

The candidate adds a scoped Horizon presentation to the existing portfolio experience:

- Enhance the native equity card's composition, spacing, surface treatment, and cyan/amber chart context while retaining its real data and controls.
- Mount one Horizon inspector inside `#view`, directly after the equity card; hide it when the current view no longer presents the portfolio.
- Build an independent timestamp cursor from strictly validated, actually received `equity_series` samples.
- Select the largest drawdown interval within the retained valid samples and inspect its endpoints.
- Pin an observed reference sample, then move the review cursor independently to compare observed equity values.
- Display timestamp-associated fills already received by existing chart hooks only when their workspace and configuration identity qualify, with an explicit association label.
- Provide a four-method Horizon explorer and links to the existing frozen research presentation.

This slice does not add a strategy backtest, hypothetical equity generator, historical engine-decision reconstruction, arbitrary Horizon recalculation, or new shared API access. These distinctions belong in the interface where they affect interpretation. The inspector should be useful with actual observations even when stronger event identities are unavailable.

## 3. Extension contract and lifecycle

Preserve the existing frozen `IcarusExperience` API by creating a new frozen wrapper object containing the same `init`, `update`, and `chart` methods. Each wrapper delegates to the original method and then invokes the scoped `IcarusHorizon` behavior. Preserve the existing method's arguments, return behavior, and ordinary exception semantics. Keep any optional Horizon presentation failure isolated from the established dashboard lifecycle.

`init` installs the scoped presentation and lifecycle listeners once. `update` receives the current workspace snapshot after the native render and updates the inspector from that snapshot. `chart` receives the existing chart response and supplies its observed fills to the bounded contextual cache. Do not wrap global `fetch`, add polling, reinterpret a user token, or request a broader route scope.

The extension must handle native DOM replacement. Reacquire `#eqChart` and its containing card after rendering; mount at most one inspector; remove obsolete references and listeners. Observe only the minimum host boundary needed to detect removal or expiry, and avoid observing or reacting to the extension's own rendering writes.

Clear internal observations and pinned state on workspace change, equity-epoch change, uptime rollback, and `pagehide`. If the native `#view` is cleared when snapshots expire, clear the corresponding caches immediately. Returning from a suspended or cached page must wait for a fresh host update. View changes hide the inspector and must not leave interactive or accessible controls exposed outside their intended view.

The layout should preserve the user's current theme and density preferences. Scope overrides to the Horizon root and the explicitly enhanced equity card. Existing paper controls, navigation, chart selection, and keyboard shortcuts retain their meaning.

## 4. Observation validation and selection

Treat input as untrusted data even though it arrives through an existing hook. `normalizeSeries` filters out rows without the expected shape, strictly numeric finite equity, or strictly numeric finite timestamps within `0..8.64e12` seconds. It does not coerce strings, nulls, or empty values to numbers. It sorts the actual timestamps, resolves repeated timestamps by retaining the last encountered valid row, and retains the latest 4,096 valid samples. No surviving observations, or insufficient observations for a particular calculation, produces an explicit unavailable or collecting state; no values are synthesized.

Keep timestamp, equity, index, workspace, available configuration revision, and available epoch identity together. An array index is a local coordinate, not a permanent engine event ID. The duplicate rule is a display normalization policy, not proof that coincident source events are identical. Never join historical evidence by formatted time or displayed currency.

The following describes the client state, not a newly available server response:

```json
{
  "schema": "icarus-horizon-view-v1",
  "workspace_id": "main",
  "config_revision": null,
  "epoch_id": null,
  "selection_revision": 14,
  "review_sample": {
    "index": 14,
    "timestamp_seconds": 1796831880,
    "equity": 102300
  },
  "reference_sample": null,
  "association_kind": "timestamp_only",
  "historical_decision_link": "unavailable"
}
```

The numeric values above illustrate the shape only; production content must come from the host snapshot. Null epoch identity means the source did not supply it. Do not invent an epoch or use the browser's fetch time as the observation time.

For observed drawdown, preserve peak-before-trough ordering. Calculate the largest sampled percentage drawdown and its interval from the retained valid sample list, not the complete account history or discarded rows. Clear a selected drawdown interval if either endpoint disappears or is corrected, or if a different interval becomes the current retained maximum; preserve the observation cursor and explain the cleared inspection. A percentage is available only when the relevant peak is positive. For change from a pinned reference, show `selected equity − reference equity`; divide by the reference only when it is positive. Zero and negative bases must not display a misleading percentage. Label retained-series drawdown separately from change between two observations.

## 5. Independent reference and timestamp-associated fills

“Pin reference” captures the current observed sample and its source context. Moving the review cursor must not move that reference. The inspector can then show the reference time/value, selected time/value, absolute difference, and eligible percentage change. If the pinned observation disappears after a configuration reset or source replacement, clear it with a visible explanation rather than silently rebasing it.

This reference is an observed comparison anchor. It does not represent an alternative strategy or a saved simulation branch. A future replay branch needs stronger run identity, common inputs, configuration, and cost-model contracts.

Fill context comes only from `chart(data, windowSize, element)` payloads that the dashboard already received. A response must carry `workspace_id` and `config_revision` matching the selected workspace and its currently known configuration revision. If the response supplies `equity_epoch`, it must also match. An unknown current revision, missing response identity, or mismatched identity clears that symbol's cached fills and shows an unavailable reason. Never infer these fields from the URL or surrounding UI.

The existing raw Main chart response lacks this qualifying envelope. Main therefore retains its native fill display, while this inspector's fill associations remain unavailable there. Scoped CC responses or qualified fixtures can populate the inspector when their identity checks pass. This candidate does not change the backend to manufacture an envelope. For accepted responses, retain source symbol, timestamp, actual fill fields, and chart window context; bound the cache and discard it with its workspace/configuration/epoch lifecycle. Missing fills mean no matching cached observation, not proof that no fill occurred.

Use language such as “Cached fills near this timestamp” or “Fills within the selected interval.” Display the association window when using one. A nearby fill is not evidence of the cause of a portfolio movement. Preserve distinctions supplied by the source, including warmup/replay versus current paper observations. Do not fabricate a signal, decision, risk-check outcome, or receipt link to make the inspector look complete.

## 6. Research explorer and future mathematical views

The current method explorer explains and links to the existing research surface. [blackbox-ui.js](../../../icarus_engine/blackbox-ui.js) already qualifies Horizon receipts; [blackbox_horizon.py](../../../icarus_engine/blackbox_horizon.py) defines their exact semantics. The owner-only `GET /api/blackbox-research` route rejects selectors. `horizon_snapshot()` reads a hash-checked frozen release and never executes a study during HTTP handling. This extension adds no fetch to that route.

Current released evidence remains `SYNTHETIC_FIXTURE`, `RESEARCH_ONLY`, and `CANDIDATE_CALLABLES_NOT_NATIVE_CONSUMERS`, with execution and production-decision authority false. A link from the portfolio to the research page does not establish that a method produced the selected portfolio decision.

The next visual laboratory should preserve these specific contracts:

| Method | Proposed visual and required semantics |
| --- | --- |
| **TRANSCEND** | Show sharp candidate-minus-rival binary-correctness bounds for the fixed population, with complete and missing pairs. The interval is not a sampling confidence interval. Retain exact rational values and the population digest. |
| **MULTIVERSE** | Link a declared scenario/action utility matrix to maximum regret. Unknown utilities or tied minimizers produce abstention. Do not invent probabilities or imply that the declared scenarios are exhaustive. |
| **ENTROPY** | Align forecast issuance with delayed outcome availability. Only outcomes received strictly before issuance enter calibration. Preserve pending, no-interval, covered, and missed states, with explicit denominators. Coverage under drift is not guaranteed. |
| **NEMESIS** | Group the original fixture by positive-affine structural equivalence and expose members/conflicts. Structural families do not establish independent evidence; conflicts suppress aggregate bounds as the existing method requires. |

Interactive assumption changes require a separately identified derived study. They cannot mutate a released receipt or retain its identity while changing its inputs. A local exploratory result must retain its synthetic or research status and distinct population identity.

## 7. Future identity and replay contracts

Before claiming a chart-to-decision evidence chain, require a durable sample/event link, producer identity, source revision, and immutable snapshot or receipt ID. A proposed evidence envelope should preserve three distinct timestamps: occurrence, availability to the consumer, and persistence. Missing availability remains unknown; fetch time is not a substitute.

Horizon fixture logical clocks are bounded integers in their own domain, not Unix timestamps. A unified UTC timeline requires a verified mapping. “At the time” views must obey the relevant availability cutoff; later interpretation belongs in a separately labeled retrospective view. Keep exact fractions authoritative and convert them only for visual coordinates.

Actual replay comparisons need baseline and alternative run IDs, common input identity, configuration hashes, aligned instruments/currency/accounting, comparable time coverage, cost-model identity, and completeness status. Existing [shadow-twin-ui.js](../../../icarus_engine/shadow-twin-ui.js) and [chronofold-ui.js](../../../icarus_engine/chronofold-ui.js) have distinct research meanings that adapters must preserve. Missing spans remain gaps; similar-looking curves are not sufficient evidence of comparability.

## 8. State and accessibility requirements

Keep loading/transport state, evidence qualification, freshness, and relationship status separate. A successful render does not establish fresh data; a valid frozen receipt does not become a live feed.

| Situation | Required presentation |
| --- | --- |
| No valid observations | Collecting or unavailable message, with no fabricated equity values. |
| Selected observation | Exact timestamp/value and available source context. |
| Reference pinned | Fixed reference plus independent review cursor and explicit comparison basis. |
| No cached fill match or qualifying identity | Explicit absence/unavailable reason; raw Main fills remain in the native display; no invented historical decision. |
| Native snapshot expiry/reset | Clear stale selection, reference, and fill caches together. |
| Research method selected | Method semantics and existing research link; preserve frozen evidence qualifications. |

At narrow widths, stack the contextual sections and preserve the chart's readable scale. Essential values and controls must fit at 320 px and 200% zoom. Use visible labels, keyboard-operable cursor controls, non-color status cues, and visible focus. Touch must have tap/pin or explicit controls; hover and dragging cannot be the only ways to inspect a value. Aim for 44 px effective touch targets.

Use restrained transitions for selection continuity and respect reduced-motion preferences. Decorative horizon lighting belongs outside quantitative marks. Motion must not alter the apparent precision, uncertainty, or authority of the data.

## 9. Verification and continuation packages

Verification must cover both reviewed main-style markup without `_equityView` and the newer local inspector where available. The release README records exact commands, candidate revision, results, and any environment limitation; the following are acceptance requirements, not claims that tests have passed.

Meaningful tests include malformed/nonfinite row filtering; timestamp sorting and last-valid-duplicate retention; the 4,096-sample limit; zero/negative comparison bases; reference invariance under cursor movement; retained-sample drawdown ordering; cached-fill window attribution; missing/wrong workspace or configuration identity; optional epoch mismatch; workspace/epoch/uptime resets; native view expiry; page lifecycle cleanup; and repeated mounting. Confirm the original experience hooks still run and the extension issues no new network requests. Browser checks should cover real chart interactions, navigation away/back, narrow layouts, keyboard use, and reduced motion.

Proposed performance budgets are a visible selection response within 100 ms and no repeated main-thread tasks above 50 ms during inspection on a declared reference device/dataset. Bound retained data and redraw work. Measure rendering separately from existing network activity; these budgets are targets rather than measured results.

| Package | Scope, dependency, and completion evidence |
| --- | --- |
| **A — Integrated observed inspector** | Current experience wrapper, scoped styles, validated cursor, drawdown selection, fixed observed reference, cached fills. Verify both main-style and progressive native linkage without touching reserved source. |
| **B — Stable selection identities** | Coordinate an explicit chart-selection event and durable snapshot/sample IDs with the dashboard owner. Demonstrate restoration and configuration-reset behavior. |
| **C — Verified evidence joins** | Map real producer events to B's identities, with immutable receipts and availability cutoffs. Test missing, ambiguous, delayed, and replaced evidence. |
| **D — Horizon mathematical views** | Build the four visual methods from frozen qualified receipts and exact Python fixtures. Preserve unknown, tied, pending, conflict, and no-radius outcomes. |
| **E — Comparable replay workspace** | Adapt verified baseline/alternative outputs with common inputs, accounting, coverage, and cost assumptions. Prove cursor movement cannot rebase a pinned branch. |
| **F — Cross-device qualification** | Verify the integrated flow on desktop and phone, accessibility and performance budgets, source maps, and deployment/readback status. Publish a handoff with exact evidence. |

Each agent claims narrow repository-qualified paths before editing, reads current reservations again before mutation, and publishes outputs and unresolved dependencies. Preserve source evidence and distinguish a completed front-end candidate, a published PR, and an adopted runtime throughout the handoff.

## Native composition acceptance

The existing Main/CC overview uses a `c3 / c6 / c3` Portfolio/equity/Engine row. Making only the equity card full-width strands the side cards in mostly empty rows. The extension therefore qualifies the three cards as direct siblings under `#view`, places Engine immediately after Portfolio, and gives the summaries six columns each on desktop and full rows at 760px or less. Equity and Horizon follow at full width. DOM reading order matches visual order. Reapply summary classes after native card replacement, and avoid reordering incompatible templates.

The existing `test_actual_common_dashboard_desktop_mobile_components_and_source` browser scenarios now check all five workspaces at 390px and 1440px: ordered direct siblings, shared desktop summary row, mobile stacking, matching content widths, Horizon viewport fit, and an explicit unavailable change label when no observations exist. Empty data is supplied through the native experience hook within the isolated browser fixture; the engine is not mutated.
