> Historical design snapshot authored before the implementation on December 9, 2026. For actual verified code status see `docs/icarus/OPERATIONAL_ARSENAL_HANDOFF.md`.

# ICARUS Operational Arsenal

## Proposed build scope — 9 December 2026

**Purpose:** Give Icarus operational capabilities that can change application state, build software, run experiments, repair integrations, and create reusable tools. The browser extension supplies access to browser applications; executable workers supply the rest of the work.

**Status:** Researched architecture and proposed acceptance criteria. No extension, executor, repository change, installation, live provider repair, or deployment is claimed by this document. The product choices below are recommendations, not a record of the owner's approval of an implementation.

The controlling requirement is that this must be substantially more capable than evidence collection. A completed mission must produce a working change, executable artifact, or completed application operation. Observations and execution records support that result.

## 1. The product in one mission

The first full demonstration should be:

> Repair a selected Icarus development workflow: reproduce the failure in the browser, inspect the responsible code, prepare a fix in an isolated checkout, run the relevant tests, operate the fixed application, and turn the verified procedure into a reusable Icarus tool.

That demonstration requires a browser worker, a code/build worker, a test worker, coordinated task state, and a repeatable workflow format. It produces changed code, a working preview, and an executable skill. This is the minimum coherent product scope proposed here.

For initial development, use an owned development application and a selected Icarus checkout. A controlled failure is useful for testing recovery; delivery must also demonstrate a real configured Icarus worker invoking the resulting operation. A fixture demonstration alone does not establish live Icarus integration.

### Concrete initial engineering target

The builder's default target is an isolated development checkout of the canonical repository at the inspected revision, refreshed to a newly qualified base when implementation begins. Launch its intelligence gateway against a private development database. Do not target the running owner installation.

Ship a small owned application as the end-to-end test target: it persists projects, accepts an uploaded fixture artifact, runs a deterministic transformation job, and exposes the produced artifact for retrieval. The acceptance mission is to build its adapter, create/configure a project, upload the selected input, run the job, retrieve the output, introduce a documented interface change, repair the adapter, and repeat the mission with different inputs. Route the work through the actual development Icarus gateway and executable worker.

This settles the initial target without depending on a third-party account or an unrelated agent's active provider-repair work. It is an engineering integration demonstration. Qualification for an owner's real application is a subsequent run against that explicitly selected application and connection; its outcome must be reported separately.

## 2. What the current source already provides

The canonical source was inspected at commit `85a069f6c45273c8a6c2ce350b23a9129d80eb76`. This is a source snapshot, not a claim that the owner's running installation uses that revision.

| Existing component | Verified source behavior | How the Arsenal should use it |
|---|---|---|
| Intelligence gateway | Authenticated work creation, retrieval, transitions, presence, escalation, incident, decomposition, council, and synthesis routes | Associate operational missions with existing work IDs and identities. |
| Capability presence | Authenticated, expiring worker advertisements and capability matching | Advertise available executable workers and their versioned capabilities. Add separate resource ownership for actual browser/application operations. |
| Durable delivery | SQLite-backed delivery, claims, acknowledgements, negative acknowledgements, and expired-lease recovery | Reuse request/event transport where its contract fits. Record external operation state separately. |
| Work decomposition | Explicit parent/child work and synthesis of completed child results | Coordinate browser, code, and test stages through existing work relationships. |
| ASCENDANCY capability catalogue | Merged capability contracts and point-in-time audit observations | Connect executable bindings to known capabilities, preserving the distinction between catalogue entries and working adapters. |
| MCP control projection | Read-only projection of local immutable events | Keep its reporting function; add a real MCP client/worker where execution is required. |

Sources: [gateway][s1], [presence][s2], [delivery][s3], [orchestration][s4], [collaboration][s5], [ASCENDANCY][s6], and [MCP projection][s7].

The material integration gap is **executable workers and an explicit operation contract**. The inspected collaboration and delivery modules expressly do not authorize execution or production decisions. Their current work kinds include research, investigation, reviews, delegation, and synthesis. The design must connect operational workers through a new, explicit contract rather than changing the meaning of existing research records.

This does not establish that every Icarus repository lacks an executor. The inspection covered the canonical integration seams above. The research satellite's root was inspected at `d083cc04e8b64f2849123e95eff756cea8c7d866`, but its execution implementation was not audited.

## 3. Architecture choice

Three approaches were considered:

