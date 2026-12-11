# Native Qlib execution on a synthetic interoperability fixture

This additive command executes Microsoft's actual pinned Qlib importer, data
provider, expression engine, dataset loader and linear model. It joins the
existing ICARUS staging and structural verifiers into one executable path.

**Scope:** synthetic API interoperability only. The fixture is generated code,
not an exchange observation, licensed market dataset or return forecast. No
backtest, financial-performance comparison, strategy adoption, live/paper broker
call, owner-PC deployment or execution authorization is performed.

## Pinned upstream and invocation

- Upstream: <https://github.com/microsoft/qlib>
- Version: `0.9.7`
- Immutable source: `da920b7f954f48ab1bb64117c976710de198373e`
- Importer: <https://github.com/microsoft/qlib/blob/da920b7f954f48ab1bb64117c976710de198373e/scripts/dump_bin.py>
- Model API: <https://github.com/microsoft/qlib/blob/da920b7f954f48ab1bb64117c976710de198373e/qlib/contrib/model/linear.py>

Provision an isolated Python environment and install that clean upstream checkout
with `python -m pip install -e /path/to/qlib-source`. The full upstream declared
dependencies are needed. The runner does not download or install anything.

From a clean committed ICARUS checkout:

```bash
python -m icarus_engine.external_qlib_native \
  --qlib-source /path/to/qlib-source \
  --output /path/to/new-synthetic-evidence \
  --producer-revision <FULL_CURRENT_ICARUS_COMMIT>
```

The output parent must exist; the output directory must be new and outside both
source checkouts. The optional revision argument is an assertion checked against
actual Git HEAD. It cannot label changed or uncommitted implementation bytes as
a verified commit. The runner verifies its own and reused modules against Git
blobs, rejects tracked source changes, requires the exact Qlib commit and
distribution version, and requires the imported Qlib module to come from that
editable checkout. It rechecks source identity after execution.

## What runs

1. Write a fixed plan and 24 synthetic single-contract OHLCV observations. The
   timestamps are UTC, at five-minute intervals beginning 5 January 2026 at 14:30.
   The fixture uses the contract-shaped identifier `NQH2026`; that identifier does
   not turn the generated values into actual futures data.
2. Invoke the existing staging, revision-bound handoff and Qlib CSV preparation
   adapters. Their denied authority and source-authenticity flags stay unchanged.
3. Run upstream `scripts/dump_bin.py dump_all` as a subprocess with one worker and
   a 120-second timeout. No simulated binary writer is substituted.
4. Independently verify every binary feature, calendar and instrument entry
   against the prepared CSV using the existing structural verifier.
5. Initialize the actual Qlib provider and call `D.calendar`, `D.list_instruments`
   and `D.features`. Compare all six raw fields plus `Ref($close,1)` against the
   fixture, including the missing first lag value.
6. Load actual `QlibDataLoader`, `DataHandlerLP` and `DatasetH` instances. The first
   16 observations are training data; the last eight are a disjoint chronological
   test segment. There are no fitted data processors or hyperparameter searches.
7. Fit Qlib's `LinearModel(estimator="ols", fit_intercept=True,
   include_valid=False)` and call its test-segment prediction API. Independently
   check the coefficient, intercept and all eight predictions within `1e-5`
   absolute numerical tolerance.

The intentionally simple target is the **same-bar** identity `high - low =
(close - open) + 2`. Recovering that known relationship proves that native
fitting and inference executed correctly in this fixture. It is not an estimate
of future returns. The chronological split tests the data-routing boundary, not
an investment edge.

## Evidence contract

On full success, a new immutable directory contains:

| Path | Meaning |
| --- | --- |
| `experiment_plan.json` | Fixed synthetic purpose, split and model settings, written before fitting |
| `raw/synthetic-bars.csv` | Generated observations, explicitly identified by the enclosing fixture contract |
| `staged/` | Existing staged CSV, manifest and quarantined handoff |
| `prepared/` | Existing Qlib-input CSV and preparation manifest |
| `native/` | Files produced by the actual upstream importer |
| `structural_verification.json` | Independent binary-layout parity result; this verifier itself does not execute Qlib |
| `readback.json` | Actual native provider and lag-expression values |
| `model.json` | Safe JSON linear parameters and actual dataset split timestamps; no executable pickle |
| `predictions.csv` | Actual native predictions and independently checked synthetic targets |
| `environment.json` | Python/platform and installed dependency versions |
| `native_receipt.json` | Source identity, execution checks and hashes/sizes of every other artifact |

Receipt schema: `icarus-qlib-native-execution-v1`. It records the actual ICARUS
revision, Qlib commit/version, runner/importer digests, source-module digests,
artifact inventory and observation time. Its successful checks cover native
conversion, readback, expressions, model fitting, prediction and split integrity.

The receipt says `model_trained=true`, `synthetic_data=true`,
`evidence_kind=SYNTHETIC_INTEROPERABILITY` and `data_kind=synthetic`.
`model_approved`, `forecasting_validated`, `market_validated` and
`execution_authorized` remain false; `authority_granted` remains `NONE`.
The inherited preparation manifest still says `model_trained=false` because that
earlier CSV-preparation stage does not train a model. The later execution receipt
reports its separate observed native stage without rewriting earlier evidence.

Dependency versions are captured, but transitive packages are not all locked by
hash. A source pin and environment inventory should not be described as a fully
hermetic build. A receipt is useful only with trusted expected source identity,
its independently obtained digest, and the actual files whose hashes it lists.
It is not a cryptographic attestation against an untrusted producer.

## Failure and verification

Missing dependencies, wrong Qlib version/import source, dirty or mismatched Git
source, importer failure or timeout, malformed native output, numerical mismatch,
or an output-path conflict make the command exit nonzero. No successful evidence
directory is published. Temporary partial outputs are removed. The runner never
treats missing native dependencies as a successful skip.

`tests_engine/test_external_qlib_native.py` is a standard-library-only refusal and
boundary suite. Passing it does **not** prove native execution. The dedicated
native workflow must actually run the command; a separate consumer must validate
its immutable artifact and independently recompute the synthetic expected values.
Hosted CI certifies only its tested revision and environment. It does not certify
the owner's Windows/WSL2 installation, any real-data model, the runtime dashboard,
or financial performance.
