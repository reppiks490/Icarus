# PEPE ASCENSION — behaviour-driven companion

Status: **implemented, tested, presentation only.** The companion is an original
procedural frog drawn on canvas. It is driven exclusively by events already
stored in the Sovereign Intelligence Fabric, never by invented activity, and it
carries no market, execution or decision authority.

## What this extends

This snapshot contained **no Pepe, StarNet or companion code** — a repository
search for `pepe`, `starnet` and `sovereign` returns nothing. What existed, and
what this module follows, is the native ICARUS presentation stack
(`world-motion.js`, `world-cinema.js`, `world-aura.js`,
`reference-choreography.js`) and its rules: procedural artwork, no bitmap
atlas, no external asset, no new dependency, bounded frame budget, and
suppression under reduced motion, hidden tabs and offscreen panels.

Nothing existing was replaced. Two new scripts are added to the existing
static allowlist and loaded after `world-motion.js`; the fabric, the engine and
every market surface are untouched. The artwork is original geometry, not a copy
of any existing character.

## Where behaviour comes from

Behaviour is a pure function of real fabric records. The vocabulary is the
fabric's own (`claim`, `alert`, `anomaly`, `research`, `risk`, `system`,
`human_note`, `agent_note`, `decision_request`, `decision_response`) plus the
collaboration protocol's `work-kind:*` and `transition:*` tags. No animation
event type was invented.

| Behaviour | Real trigger | Precedence |
|---|---|---|
| `breakthrough` | `decision_response`, or `transition:completed` carrying `evidence_ids` | highest |
| `frustration` | three consecutive failure records (`anomaly`/`risk`/`failed`/`rejected`/`expired`) | 2 |
| `debugging` | a single `anomaly`/`risk`/`alert`, or `transition:failed/rejected/expired` | 3 |
| `remote_computation` | `source_kind: foreign_lens` | 4 |
| `collaboration` | `decision_request`, `challenge`/`challenge_response`/`escalated`, or `work-kind: delegation/synthesis` | 5 |
| `scientific_research` | `work-kind: evidence/model_review/hypothesis_challenge/cross_verification/investigation`, or `evidence_added` | 6 |
| `deep_reasoning` | `research`, `work-kind:research`, or `accepted/started/partial_result` | 7 |
| `skill_acquisition` | `claim` | 8 |
| `terminal_execution` | `system` | 9 |
| `idle` | no eligible record | lowest |

Triggers are the fabric's real vocabulary. The current gateway publisher emits
`research`; the `claim` and `foreign_lens` paths animate when those records
are published by their own producers (the fabric exposes
`event_from_intelligence_claim`), and nothing fabricates activity when they
are absent.

A verified result deliberately outranks an active failure streak: success is
never hidden by accumulated frustration. A `risk` record only counts as
failure-shaped while its transition is open: a **completed** risk review is
work, animates as research, and never feeds the streak.

## Freshness

Standing behaviour decays. The `received_at` of the **most recent** record is
compared with the wall clock; after **900 s** with no new activity at all the
companion returns to `idle` with `reason: "inactive"` and exposes
`activity_age_seconds` and `last_activity_at`. A long steady run therefore
stays animated while its events keep arriving, even if the behaviour itself has
not changed for hours. Rank, experience and counters are preserved — decay
describes idleness, it does not erase earned progress. `derive()` stays
clock-free so replay is deterministic; only `snapshot()` applies decay.

Freshness is the **maximum** `received_at` in the fabric, not the timestamp of
the last row appended. A backfill that lands with an older timestamp therefore
cannot age out activity that is still live.

## Ranks

Experience is deterministic: `+3` per completed transition carrying evidence,
`+2` per `decision_response`, `+1` per other completion, `+1` per resolved
challenge. Thresholds: Hatchling 0, Scout 4, Analyst 9, Researcher 16, Architect
25, Luminary 36, Ascended Ω 49. Rank changes an accessory rather than the face,
so identity stays stable: pendant (Scout), collar (Analyst), crown (Researcher),
chest bars (Architect), halo (Luminary), Ω crest (Ascended Ω). No two ranks
share a silhouette.

## Rendering

`pepe-sprites.js` draws one frame from a handful of scalars: body, eye domes,
pupils, brows, mouth, cheeks, rank accessory, behaviour overlay. There is no
atlas to decode and nothing retained per frame, so resident cost is the canvas
backing store alone.

