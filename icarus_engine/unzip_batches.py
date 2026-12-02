# Grok (xAI) — 2026-09-22. Whole file.
from __future__ import annotations
import argparse, json, os, subprocess, zipfile, zlib
from pathlib import Path
from icarus_engine.spec import BATCHES, CSV_REPO
from icarus_engine.process_launch import background_kwargs
from icarus_plant.drop import is_candidate_export
from icarus_plant.layout import ensure, plant_root, repo_root

def _run(cmd, cwd=None):
    # Fixed argv list, no shell. The timeout keeps a stalled git transport from
    # pinning the batch ingest forever.
    return subprocess.run(cmd, cwd=cwd, check=True, timeout=600, **background_kwargs())

def fetch_repo(dest: Path):
    dest = Path(dest)
    if str(dest).startswith("-"):
        raise ValueError("repository destination must not look like a git option")
    if (dest / ".git").is_dir():
        _run(["git", "-C", str(dest), "pull", "--ff-only"])
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run(["git", "clone", "--depth", "1", "--", CSV_REPO, str(dest)])
    return dest

def _classify(name: str) -> str:
    if is_candidate_export(name):
        return "candidates"
    upper = name.upper()
    if any(tag in upper for tag in ("CME_", "CBOT_", "COMEX_", "NYMEX_", "COINBASE", "BITSTAMP")):
        return "execution"
    return "candidates"

MAX_ENTRY_BYTES = 512 * 1024 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024 * 1024
ARCHIVE_ERRORS = (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, ValueError,
                  NotImplementedError, RuntimeError, EOFError, zlib.error)


def _extract_entry(zf, info, target: Path, *, max_entry: int, remaining_total: int) -> int:
    """Copy one entry within both budgets, removing any partial target on failure."""
    written = 0
    try:
        with zf.open(info) as src_f, target.open("wb") as out:
            while True:
                chunk = src_f.read(1024 * 1024)
                if not chunk:
                    break
                if written + len(chunk) > max_entry or written + len(chunk) > remaining_total:
                    raise ValueError(
                        f"archive entry {os.path.basename(info.filename)!r} exceeds the extraction budget")
                out.write(chunk)
                written += len(chunk)
    except Exception:
        # A corrupt CRC, unsupported method, or budget failure must not leave a
        # partial target that a later run treats as an existing conflict.
        target.unlink(missing_ok=True)
        raise
    return written


def unzip_batches(src: Path, plant=None):
    paths = ensure(plant)
    root = Path(paths["history/unzipped"])
    exec_dir = root / "execution"
    cand_dir = root / "candidates"
    exec_dir.mkdir(parents=True, exist_ok=True)
    cand_dir.mkdir(parents=True, exist_ok=True)
    report = []
    total_bytes = 0
    for name in BATCHES:
        zpath = src / name
        rec = {"zip": name, "ok": False, "files": 0, "missing": not zpath.is_file(),
               "skipped_existing": 0, "conflicts": [], "error": None}
        if rec["missing"]:
            report.append(rec)
            continue
        try:
            with zipfile.ZipFile(zpath) as zf:
                for info in zf.infolist():
                    if info.is_dir() or not info.filename.lower().endswith(".csv"):
                        continue
                    base = os.path.basename(info.filename)
                    if not base or base.startswith("."):
                        continue
                    if info.file_size > MAX_ENTRY_BYTES or total_bytes + info.file_size > MAX_TOTAL_BYTES:
                        rec["error"] = f"archive entry {base!r} exceeds the extraction budget"
                        break
                    dest_dir = cand_dir if _classify(base) == "candidates" else exec_dir
                    target = dest_dir / base
                    if target.exists():
                        rec["skipped_existing"] += 1
                        if target.stat().st_size != info.file_size:
                            rec["conflicts"].append(base)
                        continue
                    written = _extract_entry(
                        zf, info, target, max_entry=MAX_ENTRY_BYTES,
                        remaining_total=MAX_TOTAL_BYTES - total_bytes)
                    total_bytes += written
                    rec["files"] += 1
            rec["ok"] = rec["error"] is None
        except ARCHIVE_ERRORS as ex:
            # One malformed vendor archive must never abort every later batch;
            # zipfile also raises NotImplementedError/RuntimeError for
            # unsupported methods and encrypted entries.
            rec["error"] = f"{type(ex).__name__}: {ex}"
        report.append(rec)
    return {"source": str(src), "execution": str(exec_dir), "candidates": str(cand_dir),
            "batches": report, "ingested_to_historyhub": False}

def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--src", default="")
    p.add_argument("--plant", default="")
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args(argv)
    plant = args.plant or plant_root()
    if args.src:
        src = Path(args.src)
    else:
        sibling = Path(repo_root()).parent / "multi-level-csv"
        src = sibling if sibling.is_dir() else Path(plant) / "history" / "unzipped" / "_repo"
    if args.fetch or not src.is_dir():
        src = fetch_repo(src)
    print(json.dumps(unzip_batches(src, plant), indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
