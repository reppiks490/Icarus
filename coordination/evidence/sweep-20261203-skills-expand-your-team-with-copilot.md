# Cross-repo sweep — skills-expand-your-team-with-copilot

- Campaign tip: Icarus `dc2b0442` (`dc2b0442408b044092a59479deb2e7d4bcdc2995`)
- Repository head: `d26eb91f4f14e4e0132c24bc9772e7b998372b84`
- Verdict: **no static gate — every workflow check is GitHub-event-scoped and owner/platform-blocked**

Tracked extension census: `33 *.png`, `17 *.md`, `6 *.py`, `5 *.yml`, `4 *.sh`, `2 *.json` — the Python and
shell files are the Flask starter app and devcontainer setup, not tests.

## Declared-surface check

`git ls-files` lists 73 files: a Flask/Mongo starter app under `src/` (`src/app.py`,
`src/backend/routers/*.py`, `src/static/*`), devcontainer scripts, docs, and five exercise workflows. There is
no `pyproject.toml`, `setup.py`, `setup.cfg`, `package.json`, `Makefile`, `tox.ini` or `noxfile.py`, and
`git ls-files` matches no test path — 0 test files, so the app has no declared test suite.

The five workflows are exercise graders, and none of their checks can run at a static tip:

- `3-prepare-environment.yml:62` uses `tj-actions/changed-files` and `:67`/`:86` use `actions/github-script`
  reading `changed_files` from the triggering event to require `.github/copilot-instructions.md` and
  `.github/workflows/copilot-setup-steps.yml` in the pushed change set.
- `0-start-exercise.yml:66`, `1-assign.yml:143-144`, `2-collaborate.yml:64-65` and `3-prepare-environment.yml:170-171`
  run `gh workflow enable/disable` with `GH_TOKEN: ${ secrets.GITHUB_TOKEN }` — an owner/GitHub credential.
- `1-assign.yml:34` and the step graders rely on `actions/github-script`, `peter-evans/find-comment` and the
  `skills/exercise-toolkit` issue lookup.

So the repository has gates only in GitHub Actions with event/issue context; it has no static verification
command, and the only way to exercise them is a GitHub run under owner credentials.