`pepe-ascension.js` owns a single `requestAnimationFrame` loop capped at 30 fps,
a device-pixel-ratio cap of 1.5, and stops on `document.hidden`, when an
`IntersectionObserver` reports the panel offscreen, on unlink, and on destroy.
Reduced motion paints one frame per state change instead of looping. Cues are a
FIFO: each plays for 1.4 s in arrival order and then falls back to the standing
behaviour, so a burst of execution events is animated one after another rather
than collapsing into the last event of the poll. In still mode the queue is
drained synchronously to the newest cue and painted once, so no loop is needed,
the panel cannot freeze, and polling never starves behind an undrained queue.

Transport is separate from the DOM (`IcarusPepeTransport`): cursor, fabric
identity, request tickets, a request timeout and backpressure live in a small
controller that the Node harness drives with a fake `fetch`. A response that
lands after unlink is ignored entirely — it cannot move the cursor, adopt a
generation, paint or pulse the dormant panel. The renderer tracks explicit
start/stop intent separately from the motion preference, so re-enabling motion
cannot restart an unlinked panel. A renderer created without a 2D context still
exposes the full API (including `clear` and `setReducedMotion`), so a fabric
reset or motion change cannot throw on a degraded canvas.

The panel mounts only on the main dashboard (`/`), starts **dormant** — one
static idle frame, no animation loop — and makes no request until the owner
presses **link**. This keeps the existing browser
contracts intact: the command-centre pages never mount it, and a fresh profile
issues no companion traffic. The first successful link **bootstraps at the
current fabric head** and skips the historical cue backlog, so a long fabric
is not replayed for minutes; the panel shows the current standing state, rank
and counters from the full fold and animates only events after the link. Linking persists
in `localStorage` and polls `/api/pepe-ascension?after=<cursor>` every four
seconds while visible. On narrow screens the panel caps the canvas width rather
than letting the sprite spill out of the card.

While the fabric is unreadable the panel keeps its last known rank and
behaviour, marks itself dormant and shows `fabric unlinked`; recovery resumes
from the stored cursor.

## Endpoint

`GET /api/pepe-ascension` — authenticated, read-only, accepts only `after`.

It opens the fabric SQLite file named by `ICARUS_FABRIC_DB` with
`mode=ro`, so serving companion state can never append or migrate. A missing
fabric is not an error: the response is `available: false`,
`reason: "fabric_unlinked"`, behaviour `idle`; a file that is not SQLite
degrades the same way with `reason: "fabric_unreadable"` rather than failing
the request. Every response restates
`presentation_only`, `paper_only`, `execution_authorized: false` and
`production_decision_authorized: false`.

Delivery is incremental and lossless. The endpoint answers with at most eight
cues plus `cue_cursor` (the last sequence actually inspected, corrupt rows
included) and `pending` (whether more remain). The client advances to
`cue_cursor`, never to the raw cursor, re-polls promptly while `pending`, and
applies backpressure instead of dropping: while its queue is deep it stops
asking, so a burst is played in full rather than spliced.

Cues carry the real failure streak. The window seeds from up to two records
before the cursor, so the third consecutive failure animates as frustration
exactly like the standing state instead of a lone `debugging`.

The cached fold is keyed on a stable generation (a hash of the first record), a
streaming content hash of every row the fold has already consumed, and the
cached head row, plus size/mtime/count/maximum and the file's device/inode. On
any file-signature change the folded content is re-hashed in flat-memory
batches before the memo is reused: an append proves its prefix is unchanged
and folds only its new rows, while a replacement or a raw envelope rewrite
(including one followed by an append) fails the hash, forces a cold fold and
returns `reset: true`. The client then adopts the current state and drops cues
instead of replaying an abandoned history. `fabric_id` names the origin (the first record), so it
stays stable across appends even when a replacement reuses that first record —
`reset` is the signal that the history behind the cursor was abandoned.

## Wiring

The companion is dormant until a fabric exists. `ICARUS_FABRIC_DB` names the
database explicitly; otherwise `<repo>/intelligence_fabric.db` and
`<repo>/state/intelligence_fabric.db` are discovered. Run the gateway with
`--db` pointed at the same file, and the existing
`runtime.publish_shadow_evidence` publisher writes the execution events the
animations consume. Reading is strictly one-way: the companion never publishes,
so it cannot fabricate activity, and with no fabric it stays idle rather than
inventing motion.

## Cost

Measured on a 5,000-event, 5.8 MB fabric on this host:

