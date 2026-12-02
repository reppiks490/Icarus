# Engine sentinel fix — durable artifact and executed restore proof (2026-12-02)

Repo: `reppiks490/Icarus-engine` (public, default `main`, **not pushable from this sandbox**: the only repo with
workspace write credentials is `reppiks490/Icarus`, and the credential re-check this turn is unchanged).

## Fix (rebased onto the current main tip)

Engine `main` advanced from `a129dd8702aa7dea9d35755c46a401847fe85435` (`[CL] federation health verdict change
[skip ci]`, 16:14Z) to `6106901914cddc7aae54a831b0b03517913e8b0b` (`automation: v3 watchdog reconciliation
20261202T174303Z [skip ci]`), 167 files of automation-intelligence data, none touching the sentinel. The patch still
applies cleanly to the new tip, so the fix was re-created on top of it rather than citing a stale prerequisite.

| artifact | path | sha256 | size |
|---|---|---|---|
| fix commit (`talos/engine-sentinel-cached-verdict-20261202-v2`) | in bundle below | `26d3824589ca534b31b227ba5f79f108b5f66faf` | — |
| fix parent | current `main` | `6106901914cddc7aae54a831b0b03517913e8b0b` | — |
| thin bundle (current) | `coordination/engine-fix/engine-sentinel-26d38245-thin.bundle` | `74f6a788be1009cca00d4d0843ff1b83c2ac4f8b385ddef58413cb0eda9f822e` | 1,542 B |
| patch | `coordination/patches/engine-sentinel-cached-verdict-20261202.patch` | `ca940817e0a075dbd0ae9f04f84b1b4816554bebdaae5328620cfbd9a4a5a824` | 2.2 KB |
| earlier bundle (superseded) | `coordination/engine-fix/engine-sentinel-e3ff4b79-thin.bundle` | `9c90e254ba64064a8c1a6263a91d18b8c8cdfa0de8652b24e728be5799f862c4` | 1,612 B |

The earlier bundle remains valid: its prerequisite `a129dd87` is a merged public commit, so it restores with
`git fetch --depth 1 origin a129dd87` even though it is no longer the tip. The current bundle needs no such step.

Why the bundle is thin: a self-contained Engine bundle is impossible. `main` has 18,523 commits; one `a129dd87`
tree is 224 MB of Git objects across 49,165 files; GitHub rejects files over 100 MB; and Git 2.43 cannot record a
shallow boundary in a bundle (such bundles claim a complete history and fail restore with
`Failed to traverse parents`). The single declared prerequisite is a durable public commit.

## What the defect was

`tools/data_sentinel.py:cl_feeds` mapped `status: "cached"` to `FAILING`, so 34 cached Databento-depth feeds (out of
36 feed failures) were reported as failing collections although their evidence bytes exist. Cached evidence is a bounded
configuration gap (`CL_DATABENTO_ROOTS` excludes the live root), i.e. `DEGRADED`, not a failed collection. The fix
classifies `cached` as `DEGRADED`, keeps genuine errors `FAILING`, and adds the regression test
`tests/test_data_sentinel.py` coverage plus `tests/test_federated_data_surface.py`.

## Owner commands (exact)

```
git clone --depth 1 https://github.com/reppiks490/Icarus-engine.git
cd Icarus-engine                                   # HEAD = 61069019 (main)
git fetch ../engine-sentinel-26d38245-thin.bundle \
  'refs/heads/talos/engine-sentinel-cached-verdict-20261202-v2:refs/heads/fix'
git checkout fix                                   # HEAD = 26d38245, parent 61069019
git push origin fix:talos/engine-sentinel-cached-verdict-20261202
# then open/refresh the PR against main
```
Patch route: `git checkout 61069019 && git am ../engine-sentinel-cached-verdict-20261202.patch`.

## Executed restore proof (published bytes)

```
$ curl -fsSL -O .../coordination/engine-fix/engine-sentinel-26d38245-thin.bundle
74f6a788be1009cca00d4d0843ff1b83c2ac4f8b385ddef58413cb0eda9f822e  engine-sentinel-26d38245-thin.bundle
$ git clone -q --depth 1 --no-tags https://github.com/reppiks490/Icarus-engine.git engrestore
BASE=6106901914cddc7aae54a831b0b03517913e8b0b
$ git fetch '../engine-sentinel-26d38245-thin.bundle' \
    'refs/heads/talos/engine-sentinel-cached-verdict-20261202-v2:refs/heads/fix'; echo $?
0
$ git checkout fix && git rev-parse HEAD && git rev-parse HEAD^
26d3824589ca534b31b227ba5f79f108b5f66faf
6106901914cddc7aae54a831b0b03517913e8b0b
$ python -m pytest -q tests/test_data_sentinel.py tests/test_federated_data_surface.py
26 passed
$ python -c "cl_feeds(Path('.'), now)"
{'OK': 20, 'DEGRADED': 34}, feed FAILING rows: []
```

## Open item

`contents:write` on `reppiks490/Icarus-engine` — the only unresolved owner-facing item. No other item needs an
exception: the Engine fix and the divine-providence fix (see `coordination/divine-fix/`) are both committed artifacts
with executed restores from published bytes.
