# ICARUS history expansion — 2026-12-02

Second reliability pass, widening the previous production-runtime analysis to the repository's
full history and to the day-one live ingress. Branch `freebuff/icarus-reliability-audit-and-claim`.

## 1. What "from the beginning" showed

- **4,827 commits** from the first commit on **2026-09-20** (`312ff258`, "Astra: Icarus engine,
  tests, bridge") to 2026-12-01. The busiest week was 2026-W40 with **1,267 commits**; W48 still
  had 219. This is a rapidly built system, so age is a poor proxy for safety.
- Highest-touch production files: `icarus_engine/server.py` (143 commits),
  `icarus_engine/experience-ui.css` (127), `tests_engine/test_dashboard_js.py` (101).
- **Day-one code still running:** `icarus_bridge/executor.py`, `journal.py`, `models.py` and
  `mapping.py` had not been modified since the first commit; `webhook.py` had only a rename.
  The bridge is 3,334 lines, accepts public TradingView webhooks, and had **zero HTTP-level
  tests**.
- **Day-one bug preserved verbatim:** `icarus_engine/correlations.py` called
  `return_correlation(points, points, ...)` and discarded the result on every snapshot — a
  pointless self-correlation validation left in since `312ff258`. Removed.
- **19 production modules had no direct test reference**, including `unzip_batches.py`,
  `plant/schwab_poll.py`, `intelligence_orchestration.py`, `trainers/logit.py` and the entire
  `icarus_bridge/preview.py`. The most safety-relevant of these now have tests.
- No meaningful `TODO`/`FIXME` backlog: grep hits were words such as "temporary file" and
  "placeholder rows", not deferred work markers.

## 2. Bridge ingress — a public surface with no tests

The bridge is the process that receives TradingView alerts and reconciles paper positions. It
defaulted to `HOST=0.0.0.0`, a public ngrok tunnel, and the repository's public default secrets.
Repairs:

| Gap | Repair |
|---|---|
| Default `HOST=0.0.0.0` and default tunnel `ngrok` could expose the dashboard and admin API | host now defaults to `127.0.0.1`; `serve` uses no tunnel unless `--tunnel` is explicit |
| Public default `change-me` / `change-me-too` secrets could face the internet through a tunnel | `create_app` refuses a non-loopback bind with default secrets; `serve` refuses any tunnel with them |
| IP allowlist trusted `X-Forwarded-For` from any client, so an attacker could spoof an allowlisted address | forwarding headers are ignored unless `TRUST_PROXY_HEADERS=true` (new setting, documented in `.env.example`) |
| Webhook parse errors journaled the first 300 bytes of the body, including the webhook secret | logs now record only the error and body length |
| Admin token parsing used substring replacement and plain `!=` | strict single `Bearer` scheme, case-insensitive, constant-time `hmac.compare_digest`; webhook secret comparison hardened the same way |
| Unbounded request bodies on the tunnel | 64 KiB cap on webhook and admin bodies, with `413` |
| Settings accepted negative position/loss limits, zero leverage, invalid port/mode | `Settings.validate()` rejects them; invalid `EXECUTION_MODE` no longer silently becomes `mirror` |
| Equity sampler swallowed all broker failures and started in every app instance | failures log at DEBUG; `create_app(..., start_sampler=False)` for tests |
| Journal `update_order` built SQL from arbitrary keyword names; negative `limit` meant "all rows" | field allowlist and `1..1000` limit clamp |
| Malformed bracket ratios from TradingView meta raised inside the trade path | `_ratio` falls back to the strategy default |
| Stop replacement swallowed broker errors | logged at DEBUG before cancel/resubmit fallback |

New `tests_engine/test_bridge_ingress.py` exercises the actual FastAPI app: auth schemes,
allowlist spoofing, secret redaction, oversized bodies, shadow execution, duplicate suppression,
admin body typing, journal allowlist/limits, and settings bounds.

## 3. Archive and poller boundaries

- `unzip_batches.py` now bounds each entry at 512 MiB and each run at 2 GiB, deletes partial
  entries on truncation, contains path declarations to a basename, reports size conflicts for
  repeated filenames instead of silently keeping the first, and turns a corrupt archive into a
  per-batch error rather than aborting every later batch. Three regressions cover all of it.
- `plant/schwab_poll.py` now rejects symbols that could escape the history directory, rejects
  non-finite/non-positive quotes instead of writing fake rows, and stamps logs in real UTC rather
  than local time with a `Z` suffix. Two regressions.

## 4. New contract tests for previously unmeasured modules

- `intelligence_orchestration.py`: decomposition canonicalisation/bounds and council projection
  (quorum, dissent preservation, duplicate/outsider/blank-claim conflicts). 3 tests.
- `trainers/logit.py`: minimum sample, shape, probability range, determinism of the Newton fit.
  3 tests.
- `correlations.py` already had integration coverage; the dead self-call removal is covered by
  that suite.

## 5. Verification

```
171 passed, 4 skipped   bridge, plant, archive, poller, orchestration, logit, market suites
29 passed               bridge ingress + hygiene (after the final changes)
69 tests                previous wave's new tests remain green
```

`ruff --select F821,B023,B904,S101` across all six non-test trees: **clean**. Remaining
`S110` count is 17 (feed/broker shutdown cleanups and CLI best-effort paths) and is recorded as
a follow-up, not silently claimed as repaired.

## 6. Remaining risks

- **Bridge forwarding/replay semantics** now have HTTP tests but no live-tunnel integration test;
  a real ngrok/cloudflared round trip remains owner-verified.
- **`S110` cleanups (17)**, `zip(strict=True)` (81), unused imports (34), reviewed dynamic SQL
  (32), `S310` (32) and `S603` (14) remain deferred with reasons in the triple-analysis doc.
- Test-only locale IO (248 sites) is unchanged; it never runs in production but still makes some
  Windows test paths depend on the ANSI code page.
- The dedicated Windows CI job still does not run the new test files (H1 workflow reservation).
- No configured git remote in this worktree, so these commits are local.