| Operation | Cost |
|---|---|
| first snapshot (cold fold) | 0.8–1.3 s, **0.79 MiB peak** Python allocations |
| later polls (memoised fold) | **3–8 ms** |
| append after a warm snapshot (1 new row) | **30–60 ms** (content-hash verification) |
| incremental cue poll after the tail | **3–15 ms** |
| stale render | **4–15 ms** |

The fold is a dozen integers and cue rows are capped at eight, so memory does
not grow with fabric history; only the first request after a change pays the
JSON parse. Counters and rank were asserted identical across cold, warm,
incremental and stale reads.

## Verification

```
python -m pytest tests_engine/test_pepe_ascension.py tests_engine/test_pepe_render.py
python -m pytest tests_engine/test_dashboard_js.py -k pepe
ICARUS_REQUIRE_WORKSPACE_BROWSER=1 python -m pytest tests_engine/test_pepe_browser.py
```

Measured on the Windows host, 2026-12-02:

- `test_pepe_ascension.py` + `test_pepe_render.py`: **38 passed** (13.09 s).
  Every behaviour is asserted from a record written to a real
  `IntelligenceFabric`, including the three-failure streak, the
  verified-result precedence, a completed risk review counting as work, rank
  arithmetic, deterministic replay, a read-only byte-hash check, a non-SQLite
  file degrading to `fabric_unreadable`, 30-day-old activity decaying to idle
  while rank survives, a resumable cue window that emits sequences 1..12 across
  two calls, incremental-vs-cold fold equality, a replaced fabric forcing a
  cold fold instead of inheriting rank, corrupt envelopes still advancing the
  cursor, streak-accurate failure cues, freshness following the latest event
  rather than behaviour onset, fabric discovery, a replacement with an
  identical first record still forcing a cold fold, still-mode cue draining,
  the cross-language behaviour catalog contract (ids, labels and mood
  palette), a backfilled older record failing to age out live activity, a warm
  snapshot plus a real append folding only the appended row while keeping
  `fabric_id` and reporting `reset: false`, real producer events from
  `build_request_event` (`work-kind:research`) and `shadow_evidence_event` both
  animating as reasoning, an in-place rewrite that keeps the same prefix, count
  and head still forcing a cold fold and `reset: true`, a rewrite followed by a
  real append also forcing a cold fold with the correct failure count, and the
  HTTP guards
  (401, 400 on bad cursor, 400 on unknown selector). The HTTP test also appends
  between two polls and asserts the same generation with the new counters.
- Node harness `pepe_render.cjs`: **all ten behaviours, four phases, every
  coordinate finite**; 31 ticks produce 28–32 frames; DPR capped to 150 px of
  backing store for a 100 px canvas; stop/destroy/reduced-motion verified;
  leaving still mode resumes only a renderer that was started, and a media
  change cannot restart an explicitly stopped one; each of the seven ranks
  draws strictly more than the one below it; a renderer without a 2D context
  still accepts the full panel API. Transport is exercised with a fake `fetch`:
  token header, **first link bootstrapping at cursor 5000 and dropping all
  history cues**, cursor resume from `cue_cursor`, backpressure, empty-generation
  establishment, append continuation without a restart, an unreadable fabric
  keeping the cursor and last state, fabric replacement, explicit `reset`,
  cursor regression, a request invalidated by unlink even across a quick
  relink, a hung request superseded by timeout, HTTP 503 and network failure
  statuses, and destroy dropping a pending response.
- Real Chromium through the served dashboard (**2 tests**): panel mounts dormant,
  sprite paints more than six distinct colours, linking against a fabric
  containing one `anomaly` shows **Debugging**, rank chip **Hatchling**, a live
  append while linked reaches **Terminal execution · 2 events** with the
  transport's restart counter unchanged and its cursor advanced, a hidden tab
  stops the loop and becoming visible starts it again, unlink returns to
  dormant, the 400 px layout keeps the canvas inside the card and square, and
  **zero page errors**; a second test earns **Scout**, makes the fabric
  unreadable and confirms the rank chip stays **Scout** through
  `fabric unlinked`, then resumes when the file returns.

## Boundaries

- Presentation only. The companion cannot authorize execution, influence a
  decision, or describe market state; it renders fabric activity and nothing
  else.
- No provider call, no credential, no spend, no broker path, no restart.
- The artwork is original. No third-party character, footage or symbol ships.
- Rollback: remove the two script tags and the two allowlist entries; the
  endpoint and module can remain inert.
