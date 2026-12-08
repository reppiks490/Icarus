# BLACKBOX / RIOS research observatory

This is the first additive, read-only ICARUS integration of the expanded discovery laboratory. It is not an active RIOS worker or a validated trading strategy.

## Implemented capabilities
- Mathematical genome: two content-addressed, bounded primitives, with explicit domain, invariants, limitations and research-only status.
- FORGE: arithmetic AST compiler, a small allowlist of operations and variables; no eval, arbitrary imports, attribute access, powers or arbitrary code execution.
- TRANSCEND: fixed-population digest, bounded evaluation, duplicate-ID rejection, both outcome classes, candidate versus simpler rival, false positives/negatives and abstentions retained.
- NEMESIS: fixed-anchor lattice identifiability. All predeclared candidate spacings are evaluated; multiple compatible spacings produce AMBIGUOUS and no selection. A unique candidate is unique only within the supplied set.
- RIOS handoff: deterministic review-only next proposal derived from the worst candidate miss/abstention fraction; exact parent receipt identity, falsifier and independent-evidence requirement. Does not call RIOS or start research.
- ARCHIVE: immutable packaged release receipt; bounded read and pinned digest, with CRLF/LF checkout equivalence. No browser-provided file paths. Historical Oracle and RIOS handoffs are separately labeled; no active state inferred.
- Owner-authenticated GET /api/blackbox-research; static page /blackbox and script /blackbox-ui.js; direct navigation from Main and common CC dashboards. Explicit POST denial. No execution, production decisions, provider calls, scheduler mutation or account state access.

## Verification
Run the explicit offline demonstration with:
    python -m icarus_engine.blackbox
Compare it with the packaged receipt by:
    python -c "from icarus_engine.blackbox import snapshot,verify_demo; s=snapshot(); assert s['status']=='AVAILABLE' and verify_demo(s['experiment'])"
Focused regression:
    python -m pytest -q tests_engine/test_blackbox.py tests_engine/test_blackbox_http.py
Browser test requires existing Chromium/Edge and Playwright (ICARUS_BROWSER_BINARY may point to existing binary).

The twelve location-change cases are deliberately constructed, affine-related fixtures across three illustrative domains. They are NOT independent domain evidence, a market backtest, statistically established transfer or new mathematical discovery. The three lattice controls are synthetic. No raw/private historical research artifacts are copied to this repository. The historical public handoff pins and RIOS R5 README are provenance of reported status, not proof of current runtime activity or independent verification.

## Next integration boundaries
Recover and independently qualify the existing private Blackbox primitive catalog and negative-result history before importing any additional approved sanitized records. Preserve Oracle's frozen windows and original-method gates. Attach real immutable data receipts, independent holdout populations, and actual RIOS lifecycle adapter separately. Native Windows supervision, source authorization, resource admission, independent review and full hosted acceptance remain mandatory before any research activation. The desktop restart hold and all live execution restrictions remain in force.

## Actual isolated R5 replay

The packaged audit is a real result from the exact R5 source manifest (30 files,
manifest SHA-256 c03a4f5b4f0b2e87a283ad112919e1ed77debffc943899b2c5d41c3e32be603a).
Blackbox receipt 703e6d52a6d31404803405d9f3d1e41f220a06f95e91102ef9c59512c68ddf0b
was reconstructed and matched the published Git blob and release SHA-256.
An actual R5 supervised store campaign audited only the four synthetic market-regime
cases against a strict >75% correct criterion; result REJECTED (3/4 correct;
signed audit statistic 0). Durable readback and repeated replay matched. The
other affine-related domains were not counted as independent evidence. This is
a retrospective fixture with logical clocks, not a prospective experiment,
native Windows supervision or actual live RIOS activity. The dashboard only
reads the exact pinned audit; missing/corrupt evidence is separately UNAVAILABLE.

## Scientific transfer laboratory

The new separately pinned receipt adapts causal anchor selection and adverse
path concepts from historical Phase XXII research, using native APEX evidence
normalization, content identity and ancestry checks. Source revisions and
subsystem copies do not inflate root families. Connected overlap components
are conservative dependency groups, not demonstrated statistical independence.
Future and locally unavailable evidence is denied at the cutoff, and a
derived leaf cannot substitute for observed roots. Memoized ancestry traversal
is bounded on a dense dependency graph. Adverse deviation uses rational
interval arithmetic and preserves missing sample uncertainty across illustrative
market, latency and worker-resource domains. All cases remain synthetic; no
continuous path bounds or real trading claims. Read-only dashboard projection
retains the original RIOS audit independently. No workers are started.