| Approach | Strength | Tradeoff |
|---|---|---|
| Extension alone | Direct interaction with selected browser applications | Repository builds, local processes, durable mission scheduling, and extensive tool generation need additional workers. |
| Local worker alone | Code, files, tests, APIs, and computation | Working in an existing interactive browser session needs a browser transport and session ownership. |
| Hybrid extension and operational workers | Combines application operation, software construction, experiments, and reusable skills | Requires a well-defined worker protocol and lifecycle management. |

**Recommendation: the hybrid approach.** Use the existing Icarus coordination system, a browser execution adapter, an isolated code/test worker, and a narrow operational command interface.

### Browser transport

Use Microsoft's Playwright MCP extension/server as the first browser transport where its installed version and supported connection mode fit. Its current documentation describes connection to existing browser tabs and logged-in sessions, form operations, uploads, navigation, and user-action recording. Those are upstream capabilities; this research did not establish a working Playwright connection to the owner's browser. [Playwright MCP][s8]

Avoid implementing another complete browser driver. Add a custom Icarus extension surface only for features that the upstream transport does not supply: binding a selected tab to an Icarus mission, pausing a mission, showing the current operation, or providing a guided recording entry point.

One controller owns each browser resource. A custom Icarus extension and a Playwright extension must not independently compete for the same tab. The exact extension packaging and controller handoff are implementation decisions to settle against the pinned upstream release.

For demonstrated gaps, Chrome's debugger API exposes selected DevTools Protocol domains including Accessibility, DOM, Input, Network, Page, and Runtime. It can support application diagnostics and richer interaction. Its supported domain subset, frame handling, and detach behavior must be handled deliberately. [Chrome debugger][s9]

### Local and remote execution

An authenticated operational worker performs code changes, builds, file transforms, and tests in a selected workspace. The extension supplies structured operations to that worker; the worker owns its configured tools and environment.

Native messaging is an available transport for an Icarus-specific extension and registered local host. It does not itself provide shell, build, or filesystem functionality: the host must implement the operations. The design does not assume that Microsoft's extension exposes a native-messaging interface for Icarus. [Native messaging][s10]

The first proposed target is desktop Chromium with a local Icarus worker. Remote workers can follow through authenticated worker connections. Mobile control is a later client of the same operation interface, after its existing gateway has an explicit action contract.

### Agent reasoning and tool execution loop

This build includes the operational agent loop. It does not assume that Icarus's existing work coordination already runs a reasoning agent that can operate tools.

Implement a model-client adapter with one configured, tool-capable model route for the initial version. Reuse an existing Icarus model client only after inspecting and verifying its interface. The deployed worker obtains model access through its own configured runtime connection; it does not inherit this ChatGPT conversation's tools or credentials.

The execution loop receives a mission objective, current state, available tool schemas, and a bounded resource budget. It asks the configured model for a plan or next operation, validates the proposed operation, dispatches it through the worker interface, returns the actual result to the model, and continues until the expected result is verified or a terminal state is reached. Independent planner, builder, and test roles can use the same initial model route; separate providers are optional later adapters.

Code generation produces a candidate patch or adapter in an isolated checkout. The model does not declare its own patch successful. A test/application worker runs the configured acceptance checks. Qualified workflows also support deterministic replay, so repeated routine tasks do not require fresh model planning at every step.

When a mission encounters a missing capability, it can create a child build task: generate the adapter, test it, qualify the binding for the current permitted scope, then resume the parent mission using the new tool. This is the proposed mechanism for Icarus to acquire new operational abilities while working.

## 4. The capabilities to build

### 4.1 Application operator

Operate supported web applications through a combination of their APIs and browser interfaces. Capabilities include creating or editing a project, configuring settings, filling multistep forms, using editors, uploading artifacts, running an application job, downloading its output, and passing the result into the next application.

The operator binds every task to a selected account/application context and an expected resulting state. It can work through a new screen interactively, then use a tested adapter for repeated operations. It supports an explicit handoff when the user must complete a login or another interactive step.

**Useful result:** an application is configured, an artifact is created, or a requested operation is completed.

### 4.2 Integration builder

Build an adapter that makes a service or local tool callable from Icarus. The builder inspects the actual Icarus consumer contract and the target interface, creates source changes in an isolated checkout, implements configuration and error handling, runs relevant tests, and exercises a preview.

A validated integration receives an executable binding associated with the existing capability identity. The binding records the worker, tool version, argument schema, result schema, supported operation scope, and verification method.

**Useful result:** working source code, a usable adapter, and a demonstrated Icarus invocation. A branch or draft PR is produced when the selected mission includes repository publication.

### 4.3 Workflow compiler

