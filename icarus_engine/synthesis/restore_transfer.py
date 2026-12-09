"""Opt-in offline restore of content-addressed ICARUS Synthesis sources.
Never runs during import/startup/CI; no external access or dependencies.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import zlib

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE_DIR = ROOT / "icarus_engine" / "synthesis"
EXPECTED_ENCODED_SHA256 = "4090189087c2075ba8596d490ce1518ffa3eceb7041fa490cb9d0c3bd856eaed"
EXPECTED = {
    "icarus_engine/synthesis/__init__.py": (331, "8995018f4e2830495abaf9653f72a4ae1601fa7c1378aea6f98c187af210d83f"),
    "icarus_engine/synthesis/kernel.py": (8099, "49ef14dfaed492b9bd857501400866a0cd1f10e357bc40719e4ad83cf41fe70c"),
    "icarus_engine/synthesis/challenge.py": (15844, "1420388f30d82bb5772320e69bd5becd725b9320122dcf07a7c4bfe15d47303e"),
    "icarus_engine/synthesis/__main__.py": (1600, "7ebf999e4d5c105d152c9ff49f49ae7c700ef2185602e9d592ccec105503dab9"),
    "tests_engine/test_synthesis_slice.py": (16917, "4bfe9d8787e0f887343ef37c01001aec734b5ff2efd15ac0a1473c332aa1a3ae"),
    "docs/superpowers/specs/2026-12-09-synthesis-instrumentation-design.md": (7152, "d4a391aa1b97ccce1c60bf4bea164607a8ee89819800928f9bcef2235863414a"),
    "docs/superpowers/plans/2026-12-09-synthesis-instrumentation.md": (7013, "1d2e227a35a8690586d9a1f7f924666c56f97eb33178e60f114898174f932729"),
    "docs/icarus/SYNTHESIS_HANDOFF.md": (9346, "d55ec84fb26c9f917585c292d937cb10ab711ca804f7fdad51bb77d0b12b73de"),
    "docs/icarus/SYNTHESIS_RESEARCH.md": (7455, "6fd21367f3ecaf3665d6b2480e6d6f7af98dbd3f4216868b1a0e74cfd9519e3a"),
    "docs/icarus/fixtures/synthesis-r1-synthetic.json": (3925, "638b3a1a38047487d4d8ac69497dff16bc7ec149d14ccc96a8f8d1901e6b1fff"),
}


def recover(*, restore: bool = False) -> dict[str, str]:
    chunks = []
    for i in range(8):
        path = ARCHIVE_DIR / f"_transfer{i:02}.b64"
        data = path.read_bytes()
        if len(data) != 4247:
            raise ValueError(f"invalid transfer segment {i} length")
        chunks.append(data)
    encoded = b"".join(chunks)
    if hashlib.sha256(encoded).hexdigest() != EXPECTED_ENCODED_SHA256:
        raise ValueError("content-addressed compressed archive mismatch")
    binary = base64.b64decode(encoded, validate=True)
    inflater = zlib.decompressobj(wbits=-15)
    raw = inflater.decompress(binary, 80743)
    if (len(raw) != 80742 or inflater.unconsumed_tail
            or not inflater.eof or inflater.unused_data):
        raise ValueError("decoded archive length or termination mismatch")
    files = json.loads(raw.decode("ascii"))
    if set(files) != set(EXPECTED):
        raise ValueError("unexpected archive file inventory")
    result = {}
    for rel, (size, digest) in EXPECTED.items():
        value = files[rel]
        if not isinstance(value, str):
            raise ValueError(f"invalid file payload: {rel}")
        contents = value.encode("utf-8")
        if len(contents) != size or hashlib.sha256(contents).hexdigest() != digest:
            raise ValueError(f"archive file mismatch: {rel}")
        dest = ROOT / rel
        if dest.exists() and dest.read_bytes() != contents:
            raise FileExistsError(f"refusing to overwrite different source: {rel}")
        result[rel] = "already present" if dest.exists() else ("restored" if restore else "missing (dry run)")
    if restore:
        for rel in EXPECTED:
            dest = ROOT / rel
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as output:
                    output.write(files[rel].encode("utf-8"))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restore", action="store_true", help="write missing validated files")
    args = parser.parse_args()
    print(json.dumps(recover(restore=args.restore), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
