"""Build and verify a deterministic local Git source export (Git 2.31+, Python 3.10+).

    python tools/source_archive.py build FULL_COMMIT NEW_DIRECTORY --repo .
    python tools/source_archive.py verify FULL_COMMIT DIRECTORY --repo .

The tar honors committed export-ignore rules, Git file modes and the commit timestamp.
Export-subst stays disabled so relative-date and ref placeholders remain stable.
Gitlinks contain no submodule contents. Pin Git when comparing different builders.
Supply a trusted commit independently of the receipt when verifying a release.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import BinaryIO


def _git(repo: Path, *args: str, env: dict[str, str]) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], env=env, stdout=subprocess.PIPE, check=True
    )
    return os.fsdecode(result.stdout).rstrip("\n\r")


def source_receipt(repo: Path, commit: str, output: BinaryIO | None = None) -> dict:
    """Stream Git's canonical tar into a digest, optionally copying it to output."""
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
        raise ValueError("expected a full lowercase Git commit ID")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", TZ="UTC", LC_ALL="C")
    objects = _git(repo, "rev-parse", "--path-format=absolute", "--git-path", "objects", env=env)
    algorithm = _git(repo, "rev-parse", "--show-object-format", env=env)
    with tempfile.TemporaryDirectory() as isolated:
        # A clean bare repository shares only the source object store. Local export
        # attributes, replacement refs, worktree bytes and decorations cannot leak in.
        bare = Path(isolated)
        _git(bare, "init", "--bare", "--quiet", "--template=", "--object-format=" + algorithm, env=env)
        # Git's export-subst permits wall-clock-dependent placeholders such as %cr.
        (bare / "info").mkdir(exist_ok=True)
        (bare / "info" / "attributes").write_text("* -export-subst\n", encoding="ascii")
        env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = json.dumps(objects, ensure_ascii=False)
        if _git(bare, "cat-file", "-t", commit, env=env) != "commit":
            raise ValueError("the requested object must be a commit")
        epoch = int(_git(bare, "show", "-s", "--format=%ct", commit, env=env))
        cmd = ["git", "-C", str(bare), "-c", "core.attributesFile=" + os.devnull,
               "-c", "core.eol=lf", "-c", "tar.umask=0022", "archive", "--format=tar", "--prefix=source/", commit]
        digest = hashlib.sha256()
        size = 0
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, env=env) as proc:
            assert proc.stdout is not None
            try:
                for block in iter(lambda: proc.stdout.read(1024 * 1024), b""):
                    digest.update(block)
                    size += len(block)
                    if output is not None:
                        output.write(block)
            finally:
                proc.stdout.close()
            if proc.wait():
                raise ValueError("git archive did not complete")
    return {"schema": "icarus-source-archive-v1", "commit": commit,
            "source_date_epoch": epoch, "archive": "source.tar", "bytes": size,
            "sha256": digest.hexdigest()}


def build(repo: Path, commit: str, destination: Path) -> dict:
    if destination.exists():
        raise ValueError("choose a new destination directory")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp) / "release"
        staged.mkdir()
        with (staged / "source.tar").open("xb") as output:
            receipt = source_receipt(repo, commit, output)
        (staged / "receipt.json").write_bytes(
            (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode("utf-8")
        )
        staged.rename(destination)
    return receipt


def verify(repo: Path, commit: str, directory: Path) -> dict:
    expected = source_receipt(repo, commit)
    receipt = json.loads((directory / "receipt.json").read_bytes())
    digest = hashlib.sha256()
    size = 0
    with (directory / "source.tar").open("rb") as artifact:
        for block in iter(lambda: artifact.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    if receipt != expected or size != expected["bytes"] or digest.hexdigest() != expected["sha256"]:
        raise ValueError("archive or receipt differs from the pinned Git export")
    return expected


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("build", "verify"))
    parser.add_argument("commit")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--repo", type=Path, default=Path("."))
    args = parser.parse_args()
    try:
        operation = build if args.action == "build" else verify
        print(json.dumps(operation(args.repo, args.commit, args.directory), sort_keys=True))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