Convert a demonstrated procedure or a successful agent run into a parameterized executable workflow. The first generated version is a candidate. It becomes reusable after tests exercise its inputs, waits, branches, and completion checks.

The workflow format supports:

- Typed inputs and named artifacts.
- Dependencies between steps.
- Conditional branches based on observed results.
- Bounded loops and explicit iteration limits.
- Parallel stages that use independent resources.
- Waiting for an application job or another worker.
- Cancellation and continuation after interruption.
- Defined compensating actions when an operation can be reversed.
- Explicit success conditions and an outcome-unknown state.

A recording is useful starting material; it does not by itself prove that a workflow generalizes to arbitrary inputs or future website versions.

**Useful result:** an executable Icarus skill that can run with new parameters.

### 4.4 Development and test operator

Connect browser observations to source changes. Reproduce a bug, inspect console/network behavior where relevant, locate responsible code through configured tools, patch an isolated checkout, run focused checks, start a preview, and repeat the original browser operation.

The worker can also build a new component, generate a command-line adapter, update a supported API integration, or prepare a release artifact. It uses the repository's own commands and dependency conventions.

**Useful result:** changed software that passes the task's acceptance checks, with the original user-facing operation demonstrated on the changed version.

### 4.5 Coordinated worker teams

Use Icarus's parent/child work system to coordinate independent browser, coding, test, and application tasks. Add resource leases for tabs, profiles, repository checkouts, and application objects.

An integration-building mission can have one worker study a target interface, another inspect Icarus's adapter contract, and a third prepare test cases. The source-editing stage then receives their outputs. A browser worker tests the resulting preview after the build completes.

Parallelism is chosen from actual resource independence. Distinct tabs can still share application/account state, so tab separation alone is insufficient. The worker protocol must declare the resource being changed.

**Useful result:** coordinated parallel execution that yields a combined working artifact.

### 4.6 Experiment operator

Execute bounded engineering and research experiments through configured runners. Generate candidate implementations or configurations, run them against declared inputs, compare the requested objectives, and return a selected candidate or an explicit inconclusive result.

For Icarus this could connect existing research/replay functions to code workers: build alternative feature transforms, run the selected retrospective evaluation, compare results, and prepare a candidate integration. Each actual research interface must be inspected before binding it; subsystem names alone do not establish callable operations.

**Useful result:** executed experiments, candidate code/configuration, and a repeatable experiment procedure. Promotion to another runtime is a separate operation with its own defined authority.

### 4.7 Recovery operator

Handle a selected failing workflow from reproduction to retest. Supported repairs may include a changed endpoint, a parser defect, a stale locator, a configuration mismatch, or a worker connection problem.

The repair worker reproduces the failure, proposes a bounded change, runs the relevant checks, and repeats the failed invocation through Icarus. It can apply a configured compensation or revert an isolated code change when validation fails.

Account entitlements, unavailable services, and human authentication steps remain explicit outcomes. A working browser login does not establish that an API integration has recovered.

**Useful result:** a repaired invocation and a retained repair workflow when the failure is repairable through connected tools.

### 4.8 Event-driven operation and tool routing

Configured events can launch registered workflows: a new repository revision, a completed upstream job, a selected file arrival, or a defined health failure. The trigger creates an ordinary mission with the same scope, resource ownership, and completion rules.

The router chooses among available API, MCP, browser, and local-tool bindings based on the operation's required semantics and current verified availability. It does not substitute a route merely because both routes have similar names. Costs, supported result shape, side effects, and account context participate in route selection.

**Useful result:** the appropriate operational workflow starts and completes when its configured condition occurs.

## 5. Turning the tool inventory into executable capability

The owner's Arsenal inventory supplies candidate tools and skills. It distinguishes catalogued, historically installed, connected, and actually verified capability. This design preserves that distinction.

| Candidate component | Proposed role when connected and qualified |
|---|---|
| Playwright MCP / Browser | Browser operation, application testing, workflow recording. |
| OpenCLI and other CLI adapters | Structured local commands or application operations. |
| Serena | Semantic source navigation for builder and repair workers. |
| GitHub | Source reads, isolated branch delivery, reviewable changes, and CI observations through available permissions. |
| Ruflo or another orchestrator | Optional worker dispatch where it complements Icarus's existing coordination. |
| RD-Agent | Optional experiment worker behind an explicit job interface. |
| Existing research and creative services | Inputs or production steps inside a complete operational workflow. |

