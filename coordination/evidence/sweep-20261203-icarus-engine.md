# Cross-repo sweep — Icarus-engine

- Campaign tip: Icarus `dc2b0442` (`dc2b0442408b044092a59479deb2e7d4bcdc2995`)
- Repository head swept: `32cd9a64`
- Command: `python -m pytest tests tests_engine -q (repo pytest config runs, incl. -q --import-mode=importlib)`
- Exit: **0**
- Counts: 1459 tests, 0 failures, 0 errors (junit)
- Verdict: **green**
- Note: First pass used `-o addopts=`, which erased the repo's required `--import-mode=importlib` and produced an `import file mismatch` on the two `test_metrics.py`. Re-ran with the repo's own configuration: 1459 pass.
