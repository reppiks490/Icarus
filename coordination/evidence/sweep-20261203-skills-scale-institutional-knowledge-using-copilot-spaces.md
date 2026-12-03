# Cross-repo sweep — skills-scale-institutional-knowledge-using-copilot-spaces

- Campaign tip: Icarus `dc2b0442` (`dc2b0442408b044092a59479deb2e7d4bcdc2995`)
- Repository head: `464afc97a402009d8a18ae275b342e200ab6bfa6`
- Verdict: **real gate — fails at head (exit 1), exercise-grading path owner/platform-blocked**

Tracked extension census: `38 *.png`, `13 *.md`, `5 *.yml` (4 workflows + issue template), `1 *.json`,
`1 .gitignore`, `1 LICENSE` — no source code. `README.md` (16 lines) says “I'm done preparing your
exercise … Go to Exercise” and points at `issues/1` in the same repository, i.e. the grader's authority is
the exercise issue and its PR, not a local suite.

## Declared-surface check

The repository has four GitHub Skills exercise workflows (`.github/workflows/0-start-exercise.yml`,
`1-step.yml`, `2-step.yml`, `3-last-step.yml`). Exactly one check is plain shell and runnable at a static tip:
`2-step.yml:88-100`, “Check README links all process documents”:

```
missing=0
for doc in docs/octoacme-*.md; do
  filename="$(basename "$doc")"
  if ! grep -Fq "$filename" docs/README.md; then
    echo "::error::docs/README.md is missing a link to $filename"
    missing=1
  fi
done
exit "$missing"
```

Run at `464afc9`: **exit 1**, with eight `::error::docs/README.md is missing a link to <doc>` lines and
`grep: docs/README.md: No such file or directory`. The companion check
`2-step.yml:79-85` (`skills/action-keyphrase-checker`, keyphrase “project management” in `docs/README.md`)
also fails because that file does not exist (`grep` exit 2).

This is an exercise grader, not a repository health suite: the starter state is intentionally incomplete and
the grader is meant to pass only after a learner's course work. Everything else in the workflows needs GitHub
platform state — `skills/exercise-toolkit` issue lookup, `GrantBirki/comment`, `gh api …/commits/…/pulls`,
`gh workflow enable/disable`, all with `secrets.GITHUB_TOKEN` (`0-start-exercise.yml:66`,
`1-step.yml:69-73`, `3-last-step.yml:84-96`). Those are owner/platform credentials, so the grading path is
recorded as owner-blocked rather than repaired — completing it would pre-complete the learner's exercise.
