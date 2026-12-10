# Icarus II build program

The program covers **20 build blueprints** and **50 integration contracts** across composition, research, observability, evidence and local runtime. Each contract has a producer, consumer and acceptance condition. Each design uses the existing Icarus federation on a laptop, or records a specific dependency that still needs an observation. No purchase or new hosted service is required for the proposed core.

The Composition Workbench is the first implementation slice. In an Icarus checkout, run `python -m icarus_engine.icarus_ii` to validate the packaged catalog and list builds with no outstanding prerequisites. Run `python -m icarus_engine.icarus_ii --html icarus-ii.html` to write a self-contained dashboard. Open the file to search by integration, inspect a build's prerequisites, and follow its dependents. The prototype label marks the catalog view and its dependency path. In the running engine, open **Icarus II workbench** from the **Subsystems** panel in Main or a Command Centre. The link retains the originating workspace. A standalone export is also available when the engine is offline.

The optional `--operator-report operator.json` argument joins the offline Owner Actions report to tracked builds. Produce that JSON with `python -m coordination_fabric.archive_report archive.sqlite ARTIFACT_ID` from the Owner Actions checkout. The workbench displays the observation time and accepts a check label only when repository, PR number and head match. Missing coverage, missing PRs and a different head have separate results. The join leaves the build's stage under catalog control. [Operator report implementation](https://github.com/reppiks490/icarus-owner-actions/pull/176)

## Archived checks in the running engine

The packaged catalog is available at `/icarus-ii`. To opt into archived checks, set the engine process's `ICARUS_II_OPERATOR_REPORT` to the absolute path of a local JSON file emitted by the Owner Actions archive report command. The running engine reads that path only after an authenticated owner requests **Load archived checks**. The response contains the known build IDs, expected PR references, recorded times and projected check labels. No raw archive payload or operator-report prose is sent to the page. The import, report and route use no remote calls. The catalog stays available when the report is absent or damaged.

The loopback acceptance passed using archived Divine artifact `16190802518`, observed at `2026-12-08T16:56:24+00:00`. Its SHA-256 is `ca7a08d219a7cc912af7b0bd0518f73fec7da9e7649e068ef7debb6cf6765ac2`. Seven tracked PRs were absent from the earlier archive and remained explicitly unobserved. A separate fixture with an identical head produced a passing check label. Archived observations provide dated evidence for the expected revision. The catalog remains the authority for build stage.

## How the parts connect

- B01 is the shared catalog and first dependency gate. B02 and B03 add profile comparison and local invocation discovery.
- B17 provides the reproducible local build kit. B18 tests laptop limits, B19 routes checks and B20 rehearses restores.
- B09 archives the dated operational evidence, B10 produces the local report and B11 projects a compact phone view.
- B14 and B15 supply contract comparison and deterministic replay. B13 and B16 trace and package their permitted outputs.
- B05–B08 connect the Blackbox, Horizon and RIOS research surfaces. B12 retains the operator handoff. B04 uses frozen recipes and isolated workspace settings to compare behavior.

Use the existing Engine federation manifest to determine repository participation and the existing Core mesh to determine authority. Planned work belongs in reviewable branches. Check each build against its own acceptance criteria. Record exact code and input revisions, failures, limitations and the last passing run. Start with bounded synthetic fixtures, then qualify permitted real artifacts separately. Carry that evidence into the dashboard before changing a build's stage.

## Arsenal audit and first implementation PRs

The uploaded invocation list was parsed across all sections. Its 41,425 bytes hashed to `493422c40c8b7ff91bca56d5acc8541b02a1dc2b3f66a38e703a2c27cd9dd6d9`. The observed totals were 226 master entries, 141 historical plugin records, 486 skill records, 76 connector namespaces and 2,758 declared operations. Counts describe inventory scope. Current access is checked independently.

| Route | Result in this workspace |
| --- | --- |
| GitHub repository and PR reads | Resolved current source, claims, merged Atlas and the isolated implementation PRs. GitHub is the publication and handoff surface. |
| Python and Git in the managed shell | Recounted and hashed the inventory. Verified catalog validation and offline file export, release replay, archive import, event comparison, and deterministic source archive. |
| Desktop Commander device lookup | Connected app returned zero connected devices. Laptop-only invocations are still unverified. |
| Serena, Ruflo, REA and RD-Agent | None resolved in the exposed tool registry or on the cloud PATH. The catalogue describes the corresponding bounded first probes. |
| Browser | Playwright resolved. The Chromium wrapper was present but its underlying binary was missing. Browser layout remains unverified. |

