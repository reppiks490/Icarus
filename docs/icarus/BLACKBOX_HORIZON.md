# HORIZON: finite-population uncertainty and counterfactual evaluation

Additive extension to the Blackbox / RIOS observatory at 74e88db1.
No new dependency, data download, paid call, research process, strategy update
or live decision authority. Uses exact rational arithmetic and bounded input
populations. The three methods are established mathematical techniques
implemented as reusable ICARUS research callables, not novel theorems.

- TRANSCEND: sharp missing-binary-outcome bounds on paired correctness
  advantage. Every predeclared member remains in the denominator. Exhaustive
  81-population completion oracle tests the endpoints.
- MULTIVERSE: finite-scenario minimax regret. Exact actions, explicit utility
  per world, tie/unknown-world abstention. No claim of exhaustive worlds.
- ENTROPY: prequential conformal-style residual intervals; only prior forecast
  outcomes received strictly before issue enter calibration. Finite rank
  ceil((n+1)(1-alpha)); abstain when no finite order statistic exists.
  Full issuance denominator includes unavailable intervals and pending labels;
  bounds are retrospective logical possibilities, not guaranteed coverage.

The fixed demonstration is synthetic: paired advantage [-1/4,1/4], 2/4 complete
pairs, so no robust winner. Regret selects b in two complete toy worlds but
abstains when any declared utility is unknown. Calibration scores three
misses among five issued forecasts, one pending and one no interval; full
issuance coverage bounds 0 to 1/5. Negative results are preserved.
The methods expose candidate interfaces for APEX, Adaptive Brain, DREAMSTATE,
PARALLAX, Data Federation and RIOS; actual native consumer integration is not
asserted. Existing Oracle, R5 and science receipts are unchanged.

The owner-only GET /api/blackbox-research reads the pinned packaged receipt;
the dashboard does not execute these methods. Missing or tampered Horizon
receipt is separately unavailable. Native UI uses textContent and no writes.
A population hash detects changes but is not an externally authenticated
precommitment. Real-world experiments need independently qualified inputs,
time provenance, a preregistered population, costs and review.

Replay: python -c "from icarus_engine.blackbox_horizon import horizon_demo,horizon_snapshot; assert horizon_demo()==horizon_snapshot()['receipt']"
Tests: python -m pytest -q tests_engine/test_blackbox_horizon.py tests_engine/test_blackbox.py tests_engine/test_blackbox_science.py tests_engine/test_blackbox_http.py

## Source-linked anti-duplication audit

The exact previously published Blackbox demo receipt is independently replayed
against its original population. Jointly normalize the two sequences by their
first reference value and the maximum absolute offset. Positive affine
equivalents have the same signature; labels and outcomes must agree within a
family or the estimate is withheld. Twelve nominal cases collapse to five
structural families (sizes 1,2,3,3,3), with an operational candidate advantage
of 1/5 when abstentions count as incorrect and latent advantage bounds 0 to 2/5
when both abstained outcomes are unknown. No independence or significance claim.
The Horizon receipt binds the original experiment receipt ID, and the dashboard
withholds Horizon if that parent differs. Candidate adoption is research-only.

This is evidence reuse and a diagnostic of synthetic duplication, not a
reclassification of the original experimental receipt or Oracle windows.
