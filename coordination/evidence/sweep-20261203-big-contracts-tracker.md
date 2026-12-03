# Cross-repo sweep — big-contracts-tracker

- Campaign tip: Icarus `dc2b0442` (`dc2b0442408b044092a59479deb2e7d4bcdc2995`)
- Repository head: `0741679319829ca9cfc68811a2f83a199a1a43ab`
- Verdict: **not-applicable — no executable gate (cited)**

Tracked extension census: `2 *.md`, `1 *.json` — no code file of any language.

## Declared-surface check

`git ls-files` lists exactly three files: `README.md` (76 lines, documents a manual monthly data-pull procedure),
`data/mega_awards_snapshot.md` and `schema/contract_record.json`. `.github/workflows` does not exist (0 workflows);
there is no `pyproject.toml`, `setup.py`, `setup.cfg`, `package.json`, `Makefile`, `tox.ini` or `noxfile.py`;
`git ls-files` matches no test path — 0 test files. The schema is data documentation, not a validator with a runner.
