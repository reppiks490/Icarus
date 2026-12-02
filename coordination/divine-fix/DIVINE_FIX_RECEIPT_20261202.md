# divine-providence — loopback credential guard fix (durable artifact)

Repo: `reppiks490/divine-providence` (public, default `main`, **not pushable from this sandbox** — the only
repo with workspace write credentials is `reppiks490/Icarus`, which is why this fix travels as an artifact instead
of a branch, exactly like the Engine sentinel fix).

## What the defect is
`src/divine_providence/engine.py` attaches the engine bearer credential to any URL, including a caller-supplied
proxy or a plaintext `http://` non-loopback target. PR #61 `d8b49aee` ("Keep engine bearer credentials on verified
loopback transport") fixes it: credentials are only sent to `http(s)://127.0.0.1`, `[[::1]]` or `localhost`, and
plain `https://` origins; anything else (proxy, other host, plain http) is rejected before headers are built.
The PR is a draft and unmerged, so the fix does not exist on `main` — this artifact is what makes it landable and
recoverable.

## Artifacts (committed, published on the coordination branch)
| artifact | path | sha256 | size |
|---|---|---|---|
| patch | `coordination/divine-fix/divine-loopback-guard-20261202.patch` | `f10ba5ae0914334b2689f926555e1c9126d9d40a228c937f9e1712011a9e4268` | 2.3 KB |
| thin bundle | `coordination/divine-fix/divine-loopback-guard-d8b49aee.bundle` | `82e650f6933463c9373a4b41fa579df50f43ee9f9fd1cc75c82e3caad45396d1` | 2,676 B |

- Fix commit (branch ref inside the bundle): `talos/engine-loopback-credential-guard-20261202`
  = `d8b49aee67c4526877663bf309ab25693af71afa`, parent `c7d57c3c9b7089ec834beaa180d4087481b05d60` (public `main`).
- Diff: `src/divine_providence/engine.py` +27, `tests/test_engine_transport_guard.py` +98, `tests/test_hub.py` 3±.
- Bundle header re-creates both prerequisites, so it is a thin bundle whose single prerequisite is the public
  `main` commit `c7d57c3c9` (same technique as the Engine fix: a self-contained pack is impossible for these repos,
  and the prerequisite is a durable public commit).

## Owner commands (exact)
```
git clone --depth 1 https://github.com/reppiks490/divine-providence.git
cd divine-providence                                    # HEAD = c7d57c3c9 (main)
git fetch ../divine-loopback-guard-d8b49aee.bundle \
  'refs/heads/talos/engine-loopback-credential-guard-20261202:refs/heads/fix'
git checkout fix                                        # HEAD = d8b49aee, parent c7d57c3c9
git push origin fix:talos/engine-loopback-credential-guard-20261202
# then create/undraft the PR for that branch (or push onto PR #61's head branch)
```
Patch route (no bundle): `git checkout c7d57c3c9 && git am ../divine-loopback-guard-20261202.patch`.

## Executed restore proof (published bytes, not the sandbox)
```
$ curl -fsSL -O .../coordination/divine-fix/divine-loopback-guard-d8b49aee.bundle
82e650f6933463c9373a4b41fa579df50f43ee9f9fd1cc75c82e3caad45396d1  divine-loopback-guard-d8b49aee.bundle
$ git clone -q --depth 1 --no-tags https://github.com/reppiks490/divine-providence.git divfresh
$ cd divfresh && git rev-parse HEAD
c7d57c3c9b7089ec834beaa180d4087481b05d60
$ git fetch ../divine-loopback-guard-d8b49aee.bundle 'refs/heads/talos/engine-loopback-credential-guard-20261202:refs/heads/fix'; echo $?
0
$ git checkout fix && git rev-parse HEAD && git rev-parse HEAD^
d8b49aee67c4526877663bf309ab25693af71afa
c7d57c3c9b7089ec834beaa180d4087481b05d60
$ PYTHONPATH=.:src python -m pytest -q tests/test_engine_transport_guard.py
12 passed
```
Patch pre-check: `git apply --check` of the published patch against the clone at `c7d57c3c9` succeeds (on the
fix branch it is already applied, which is why an extra check there reports "already exists"/"does not apply").

## Open item
Owner-facing item remains the Engine write credential (`contents:write` on `reppiks490/Icarus-engine`); this
divine-providence fix needs no workspace credential — it is already durable, the owner only has to run the push/PR
commands above (or copy the branch from the bundle).
