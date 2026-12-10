# Native Qlib execution and independent acceptance

This lane proves a bounded integration claim: the exact committed ICARUS adapter
executes pinned Microsoft Qlib code, produces an immutable synthetic research
artifact, and a separate ICARUS consumer verifies and projects that artifact.
Workflow configuration alone is not proof of a successful run. A completion claim
must cite the final tested ICARUS commit, workflow run and attempt, native artifact
ID, native receipt digest, and independent acceptance receipt.

## Real upstream execution

The native job installs the editable source of
[Microsoft Qlib v0.9.7](https://github.com/microsoft/qlib/tree/da920b7f954f48ab1bb64117c976710de198373e).
The upstream commit is `da920b7f954f48ab1bb64117c976710de198373e`.
The runner verifies the actual Git commit and clean tracked source, the installed
distribution version, the imported module's source location, and the committed
bytes of the official conversion script. ICARUS's reused producer modules are
also compared with their exact committed Git blobs.

The bounded experiment executes the official `scripts/dump_bin.py dump_all`,
native calendar/instrument/feature queries, the native `Ref($close,1)` expression,
and `qlib.contrib.model.linear.LinearModel.fit` and `predict` through `DatasetH`.
There is no successful fallback when Qlib is missing or any native stage fails.
Native failure returns a nonzero exit status and does not publish a passing
artifact directory.

The input is a deterministic 24-row synthetic fixture for the contract-shaped
identifier `NQH2026`, at five-minute intervals beginning January 5, 2026, 14:30 UTC.
Those values are generated, not historical exchange observations. The first
16 rows are used for the fixed OLS fit and the final eight rows for API prediction
checks. The feature is same-bar `close - open`; the label is same-bar `high - low`.
The fixture is constructed so that the label equals the feature plus two.
The exact chronological split and fixed model parameters are recorded before
native execution.

**This algebraic identity qualifies software interoperability. It does not test
forecasting, profitability, strategy selection, or realistic fills.** The receipt
records actual `model_trained=true` while retaining `model_approved=false`,
`forecasting_validated=false`, `market_validated=false`,
`execution_authorized=false`, and `authority_granted=NONE`.

## Two separate hosted jobs

| Stage | Required evidence |
| --- | --- |
| Exact source checkout | Both jobs check out the PR head SHA, or the triggering commit for push/dispatch. They do not follow a moving branch. Checkout credentials are not persisted. |
| Offline regression tests | ICARUS core dependencies and pytest are installed, then pytest executes every external Qlib Python test, including function-based consumer tests. Node executes the shipped ASCENDANCY Qlib controller tests. These checks run before Qlib installation. |
| Native producer | Actual pinned upstream conversion, queries, fit, and prediction complete. The runner checks both source checkouts before and after execution. |
| Receipt binding | SHA-256 of `native_receipt.json` is passed as a producer job output. It is not rediscovered from an adjacent self-attestation. |
| Artifact transfer | The second job downloads the exact artifact ID returned by the upload action, rather than selecting a similarly named historical artifact. |
| Independent consumer | The strict receipt consumer checks the external digest, both source identities, required execution checks, safe complete file inventory, artifact hashes and denied authorities. |
| Independent data checks | Existing staging verification and native binary parity are rerun; the numerical oracle independently checks all raw/readback observations, lagged values, chronological split, coefficients and predictions. |
| Native product projection | The consumer exercises the existing ASCENDANCY capabilities snapshot and requires the accepted Qlib receipt, exact source identities, and denied execution authority in the product payload. |
| Real HTTP workspace | An isolated native ICARUS server requires anonymous denial and authenticated success; wrong receipt binding must reject Qlib evidence while unrelated capabilities remain healthy, then recover after the correct binding is restored. The temporary server is closed afterward. |
| Rendered native workspace | Playwright 1.62.0 and its matching Chromium render the shipped dashboard at 1280x900 and 390x900. All nine required content sections must scroll into full, unobscured view below the sticky header. The status tiles require four desktop columns and one phone column. Separate full-panel archives retain the same widths and record their taller viewport heights, screenshot hashes, and unobscured capture checks. |
| Adversarial copies | Isolated copies test wrong source/digest, missing execution checks, an integer in a boolean claim, future receipt time, extra files, and corrupted native readback. The accepted original is unchanged. |
| Final receipt | The bounded verdict is stored with workflow run/attempt, source commit, source artifact ID, GitHub-reported artifact digest, and verified native receipt digest. |

The archive digest is recorded as the value returned by GitHub's upload action.
The independent verifier directly verifies the native receipt bytes and every
listed payload file. It does not claim to recompute GitHub's compressed ZIP digest
from the extracted directory.

The independent acceptance receipt also records the consumer's actual Git
revision, tracked-tree cleanliness, and SHA-256 of its five relevant source
files. Each file is compared with the recorded Git commit before and after
acceptance. Local work can establish functional artifact verification while
explicitly reporting uncommitted consumer source; the hosted lane requires a
clean consumer with all those files bound to the same exact tested commit.
The real HTTP rehearsal separately requires the same clean commit and verifies
its native runtime, endpoint, dashboard, projection, and rehearsal source bytes
before and after execution. Both source-binding results are checked again when
the final hosted receipt is assembled.

Browser visibility has two distinct records. At each actual 900-pixel viewport
height, the rehearsal scrolls the title, receipt status, four status values,
both source identities, and the forecasting/trading limitation into view. Every
target must fit horizontally and vertically below the sticky header, and nine
interior hit-test points must resolve to that target or its descendants. The
final assembler requires exactly those nine targets, strict Boolean success
flags, valid target/header geometry, and the expected responsive column count.
An empty target list or a truthy numeric substitute cannot pass.

The archive then expands only the viewport height at the same width so the
complete panel can be captured without the sticky header obscuring it. All nine
targets are checked again before and after capture. The report marks this as
`capture_kind=full_panel_at_same_width` and records `capture_viewport_height`
separately from the actual `viewport_height=900` scroll proof. The explicit
`capture_viewport_width` must equal the validated width. The assembler rehashes
each screenshot. A taller archive is not evidence that the whole
phone card fits in a 900-pixel viewport without scrolling.

The workflow has read-only repository permission and uses no market-data or
broker credentials. It has no scheduler, provider collection, deployment, or
live-order step. Source code changes continue through the ordinary `verify`
and platform workflows as well; success in this new lane does not replace those
required checks or authorize merging a failing branch.

## Independent command

Run the consumer from the exact ICARUS checkout associated with an already
produced artifact. The producer revision and receipt digest must come from a
trusted execution record, such as the producing job's outputs:

```bash
python -m tools.verify_external_qlib_native_acceptance \
  --root /isolated/downloaded-native-artifact \
  --receipt-sha256 VERIFIED_PRODUCER_JOB_RECEIPT_SHA256 \
  --producer-revision VERIFIED_FULL_ICARUS_COMMIT_SHA \
  --project-native \
  --adversarial-checks \
  --out /isolated/new-independent-acceptance.json
```

The uppercase argument values are placeholders, not discovered receipts. The
output filename must be new and outside the immutable artifact root. The independent
artifact command needs only the Python standard library and the ICARUS source
tree; it does not install or import Qlib. The hosted second job also installs
ICARUS's declared core dependencies and the pinned browser test driver for the
separate real HTTP and rendered-dashboard rehearsal. The
native capabilities projection is exercised using a
temporary process environment and the previous environment is restored afterward.

The separate HTTP product check uses the same artifact and trusted bindings:

```bash
python -m tools.rehearse_external_qlib_workspace \
  --artifact-root /isolated/downloaded-native-artifact \
  --expected-receipt-sha256 VERIFIED_PRODUCER_JOB_RECEIPT_SHA256 \
  --producer-revision VERIFIED_FULL_ICARUS_COMMIT_SHA \
  --output /isolated/new-workspace-rehearsal
```

This writes `workspace_rehearsal.json` outside the immutable native artifact.
The optional `--browser` additionally requires Playwright and Chromium and
renders the shipped dashboard at desktop and phone widths. **The hosted workflow
requires `--browser`** and rejects a report without both complete viewport scroll
proofs and separately qualified full-panel archives.
The command shown above is the separate HTTP-only invocation and does not claim
a rendered-browser pass. Neither path restarts or changes the owner's running
desktop engine.

The evidence reader distinguishes verified historical execution from freshness.
This CI acceptance requires `FRESH`; a receipt older than the default 24-hour
window cannot silently pass a new acceptance run. Changing the trusted source
expectation or any artifact byte requires new producer evidence.

## Reproducibility and test routing

The upstream source and GitHub action revisions are pinned. The native artifact
includes the Python/platform identity and complete installed distribution versions.
The upstream dependency resolver is not yet a fully hashed dependency lock:
`environment.json` explicitly records `dependencies_hash_locked=false`. A later
dependency resolution can change or fail and must produce a new accepted receipt;
the source pin alone is not a claim of bit-identical environments.

`tests_engine/test_external_qlib_native_acceptance.py` uses only the standard
library and is covered by the existing `external` Verify chunk through
`tests_engine/test_external_*.py`. It exercises the independent oracle without
importing Qlib or disguising a missing native dependency as a skipped integration
test. The combined Python suite uses pytest so that both unittest cases and
pytest function/fixture tests execute; unittest discovery alone would omit the
consumer's function-based cases. The separate Node command executes the shipped
controller's tests without an npm dependency install. The actual native execution
belongs to the dedicated hosted job. No change
to `icarus_engine/verify.py`, its catch-all cap, or another session's routing
reservation is required.

The independent tests reject wrong native prices, incorrect lagged values,
non-raw factors, instrument aliases, missing or reordered predictions, corrupted
predictions, nonfinite and boolean numeric values, training/test overlap,
incorrect coefficients, future prediction timestamps, widened scientific claims,
and duplicate JSON keys. Positive tests establish the complete expected
24-observation/eight-prediction result.

## What the receipts do not establish

The hosted lane is not evidence that Qlib is installed on the owner's Windows or
WSL2 machine, that the running Icarus desktop has been updated, that a model is
financially useful, that market data is authentic or licensed, or that an order
route is authorized. A deployed product must retain its own trusted source and
receipt bindings. This workflow creates no automatic promotion into Brain,
strategy selection, order sizing, or live broker execution.