Parallel implementation began with [offline release replay B05](https://github.com/reppiks490/Icarus/pull/597), [laptop evidence import B09](https://github.com/reppiks490/icarus-owner-actions/pull/174), [event compatibility B14](https://github.com/reppiks490/Icarus-engine/pull/319), and [deterministic source packaging I42](https://github.com/reppiks490/Icarus/pull/598). Each is an implementation slice with its own acceptance evidence. The [main Atlas integration](https://github.com/reppiks490/Icarus/pull/592) provides the existing Blackbox, Horizon, Oracle and RIOS dashboard.

## Repository revisions inspected

| Repository | Main revision at inspection |
| --- | --- |
| reppiks490/Icarus | [`6bb9df78cd6d`](https://github.com/reppiks490/Icarus/commit/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc) |
| reppiks490/Icarus-engine | [`95d4b059624e`](https://github.com/reppiks490/Icarus-engine/commit/95d4b059624e730f298b37fcb88ada7b20160911) |
| reppiks490/icarus-owner-actions | [`593625838fd7`](https://github.com/reppiks490/icarus-owner-actions/commit/593625838fd793df95e00b6062d98d11436d84c8) |
| reppiks490/divine-providence | [`cf2b64820a6b`](https://github.com/reppiks490/divine-providence/commit/cf2b64820a6b8f9ff8c042731bc908aacea0d40f) |
| reppiks490/icarus-oracle-blackbox | [`fd54ab064ee8`](https://github.com/reppiks490/icarus-oracle-blackbox/commit/fd54ab064ee8358714ec5b610b0bbe610aa2cf29) |
| reppiks490/icarus-context-ledger | [`0feca1e0324c`](https://github.com/reppiks490/icarus-context-ledger/commit/0feca1e0324caf32b34658b2f07be844932ab06f) |

## Composition

Baseline inspected: Core `6bb9df78cd6dd5d153adbc89475dba5f61af7ffc`. The workbench is a read-only application surface for the existing fabric. Engine's `config/federated_repo_evidence.json` remains the repository authority. The existing Core asset registry, mesh and jobs registry remain the authorities for their respective fields. [Core mesh](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/integration/ICARUS_MESH.json) · [Engine federation manifest](https://github.com/reppiks490/Icarus-engine/blob/main/config/federated_repo_evidence.json)

## B01 · Composition Workbench

**Outcome.** Open any proposed Icarus II build or hybrid from one page and see its prerequisites, producer, consumer, measurable gate and present delivery state. The dependency view should explain why a build is blocked and reveal the first available prerequisites.

**Flow.** A versioned catalog references each blueprint, source subsystem and integration contract. Python validates count, stable IDs, complete references and an acyclic dependency graph. The local dashboard reads a static JSON projection and displays searchable build and integration rows. A Git digest identifies the catalog artifact. Implementation and verification states require evidence for the specific revision. The catalog is additive to the capability fabric, so it does not import repositories or start processes when read.

**Proof.** Validate 20 distinct builds and 50 distinct commitments. A missing prerequisite and a cycle both fail validation. Cold dashboard load works from the checked-out files and at phone width. Sorting or search transforms only the view. Report dependency frontiers consistently for a disconnected node, a chain and a shared prerequisite. Render links with text-safe DOM APIs. Standard library, static browser, no new service. The proposed clean-room gate is under 150 KB of uncompressed page and catalog, excluding the existing dashboard shell.

## B02 · Configuration Counterfactual Workbench

**Outcome.** Compare how two paper workspace profiles resolve and produce an inspectable, typed proposal for a third workspace profile. Give the operator per-field inheritance, provenance and collisions.

**Flow.** Feed immutable copies of the effective workspace settings, revision, overrides and asset metadata to a preview resolver. Use the current shared workspace resolver for validation. Produce a deterministic three-way diff (original, proposed, destination) and monotonically track where each field came from. The workspace dashboard shows a preview, grouping invalid fields and revision collisions. A machine-readable export contains profile revision, base and result digests, and conflicts. Keep writes out of the preview path.

**Proof.** Round-trip scalar and empty values without coercion, preserve explicit false and zero, and expose a conflict when parent and destination moved differently. Feed a stale revision and verify it remains visible as stale. Generate output from intentionally different asset mappings and verify that no cross-asset default changed. Operate against copied JSON from two local fixtures with no provider calls. [Workspace configuration](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_engine/workspace_config.py)

## B03 · Arsenal Capability Directory

**Outcome.** Create a searchable, revision-bound list of the local Arsenal's real invocation types, arguments, output schemas, dependencies and execution class. Show whether a tool is present, inspected, eligible for a bounded fixture run, or deferred.

**Flow.** Discover the owner-selected Arsenal root when the laptop is connected. Read manifests and entry-point metadata within that root, hash source files, and classify each capability. Print or preview structured arguments from an explicit descriptor. A normal invocation must map to a reviewed fixed handler, an isolated fixture and an output validator before a smoke run is recorded. Commands, scripts and network actions found in the Arsenal are source inputs to inspect. Connect the directory's redacted result to the workspace jobs view once its identity and fixtures pass.

**Proof.** Use a synthetic fixture directory with a harmless capability, a broken descriptor and a file outside the authorized root. Only the eligible fixture gets a run receipt. Verify path and source digest before using a descriptor, verify receipt digest after the run, and record file changes or disconnected machines as unavailable. The local laptop is a dependency for inspecting its real Arsenal. Repository package entry points are separate sources. [Workbench jobs](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_engine/workspace_jobs.py) · [Package entry points](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/pyproject.toml)

## B04 · Parallel Workspace Trace Comparator

**Outcome.** Run the same bounded synthetic intake trace through two isolated paper workspace configurations. Reveal exactly where routing, validation, or artifact identities diverge at each stage.

**Flow.** Convert a fixture into common ordered input records. Run explicitly named paper-only adapter functions in independently allocated fixture directories. Project normalized stage events with input digest, component ID, fixture offset, state class and result digest. Align traces by the input digest plus stage identity. The existing paper-workspaces pane shows first disagreement, absent stages and result details. Export a small comparison receipt for Divine and pin it in a Ledger handoff.

**Proof.** Equal profiles produce equivalent stage traces and separately named workspaces. Inject a missing stage and a shifted observation to verify deterministic reports. Measure memory and time for 1,000 fixtures against a 256 MiB and 30-second provisional budget. Repeat with copy-safe fixtures and the network disabled. Fixtures represent routing behavior, with outcome and performance qualification reserved for separately controlled research. [Paper workspaces](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_engine/paper_workspaces.py)

## Ten distinct integration contracts

| ID | Build | Producer → consumer | Output and acceptance evidence |
| --- | --- | --- | --- |
| I01 | B01 | Core Integration Mesh → Composition Workbench | Displays known source and target for each catalog integration, preserving state and the authority label at the mesh revision. |
| I02 | B01 | Build dependency catalog → Dashboard prerequisite view | Returns direct dependencies and offers the earliest remaining prerequisite. Reject duplicate IDs, unknown edges and cycles offline. |
| I03 | B01 | Owner Actions PR check receipts → Build state projection | A verification linkage targets the received PR revision. A mismatch displays pending or stale, even if an older PR head passed. |
| I04 | B02 | Workspace inheritance resolver → Profile comparison | Lists inherited and explicit values and typed changes. An explicit false override remains distinct from absence. |
| I05 | B02 | Core asset registry → Configuration preview | Resolves proposed profiles by the asset's documented defaults. Unsupported combinations receive the existing settings error. |
| I06 | B03 | Laptop Arsenal manifests → Invocation directory | Records exact descriptor bytes and independently resolved entrypoint identity. A dangling or uninspectable descriptor shows unavailable. |
| I07 | B03 | Reviewed fixture handler → Workspace job receipt reader | Runs only the reviewed local fixture handler and exposes its validated output schema and bounded result. |
| I08 | B04 | Synthetic trace fixture → Dual paper workspace adapters | Each adapter consumes the same immutable input and returns a stage map. Stage omission and drift have separate states. |
| I09 | B04 | First-divergence result → Workspace dashboard | Aligns the same inputs by identity and navigates directly to differing or absent stages. Multiple differences preserve order. |
| I10 | B04 | Digest-pinned comparison receipt → Ledger handoff | Records both profile identities and the divergence index. A replay with a different profile or sample digest fails the pinned comparison. |

## Reference decisions

- Python 3.10 includes topological ordering and cycle reporting in the standard library. Build ordering does not need a dependency solver or an added service. [Python graphlib](https://docs.python.org/3.10/library/graphlib.html)
- JSON structural validation and duplicate-member rejection are explicit. The format favors stable UTF-8 data and keeps type differences visible. [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259) · [JSON Schema object reference](https://json-schema.org/understanding-json-schema/reference/object)
- A Git tree listing can signal truncation. On that signal the consumer must enumerate subtrees or record the inventory as incomplete. [GitHub Git trees](https://docs.github.com/en/rest/git/trees)

## Research

These four proposals use the existing Oracle, Blackbox, Horizon, RIOS and Ledger work. The deliverables are new research tools. Their inputs already exist on pinned GitHub revisions. The Atlas, Horizon, observatory and Oracle producer PRs were open at review time. Their branch revisions are prerequisites wherever a build uses code absent from main. A prior merge into an intermediate branch does not satisfy a main-release gate. [Observatory #583](https://github.com/reppiks490/Icarus/pull/583) · [Horizon #584](https://github.com/reppiks490/Icarus/pull/584) · [Atlas #592](https://github.com/reppiks490/Icarus/pull/592) · [Oracle producer #7](https://github.com/reppiks490/icarus-oracle-blackbox/pull/7)

I reran the pinned Oracle producer locally. All 25 tests passed. The CLI emitted 2,433 bytes, identical to the Atlas package, with SHA-256 `af388e65de28dbc02b7f68dde5d8e46b493f44bd20315345cb304ae4d05acc34`. The cached Blackbox and Horizon replays returned receipt IDs `703e6d52a6d31404803405d9f3d1e41f220a06f95e91102ef9c59512c68ddf0b` and `5f9f76559e3d4d082f7d7f26b4850992e701b009b1211f73c708e5dcf73b5777`. The packaged RIOS retrospective audit loaded with verdict `REJECTED`. The original Oracle-method handoff still records 2/10 gates and zero real windows scored. Its population is distinct from the eight dates in the frozen Phase XXII benchmark. [Producer](https://github.com/reppiks490/icarus-oracle-blackbox/blob/cb897e02072a94ff6a847f1d84d229b33d190585/code/phase22_dashboard.py) · [Consumer](https://github.com/reppiks490/Icarus/blob/d4df5cd032ec3e68599efc09d8a2d84fe9996390/icarus_engine/oracle_benchmark_receipt.py) · [Ledger handoff](https://github.com/reppiks490/icarus-context-ledger/blob/0feca1e0324caf32b34658b2f07be844932ab06f/dispatch/coordination.md)

## B05. Reproduce a research release from local source

**Outcome.** A reviewer selects pinned local checkouts and receives an offline report showing which consumer artifacts were regenerated byte-for-byte, which were only read from an archive, and which inputs are missing. Today the Oracle CLI, package digest, synthetic receipt identity and archived RIOS audit are checked through separate entry points. The new build supplies the repeatable cross-repository comparison and a single manifest.

**Construction.** First implement an explicit manifest of local repository, commit, source path, producer command and expected output or semantic identity. Limit commands to the named fixture producers. Next run each offline in a disposable directory, compare emitted bytes to the package or use the existing canonical identity function as declared per entry. Report digest, byte count, source commit, evidence grade and mismatch. Mark the historical RIOS item as archive-read unless its reconstruction and replay have actually succeeded. Present a local HTML or JSON report after the CLI is stable. [Oracle exporter](https://github.com/reppiks490/icarus-oracle-blackbox/blob/cb897e02072a94ff6a847f1d84d229b33d190585/code/phase22_dashboard.py) · [Horizon replay](https://github.com/reppiks490/Icarus/blob/b04636b3d0d5cba5dfa68876033744629107ba09/icarus_engine/blackbox_horizon.py)

**Acceptance.** From the pinned Oracle checkout run `python -m unittest discover -s code -p 'test_*.py'` and `python code/phase22_dashboard.py`. Compare captured standard output byte-for-byte to the pinned Atlas file and the digest above. Repeat from an empty output directory. Change one displayed numeric field in a **disposable** copy and require a mismatch. Remove the package and require missing evidence with the remaining entries still reported. Test the Blackbox count-type regression and mismatched Horizon parent separately. A reviewer must be able to repeat all results with networking disabled once inputs are present. [Receipt regression](https://github.com/reppiks490/Icarus/blob/78374a71c1d935f328a0cdd40853acd9174e5e52/tests_engine/test_blackbox.py) · [Packaged Oracle file](https://github.com/reppiks490/Icarus/blob/d4df5cd032ec3e68599efc09d8a2d84fe9996390/icarus_engine/oracle-phase22-summary.json)

**Laptop scope.** Python standard library, one producer at a time, existing eight-session dataset, no installations, added subscriptions or broker connections. Record measured elapsed time and workspace bytes on the target laptop. Proposed first milestone is a CLI with two verified producers. The final milestone includes the archive classification and portable report.

## B06. Compare frozen benchmark policies with all opportunities visible

**Outcome.** A reviewer can answer how two specified benchmark policies compared on the same dates, how missing inputs change that answer and which timing assumptions constrain interpretation. Existing Phase XXII summaries expose aggregate errors. This build adds a preregistered paired population, diagnostics and exportable uncertainty bounds.

**Construction.** Register the eight fixed dates, two sides, candidate and rival policy names, four-index-point error threshold and cutoff before decoding outcomes. Compute binary correctness for both policies from the producer's per-date details. Use exact rational errors from original inputs when deriving threshold crossings. Feed one row per date and side into Horizon's paired bounds, retaining every missing row. Include observed mean absolute error and a side-by-side denominator table. Separately accept synthetic forecast records with authenticated logical issue and outcome-availability clocks for prequential diagnostics. Oracle's frozen file explicitly marks forecast issuance unauthenticated and must remain in the retrospective lane. [Phase XXII evaluator](https://github.com/reppiks490/icarus-oracle-blackbox/blob/cb897e02072a94ff6a847f1d84d229b33d190585/code/phase22_benchmark.py) · [Horizon methods and tests](https://github.com/reppiks490/Icarus/blob/b04636b3d0d5cba5dfa68876033744629107ba09/tests_engine/test_blackbox_horizon.py)

**Acceptance.** Freeze ON versus PRIOR. Check sixteen opportunities on the complete fixture, agreement with the original summary's ON combined MAE of 107.46875, and zero successes within four points for both policies. The paired interval must be exactly [0,0] for that fixed criterion. Remove the predecessor session for one target in an isolated copy. Its two side rows must remain missing, and their possible contributions must widen the bounds. Change a future label and require every earlier synthetic interval to stay identical. Count a change to the registered criterion as a new analysis with a new identity. Report no performance inference beyond these fixtures. [Producer fixtures and expected outcomes](https://github.com/reppiks490/icarus-oracle-blackbox/blob/cb897e02072a94ff6a847f1d84d229b33d190585/code/test_phase22_dashboard.py)

**Laptop scope.** Begin with two policies and 16 rows, then run six policy pairs from four policies against one registered threshold. Do not run a threshold sweep and select a winner from this eight-date sample. Proposed first milestone is the complete denominator table. The final milestone includes the missing-session and delayed-label controls and an immutable report.

## B07. Audit RIOS lineage and interrupted work offline

**Outcome.** An independent reviewer can inspect the archived fixture's input lineage, reservations and recorded termination state, and determine whether reconstruction or a live-process property was actually tested on the current computer.

**Construction.** Implement a read-only verifier in the research codebase and put its checkpoint reference in the Ledger. Inventory local R3, R4 and R5 inputs first. Verify each archive digest before extraction in a fresh temporary directory. Apply R4 and R5 as the producer describes and verify the reconstructed file manifest. From a saved synthetic RIOS result, trace each selected APEX source to its root family and show overlaps, invalid chronology and missing dependencies. Expose the recorded reservation and terminal-state evidence separately from replayed controls. Enable supervised process recovery checks only on the qualified Linux fixture environment. A laptop without pidfd support can still verify archive hashes and read saved evidence. [R4 reconstruction and lineage](https://github.com/reppiks490/icarus-context-ledger/blob/d34c604cd9c3a3c77e82a8fb4c282cbc5d2befdf/fixtures/rios_r4/README.md) · [R5 reconstruction and limitations](https://github.com/reppiks490/icarus-context-ledger/blob/630ad6f365d4aa3a6787a81ced3367d91338af9d/fixtures/rios_r5/README.md) · [APEX lineage consumer](https://github.com/reppiks490/Icarus/blob/b04636b3d0d5cba5dfa68876033744629107ba09/icarus_engine/blackbox_science.py)

**Acceptance.** Require the documented R5 compressed patch SHA-256 `0e688616cbe8209523fab5059331c15a3d9b2e2c4202cd6df6cb66a0bdf0ef12` and decompressed SHA-256 `e0b8f733d00cff1f7581d73fb84f8cc4a409b18766bb4d054c635a2874484986`. Remove a part and require an incomplete result before any application. Test a copied source row under a second subsystem label and require a shared root family. In the qualified Linux sandbox run the reconstructed producer's `python verify_r5.py`, record actual exit, counts and warnings, and compare to the archive's reported 167 checks. On other operating systems preserve the explicit unsupported process-check status. Do not assume the prior full source archive or a suitable Linux runtime is available. [Reported R5 tests and recovery cases](https://github.com/reppiks490/icarus-context-ledger/blob/630ad6f365d4aa3a6787a81ced3367d91338af9d/fixtures/rios_r5/README.md)

**Laptop scope.** Read small local bundles, run one synthetic generation at a time and use a temporary copy of any SQLite fixture. A receipt from a query-only transaction does not establish that a WAL-backed filesystem stayed byte-identical. First milestone is portable archive verification. The Linux-only reconstruction and interruption tests are a separately reported milestone.

## B08. Export reproducible case handoffs from Atlas

**Outcome.** A reviewer navigating a case can export a compact Markdown handoff that another person can replay after the original session ends. The existing Atlas can filter cases, navigate families and display Oracle and RIOS receipts. The new feature preserves the exact selection, provenance and next falsification step between sessions.

**Construction.** Build a pure case-to-handoff serializer around the existing Atlas case IDs, qualified parent receipt ID, family signature and evidence grade. Include section and filter state, exact source commit and path, expected digests, reproduction command, outstanding evidence and proposed reviewer action. Resolve links from the pinned manifest. Distinguish “case absent from fixture” from “parent changed since handoff.” Offer a local file export with no automatic GitHub posting. Ledger's checkpoint fields can consume the reviewed handoff. The existing owner-only research surface remains the source for the UI. [Atlas case navigation](https://github.com/reppiks490/Icarus/blob/d4df5cd032ec3e68599efc09d8a2d84fe9996390/icarus_engine/blackbox-atlas.js) · [Ledger checkpoint fields](https://github.com/reppiks490/icarus-context-ledger/blob/0feca1e0324caf32b34658b2f07be844932ab06f/START.md)

**Acceptance.** Export the same case twice from the same pinned fixture and require identical bytes. Open a saved handoff against the same bundle and recover its case and family. Use an unknown case, a different parent and a missing RIOS audit as separate fixtures. Each must report the specific missing relation. A rejected RIOS result must round-trip as rejected. Enforce an allowlist of export fields and verify that credentials, session identifiers and raw market rows are absent. The existing browser/HTTP tests must still pass in the configured project environment, including unauthorized access checks. [Atlas route and UI tests](https://github.com/reppiks490/Icarus/blob/d4df5cd032ec3e68599efc09d8a2d84fe9996390/tests_engine/test_blackbox_atlas.py)

**Laptop scope.** Local browser plus static assets and the existing read-only endpoint. No new server or persistent worker. First milestone is the pure serializer and saved-case round trip. The final milestone includes integration into the existing browser UI, keyboard access and a human-reviewed Ledger checkpoint.

## Ten separately testable integrations

Each row identifies one new artifact or behavior. Existing data connections provide the inputs.

| ID | Build | Producer → consumer | New behavior and verification |
| --- | --- | --- | --- |
| I11 | B05 | Oracle dashboard CLI → release comparison report | Store emitted byte length, digest and equality against the consumer package. Fail the comparison when one byte changes. |
| I12 | B05 | Blackbox and Horizon release receipts → parent/child manifest | Record both content IDs, source commits and parent relation. Reject a valid but unrelated parent while preserving the other entries. |
| I13 | B06 | Phase XXII per-date policy details → Horizon paired bounds | Register all 16 case-side opportunities and report bounds from paired correctness. Remove one predecessor and retain missing rows in the denominator. |
| I14 | B06 | APEX source clocks → prequential calibration cohort | Admit only prospectively timed synthetic examples to calibration. Require retrospective-only status for the Oracle fixture and unchanged earlier radii after a future label edit. |
| I15 | B06 | Phase XXII frozen policy set → finite-world regret table | Define a separate stress experiment with an explicit action-by-scenario utility matrix from declared synthetic costs. Compare all worlds manually for a two-action sample. A missing utility must cause abstention. |
| I16 | B07 | R3/R4/R5 archive chain → reconstruction manifest | Verify every locally present source part, overlay order and reconstructed file hashes. Independently report unavailable inputs and stop before applying unverified bytes. |
| I17 | B07 | RIOS read-only snapshot → APEX root-family report | Resolve selected dependencies at their recorded cutoffs. Duplicating a source under a new label must preserve the family count. Missing ancestry invalidates that branch. |
| I18 | B07 | RIOS reservation and interruption records → checkpoint recovery table | Show reserved resources, observed terminal state and eligibility for replay separately. An interrupted unresolved generation must stay unresolved and retain its reservation. |
| I19 | B08 | Atlas selected case and Horizon signature → portable case locator | Store case ID, receipt ID and family signature together. Resolve exactly against pinned input and surface parent drift after a receipt replacement. |
| I20 | B08 | Reviewer case selection and replay evidence → Ledger checkpoint draft | Export grade, source refs, reproduction result, limitations and next owner action. Reopen the exported artifact using a fresh session and recover the same evidence without secret or raw-data fields. |

B05 can begin with existing pinned inputs. B06 and the portable part of B07 can run independently. B08 can start with the existing receipts and add B05 manifest references once their format stabilizes. Suggested implementation budgets are design targets until measured on the owner’s laptop. All four builds can operate with existing checkouts, CPU, disk and the Python standard library or existing project browser assets. Hardware performance, full-suite CI and native laptop acceptance remain to be measured per build.

## Observability

Four proposed systems and ten connections for central design review. All ten are design work. The cited repositories and existing hosted artifacts establish the starting point. Deployment, a device connection and new integration tests have not been performed for these proposals.

## Verified starting points

| Repository | Pinned implementation | Relevant observation |
|---|---|---|
| Icarus | [Mobile gateway](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_mobile_gateway/server.py) and [observer tests](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/tests_engine/test_mobile_browser_observer.py) | The observer role can read cached snapshot and events and revoke its session. The existing server denies other routes to that scope. |
| Engine | [Federation report](https://github.com/reppiks490/Icarus-engine/blob/d86771cda29f91b139482352fb8c9dbcaec1409d/automation_intelligence/cl_lab/federation_health.json) | At its recorded 20:32:51 UTC observation on December 8, the canonical gate and Engine tests passed. The verdict was RED because two scheduled-delivery floors were missed. |
| Owner Actions | [Inventory reader](https://github.com/reppiks490/icarus-owner-actions/blob/2a53a0791b5178a192547c7d5b381e76c6ce3856/coordination_fabric/tasks.py) and [owner status](https://github.com/reppiks490/icarus-owner-actions/blob/2a53a0791b5178a192547c7d5b381e76c6ce3856/coordination/owner_status.json) | The reader already renders bounded hub and federation evidence, flags source errors and collects closing references. Owner status is a separately timestamped authority record. |
| Divine Providence | [Task inventory workflow](https://github.com/reppiks490/divine-providence/blob/cf2b64820a6b8f9ff8c042731bc908aacea0d40f/.github/workflows/icarus-task-inventory.yml) | Existing artifact includes an inventory, original reports and source records. A verified [historical run](https://github.com/reppiks490/divine-providence/actions/runs/48112040645) read 12 repositories. |
| Context Ledger | [Continuity index](https://github.com/reppiks490/icarus-context-ledger/blob/0feca1e0324caf32b34658b2f07be844932ab06f/CHECKPOINT-INDEX.md) | The index distinguishes a visible reply from a verified result. It contains private-conversation references that the operator export should omit. |
| Oracle Blackbox | [Research repository](https://github.com/reppiks490/icarus-oracle-blackbox/tree/fd54ab064ee8358714ec5b610b0bbe610aa2cf29) | Research-only boundary applies. This lane does not infer performance or promotion from test counts. |

## Four proposed builds

| Build | Function and one useful release | Implementation, dependency and rollback |
|---|---|---|
| B09. Laptop evidence archive | An operator can import a Divine task-inventory ZIP or a local mirror and locate the original bytes and repository revision behind every imported observation. | Owner Actions adapter alongside the existing inventory reader. Python standard library zipfile, hashlib and sqlite3. Use a temporary staging directory with entry count, uncompressed size and path checks. Store payloads by digest and commit an import record after validation. Missing or expired GitHub archives yield an explicit gap. Remove the local derived directory to roll back. |
| B10. Six-repository operator report | This operational view complements the B01 catalog. An offline HTML file shows owner authority, recorded federation health, CI, open work and coverage as separately dated observations with source links. | Extend the existing Owner Actions HTML renderer behind an optional archive input. Preserve the existing CLI and its native repository scope. Provide a six-repository view and a short change list with a local previous snapshot. The existing report remains usable if the new input is absent. |
| B11. Phone observation summary | A paired operator sees the same dated evidence summary as the laptop. A stale laptop remains visibly stale on the phone. | Create a bounded, allowlisted projection from B10 in the existing Icarus cached snapshot. Add one optional rendering section to the existing observer. No new route, notification service, pairing mechanism or public network listener is needed. If the source file is absent, mark evidence unavailable and retain existing telemetry. Remove the projection and rendering section to roll back. |
| B12. Handoff and reproducibility pack | A successor can distinguish measured results from pending work and rebuild the six-repository report with the network disabled from a portable evidence pack. | A local export includes approved files, canonical manifest, source hashes and explicit omissions. Use Ledger work IDs and public issue references only. Reuse B09 stored bytes and B10 report. Add an offline import/compare command that reports missing or changed bytes. No writes to upstream research repositories are required for replay. |

## Ten producer-to-consumer integrations and acceptance tests

| ID | Build | Producer → consumer | V1 contract and failure behavior | Proof required before shipping |
|---|---|---|---|---|
| I21 | B09 | Divine Actions inventory artifact → B09 importer | Key by repo, run ID, attempt and artifact ID, verify the GitHub API digest of the ZIP before extraction. Store accepted input once. A local-only pack carries its separate source classification. | Import the same fixture twice, alter one archive byte, submit an expired artifact record and interrupt publication. Assert one committed record, visible failures and clean retry. |
| I22 | B09 | Engine source record and federation bytes → B09 observations | Bind the full commit, repo, report path, checked time and file digest to the verdict and reasons already parsed by the Owner reader. Retain a missing or invalid source as unavailable. | Replay GREEN, RED and UNKNOWN fixtures, mismatched digest, missing report and invalid observation time. Assert reported evidence and errors independently. |
| I23 | B09 | Divine Observatory run record and validation report → B09 observations | Retain run ID, attempt, head, conclusion, report digest and declared suite scope. Persist partial suite omissions and collector failures. | Fixture with a failed run and passing subset stays partial. Two attempts on one run have separate identities. No complete-build count is inferred from a subset. |
| I24 | B10 | Owner authority record → B10 report | Display the producer's exact observed flag, source commit and update time separately from technical checks. An absent or invalid owner record displays unknown. | Feed an all-green test inventory and owner arming false. Verify the report retains false. Remove the owner record and ensure the view displays unknown. |
| I25 | B10 | Owner six-repo issues, linked PRs and exact-head CI → B10 change view | Compare by repo, item number and head SHA. A missing repository yields unknown coverage for its rows. A vanished open item means left the open set until an explicit lifecycle event is read. | Two snapshots with PR head replacement, re-open, same number in different repos and failed repository fetch. No stale green badge or fabricated closure survives. |
| I26 | B10 | B09 observed federation and hub evidence → B10 evidence detail | Join through the import ID; expose each timestamp and source. Link digest to the retained bytes. Never derive live readiness from a passing hub suite. | Use the recorded RED sample with passing canonical and Engine jobs. Report both successful checks and the two delivery gaps. |
| I27 | B11 | Local B10 snapshot → Icarus cached observer snapshot | Select only version, observed time, coverage count, verdict, stale flag and public source references. Bound serialized size and use atomic file replacement. | Old format, partial write, stale timestamp and unknown future fields cause no gateway crash or data leakage. Fixed-size response, zero outbound requests during snapshot serving. |
| I28 | B11 | Icarus cached snapshot/events → paired phone view | Present last observation time and verdict using the existing read-only observer. Preserve the current event cursor, authorization and revocation behavior. | Browser fixture verifies reconnect, duplicate event, revoked session, narrow viewport and stale/offline labels. Physical device acceptance remains separate. |
| I29 | B12 | Context Ledger checkpoint IDs/status + B10 public references → handoff index | Export job ID, classification and explicit evidence reference when supplied. Exclude conversation URLs and unrelated free text. Label a visible reply without attached proof as unverified. | Test a ledger entry with a private conversation reference, an inaccessible entry and one public PR-linked submission. Export contains only approved fields and retains uncertainty. |
| I30 | B12 | Archive blobs and handoff manifest → offline reproduction check | Bundle local verified files with byte counts and digests, versions and input order. Recompute the normalized data from frozen inputs and a fixed observation clock. | Disconnect network, restore to a fresh directory and compare canonical JSON. Inspect a missing blob, changed report bytes and interrupted import. Corruption must yield a nonzero result with the exact affected item. |

## Cost, sequencing and evidence

Start I21/I22 with a local fixture and a previously retained bundle. Add I23 and the B10 comparisons before the phone. B12 export follows once the projected fields and evidence classifications are stable. Use existing disk, Python and browser. All proposed work must pass offline fixtures. Adding a paid runner, hosted database, hosted deployment, market-data subscription or a new schedule is unnecessary. Set a user-chosen local retention cap and preserve pinned handoff packs explicitly. New GitHub artifact creation is optional. If included storage cannot be confirmed, keep the new output local. A personal laptop and device have not been profiled or tested.

The GitHub artifact API supplies archive IDs, expiry state and digest information. Standard public-repository runners currently have free compute, while larger runners and excess eligible storage may incur charges. Local-only is the default cost boundary. Python's SQLite interface supports consistent database backup for optional portability without copying a live WAL database. [Artifact API](https://docs.github.com/en/rest/actions/artifacts) · [GitHub billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [SQLite backup API](https://www.sqlite.org/c3ref/backup_finish.html)

## Evidence

These are proposed engineering builds. The replay experiment below was executed. Capacity limits and acceptance criteria for the four designs are proposed targets. A local clone, Git, Python and its bundled SQLite are sufficient for the first milestone. No API key, hosted compute, GPU or new vendor data is required. Compare resource use on the owner's actual laptop before raising the limits.

## B13. Cross-repository evidence lineage

**Question answered.** If a source file or bar batch changes, which research claims need review, and which remain backed by identical inputs? Core's existing graph projects Brain events and settled proof statistics. Its default view takes at most 1,000 events. Reuse its node/edge projection and add a local, rebuildable index for explicit file and run dependencies across repositories.

**Build.** A CLI resolves each selected file at an exact Git commit, computes a SHA-256 content digest and records the Git blob ID separately. Put file entities, activities and typed relationships into SQLite. Preserve repository, path, license/evidence class and access status. Store the method, parameter digest and source revision on each run. A derivation edge requires a recorded input reference. Return “unresolved” when only a label or date is shared. Use recursive queries with a visited bound to show affected descendants.

**First milestone.** Index two commits, two licensed-data receipt manifests containing only permitted metadata, and one Blackbox benchmark result. Print a claim, its inputs, the earliest unresolved edge and the reconciliation count. Then connect the verified subset to Core's existing projection. Build batches of 500 and cap a traversal at 10,000 visited objects; an explicit truncated flag accompanies partial results.

**Acceptance.** Importing twice produces the same logical edge set. A file rename with identical contents retains both historical paths. Changing one fixture marks exactly the two dependent fixture claims for review. A cycle terminates and is reported. A wrong digest leaves the claim unresolved. Proposed scale target is 100,000 edges, 1 GiB peak process memory, zero network calls and a cold rebuild under ten minutes on the selected laptop.

[Core evidence graph](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_engine/evidence_graph.py) · [Bar receipt fields](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_engine/bar_receipts.py) · [W3C PROV data model](https://www.w3.org/TR/prov-dm/) · [SQLite recursive queries](https://sqlite.org/lang_with.html)

## B14. Event contract compatibility workbench

**Question answered.** When an event producer or consumer changes its contract, which historical events remain readable, which cannot be ingested, and which require owner review? Engine declares eleven mandatory producer fields. Its consumer separately specifies accepted sources, categories and exact historical blob exceptions. The earlier #307 review identified cases in which an unattributed record could still pass the proposed corpus test.

**Build.** Read both contracts from two pinned revisions. Classify every locally available event twice, once per contract pair. Track byte identity, structural validity, producer attribution and consumer eligibility as separate outputs. Preserve existing monitor semantics for missing inputs. Give each finding a stable code and path. Unknown fields remain available to future readers. Add an optional, separately versioned JSON Schema export only after it agrees with hand-checked Engine fixtures. Keep refs local for offline runs.

**First milestone.** Supply a read-only CLI with a small golden fixture set. Generate a before/after matrix with one row per input blob, including previously unknown producers. Pin the baseline so removing a finding requires a changed input, contract or explicitly reviewed exception.

**Acceptance.** A well-formed event from an unlisted producer can be structurally valid and ineligible for ingestion. A missing source produces an attribution finding. A non-object contract produces an unavailable result. Only the exact historical blob can receive its configured exception; changing one byte invalidates it. Input iteration order must not change the report. Cap inputs by size and stream files individually; include any blocked or omitted input in reconciliation totals.

[Producer contract](https://github.com/reppiks490/Icarus-engine/blob/d86771cda29f91b139482352fb8c9dbcaec1409d/automation_intelligence/mcp_interface/contract.json) · [Consumer contract](https://github.com/reppiks490/Icarus-engine/blob/d86771cda29f91b139482352fb8c9dbcaec1409d/automation_intelligence/mcp_interface/icarus_consumer_contract.json) · [Open integration findings](https://github.com/reppiks490/Icarus-engine/pull/307#issuecomment-7536331742) · [JSON Schema 2020-12](https://json-schema.org/draft/2020-12)

## B15. Deterministic research replay

**Question answered.** Can another person reconstruct a reported research result from the same inputs, and locate the first cause of any discrepancy? Start with Blackbox's frozen Phase 22 aggregate benchmark. It has an explicit target-date list, CSV loader, baseline predictions and date-level outputs.

**Build.** A local runner selects a reviewed recipe by name and reads the specified files by commit and path. Verify their hashes. Run in a fresh process and temporary directory, record Python version and an input manifest, then compare stable result fields against an expectation. Record missing dates, declared scope and coverage. Preserve the original result bytes alongside the normalized comparison digest. A changed data value should yield an input difference, while a calculation change should yield a source difference. Restrict the runner to locally reviewed entry points. Put runtime, host name and wall clock outside the deterministic payload.

**Executed feasibility check.** Python 3.12.16 executed the existing Phase 22 benchmark twice in independent temporary directories. Each invocation used the three Git blob-verified files for the pinned revision. Hash seeds 1 and 99 produced eight scored target dates, no missing target dates, and the same digest for compact sorted-key JSON: `a4566dc225d850879303be2c29bf5a6ddb90a57cbc53876479fbe1e0599bdf39`. This verifies rerun agreement for the frozen aggregate benchmark. Its recorded scope is `retrospective_aggregate_falsification`. Prospective accuracy, tick-level performance and trading results remain unmeasured.

**Acceptance.** Verify output after moving the working directory and changing the hash seed. Removing a prerequisite row produces an explicit missing date. A modified source or fixture fails the reference-hash check before scoring. The first CLI supports one recipe, one worker, a 60-second deadline and a configurable maximum output size. Add a second recipe only after repeatability and negative controls pass.

[Benchmark source](https://github.com/reppiks490/icarus-oracle-blackbox/blob/fd54ab064ee8358714ec5b610b0bbe610aa2cf29/code/phase22_benchmark.py) · [Frozen input](https://github.com/reppiks490/icarus-oracle-blackbox/blob/fd54ab064ee8358714ec5b610b0bbe610aa2cf29/docs/PHASE22_SESSIONS.csv) · [Timestamp reproducibility](https://reproducible-builds.org/docs/timestamps/)

## B16. Portable research evidence packages

**Question answered.** What can a successor verify offline after the original chat or machine disappears? Ledger's checkpoint index distinguishes visible work from verified evidence. Engine's data manifest separately describes access, ingestion, consumption and licensed-material handling. Use both distinctions in the handoff format.

**Build.** Create a directory with a root dataset record, result summary, methods, dependency manifest, rights classification and a SHA-256 inventory. Package only a small allowlisted set of redistributable derivatives, receipts and test summaries. Record reference-only assets with source, revision, required authorization and a concrete offline status. Generate readable Markdown and an RO-Crate metadata view of the same inventory. Add a Ledger checkpoint link only after the verifier checks the package. A conversation reference alone stays a lead.

**First milestone.** Export the Phase 22 aggregate replay plus a Core execution-evidence receipt. A second local process should open the package in an empty directory and distinguish integrity verified, replay verified and external input unavailable. Store the manifest in Git when permitted; a local package can persist separately if derived files are too large.

**Acceptance.** Verify every included payload digest offline. Corrupting one permitted file identifies its path and fails integrity. Missing rights metadata blocks inclusion and reports the omission. Reject absolute or parent-relative member paths during import. Enforce an unpacked-byte budget before extraction. Two packages made from identical permitted inputs yield identical inventory hashes despite wall-clock differences. A reference-only input leaves its dependent claim at the recorded verification level.

[Ledger checkpoint index](https://github.com/reppiks490/icarus-context-ledger/blob/0feca1e0324caf32b34658b2f07be844932ab06f/CHECKPOINT-INDEX.md) · [Engine manifest](https://github.com/reppiks490/Icarus-engine/blob/d86771cda29f91b139482352fb8c9dbcaec1409d/config/data_ingestion_manifest.json) · [Core execution evidence](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_engine/verify_evidence.py) · [Pinned RO-Crate 1.1 specification](https://www.researchobject.org/ro-crate/specification/1.1/)

## Ten distinct integrations

| ID | Build | Producer → consumer | Specific exchange | Acceptance gate |
|---|---|---|---|---|
| I31 | B13 | Engine provider catalog → Core bar receipt inspector | Join an Engine source ID to the explicit provider identity in Core's receipt and display credential, ingestion and consumption status separately from data quality. Require an explicit mapping when names differ. | A fixture with active ingestion and unknown bar entitlement preserves both states. |
| I32 | B13 | Core qualification store → lineage index | Import each gate receipt by candidate source revision and semantic digest, then resolve its recorded evidence to entities. | Two revisions of the same candidate yield separate claim histories. A revoked receipt retains its earlier observation. |
| I33 | B14 | Engine event contracts → historical compatibility report | Apply old/new producer-consumer pairs to the same immutable corpus and group differences by structural, attribution and ingest rule. | Changing accepted sources only updates eligibility for an otherwise valid newly accepted fixture. |
| I34 | B14 | Contract findings → Ledger review queue | Emit a deduplicated review packet keyed by contract revision, input digest and finding code. Preserve separately the first observation and later resolution. | A rerun creates zero duplicate review items; a corrected blob links to the preceding finding. |
| I35 | B15 | Blackbox frozen benchmark → offline replay | Register the exact Phase 22 entry point, module and CSV in a reviewed recipe. | Eight fixture dates reproduce the pinned normalized digest under two process hash seeds. |
| I36 | B15 | Core JUnit execution parser → replay verdict | Attach actual executed-file and skip counts to each replay's code-validation stage. Use the existing parser and keep replay output comparisons independently visible. | A successful process with an all-skipped fixture suite cannot receive a tested-code receipt. |
| I37 | B15 | Engine heartbeat history → deterministic monitoring replay | Persist a permitted, compact sample of commit metadata with observation cutoff and pin the policy. Feed the sample to the existing heartbeat collector using its read adapter. | A controlled missing publication changes the largest gap; an empty or unavailable page preserves its distinct reported state. |
| I38 | B16 | Engine rights manifest → package exporter | Decide inclusion per asset. Export permitted summaries while retaining the necessary reference for restricted raw inputs. | A fixture combining allowed metadata and a restricted payload excludes the payload and reports the resulting offline limitation. |
| I39 | B16 | Research package → Ledger checkpoint index | Associate the package inventory hash and verified replay status with an existing handoff identifier. Preserve continuity-only rows. | A digest mismatch prevents the verified marker; a missing package leaves the checkpoint in its previous evidence state. |
| I40 | B13 | Replay differences → Core evidence graph | Represent two immutable result runs and their input digests as linked observations, so operators can inspect the earliest input or code divergence. | Reordering object keys preserves the normalized result; altering one session input creates a new derivation linked to its original. |

Build order: start with the measured Blackbox fixture, then export its first local package. Use that known-good package to validate the lineage importer and contract workbench. Only verified evidence links propagate to the Ledger. Record both elapsed time and peak memory on the owner's laptop before expanding the corpus.

## Runtime

These four proposals use the ICARUS source revision `6bb9df78cd6dd5d153adbc89475dba5f61af7ffc`. The laptop model and operating system remain unverified. All four can start on one existing CPU, Python, Git and disposable fixtures. Initial budgets below are design targets awaiting measurement on the owner’s hardware.

## B17. Offline build and release kit

**Outcome.** Rebuild a named paper-research release from an immutable commit, take it to a disconnected laptop, and identify the exact bytes used for an experiment.

**Build.** Read the package name, Python floor, console scripts and optional extras from `pyproject.toml`. Make a small profile for the core package and its transitive dependencies, plus an optional verification profile. Keep bridge extras, ML runtimes and the Vercel requirements out of the default wheel cache. Capture the exact interpreter, build backend, pip and wheel digests per OS, architecture and Python version. Use free upstream package downloads once during preparation. When using a clean environment offline, install with a hash-locked file and local wheels using `--no-index --find-links <wheelhouse> --require-hashes --only-binary=:all:`. Ship the ICARUS project wheel in that same locked manifest. A missing build dependency or wheel produces a list of missing inputs. Never include a local virtual environment in the package.

**First deliverable.** One supported laptop target, core command help, a lock file, a manifest of licenses and SHA-256 digests, and an offline installation transcript. Start with one build worker and a 1 GiB staging cap. Refuse an over-budget profile and print its measured size.

**Acceptance.** Build twice on that target in different absolute directories and wall-clock times. Normalize file order, timestamps, executable modes and stored paths, then compare archive and member digests. Install with networking disabled and run `icarus-verify --help`. Corrupt one wheel and require failure before first launch. Retain the prior accepted bundle for rollback. The digest proves reproducibility against the pinned input set. Authenticity additionally requires a trusted external digest or signature.

**Grounding.** [ICARUS packaging](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/pyproject.toml) · [Deployment-specific requirements](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/requirements.txt) · [pip hash checking](https://pip.pypa.io/en/stable/topics/secure-installs/) · [pip local installation](https://pip.pypa.io/en/stable/cli/pip_install/) · [SOURCE_DATE_EPOCH specification](https://reproducible-builds.org/specs/source-date-epoch/).

## B18. Laptop workload scheduler

**Outcome.** Run independent paper experiments and verification chunks on a laptop while preserving interactive use, making pauses visible, and keeping incomplete work out of research results.

**Build.** Introduce an admission queue around bounded UMBRA waves and verification chunks. Tag each work item with source, seed, input digest, estimated scratch use and stable identifier. Default to one worker. Gather free disk space using the standard library and accept optional Linux cgroup memory and pressure telemetry from the process’s actual cgroup. Missing or unreadable telemetry selects the serial profile. Record estimated versus observed duration and peak resources where measurable. Budget admission is portable. Kernel-enforced resource limits require an OS-specific adapter and must be labelled accordingly.

**First deliverable.** A local JSON queue, a single process supervisor and a read-only queue report. Allow a second worker only after an operator-selected ceiling and measured headroom permit it. Under pressure, defer the next chunk or wave at a supported boundary. Finish or explicitly cancel already-running work. Save state locally and resume by work identifier.

**Acceptance.** Simulated low disk defers allocation without creating a partial result. Unreadable cgroups select one worker without crashing. Three resource-pressure samples followed by recovery cause one pause and one resume under the configured hysteresis. A timed-out subprocess receives a timeout receipt. Replaying a checkpoint with the same job and seed produces a single accepted result. Preserve the experiment’s existing execution authorization throughout.

**Grounding.** [UMBRA bounded campaign](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_engine/umbra_lab/campaign.py) · [Chunk timeouts and receipts](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_engine/verify.py) · [Linux pressure measurements](https://docs.kernel.org/accounting/psi.html) · [cgroup v2 memory events](https://docs.kernel.org/admin-guide/cgroup-v2.html).

## B19. Local verification workbench

**Outcome.** A maintainer can see which tests actually ran for a changed subsystem, how expensive they were, and which run supplies the final evidence.

**Build.** Feed the existing test router a versioned changed-path map and compute an advisory subset. Always run the affected tests against the checked-out revision. Keep the existing complete chunk assembly as the release acceptance path. Parse JUnit with the existing evidence reader, preserve timeout and skipped states, and join runs by source commit, OS, Python version and profile. Read-only summaries may group failure signatures or compare latency percentiles once there are enough completed runs. Keep the source and full output digest with each summary.

**First deliverable.** A CLI that prints routed files, observed test files, missing coverage, execution time, and the path to the assembled receipt. Store one compact receipt per run and cap retained text logs separately. Start with one chunk at a time and the runner’s own deadlines.

**Acceptance.** Feed it a routed file absent from JUnit, a failed assertion, a pre-launch timeout and a receipt from another commit. Each case retains its distinct nonpassing or incomparable status. A changed shared helper widens the advisory selection according to the dependency map. Run the full assembly with one part intentionally absent and require failure. Removing the advisory selector restores the ordinary full verification path.

**Grounding.** [ICARUS verification router and assembler](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_engine/verify.py) · [JUnit execution-evidence parser](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_engine/verify_evidence.py).

## B20. Paper-runtime recovery rehearsal

**Outcome.** Prove that a saved paper journal and a matching runtime can be restored before the owner needs them. First demonstrate the entire procedure on synthetic data and disposable paths.

**Build.** Use the SQLite online backup API for the bridge journal with a bounded page batch and timeout. Create a fresh temporary destination, verify its integrity and application-level invariants, fsync where available, then atomically publish the finished snapshot within the same filesystem. Record the schema fingerprint, source revision, artifact digest and snapshot timestamp in a local manifest. Copy only explicitly approved paper-state files. Published receipts should contain aggregate results and exclude private journals and account settings. When combining multiple stores, quiesce their paper writers or record separate snapshot positions. SQLite guarantees a consistent snapshot of an individual database.

**First deliverable.** An offline restore command that writes to a new empty directory, reads a synthetic journal, and prepares a redacted comparison report. Preserve the original database. Check space for the staged and retained snapshots before starting. Practice roll-forward with a known later snapshot and rollback by selecting the previous manifest. Keep automatic rollback away from the working PC.

**Acceptance.** A writer commits new rows after snapshot completion. The restore retains the snapshot’s original counts and record identities while the source advances. Test missing manifest members, a truncated snapshot, interrupted staging and an incompatible schema. Each failed rehearsal leaves the last accepted snapshot usable. Start the disposable recovery profile with broker adapters disabled and verify that it opens no outbound connection.

**Grounding.** [ICARUS SQLite journal and schema](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/icarus_bridge/journal.py) · [Operator recovery procedure](https://github.com/reppiks490/Icarus/blob/6bb9df78cd6dd5d153adbc89475dba5f61af7ffc/docs/recovery/PRIME_AS_IS_RESTART.md) · [SQLite online backup](https://www.sqlite.org/backup.html).

## Ten integration contracts

| Integration | Blueprint | Producer to consumer | Interface and acceptance |
| --- | --- | --- | --- |
| I41 | B17 | Package metadata to offline wheel cache | Derive core plus transitive requirements from the project, resolve for one platform, and record every wheel digest. A clean disconnected environment installs the core profile, and removing one wheel identifies the missing distribution. |
| I42 | B17 | Git revision to deterministic archive | Use the commit timestamp as SOURCE_DATE_EPOCH and normalize the release archive. Two independent builds of the same source and toolchain must yield identical byte hashes. |
| I43 | B18 | OS pressure signals to UMBRA admission | Translate readable cgroup pressure counters into queue admission events. A pressure fixture defers the next wave, and an unavailable signal selects a serial run with an explicit reason. |
| I44 | B18 | Free storage to scratch reservation | Reserve estimated bytes for each concurrent job under the queue lock before allocating its staging directory. Two requests that individually fit but jointly exceed available space admit only one. |
| I45 | B18 | Campaign checkpoint to retry queue | Key resumable work by source, scenario, seed, input digest and wave index. Kill the worker after output publication but before acknowledgement, then retry and verify that one result survives. |
| I46 | B19 | Git diff to test router | Convert changed source and dependency edges into an advisory list of existing chunks. A shared module change selects all known dependents, and an unknown path requests full verification. |
| I47 | B19 | JUnit evidence to local run comparison | Join existing routed/executed-file evidence with platform and revision metadata. A fixture with an omitted file cannot appear fully covered. Mismatched platforms display separate cohorts. |
| I48 | B20 | Verified release artifact to recovery manifest | Tie the runtime artifact digest and schema reader version to the snapshot manifest. Substitute another release and require an explicit compatibility result or a blocked restore. |
| I49 | B20 | SQLite journal to staged recovery image | Save a transactional snapshot through the online backup API. Concurrent post-snapshot writes stay in the origin, and a truncated destination fails integrity verification. |
| I50 | B20 | Restore rehearsal to operator evidence | Compare fixed synthetic record identities, row counts and selected state against an expected fixture, record the exact snapshot and comparison digest, and expose only the redacted rehearsal verdict. A changed fixture result fails the rehearsal. |

**Small feasibility checks performed.** Two fixture archives built from the same two members supplied in reversed order produced SHA-256 `73571c8c1db0edd1c09a2fe2bb04f6b6452b4d83dfa8149620477d7f739d259a` with fixed ZIP metadata. A synthetic SQLite WAL journal produced a consistent snapshot with 100 rows and aggregate 4,950 after the source advanced to 101 rows. These checks exercised standard-library primitives in the workspace. Packaging the ICARUS distribution and timing recovery on the owner’s PC remain acceptance work.
