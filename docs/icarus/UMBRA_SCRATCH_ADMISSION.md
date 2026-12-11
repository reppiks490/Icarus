# Reserve space for offline UMBRA research jobs

Use an existing, dedicated scratch directory shared by your local jobs. Each admission reads
current free bytes and subtracts active reservations and the requested free-space floor. An
admitted job receives an identifier and staging directory in the JSON response.

```text
python -m icarus_engine.umbra_lab.scratch_admission --root SCRATCH reserve 52428800 --keep-free-bytes 104857600
python -m icarus_engine.umbra_lab.scratch_admission --root SCRATCH list
python -m icarus_engine.umbra_lab.scratch_admission --root SCRATCH release RESERVATION_ID
```

Run a job only after it receives `status: reserved`. A deferral exits with status 2 and creates
no staging directory. The queue lock is a SQLite write transaction in `.icarus-scratch.sqlite`.
It serializes storage measurement, reservation, and staging allocation across processes using
the same scratch directory. The Python API exposes the same `reserve`, `reservations`, and
`release` operations.

Move any outputs you intend to retain before release. A nonempty staging directory keeps its
reservation when release fails. A completed reservation persists across process exit. If a
process crashes, use `list --reconcile` to compare the reservation rows with staging directories.
It reports `tracked_without_stage` and `untracked_stages` separately. It does not traverse
symlinks or junctions, inspect staged payloads, or remove anything. Like plain `list`, it can
initialize the queue database on first use. An untracked stage cannot be released by ID;
inspect it manually, retain any needed files, and only then consider cleanup. Release a tracked
stage after inspecting and emptying it. Use the same local filesystem root for all cooperating jobs.

This is cooperative admission, so jobs must honor their estimates. Free space may still
change due to other applications. The queue counts the full estimate for every active job,
even when that job has already written part of its budget. The CLI does not start jobs.