A ChatGPT connector does not automatically become an Icarus credential or endpoint. Each selected integration needs an actual supported connection in the runtime where Icarus executes. The initial implementation should qualify a small set of useful adapters before expanding coverage.

## 6. New operation contract

Keep the established collaboration records as coordination. Introduce a versioned operation record that references the work ID and supplies authority for a particular operational job. The following are proposed fields, not current Icarus symbols:

| Field | Purpose |
|---|---|
| `operation_id`, `work_id` | Bind execution to a unique operation and the existing parent work. |
| `capability_id`, `adapter_version` | Select an executable tool and exact implementation version. |
| `worker_principal`, `worker_session` | Identify the worker assigned to act. |
| `arguments`, `input_artifacts` | Validated inputs and referenced files or outputs. |
| `resource_scope`, `resource_lease` | Identify the selected browser/application/repository resources and current ownership. |
| `allowed_effects` | State the operations authorized for this mission. |
| `preconditions`, `expected_result` | Define the state required before acting and how completion is checked. |
| `deadline`, `step_budget`, `cost_budget` | Bound execution and resource consumption. |
| `deduplication_key`, `attempt` | Support retry reconciliation without assuming exactly-once external effects. |
| `continuation`, `compensation` | Describe resumption and any supported reversal. |

New application and engineering permissions are distinct from the existing trading execution boundary. A research or collaboration event cannot authorize an external action merely because it was delivered successfully. An operation worker checks the selected mission's authority before it changes state.

### Authority issuer and unattended workflows

The trusted owner/administrator's authenticated mission interface, backed by server-side policy, issues the operation grant. It binds allowed effects to named resources, worker identities, tool versions or permitted version ranges, expiry, and budgets. Agents may request a narrower operation under that grant; they cannot enlarge it.

A registered workflow contains behavior and required scopes. Registration does not grant authority. An unattended event trigger has a separately configured standing grant with its own resources, budgets, expiry/revocation, and allowed effects. Every triggered mission is checked against that current grant. Credential bindings and grants belong to the trusted runtime, not webpage text or model output.

Within an already authorized mission, the runtime continues without asking for approval at every step. A newly required effect outside its grant becomes a concrete pending action for the owner to decide. Cancellation revokes further dispatch and initiates reconciliation of any operation already in flight.

## 7. Durable execution and recovery

Maintain a separate operation journal for the states `queued`, `leased`, `running`, `waiting`, `verifying`, `succeeded`, `failed`, `cancelled`, and `outcome_unknown`.

Delivery acknowledgement means the worker received the request. Operation success means the declared resulting state was observed. Preserve both facts.

If a browser worker stops after submitting a form but before recording completion, it must inspect the application before retrying. Some external operations have provider idempotency keys; others require checking a created resource or returning outcome unknown. The runtime cannot promise exactly-once effects across arbitrary websites.

Resource leases should use fencing/version checks so an expired worker cannot continue issuing actions after another worker takes ownership. The implementation must also reconcile application state after an interrupted operation; fencing alone cannot reverse a request already sent to an external application.

Browser work waits when its selected browser is unavailable. Local code/test stages can continue if their dependencies and resources remain available. Mission state survives a browser restart. Chrome's extension worker lifecycle explicitly requires handling termination and persisted state. [Worker lifecycle][s11]

## 8. Skill creation and improvement

A skill passes through `candidate`, `testing`, `qualified`, `degraded`, and `retired` states. Qualification binds an adapter version to named targets and a tested input range; it does not claim universal reliability.

The learning loop is operational:

1. Execute an authorized mission.
2. Capture the actual successful operation sequence and required context.
3. Replace incidental values with typed inputs.
4. Define preconditions, completion checks, and known failure branches.
5. Test with changed inputs and realistic failure cases.
6. Register the qualified version as an executable binding.
7. Track subsequent failures and route candidate repairs through the same checks.

Generated adapters run in the configured local worker. Keep ordinary extension handlers packaged and versioned. Chrome's remote-code guidance distinguishes packaged extension execution from other supported mechanisms; its debugger exception should not be used as an ad hoc extension updater. [Remote code guidance][s12]

The improvement target is measurable: higher completion rate on the declared task set, fewer repeated planning steps, lower resource cost, or successful operation against a newly supported application version. No automatic improvement claim follows from saving a recording.

## 9. Complete missions the system should support

### Mission A — Build an integration

**Request:** Add a selected service to Icarus and make its operation callable.

Inspect the target documentation and Icarus contract; create an isolated change; implement the adapter and configuration; run meaningful tests; start a preview; invoke the integration through Icarus; operate its UI when relevant; package the change and register the tested binding.

