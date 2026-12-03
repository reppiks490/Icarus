# Cross-repo sweep — icarus-csv-evidence-lab

- Campaign tip: Icarus `dc2b0442` (`dc2b0442408b044092a59479deb2e7d4bcdc2995`)
- Repository head swept: `e19d50e`
- Command: `python -m pip install -e . ; python -m compileall -q src tests ; python -m unittest discover -s tests -v`
- Exit: **0**
- Counts: 17 tests OK
- Verdict: **green**
- Note: Bare clone failed `No module named 'csv_evidence'`; the repo's CI (`python-package-conda.yml`) installs the package (`pip install -e .`) before compileall + unittest. Green with that step.
