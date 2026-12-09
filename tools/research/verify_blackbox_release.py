"""Verify the pinned Oracle and Atlas research releases from local checkouts.

Usage: python tools/research/verify_blackbox_release.py --oracle ORACLE_DIR --icarus ICARUS_DIR

The JSON report describes a regenerated export, replayed parent/child receipts,
and a read-only archived audit. Exit 0 means all three checks passed. The
source checkout may use CRLF; raw output equality is reported separately.
"""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path


ORACLE_REVISION = "cb897e02072a94ff6a847f1d84d229b33d190585"
ATLAS_REVISION = "d4df5cd032ec3e68599efc09d8a2d84fe9996390"
SOURCE_SHA256 = {
    "code/phase20.py": "55ed4205648f99b26f4e6e5c963a0f1eaf1158825aa49a085cda62a69aa6a7aa",
    "code/phase22_benchmark.py": "2353521de0e8b9bff2413b39d085e157937c3ed607d214bd84ff5388202beb41",
    "code/phase22_dashboard.py": "c3890460d88f8bfc3baa278ccdc6a6bdbeb69b5ab6f8f9aaf6a7c4dea6ad4276",
    "docs/PHASE22_SESSIONS.csv": "1c63fd4c2c7b049ce4efe37c081d9ec04b45dc3e491d26db3371ff3923aff4e1",
}
REPLAY_SHA256 = {
    "icarus_engine/blackbox.py": "d86995031cb0d32e5692465d54925adeb493637a2544050a4231985b1a277ae4",
    "icarus_engine/blackbox_horizon.py": "b253cbb74349f968a0a2872c9c27b41ab8addf3c85660b01d0e4f8d22d6f2301",
}
ORACLE_SHA256 = "af388e65de28dbc02b7f68dde5d8e46b493f44bd20315345cb304ae4d05acc34"
BASE_SHA256 = "06d627d0fb2cffced5a9b19c8de4aa0630dc0860e2cec2a9032f47ad8957c553"
HORIZON_SHA256 = "10cc3080ff047be3cf6fa6cbc1423bbc8623b8877fd91c3827dc082586bd8316"
RIOS_SHA256 = "388869173f456dc7466b7a0c4f656e219e2ed138c04c4b1c956827c8af71ffc6"
MAX_BYTES = 65_536


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_release(root, relative):
    try:
        with (root / relative).open("rb") as source:
            data = source.read(MAX_BYTES + 1)
    except FileNotFoundError:
        raise FileNotFoundError(relative) from None
    if len(data) > MAX_BYTES:
        raise ValueError(f"{relative} exceeds {MAX_BYTES} bytes")
    return data


def pinned(root, relative, expected):
    data = read_release(root, relative).replace(b"\r\n", b"\n")
    actual = sha256(data)
    if actual != expected:
        raise ValueError(f"{relative} SHA-256 {actual} differs from expected {expected}")
    return data


def run_pinned(root, source_pins, launch):
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        for relative, digest in source_pins.items():
            data = pinned(root, relative, digest)
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        process = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", launch],
            cwd=stage, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
        )
        if process.returncode:
            raise RuntimeError(f"pinned producer exited {process.returncode}")
    return process.stdout


def compare_oracle(oracle, assets):
    package = read_release(assets, "oracle-phase22-summary.json")
    generated = run_pinned(oracle, SOURCE_SHA256, (
        "import runpy, sys; sys.path.append('code'); "
        "sys.stdout.reconfigure(encoding='utf-8', newline='\\n'); "
        "runpy.run_path('code/phase22_dashboard.py', run_name='__main__')"
    ))
    equal_bytes = generated == package
    matched = sha256(generated) == ORACLE_SHA256 and generated == package.replace(b"\r\n", b"\n")
    return {
        "status": "verified" if matched else "mismatch",
        "mode": "regenerated", "exact_bytes": equal_bytes,
        "generated_bytes": len(generated), "generated_sha256": sha256(generated),
        "package_bytes": len(package), "package_raw_sha256": sha256(package),
        "expected_lf_sha256": ORACLE_SHA256,
    }


def receipt(assets, name, expected, id_key="receipt_id"):
    data = json.loads(pinned(assets, name, expected))
    payload = {k: v for k, v in data.items() if k != id_key}
    content = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if sha256(content.encode("utf-8")) != data[id_key]:
        raise ValueError(f"{name} content identity differs")
    return data


def check_parent(assets, child, mode, parent_id):
    base = receipt(assets, "blackbox-release.json", BASE_SHA256)
    if parent_id != base["receipt_id"]:
        raise ValueError("parent receipt identity differs")
    return {"status": "verified", "mode": mode, "id": child, "parent_receipt_id": parent_id}


def check_horizon(assets):
    child = receipt(assets, "blackbox-horizon-release.json", HORIZON_SHA256)
    result = check_parent(assets, child["receipt_id"], "regenerated",
                          child["source_transfer"]["parent_receipt_id"])
    raw = run_pinned(assets.parent, REPLAY_SHA256, (
        "import json, sys; sys.path.append('.'); "
        "from icarus_engine.blackbox import demo_receipt; "
        "from icarus_engine.blackbox_horizon import horizon_demo; "
        "print(json.dumps([demo_receipt(), horizon_demo()], sort_keys=True, separators=(',', ':')))"
    ))
    parent = receipt(assets, "blackbox-release.json", BASE_SHA256)
    canonical = json.dumps([parent, child], sort_keys=True, separators=(",", ":"), allow_nan=False)
    if raw.rstrip(b"\r\n") != canonical.encode("ascii"):
        raise ValueError("regenerated Blackbox or Horizon receipt differs from package")
    return result


def read_rios(assets):
    audit = receipt(assets, "blackbox-rios-audit.json", RIOS_SHA256, "audit_id")
    result = check_parent(assets, audit["audit_id"], "archive_read", audit["parent_receipt_id"])
    result["historical_verdict"] = audit["result"]["verdict"]
    return result


def observe(operation, *args):
    try:
        return operation(*args)
    except FileNotFoundError as exc:
        return {"status": "missing", "detail": str(exc)}
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        return {"status": "failed", "detail": str(exc)}


def verify(oracle, icarus):
    assets = icarus / "icarus_engine"
    checks = {
        "oracle": observe(compare_oracle, oracle, assets),
        "horizon": observe(check_horizon, assets),
        "rios": observe(read_rios, assets),
    }
    return {
        "schema": "icarus-research-release-check-v1",
        "reference_revisions": {"oracle": ORACLE_REVISION, "icarus": ATLAS_REVISION},
        "passed": all(item["status"] == "verified" for item in checks.values()),
        "checks": checks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--oracle", type=Path, required=True, help="local Oracle source root")
    parser.add_argument("--icarus", type=Path, required=True, help="local Atlas source root")
    args = parser.parse_args()
    report = verify(args.oracle, args.icarus)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
