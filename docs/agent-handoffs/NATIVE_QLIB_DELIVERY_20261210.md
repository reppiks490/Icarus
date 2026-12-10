# Native Qlib execution, independent acceptance, and ASCENDANCY delivery

Coordination session: `chatgpt-20261210-native-qlib-521b45`.
Implementation branch: `chatgpt/native-qlib-workspace-521b45`.

This delivery closes the gap between preparing Qlib-shaped files and actually
executing Qlib, then consuming the resulting evidence inside the existing Icarus
workspace. It adds three connected implementation paths and an isolated product
rehearsal. It does not qualify a market model or authorize a running owner device.

## Delivered behavior

| Path | Implementation and result |
| --- | --- |
| Native producer | `icarus_engine.external_qlib_native` executes the official converter, native data APIs, and a native linear model from clean, pinned source. Only successful execution publishes an artifact directory. |
| Independent acceptance | `tools.verify_external_qlib_native_acceptance` checks the separately supplied digest and source identity, every payload file, binary parity, all synthetic observations and predictions, and seven adversarial copies without importing Qlib. |
| Native workspace | The existing authenticated ASCENDANCY capabilities endpoint returns `external_research.qlib`; the existing controller renders the scoped native research evidence in `#nativeQlibEvidence`. |
| Product rehearsal | `tools.rehearse_external_qlib_workspace` exercises an actual ephemeral native HTTP server and optionally the shipped dashboard at 1280- and 390-pixel widths. The server uses temporary state, an in-memory journal, offline file feeds, and no background workers. |
| Hosted CI | `.github/workflows/external-qlib-native.yml` connects exact source checkout, real upstream execution, immutable artifact transfer, a separate consumer, and product acceptance. Normal repository checks remain required. |

The Qlib source is pinned to the v0.9.7 upstream commit recorded in the
[native execution contract](../integrations/EXTERNAL_QLIB_NATIVE.md). The fixture consists of
24 generated five-minute observations, split into 16 training rows and eight
chronologically later test rows. The label is a deliberately known same-bar
algebraic relationship. Exact prediction of it establishes API interoperability,
not forecasting skill, historical performance, or profitability.

## Evidence chain

1. The producer verifies both actual Git checkouts, committed producer bytes,
   installed Qlib version, and the loaded Qlib module location. It records the
   experiment plan before conversion or fitting and verifies it afterward.
2. The producer writes `native_receipt.json` and a complete SHA-256 inventory.
   CI independently passes the receipt digest and exact producer revision as job
   outputs. The downloaded artifact is selected by its immutable artifact ID.
3. The second job validates the receipt and the entire inventory, recomputes the
   numerical expectations independently, and exercises the native capability
   projection. Corrupted copies must fail without changing the accepted original.
4. The real workspace rehearsal checks anonymous HTTP 401, authenticated HTTP
   200, scoped synthetic evidence, wrong-digest rejection without losing unrelated
   capabilities, recovery, and temporary-server shutdown. HTTP clients bypass
   inherited proxies and browser requests are restricted to the temporary origin.
5. The independent and HTTP receipts record actual consumer Git identity and
   source hashes. Hosted acceptance requires clean consumer source equal to the
   selected producer commit. The HTTP rehearsal checks that identity before and
   after exercising the server and UI.

Rendered acceptance also checks that nine meaningful sections can each be
scrolled fully into unobscured view at the actual 900-pixel viewport height.
Hit-testing catches sticky-header overlap that a visible bounding box alone
misses. The phone-width status tiles use one column; desktop uses four. The
complete panel image is then archived at the same width in a separately recorded
taller viewport, with its own unobscured-content checks. That archival image is
not substituted for the actual-height scroll proof or a physical-device test.

A run is complete only when its actual hosted jobs succeed and their retained
receipts identify the delivered source revision. The presence of this workflow
or this handoff document alone is not execution evidence. The PR and central
coordination completion record carry the observed run IDs and final outcomes.

## Verification performed during implementation

Historical local pre-publication producer commit: `f0723893928b741ab443b098600f6927109f21c8`.
The first real execution used that producer and the pinned upstream revision.
It completed at `2026-12-10T01:43:19.913856Z`, produced 21 hashed payload files,
and passed all nine required native/structural checks. Its receipt SHA-256 was
`c5d6a9c47c8b36875177b70926823563e1d6258497428a167c8005ee4186bf25`.
An independent consumer accepted those actual bytes and rejected all seven
adversarial copies. This is explicitly an initial producer-only revision;
subsequent integrated runs must bind the complete delivered source independently.

The broader local external-research, ASCENDANCY, server, dashboard-JavaScript,
and native-validation regression selection passed **452 tests**, with **19
optional skips** and **94 passing subtests**. The new shipped-controller Node
suite passed all six cases. Source integrity reported zero errors and conformance
to existing warning ceilings; no ceiling was raised. The new native execution
check fails when its dependencies or any native stage fail, rather than turning
a missing dependency into a successful skip.

Review found and corrected library-level diagnostic output, inherited live-feed
selection in the rehearsal, proxy use for loopback requests, incomplete consumer
source binding, and an unbounded dashboard promise. Those corrections are part
of the integration, with boundary regressions where appropriate.

Local browser provisioning was unavailable in the implementation workspace: the
system launcher pointed to a missing executable, and the official download was
denied by the environment. Therefore local HTTP/controller results alone are
not reported as rendered-browser acceptance. The hosted browser stage records
its own outcome and screenshots when it succeeds.

## Operating the delivered integration

Follow the detailed commands and configuration in:

- [Native execution](../integrations/EXTERNAL_QLIB_NATIVE.md)
- [Independent and hosted acceptance](../integrations/EXTERNAL_QLIB_NATIVE_CI.md)
- [Native workspace evidence](../integrations/EXTERNAL_QLIB_WORKSPACE.md)

The workspace requires an explicit artifact root and three independently supplied
bindings: receipt SHA-256, producer revision, and upstream revision. A partial,
malformed, stale, or changed record cannot silently become current execution
evidence. Receipt age measures recorded-run age, not market-data freshness or
whether a particular owner device has adopted the code.

## Scope that remains separate

This delivery does not supply licensed market data, predictive model validation,
transaction-cost or slippage evaluation, financial model approval, or an order
route. The model is recorded as trained for interoperability and remains
unapproved. Forecasting, market validation, production decisions, and execution
authorization remain false. No owner runtime is restarted or redeployed.

The pinned upstream code and recorded dependency versions are reproducible
inputs, but the environment is not a fully hashed dependency lock. Receipts
explicitly record that limitation. Real market evaluation and persistent device
adoption require their own source-qualified evidence and the existing approval
gates; neither follows automatically from a passing software integration.
