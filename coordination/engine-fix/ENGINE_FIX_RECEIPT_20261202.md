# Engine fix receipt — 2026-12-02

Everything here is bound to exact Git objects. No provider call, no credential use, no
`main` push, no merge, no live arming.

## The fix commit

| Field | Value |
|---|---|
| Branch | `talos/engine-sentinel-cached-verdict-20261202` |
| Commit | `e3ff4b79ac24bdaa2e94f9612fce268387ae246f` |
| Parent | `a129dd8702aa7dea9d35755c46a401847fe85435` (Engine `main`) |
| Author / committer | `Talos (Freebuff) <noreply@freebuff.dev>`, 2026-12-02T16:42:52Z |
| Patch | [coordination/patches/engine-sentinel-cached-verdict-20261202.patch](../patches/engine-sentinel-cached-verdict-20261202.patch) |
| Patch sha256 | `ca940817e0a075dbd0ae9f04f84b1b4816554bebdaae5328620cfbd9a4a5a824` |
| Bundle | `coordination/engine-fix/engine-sentinel-e3ff4b79-thin.bundle` |
| Bundle sha256 | `9c90e254ba64064a8c1a6263a91d18b8c8cdfa0de8652b24e728be5799f862c4` |
| Bundle size | 1,612 bytes |

The patch is the exact diff between `a129dd87` and `e3ff4b79`; applying it on `a129dd87`
produces the same tree (`01bf3fa9976c8a5401be3d21e5895195ca80f726`). The bundle contains the
real commit object, so restoring from it preserves `e3ff4b79` byte for byte.

## Why the bundle is thin, not a multi-hundred-MB self-contained pack

A fully self-contained bundle would have to carry every object reachable from `e3ff4b79`:

- Engine `main` has **18,523 commits** (2026-09-19 → 2026-12-02).
- A single checked-out tree of `a129dd87` is **224 MB** in Git objects (49,165 tracked files).
- GitHub rejects any file over 100 MB, and Git 2.43's `git bundle create` cannot record a
  shallow boundary from a shallow repository: bundles made that way declare a "complete
  history" and fail on restore with `Failed to traverse parents`.

So the bundle records exactly one prerequisite, `-a129dd87`, and the fix commit itself. The
prerequisite is Engine `main`, a public commit, so it is durably fetchable. The restore below
was actually executed and checked, not assumed.

## Restore and verification (executed)

```bash
# 1. Public base, exact commit (main is a129dd87 as of this writing)
git clone --depth 1 --no-tags https://github.com/reppiks490/Icarus-engine.git restored
cd restored
# or, with an existing Engine checkout at a129dd87: git checkout a129dd8702aa7dea9d35755c46a401847fe85435

# 2. Apply the bundle
git fetch ../coordination/engine-fix/engine-sentinel-e3ff4b79-thin.bundle \
  'refs/heads/talos/engine-sentinel-cached-verdict-20261202:refs/heads/talos/engine-sentinel-cached-verdict-20261202'
git checkout talos/engine-sentinel-cached-verdict-20261202

# 3. Prove identity
git rev-parse HEAD    # e3ff4b79ac24bdaa2e94f9612fce268387ae246f
git rev-parse HEAD^   # a129dd8702aa7dea9d35755c46a401847fe85435

# 4. Prove behaviour
python -m pytest tests/test_data_sentinel.py tests/test_federated_data_surface.py -q
python -m tools.data_sentinel  # or the code path that builds data_health
```

Recorded result of that exact sequence from a clean clone (run 2026-12-02T17:33Z):

```
BASE=a129dd8702aa7dea9d35755c46a401847fe85435
fetch exit=0
RESTORED=e3ff4b79ac24bdaa2e94f9612fce268387ae246f
PARENT=a129dd8702aa7dea9d35755c46a401847fe85435
26 passed (17 sentinel + 9 federated data surface)
cl_feeds: 20 OK, 34 DEGRADED, 0 feed FAILING
```

A rescanned `tools/data_sentinel.py` on that tree classifies every `cached` Databento feed as
`DEGRADED` ("cached only … root not in CL_DATABENTO_ROOTS") and leaves malformed entries
`FAILING`. The only `FAILING` rows left in the committed health snapshot are the two genuine
workflow failures, `workflow:cl-depth-sweep.yml` (run 46904949788) and
`workflow:databento-depth-research-context.yml` (run 46888343871).

## Owner commands to land it

```bash
# from a checkout on the branch above
git push origin talos/engine-sentinel-cached-verdict-20261202
# open the PR against main, then merge per owner policy
```

If the bundle path is not convenient, the patch is equivalent:

```bash
git checkout -b talos/engine-sentinel-cached-verdict-20261202 a129dd8702aa7dea9d35755c46a401847fe85435
git am coordination/patches/engine-sentinel-cached-verdict-20261202.patch
```

## The single open item

This workspace cannot push to `Icarus-engine`: there is no `gh`, no credential helper, no
`~/.netrc`, `~/.git-credentials` or `~/.config/gh`, and no `GITHUB_TOKEN`/`GH_TOKEN`. Re-checked
once at 17:30Z, unchanged. Only the connected `reppiks490/Icarus` repository is pushable. So
`contents:write` on `Icarus-engine` (or the owner running the commands above) is the one open
item; nothing else is unresolved.
