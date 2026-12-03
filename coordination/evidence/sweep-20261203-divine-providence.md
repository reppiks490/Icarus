# Cross-repo sweep — divine-providence

- Campaign tip: Icarus `dc2b0442` (`dc2b0442408b044092a59479deb2e7d4bcdc2995`)
- Repository head swept: `c7d57c3`
- Command: `python -m pip install -e . ; python -m pytest -q tests`
- Exit: **0**
- Counts: 176 tests, 3 skipped (junit)
- Verdict: **green**
- Note: Bare clone failed with `ModuleNotFoundError: No module named 'divine_providence'`; the repo's CI (`icarus-institution.yml`) runs `pip install -e .` first. With that install step the suite is green.
