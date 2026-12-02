# RELIABILITY delta audit — `360e9e78..6cd1a777`

## Scope

- Lane: `freebuff/icarus-reliability-audit-and-claim`
- New commit: `6cd1a77744cc3442afb7f54c2b6c53823992318e` — “reliability: harden day-one bridge ingress and archive/poller boundaries”
- Parent/reviewed prefix: `360e9e78`
- Delta: **19 paths, +789/−50 (7 added, 12 modified)**. The lane is now **15 commits, 114 files, +5,619/−278** against `3b5eb8b`.
- Method: `git show`, `git diff`, `git grep` and source inspection. The lane is not checked out, so **no lane test was executed and no pass is claimed** here. The commit’s own verification prose is recorded, not reproduced.

## Path inventory

| Group | Paths |
|---|---|
| Bridge (7) | `icarus_bridge/.env.example`, `cli.py`, `config.py`, `executor.py`, `journal.py`, `models.py`, `webhook.py` |
| Engine (2) | `icarus_engine/correlations.py`, `icarus_engine/unzip_batches.py` |
| Plant (1) | `icarus_plant/schwab_poll.py` |
| Tests (5, all new) | `tests_engine/test_bridge_ingress.py`, `test_intelligence_orchestration_contracts.py`, `test_schwab_poll.py`, `test_trainers_logit.py`, `test_unzip_batches.py` |
| Reliability docs (2) | `docs/reliability/ICARUS_HISTORY_EXPANSION_2026-12-02.md`, `docs/reliability/ICARUS_TRIPLE_ANALYSIS_2026-12-02.md` |
| Coordination (2) | outbox `README.md` and `events/20261202T052848Z-update-reliability-history.json` |

There are no workflow, broker-adapter, execution-authority, migration, or credential-file paths in the delta.

## Security / behavior review

### Bridge ingress

- **Loopback default.** `Settings.host` and `Settings.load()` default to `127.0.0.1`; `serve --tunnel` defaults to `none`. A non-loopback bind with a known public default secret is refused in `create_app`; `serve` separately refuses any requested tunnel while `WEBHOOK_SECRET`/`ADMIN_TOKEN` is a known default (`cli.py`). An explicit non-default secret allows an explicit non-loopback bind, which is the intended opt-in.
- **Bearer auth.** `_bearer_token` requires exactly one case-insensitive `Bearer` scheme and one non-empty token; admin and webhook-secret comparisons use `hmac.compare_digest`. The test covers `Bearer`, lowercase `bearer`, `Basic`, a missing space, a wrong token and no header. Duplicate `Authorization` headers are not explicitly tested.
- **Proxy trust.** `X-Forwarded-For`/`CF-Connecting-IP` are ignored by default (`trust_proxy_headers=False`); the test proves an attacker header cannot satisfy the allowlist. When opted in, the code trusts the header and takes the first XFF value. The documentation correctly requires a proxy that overwrites the header; a misconfigured trusted proxy remains an exposure risk, not a defeat of the default.
- **Payload redaction.** Parse-error journaling now records only the exception and body length, not the first 300 bytes. The test sends a wrong secret and verifies it is absent from the journal.
- **Body bounds.** `MAX_BODY_BYTES = 64 KiB`; a declared oversized `Content-Length` is rejected before parsing, and an actually oversized body is rejected after `request.body()`. The cap is tested. It is not a streaming cap: a chunked or dishonest-length body can still be buffered up to the ASGI server’s limit before the length check.
- **Settings/journal bounds.** `Settings.validate()` rejects invalid port/mode/sizing, non-finite or non-positive leverage, negative exposure/loss values and invalid ratios. `Journal.update_order` now allowlists column names and clamps negative/huge limits to `1..1000`; `executor._ratio` falls back for malformed bracket ratios. These are fail-closed changes, not authority changes.
- **Sampler and broker logging.** The equity sampler is optional for tests (`start_sampler=False`) and broker poll failures are logged at DEBUG rather than swallowed. Stop-replacement failure is logged before the cancel/resubmit fallback. No broker call, order method or execution flag is added.
- **Residual loopback-check defect (material, confirmed).** `_is_loopback()` accepts any host string starting with `127.`, so `127.evil.example` and `127.0.0.999` are treated as loopback even though they are not loopback IP literals. A direct probe against `6cd1a777` returned `True` for both; the 95-test selected run does not cover this case (`RELIABILITY_TESTS.md`). A deployment that sets `HOST=127.evil.example` with a public default secret would pass the refusal gate. The test covers `0.0.0.0`, not a DNS-looking `127.*` host.
- **Residual default-secret matching.** `default_secrets()` compares exact strings, without trimming or case folding. `CHANGE-ME` or `change-me ` would not be recognized as public defaults. This is user misconfiguration, but the guard is weaker than its wording.

### Archive extraction

