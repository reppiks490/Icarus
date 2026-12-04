"""Read/write operator CLI for the research-only evolution ledger."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Sequence

from .board import EvolutionBoard
from .contracts import EvolutionProposal


def _load(path: str) -> Any:
    try:
        with Path(path).open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as ex:
        raise ValueError(f"cannot read JSON input {path!r}: {ex}") from ex


def _emit(value: Any) -> None:
    print(json.dumps(value, indent=2, sort_keys=True))


def _board(args: argparse.Namespace) -> EvolutionBoard:
    return EvolutionBoard(args.ledger)


def _init(args: argparse.Namespace) -> int:
    _board(args)
    _emit({"ok": True, "ledger": args.ledger, "execution_authorized": False})
    return 0


def _ingest_proposal(args: argparse.Namespace) -> int:
    proposal = EvolutionProposal.from_dict(_load(args.proposal))
    _emit(_board(args).record(proposal).as_dict())
    return 0


def _ingest_apex(args: argparse.Namespace) -> int:
    envelope = _load(args.input)
    if not isinstance(envelope, dict) or "body" not in envelope or "result" not in envelope:
        raise ValueError("APEX input must contain body and result objects")
    decision = _board(args).ingest_apex(
        envelope["body"],
        envelope["result"],
        source_revision=args.source_revision,
        created_at=args.created_at,
    )
    _emit(decision.as_dict())
    return 0


def _ingest_ascendancy(args: argparse.Namespace) -> int:
    decision = _board(args).ingest_ascendancy(
        _load(args.input),
        source_revision=args.source_revision,
        created_at=args.created_at,
    )
    _emit(decision.as_dict())
    return 0


def _ingest_mcp(args: argparse.Namespace) -> int:
    decision = _board(args).ingest_mcp_event(
        _load(args.input),
        created_at=args.created_at,
    )
    _emit(decision.as_dict())
    return 0


def _refresh(args: argparse.Namespace) -> int:
    _emit([decision.as_dict() for decision in _board(args).refresh()])
    return 0


def _snapshot(args: argparse.Namespace) -> int:
    _emit(_board(args).snapshot().as_dict())
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m icarus_engine.evolution",
        description="Research-only ICARUS whole-system evolution ledger",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    def add_common(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--ledger", required=True, help="path to the append-only SQLite ledger")

    init = commands.add_parser("init", help="initialize the ledger schema")
    add_common(init)
    init.set_defaults(func=_init)

    proposal = commands.add_parser("ingest-proposal", help="ingest a canonical proposal JSON object")
    add_common(proposal)
    proposal.add_argument("proposal", help="proposal JSON file")
    proposal.set_defaults(func=_ingest_proposal)

    apex = commands.add_parser("ingest-apex", help="ingest an APEX body/result envelope")
    add_common(apex)
    apex.add_argument("input", help="JSON file with body and result")
    apex.add_argument("--source-revision", required=True)
    apex.add_argument("--created-at", type=int)
    apex.set_defaults(func=_ingest_apex)

    ascendancy = commands.add_parser("ingest-ascendancy", help="ingest an ASCENDANCY action")
    add_common(ascendancy)
    ascendancy.add_argument("input", help="ASCENDANCY action JSON file")
    ascendancy.add_argument("--source-revision", required=True)
    ascendancy.add_argument("--created-at", type=int)
    ascendancy.set_defaults(func=_ingest_ascendancy)

    mcp = commands.add_parser("ingest-mcp", help="ingest a repository MCP evolution receipt")
    add_common(mcp)
    mcp.add_argument("input", help="MCP event JSON file")
    mcp.add_argument("--created-at", type=int)
    mcp.set_defaults(func=_ingest_mcp)

    refresh = commands.add_parser("refresh", help="re-evaluate all proposals in dependency order")
    add_common(refresh)
    refresh.set_defaults(func=_refresh)

    snapshot = commands.add_parser("snapshot", help="print the read-only cross-lane frontier")
    add_common(snapshot)
    snapshot.set_defaults(func=_snapshot)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (KeyError, OSError, TypeError, ValueError, sqlite3.Error) as ex:
        print(f"evolution: {type(ex).__name__}: {ex}", file=sys.stderr)
        return 2


__all__ = ["build_parser", "main"]