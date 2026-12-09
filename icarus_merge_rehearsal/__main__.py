"""Offline CLI: python -m icarus_merge_rehearsal --repo LOCAL --manifest JSON."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import ConfigError, rehearse


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Source-only ICARUS Git merge rehearsal; never deploys or executes target code")
    parser.add_argument("--repo", required=True, type=Path, help="existing LOCAL Git repository; never a remote URL")
    parser.add_argument("--manifest", required=True, type=Path, help="JSON manifest containing exact commit SHAs and assertions")
    parser.add_argument("--max-blob-bytes", type=int, default=1048576)
    args = parser.parse_args(argv)
    try:
        if args.manifest.is_symlink() or not args.manifest.is_file():
            raise ConfigError("manifest must be a regular local JSON file, not a symlink")
        if args.manifest.stat().st_size > 65536:
            raise ConfigError("manifest exceeds 64 KiB")
        raw = json.loads(args.manifest.read_text(encoding="utf-8"))
        result = rehearse(args.repo, raw, max_blob_bytes=args.max_blob_bytes, require_assertions=True)
    except (ConfigError, ValueError, OSError, UnicodeError, json.JSONDecodeError) as error:
        # Avoid repeating untrusted manifest content, source paths, or provider data.
        print(json.dumps({"error": type(error).__name__, "status": "INVALID_INPUT"}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
