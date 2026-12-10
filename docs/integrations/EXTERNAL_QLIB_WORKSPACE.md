# Native Qlib execution evidence in the Icarus workspace

The existing ASCENDANCY panel can display a recorded native Qlib execution after
Icarus verifies its separately pinned receipt and every declared output file.
The authenticated `GET /api/ascendancy/capabilities` response includes the bounded
projection at `external_research.qlib`; the shipped `ascendancy-ui.js` displays it
in **Qlib native research**. This uses the existing native workspace and route.

The first supported receipt is deliberately narrow: the
`icarus-qlib-synthetic-bars-v1` fixture contains 24 synthetic five-minute bars for
`NQH2026`, with 16 training and 8 later test rows. The producer uses pinned Qlib
`da920b7f954f48ab1bb64117c976710de198373e` (0.9.7), runs its binary converter,
initializes Qlib, reads the native calendar/instrument/features/expressions, and
fits and predicts with a native model. The synthetic numerical relationship is
an interoperability check. It provides no evidence of forecasting skill or
market performance.

## What the panel establishes

| Display | Meaning |
| --- | --- |
| Receipt integrity verified | The configured independent receipt SHA-256 matches; source revisions, strict receipt claims, inventory, sizes and all artifact hashes pass the reader's checks. |
| NATIVE QLIB — EXECUTED | The accepted receipt records the required converter, native readback, model fit and prediction checks. Reading the panel does not execute Qlib again. |
| STRUCTURAL CHECK — PARITY CHECKED | The receipt separately records the native binary structural comparison. Structural success by itself is insufficient for this panel's verified execution state. |
| DATASET — SYNTHETIC | The fixed synthetic fixture was used; no licensed or live market dataset is implied. |
| MODEL APPROVAL — NOT APPROVED | A model was fitted for the interoperability test. Model approval, forecasting validation, market validation and execution authorization remain false. |
| Recent / stale receipt | The run record is at most / more than 24 hours old. This measures the age of the recorded execution, not market-data freshness or current availability on this device. |

The page provides the full Icarus producer revision and Qlib revision as links to
their fixed repositories, the recorded UTC time, row split, receipt digest and
number of artifact bytes checked. A receipt never increases the capability
provider counts or marks a subscription/provider as available. No trading state
is written, no provider request is started, and no execution authority is added.

The four Qlib status tiles use a panel-scoped responsive grid with a 220-pixel
minimum tile width, limited to the available width on smaller screens. This
keeps the status text readable in one column at the 390-pixel viewport while
allowing four columns at the 1280-pixel viewport. Other native panels retain
their existing grid styles. Browser screenshots still need visual review for
overlays and occlusion; an element's bounding box fitting the viewport alone
does not establish that its text is visible.

## Configure an existing native engine

Set all four environment variables in the environment of the engine that should
read an already produced artifact:

| Variable | Required value |
| --- | --- |
| `ICARUS_QLIB_NATIVE_EVIDENCE_ROOT` | Absolute path to the one downloaded or locally produced artifact directory containing `native_receipt.json`. |
| `ICARUS_QLIB_NATIVE_RECEIPT_SHA256` | Lowercase 64-character digest obtained independently from the producer job's receipt-hash output or another reviewed execution record. |
| `ICARUS_QLIB_NATIVE_PRODUCER_REVISION` | Exact lowercase 40-character Icarus source revision used by that execution. |
| `ICARUS_QLIB_NATIVE_UPSTREAM_REVISION` | Exact lowercase 40-character Qlib revision used by that execution; the current producer pins `da920b7f954f48ab1bb64117c976710de198373e`. |

Keep the digest and expected revisions outside the artifact's trust boundary.
Computing a new digest from an arbitrary downloaded receipt and accepting it as
the expected digest would only authenticate that newly selected file. A sibling
manifest or a claim inside the receipt does not establish independent identity.
CI carries the producer's digest separately to the acceptance job and downloads
the artifact into a new directory. See
[EXTERNAL_QLIB_NATIVE_CI.md](EXTERNAL_QLIB_NATIVE_CI.md) for that workflow and its
independent structural and numerical checks.