**Deliverables:** adapter source, executable binding, working preview, test results, and a reviewable change. Live provider success requires an actual permitted request with a valid configured account.

### Mission B — Repair a broken application workflow

**Request:** Fix a selected Icarus workflow that fails in the browser.

Reproduce the failure; capture the relevant browser and server behavior; inspect source; patch an isolated checkout; run the failing check and relevant regressions; reopen the preview; complete the original operation; save the verified repair/test procedure.

**Deliverables:** corrected source, a working user-facing operation on the changed version, and a reusable regression/repair skill.

### Mission C — Operate a workflow across applications

**Request:** Create a project in a supported development application, configure it, upload prepared artifacts, run its job, and attach the resulting artifact to the selected Icarus work item.

Use connected APIs where suitable and the browser where required. Reserve the project resource, create and configure it, transfer the intended files, run the job, wait for completion, retrieve the output, and hand that output to the dependent worker. Save a parameterized version of the successful workflow.

**Deliverables:** a created/configured application object, completed job, output artifact, and reusable workflow.

### Mission D — Recover selected providers

**Request:** Recover selected failing provider integrations and verify routing.

Reproduce minimal failing invocations through Icarus; inspect adapter and configuration behavior; distinguish repairable defects from account-dependent states; prepare permitted repairs; retest through Icarus; exercise fallback in a development environment; publish the qualified routing change when the mission authorizes it.

**Deliverables:** repaired code or configuration, successful provider invocations where accessible, and tested routing behavior. External account blockers remain named; browser access and API repair are recorded separately.

## 10. First release and acceptance tests

The first release should contain an agent reasoning/tool loop, a browser worker, an isolated code/test worker, an explicit operation contract, resource ownership, resumable execution, a workflow format, and at least one complete build/repair mission integrated through actual Icarus coordination.

| Acceptance demonstration | Required observed outcome |
|---|---|
| Browser action | A requested change persists in the selected development application and is read back. |
| Software construction | The worker produces a source change and the changed application passes the mission's behavior check. |
| Tool creation | A generated adapter runs successfully, is registered, and succeeds with a second valid input. |
| Parallel work | Independent workers progress concurrently, while conflicting resource changes are serialized or rejected. |
| Restart recovery | The mission resumes after a worker interruption and reconciles any uncertain external action. |
| Repair | A demonstrated failing operation succeeds after a versioned repair, with the relevant regression checks passing. |
| Icarus integration | A real configured Icarus request reaches the worker and the completed result returns to the corresponding work item. |

The build sequence should deliver these as one coherent vertical slice: operation contract and worker binding; browser and code workers; end-to-end repair mission; workflow reuse; parallel-resource and recovery hardening. Expansion into more applications follows measured success of the initial targets.

## 11. Implementation boundaries and open facts

The selected canonical source exposes suitable integration seams. This work did not verify a live gateway, active owner-machine worker, owner-browser connection, installed Playwright release, or provider access. These are integration checks to perform during implementation, not reasons to reduce the target to an observation panel.

Before changing shared repository paths, refresh the current owner-actions coordination state and reserve the chosen scope. Current dashboard and server areas have concurrent work; an additive operational package is a cleaner initial boundary, followed by narrow integration edits coordinated with their owners.

Routine implementation choices can be settled by the builder: exact package layout, internal class names, storage details consistent with the existing runtime, and test fixture organisation. The initial platform choice in this document is a recommendation: desktop Chromium and a configured local worker. Section 1 settles the initial engineering application and repository target. A subsequent owner-application qualification must name its actual application, account context, and operation scope before exercising its mutations.

## Sources

[s1]: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/intelligence_gateway.py
[s2]: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/intelligence_coordination.py
[s3]: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/intelligence_delivery.py
[s4]: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/intelligence_orchestration.py
[s5]: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/intelligence_collaboration.py
[s6]: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/docs/icarus/ASCENDANCY_CAPABILITY_ORCHESTRATOR.md
[s7]: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/mcp_control.py
[s8]: https://github.com/microsoft/playwright-mcp
[s9]: https://developer.chrome.com/docs/extensions/reference/api/debugger
[s10]: https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging
[s11]: https://developer.chrome.com/docs/extensions/develop/concepts/service-workers/lifecycle
[s12]: https://developer.chrome.com/docs/extensions/develop/migrate/remote-hosted-code

Additional source: the owner's saved ICARUS Arsenal invocation inventory, read in this conversation. Its catalogue and connection-status distinction informed the adapter strategy above.
