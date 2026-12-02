# Lane-level review — four branches outside HEAD

Observed `2026-12-02T05:32:05Z`, local HEAD `b62ed3f0`, against the measured
lineage head `3b5eb8b`. This is a file/commit review of the four unmerged lanes,
not a lane test run, merge, checkout or authority grant. The detailed reviews
are in `lanes/LEAD.md`, `lanes/DATA.md`, `lanes/RELIABILITY.md`,
`lanes/RELIABILITY_DELTA.md` and `lanes/SCIENCE.md`; `lanes/CROSSCHECK.md`
recomputes the numbers independently.

## Result

**85 commits outside HEAD = 80 lane commits + 5 cloud-landing commits.**
The four lanes change **229 path-instances across 225 unique paths**
(+14,743/−443). Four paths are changed by two lanes each and none by three.
All four lane tips are non-ancestors of `3b5eb8b`; the cloud snapshot is a
transport artifact, not lane work.

| Lane | Tip | Commits | Files | Insertions / deletions | Main areas | Verdict |
|---|---|---:|---:|---:|---|---|
| LEAD | `31d01091` | 20 | 28 | +2,522 / 0 | coordination 28 | **Evidence packet only.** No source, execution or credential change; future-dated acceptance clocks and a publication pin one commit behind the tip. |
| DATA | `47c1ab68` | 13 | 30 | +3,062 / −75 | engine 6, tests 8, coordination 13, docs/config 3 | **Port with verification.** Fail-closed catalog/link/licensing readiness; all 11 licence entries remain outstanding; lane tests not run. |
| RELIABILITY | `6cd1a777` | 15 | 114 | +5,619 / −278 | engine 42, tests 25, workflows 16, bridge 7, coordination 10, other 14 | **Hold for fixes and lane tests.** Strong security/boundary core; `127.*` loopback guard and post-read body cap are material gaps. |
| SCIENCE | `0b42dcaf` | 32 | 57 | +3,540 / −140 | docs 30, engine 17, tests 10 | **Port selectively, not complete.** Code/test definitions are plausible; no canonical summary; SCI-C2/S4/R2 remain open. |
| **Lane total** | | **80** | **229 path-instances / 225 unique** | **+14,743 / −443** | | **No lane is merge-authorized.** |
| Cloud | `39c256ad` | 1 | 86 | +13,033 / −295 | 4 binaries | Transport snapshot only; do not merge as source. |

## Lane findings

### LEAD — coordination and evidence packet

- All 28 paths are new files under `coordination/lead-20261201/**`; no engine,
  test, workflow, config or package file is touched.
- The packet records a 12-event/1-session/0-summary lead bus, a 4,437/27/0
  merged non-browser receipt, and a partial browser receipt of 120/1/3.
- The arithmetic of the group manifests and receipts is internally consistent.
  The runs themselves are not reproducible from this branch: the scratch tree
  and logs are absent, and no browser was run here.
- Material defects: several acceptance files contain timestamps later than the
  commits that contain them (`31d01091` carries `23:55Z` metadata); the
  publication record still names `52872385`, not the final `31d01091`; the G3
  patch is unapplied and has trailing whitespace.
- No authority change. The browser gate is partial, not green.
- **Decision:** keep as an evidence packet for an owner-authorized PR. Do not
  merge from the packet; correct the clocks and publication pin first.

### DATA — discovery registry, readiness and licensing

- Six engine files implement GET-only catalog linking, exact-route precedence,
  replay re-resolution, candidate/store qualification and a licensing ledger.
  Eight test files, including three new ones, define the new behaviors.
- Provider readiness is a projection over a fresh, substantive collection and
  a still-linkable GET; it is not authentication, entitlement, freshness or
  execution authority. `execution_authorized` and
  `production_decision_authorized` remain false.
- `config/provider_licensing.json` covers 11 providers, all
  `OUTSTANDING`/`NOT_AUTHORIZED`/`UNKNOWN`; no rights review is claimed.
- The committed catalog has 1,105 raw operations, 1,103 admitted and 1,097
  linkable GETs. The ten collection receipt counts match the raw catalog
  independently (10/10), but the endpoint catalog’s vendor source pins are not
  committed; `provenance_verified` remains empty.
- The lane’s 259-test claim and the provider/credential observations are
  receipt-level evidence, not live probes. The local bus mirror is not a
  canonical-bus publication.
- **Decision:** port the engine/config/tests as a reviewed unit after a lane
  worktree run and conflict resolution against RELIABILITY/SCIENCE; archive the
  local bus and keep all external rights/entitlement blockers explicit.

### RELIABILITY — boundaries, ingress and workflow hardening

