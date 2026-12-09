# ICARUS Synthesis R1 — implementation handoff (2026-12-09)

## Status and provenance

This is an **isolated, synthetic-only** scientific-instrument prototype, not production integration or verified causal/trading advantage. Workstream: `chatgpt-20261209-synthesis-instruments-2135` in `reppiks490/icarus-owner-actions`. Branch: `chatgpt/synthesis-instruments-20261209`; initial main base `85a069f6c45273c8a6c2ce350b23a9129d80eb76`. Do not merge or enable live actions.

The local working directory contained ten source/doc/test/fixture files, Python 3.10+ stdlib only, plus a deterministic synthetic receipt. Local validation on Python 3.13.5: `python -m unittest discover -s tests_engine -p test_synthesis_slice.py -v` -> **47 passed**, zero failures (2026-12-09). `python -m icarus_engine.synthesis --verify docs/icarus/fixtures/synthesis-r1-synthetic.json` -> `VERIFIED_SYNTHETIC_ONLY`. Local success is not hosted CI or independent review.

## Source inventory

- `icarus_engine/synthesis/{__init__.py,kernel.py,challenge.py,__main__.py}`: finite registered hypotheses; typed, read-only synthetic probes; bounded probe-set search; strictly calibrated count-to-binary converter; blind-by-API evaluator; evidence timing, units, authority and ancestry admission; deletion-minimal counterexample; deterministic content-hash receipt; write-once and verifier.
- `tests_engine/test_synthesis_slice.py`: 47 focused tests covering admission, planner selection, baselines, tampering and restart readback.
- `docs/superpowers/specs/2026-12-09-synthesis-instrumentation-design.md` and `docs/superpowers/plans/2026-12-09-synthesis-instrumentation.md`: design and executable review plan.
- `docs/icarus/SYNTHESIS_HANDOFF.md` and `docs/icarus/SYNTHESIS_RESEARCH.md`: continuation contract and literature.
- `docs/icarus/fixtures/synthesis-r1-synthetic.json`: frozen synthetic receipt.

The isolated branch currently contains a partial source-transfer staging set, not an entire qualified implementation. **Do not treat this branch as runnable until all listed sources are published, read back and tested at the exact head**. If GitHub commit creation remains blocked, recover the complete archive from the original chat's verified container artifact rather than combining incomplete transfer segments. Transfer artifacts are packaging only, not executable plugins.

## Scientific result and limits

The selected two-probe `x,z` protocol costs 2 and separates the four **registered noiseless** worlds; the single combined `xz` probe also costs 2 but leaves two possible worlds. Equal-budget round robin `x,z` performs equally well; **no advantage over that baseline is claimed**. The negative case reduces three records to two sharing ancestry. This is not arbitrary instrument discovery, statistical inference, a true blind experiment, empirical market evidence or authorization.

## Restart/handoff and authority

Read `reppiks490/icarus-owner-actions/coordination/{START_HERE.md,ACTIVE.md,collisions.json}` and RIOS charter before new edits; claim nonoverlapping paths. Independent reviewer must challenge missingness, out-of-model outcomes, timing/lookahead, duplicate ancestry, altered receipts, restart and cross-platform hardlink behavior. Integrations to APEX, ORACLE/PROMETHEUS, DAEDALUS, NEXUS/AION and native Horizon are **proposed only** and must respect subsystem authority. No PC workload, new spending, provider calls, release, deployment, scheduler, broker arming or merging. Hosted CI and reviewer signoff remain pending.