- Entry paths are reduced to `os.path.basename` and written only under the execution/candidate directories; declarations such as `../../escape.csv` cannot escape. The test confirms the basename lands inside and no outside path is created.
- Per-entry `file_size` is capped at 512 MiB, total extracted bytes at 2 GiB, the streamed write is independently counted and a partial file is removed on overflow. Existing files are skipped and size conflicts reported. Corrupt ZIPs become a per-batch error, so later batches continue.
- The size cap is a disk budget, not a compression-ratio check; a highly compressed archive can produce up to the 2 GiB limit. `zipfile.LargeZipFile`/`RuntimeError` (for example encrypted or unsupported compression) are not in the caught tuple, so those failures can still abort the run rather than becoming a per-batch error.

### Schwab poller and correlations

- `_safe_symbol` permits only `[A-Za-z0-9._!-]{1,32}` and rejects `..`; separators and parent references are skipped before the path is built. The test covers `/`, `\`, `../`, `.` and an overlong symbol.
- Quotes must be finite and strictly positive before a CSV row is written; non-finite, zero, text and empty quotes are skipped. Logs use UTC.
- `correlations.py` removes a discarded self-correlation call. It is a dead-code cleanup; no output path changes.

### Boundary scan

No added production line sets `execution_authorized` or `production_decision_authorized` true, arms a broker, submits an order, changes `ALPACA_PAPER`, adds a workflow, or contains a real credential. The new tests use a shadow broker and synthetic secrets. The only authority-shaped literals are negative assertions in the orchestration test. No destructive data migration is present; the new ZIP deletion is limited to an over-budget file just written by the extractor.

## Test mapping

The five new files contain exactly **21 tests**, and no `pytest.mark.skip`/`skipif` marker:

| File | Tests | Target |
|---|---:|---|
| `test_bridge_ingress.py` | 10 | Actual FastAPI app: loopback/default-secret refusal, strict bearer, proxy-header spoofing, redaction, 64 KiB body, shadow execution/dedup, admin object body, journal allowlist/limits, bracket ratio |
| `test_intelligence_orchestration_contracts.py` | 3 | Decomposition bounds/canonicalization and council quorum/dissent/authority flags; these modules were not changed by this commit |
| `test_schwab_poll.py` | 2 | Path containment and finite/positive quote rows |
| `test_trainers_logit.py` | 3 | Minimum sample, shape, determinism; `logit` was not changed by this commit |
| `test_unzip_batches.py` | 3 | Basename containment/conflicts, corrupt archive isolation, extraction budget |

The bridge tests are direct endpoint tests. The archive, poller and orchestration tests target the changed or adjacent behavior. The commit prose claims “171 passed / 4 skipped” and “29 passed” on a bridge/hygiene recheck; those runs are not reproducible from this worktree and are not verified here. The new bridge tests assume FastAPI `TestClient`, a shadow broker and `:memory:`/tmp journals.

## Risks / limits

1. **The `127.*` hostname bypass must be fixed before treating the non-loopback/default-secret guard as reliable.** Use `ipaddress.ip_address(host.strip("[]"))` and require `is_loopback`, rather than a prefix.
2. **The 64 KiB body cap is post-read for chunked/dishonest bodies.** A streaming receive cap would bound memory, not just parsing.
3. **Proxy trust is only as good as the proxy.** `TRUST_PROXY_HEADERS=true` with a proxy that passes through client headers reintroduces allowlist spoofing.
4. **ZIP limits bound disk, not CPU/decompression amplification.** Add ratio/entry-count limits and catch the remaining `zipfile`/`RuntimeError` classes if the extractor is exposed to untrusted archives.
5. **No lane tests or live tunnel were run.** The bridge’s ngrok/cloudflared round trip, real TradingView replay and Windows path behavior remain unverified here.
6. **The commit’s docs claim “spoof-proof allowlist” and “any tunnel” more broadly than the code proves.** The default is safe; explicit `TRUST_PROXY_HEADERS=true` and non-default-secret non-loopback binds are owner choices that need proxy/tunnel verification.
7. **No authority change.** This delta does not arm live execution; merging it would still require the lane’s tests and the owner’s execution gate.

## Owner decision

Do not merge the lane wholesale. Port the bridge ingress hardening as a reviewed unit only after fixing `_is_loopback` and adding a test for a DNS-looking `127.*` host, then run the 10 bridge tests, the archive/poller tests and the existing bridge/hygiene suite in the lane worktree. Keep `TRUST_PROXY_HEADERS=false` by default, require real secrets for any non-loopback/tunnel deployment, and leave the tunnel round trip and Windows CI to the owner. The archive/poller changes are independently useful; add the missing exception/ratio bounds before calling the extractor hardened against hostile archives.

VERDICT: **PORT-SELECTIVELY — STRONG FAIL-CLOSED INGRESS WORK, BUT THE `127.*` LOOPBACK CHECK AND POST-READ BODY CAP ARE MATERIAL GAPS; NO LIVE AUTHORITY.**
