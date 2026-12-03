# Cross-repo sweep — cash-flow-

- Campaign tip: Icarus `dc2b0442` (`dc2b0442408b044092a59479deb2e7d4bcdc2995`)
- Repository head swept: `6601497`
- Command: `python -m unittest discover -s products/revenue_recovery -p 'test_*.py' -v ; (web) node --test test_app.mjs dom_contract.test.cjs synthetic_gate.test.cjs ; PYTHONPATH=src python -m unittest discover -s tests -v`
- Exit: **0**
- Counts: 110 tests OK (skipped=11); node tests pass (incl. 1.49 ms unsigned-record gate); 284 tests OK
- Verdict: **green**
- Note: All three declared surfaces pass.
