# Memory-telemetry blast radius — 2026-12-02 (Talos / Freebuff)

Follow-up to
[UMBRA_MEMORY_PROBE_QUALIFICATION_20261202.md](UMBRA_MEMORY_PROBE_QUALIFICATION_20261202.md):
where else does the "read `/sys/fs/cgroup` and trust it" assumption live?

## Current main tree

`grep -rlE 'available_ram|MemAvailable|memory\.max|memory\.current|cgroup'` over
`icarus_engine/`, `icarus_plant/`, `tests_engine/` at `main` (`f4a239dc`):
**no matches**. The probe does not exist on `main` — it lives only on the UMBRA
branch (`agent/umbra-parallel-foundation-20261124@06fbb2a3`).

## On the UMBRA branch

| file | role |
|---|---|
| `icarus_engine/umbra_lab/agent_lab.py:105` | `available_ram()` definition (meminfo + cgroup v2 narrowing) |
| `icarus_engine/umbra_lab/agent_lab.py:171` | call inside `run_wave(...)`'s `measure()` |
| `icarus_engine/umbra_lab/campaign.py:74` | call inside `advance(...)` before each wave |
| `icarus_engine/umbra_lab/ollama_review.py` | separate probe (`ctypes`, `os`, `Path`) emitting `available_ram` per wave |

So the blast radius today is small — two call sites in one package, plus
`ollama_review.py`'s own copy of the same idea — but it is the *gate* for both
worker execution paths, and `ollama_review.py` is not covered by the five-file
focused suite that the patch makes green.

## Why this matters beyond UMBRA

The failing case is a **delegated cgroup** (`/sys/fs/cgroup/freebuff/<id>` present
in `/proc/self/cgroup`, unreadable by the uid). That is exactly the shape of CI
runners, container jobs and non-owner sandboxes — i.e. the first place anyone
would want to run these tests. Any lane that copies this pattern (and
`ollama_review.py` already re-implements it) inherits the same hard failure.

## Recommendation (not started)

1. Apply the one-hunk patch from the qualification audit, or decide explicitly to
   stay fail-closed and mark the environment unsupported.
2. Add one regression that simulates the unreadable delegated cgroup (monkeypatch
   `Path.is_dir` / `os.stat` to raise `PermissionError`) rather than relying on
   the host being delegated — that pins the behaviour anywhere.
3. Give `ollama_review.py` the same treatment, or import `available_ram()`
   instead of duplicating the probe, so there is one qualified implementation.