These variables enable a read-only projection. They do not schedule execution,
enable auto deployment, restart an owner's engine, install Qlib in the UI
process, authorize training on market data, or approve a candidate. Deployment
and configuration of a persistent runtime remain separate operations.

With the variables absent, the panel reports **No native Qlib receipt
configured**. Partial configuration reports `CONFIGURATION_ERROR`. A missing,
changed, malformed or unsupported artifact reports `REJECTED` with a bounded
error code. The capability endpoint continues to return the other capabilities
when this evidence is unavailable. Its existing admin-token authentication
applies; an anonymous request returns HTTP 401.

## Consumer contract

`icarus_engine.external_qlib_evidence.read_qlib_execution_evidence` accepts an
explicit artifact root and independent expectations:

```python
projection = read_qlib_execution_evidence(
    artifact_root,
    expected_receipt_sha256=trusted_receipt_sha256,
    expected_producer_revision=trusted_producer_revision,
    expected_qlib_revision=trusted_qlib_revision,
)
```

It raises `NativeEvidenceRejected` with a stable `code` on rejection.
`configured_qlib_evidence()` wraps expected evidence failures as a safe status
object for the existing capability route. It makes no filesystem calls when
configuration is absent or incomplete. Runtime paths, stack traces, raw model
outputs and file contents are never returned by the projection.

A successful projection uses schema `icarus-qlib-execution-evidence-v1`,
`status: PASS`, `evidence_state: VERIFIED_RECEIPT`, `dataset_kind: synthetic`,
`native_runtime_executed: true` and `structural_binary_parity: true`. It preserves
`model_trained: true` separately from the denied authority flags. Old evidence
keeps its historical result with `freshness: STALE`; a future timestamp is
rejected. The programmatic reader allows an explicit timezone-aware observation
clock and a bounded freshness interval; the native route uses the actual UTC
clock and the 24-hour default.

The reader accepts only the exact versioned receipt fields, source-file list,
fixture identity, row split, native check names and authority boundary. It
rejects coerced booleans, duplicate JSON keys, nonfinite numbers, altered source
identity, incomplete checks and unexpected authority fields. Native execution
claims must include conversion, all four readback checks, model fit/predict and
chronological split verification. See `external_qlib_evidence.py` for the
complete schema constants.

All output files are bound by the receipt's artifact list. The reader requires
the producer's expected staged, prepared, native, model, prediction,
environment and structural evidence files, verifies every listed size and
SHA-256, and rejects undeclared files/directories. It refuses symlinks, reparse
points, special files, traversal paths and file changes observed during reads.
There is no recursive search for evidence elsewhere on the machine. Each
inspection is limited to this configured root, at most 128 artifact files,
256 filesystem entries, 128 KiB for the receipt, 16 MiB per artifact and
64 MiB of total artifact bytes.

Hashes establish that the selected recorded bytes are intact. They do not
independently prove every computation claimed in those bytes. The native
producer binds its actual clean source trees and import path before execution;
the CI acceptance tool independently rechecks prepared/native consistency and
the synthetic prediction relationship. The UI reports that scoped, pinned
recorded execution. A receipt is never a substitute for market-data rights,
evaluation on real observations, transaction-cost analysis, scientific review
or model approval.

## Verification

The receipt tests use clearly isolated unit-test artifacts to exercise the
consumer's rejection and projection behavior. They do not publish or claim a
native Qlib run. They also exercise the real capability HTTP route, including
anonymous rejection and continued availability after a bad receipt.

```sh
python -m pytest tests_engine/test_external_qlib_evidence.py tests_engine/test_ascendancy_capabilities.py tests_engine/test_native_validation_ui.py -q
node --test tests_engine/test_external_qlib_ui.cjs
```

The Node suite executes the shipped UI controller and checks scoped labels,
source links, stale/error handling, authority boundaries, escaped content and
out-of-order refresh behavior. The end-to-end native CI path executes upstream
Qlib and feeds that actual artifact through independent acceptance and the same
consumer. The ephemeral workspace rehearsal can additionally exercise the
native API and browser against a produced artifact without changing the owner's
runtime.