- Fourteen commits through `360e9e78` add bounded HTTP servers, phone-relay
  framing/host/path/auth boundaries, canonical mobile token decoding,
  no-redirect/no-proxy push egress, feed row validation, plant PID/refusal
  ownership and 16 workflow hardenings.
- `6cd1a777` adds the day-one bridge ingress work: loopback default,
  `--tunnel none`, refusal of default `change-me` secrets on public bind/tunnel,
  strict single-bearer parsing with constant-time comparison, forwarding-header
  spoof resistance, payload redaction, bounded bodies/settings/journal fields,
  bounded ZIP extraction and a contained Schwab poller. It adds five test files
  (21 tests statically visible).
- Material gap: `_is_loopback()` treats any string beginning `127.` as
  loopback, so `127.evil.example` can pass the non-loopback/default-secret guard.
  The 64 KiB body cap is checked after `request.body()`, so a chunked or
  dishonest-length body can still be buffered. ZIP limits bound disk, not
  compression ratio, and some `zipfile`/`RuntimeError` cases are not caught.
- No broker arming, execution-authority change, workflow write escalation,
  real credential value or destructive data migration was introduced. Existing
  write-capable provider workflows remain a pre-existing owner surface.
- No lane tests or CI were executed here; the 20+ test files are mapped to the
  changed behaviors, not green results.
- **Decision:** hold for lane tests and fix `_is_loopback` before treating the
  public-bind guard as reliable; port the security/boundary core, not the branch
  wholesale. Keep `TRUST_PROXY_HEADERS=false` by default.

### SCIENCE — qualification, replay and evidence scope

- Seventeen engine files harden qualification receipts, operator gates, model
  replay, asset-scoped events, label-availability purging, holdout containment,
  significance clustering and tape asset checks. Ten test files add 50 test
  functions.
- The code/test pairing is direct for the headline fixes, but no lane test was
  executed here. The claimed 262/304-test runs are self-filed prose; there is
  no canonical SCIENCE session, summary or receipt.
- Explicitly open: SCI-C2/CAN-02 nested candidate selection, SCI-S4
  multiple-testing control, SCI-R2 declared-versus-engine replay authenticity,
  and eight skipped PyTorch deep-challenger cases.
- No live broker arming or execution authority change. Qualification is still
  not a profitability or exchange-parity claim.
- **Decision:** port selectively with fresh focused suites and a canonical
  summary; do not describe SCIENCE as complete.

## Cross-cutting checks

- **Overlaps:** `icarus_engine/audit/run.py`, `discovery_registry/store.py`,
  `events/calendar.py` and `trainers/run.py` occur in two lanes each. All
  relevant pair merges are textually clean at these tips, but a clean merge is
  not behavioral compatibility; a combined REL/SCI test run is still required.
- **Authority and secrets:** no lane adds a true execution/production flag,
  broker arming, order submission, credential value or destructive migration.
  The only true literals are negative test mutations. Test fixtures use
  synthetic secrets.
- **Cloud:** `39c256ad` adds 86 files, including a 146.1 MiB desktop ZIP whose
  recorded SHA-256 matches the Git blob. No archive entry is named as a secret,
  cache or dependency; the binary was not decompiled. Do not merge the snapshot
  as source.
- **Receipt coverage:** the 44-event receipt is **26 INTEGRATION + 12 DATA +
  6 RELIABILITY**. LEAD and SCIENCE are absent. The DATA/RELIABILITY session
  branches named in the receipt are not refs in this worktree, and RELIABILITY
  is `active` in its session view but `TERMINAL` in the role view. “DATA/REL
  only” is shorthand and must not be used literally.
- **Tests:** the integration-audit suite is **69 passed** on this branch (65
  pass-12 tests plus 4 hermetic `refs` tests). No lane code was executed.

## Disposition

| Lane | Disposition | Required before merge/port |
|---|---|---|
| LEAD | Archive or keep as owner evidence packet | Correct future-dated clocks and publication pin; reproduce or explicitly accept scratch/browser receipts |
| DATA | Port with verification | Run the 259-test group in a lane worktree; resolve the four shared paths; keep rights/entitlement/provenance blockers explicit |
| RELIABILITY | Hold, then port the security subset | Fix `_is_loopback`; test a DNS-looking `127.*` host; improve streaming body cap and ZIP exception/ratio bounds; run lane tests and CI |
| SCIENCE | Port selectively | Run focused suites; publish a canonical SCIENCE summary; keep C2/S4/R2 open; do not claim complete |
| Cloud | Archive as transport evidence | Never merge the desktop ZIP or alternate docs as source |

Nothing in this review changes the execution boundary: live broker arming is
disabled, `execution_authorized=false`, and no merge or restart is authorized.
