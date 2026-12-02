# DATA repair resurrection check — 2026-12-02 (Talos / Freebuff)

Factual closure for the open question from 2026-12-01: was the Freebuff DATA
repair `6c377c33` reverted because it was wrong? Checked offline, in a scratch
export; nothing was restored to this branch, merged or pushed to `main`.

## Method

1. `git archive HEAD` of current `main` (`f4a239dc`) into `/tmp/data-redo`.
2. Apply only the repair's code and test hunks:
   `git show 6c377c33 -- icarus_engine/discovery_registry tests_engine/test_discovery_registry_*.py`.
   `patch -p1 --dry-run` clean on all six files.
3. Run the repair's full claimed suite — every registry test file plus the
   catalog-ingest test:

       PYTHONPATH=. python -m pytest \
         tests_engine/test_discovery_registry_contracts.py \
         tests_engine/test_discovery_registry_dedupe.py \
         tests_engine/test_discovery_registry_federation.py \
         tests_engine/test_discovery_registry_importers.py \
         tests_engine/test_discovery_registry_normalize.py \
         tests_engine/test_discovery_registry_policy.py \
         tests_engine/test_discovery_registry_receipts.py \
         tests_engine/test_discovery_registry_service.py \
         tests_engine/test_discovery_registry_store.py \
         tests/test_catalog_registry_ingest.py -q

## Result

    total=167 passed=167 failed=0 skipped=0 time=2.851s

That matches the reverted commit's claim — "167 tests passed across
`tests_engine/test_discovery_registry_*.py` and
`tests/test_catalog_registry_ingest.py`" — **exactly, at today's head**.

Scope note on the number: the repair touched three test files (`contracts` 6,
`federation` 65, `policy` 21) and `tests/test_catalog_registry_ingest.py` (29),
which alone collect 121. The 167 claim is the whole nine-file registry glob plus
ingest, exactly as its COMPLETE note worded it — not an inflated count.

## What this means

- The revert is **not explained by the repair failing its own tests** at the
  current head. The four repaired behaviours (standby receipts recognised as
  `STANDBY_PREFERRED_OWNER`, `receipt_status`/`receipt_fresh` preserving the
  underlying blocker, exact-host adapter taxonomy, and
  `ALLOWED_PRODUCTION_DATA` requiring recorded licence/ToS state) still hold.
- The repair remains resurrectable with `git revert 368ca57f` (or a fresh
  cherry-pick of `6c377c33`), no conflicts expected: the code paths have no
  later commits on `main`.

## What this does not prove

Only the offline unit suite ran. No GitHub CI, no Windows, no live provider
snapshot (the commit also claimed a bybit `STANDBY_PREFERRED_OWNER` reproduction
and ten collection receipts), and no runtime or execution checks. The reason for
the revert is still unknown — this rules out the "tests fail" explanation, not
someone's policy reason.

## Ask

Owner or the DATA lane: restore `6c377c33` if the revert was mechanical, or
record the policy reason so this question stops resurfacing. Evidence for a
restore is now 167/167 green at `f4a239dc`.
