"""Packet assembly, rendering and the read-only integration-audit CLI."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from ..canonical import CanonicalizationError, load_json, sha256_digest
from .index import build_index
from .refs import check_refs, snapshot_refs
from .records import (
    DEFAULT_MIRROR,
    ROLES,
    SCHEMA_VERSION,
    _stamp,
    authority_declarations,
    load_mirror,
    mirror_warnings,
    session_has_evidence,
    session_is_terminal,
    validate_mirror,
)
from .reservations import compile_reservations, find_conflicts
from .roles import role_receipts

def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _reproduction_matches(item: Mapping[str, Any]) -> bool:
    """Derive the verdict from the numbers; an evidence-free row is unverified."""
    if item.get("matches") is False:
        return False
    if item.get("exit_code") not in (0, None):
        return False
    numbers = [item.get(key) for key in ("passed", "expected_passed", "failed")]
    if not any(_is_count(value) for value in numbers):
        return False
    if _is_count(item.get("failed")) and item["failed"] > 0:
        return False
    passed, expected = item.get("passed"), item.get("expected_passed")
    # A bare passed count with no expectation is not a verdict; require both.
    if not (_is_count(passed) and _is_count(expected)):
        return False
    return passed == expected


def _reproduction_verdict(item: Mapping[str, Any], matched: bool) -> str:
    if matched:
        return "verified"
    # Without both counts there is nothing to compare, however many other
    # numbers the row carries.
    if not (_is_count(item.get("passed")) and _is_count(item.get("expected_passed"))):
        return "unverifiable"
    return "mismatch"


def audit(
    mirror: str | Path | Iterable[str | Path] = DEFAULT_MIRROR,
    *,
    roles: Iterable[str] = ROLES,
    reproduction: Iterable[Mapping[str, Any]] = (),
    now: datetime | None = None,
    heads: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Produce the integration packet: compatibility, conflicts, roles, reproduction."""
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    loaded = load_mirror(mirror)
    errors = validate_mirror(loaded)
    rows = compile_reservations(loaded, moment)
    conflicts = find_conflicts(rows)
    # The live view is necessarily empty once every lane is terminal, so the
    # lifetime scan repeats the check over every target a session ever declared.
    lifetime = find_conflicts(rows, lifetime=True)
    warnings = mirror_warnings(loaded)
    authority = authority_declarations(loaded)
    role_view = role_receipts(loaded, roles)
    assurance = [entry for entry in role_view.values() if entry["status"] == "ABSENT"]
    events_by_session: dict[str, list[Mapping[str, Any]]] = {}
    for item in loaded["events"]:
        doc = item.get("doc") or {}
        sid = doc.get("session_id")
        if isinstance(sid, str):
            events_by_session.setdefault(sid, []).append(doc)
    # A lane past its stale window with no terminal record is abandoned work. The
    # check uses the session's own event stream and summary, never its role name:
    # a finished lane is finished even when no campaign role matches its id.
    def _events(sid: str) -> list[Mapping[str, Any]]:
        return events_by_session.get(sid, [])

    def _summary(sid: str) -> Mapping[str, Any] | None:
        return loaded["summaries"].get(sid)

    incomplete = [
        row["session_id"]
        for row in rows
        if row.get("stale")
        and not session_is_terminal(_events(row["session_id"]), _summary(row["session_id"]))
    ]
    # A terminal record with no evidence anywhere is a completion claim, not a
    # receipt; a blocked summary is honest but not a clean finish. Both need the
    # lead's attention and neither may read as a green audit.
    unevidenced = [
        row["session_id"]
        for row in rows
        if session_is_terminal(_events(row["session_id"]), _summary(row["session_id"]))
        and not session_has_evidence(_events(row["session_id"]), _summary(row["session_id"]))
    ]
    blocked = [
        row["session_id"]
        for row in rows
        if (_summary(row["session_id"]) or {}).get("result") == "blocked"
    ]
    reproduction_rows = []
    for item in reproduction:
        row = dict(item)
        row["derived_matches"] = _reproduction_matches(item)
        row["verdict"] = _reproduction_verdict(item, row["derived_matches"])
        reproduction_rows.append(row)
    mismatched = [item for item in reproduction_rows if not item["derived_matches"]]

    counts = loaded["counts"]
    if counts["sessions"] == 0 and counts["events"] == 0 and not errors:
        compatibility = "EMPTY"
    elif counts["sessions"] == 0 or counts["events"] == 0:
        # Identity without activity, or activity without identity: readable in
        # shape but no evidence chain, so never absent and never valid.
        compatibility = "UNREADABLE"
    elif errors:
        compatibility = "INVALID"
    else:
        compatibility = "VALID"

    packet = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": moment.isoformat().replace("+00:00", "Z"),
        "mirror": {
            "root": loaded["root"],
            "roots": loaded["roots"],
            "record_digest": loaded["record_digest"],
            "counts": loaded["counts"],
        },
        "compatibility": {
            "status": compatibility,
            "errors": errors,
            "warnings": warnings,
            "checked": [
                "session/event/summary schema identifiers",
                "timezone-bearing timestamps",
                "relative coordination paths",
                "repository-qualified targets",
                "unique event ids per session",
                "summary/session agreement",
                "terminal-only orphan events",
            ],
        },
        "sessions": rows,
        "conflicts": {
            "status": "OPEN" if conflicts else "CLEAR",
            "items": conflicts,
            "lifetime_status": "OVERLAP" if lifetime else "CLEAR",
            "lifetime_items": lifetime,
            "note": (
                "status covers live reservations; once every lane is terminal it is "
                "necessarily CLEAR, so lifetime_items is the non-overlap check that "
                "can still fail."
            ),
        },
        "roles": role_view,
        "role_gaps": [entry["role"] for entry in assurance],
        "incomplete_sessions": incomplete,
        "unevidenced_sessions": unevidenced,
        "blocked_sessions": blocked,
        "authority_violations": authority,
        "reproduction": reproduction_rows,
        "reproduction_failures": mismatched,
        "execution_authorized": False,
        "note": (
            "Read-only integration audit of a local coordination mirror. A VALID, "
            "CLEAR result does not authorize execution, merge or publication, and it "
            "does not substitute for the canonical bus compile."
        ),
    }
    if heads is not None:
        # The external head snapshot belongs in the machine artifact, not only in
        # the Markdown, so a reader of the receipt can see what "current" meant.
        packet["heads"] = dict(heads)
    packet["packet_digest"] = sha256_digest(packet)
    return packet

def _print_packet(packet: Mapping[str, Any], fmt: str) -> None:
    if fmt == "json":
        print(json.dumps(packet, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False))
        return
    mirror = packet["mirror"]
    print(f"mirror      {' + '.join(mirror.get('roots') or [mirror['root']])}")
    print(f"digest      {mirror['record_digest'][:23]}...")
    print(f"records     sessions={mirror['counts']['sessions']} events={mirror['counts']['events']} "
          f"summaries={mirror['counts']['summaries']}")
    print(f"compatible  {packet['compatibility']['status']}")
    for error in packet["compatibility"]["errors"]:
        print(f"  - {error}")
    for warning in packet["compatibility"].get("warnings") or []:
        print(f"  ! {warning}")
    conflicts = packet["conflicts"]
    print(f"conflicts   live={conflicts['status']} lifetime={conflicts['lifetime_status']}")
    for item in conflicts["items"] + conflicts["lifetime_items"]:
        print(f"  - {item['sessions'][0]} vs {item['sessions'][1]} "
              f"({item['repo']}): {item['path_pairs']}")
    for role, entry in packet["roles"].items():
        handoffs = f"; {len(entry['handoffs'])} handoff(s)" if entry.get("handoffs") else ""
        print(f"role {role:<12} {entry['status']:<8} {entry['detail']}{handoffs}")
    for sid in packet.get("incomplete_sessions") or []:
        print(f"incomplete  {sid} is past its stale window with no terminal record")
    for sid in packet.get("unevidenced_sessions") or []:
        print(f"unevidenced {sid} is terminal but published no verification evidence")
    for sid in packet.get("blocked_sessions") or []:
        print(f"blocked     {sid} closed with a blocked summary, not a clean finish")
    for violation in packet.get("authority_violations") or []:
        print(f"authority   {violation['record']} declares execution_authorized={violation['value']!r}")
    if packet["reproduction"]:
        print("reproduction")
        for item in packet["reproduction"]:
            print(f"  - {item.get('claim')}: passed={item.get('passed')} "
                  f"expected={item.get('expected_passed')} verdict={item.get('verdict')} "
                  f"(claimed matches={item.get('matches')})")
    print(f"execution_authorized={packet['execution_authorized']}")


def _mirrors(args: argparse.Namespace) -> list[str]:
    roots = getattr(args, "mirror", None) or [DEFAULT_MIRROR]
    return list(roots)


def parse_now(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    return _stamp(value, "--now")


def cmd_validate(args: argparse.Namespace) -> int:
    loaded = load_mirror(_mirrors(args))
    errors = validate_mirror(loaded)
    counts = loaded["counts"]
    valid = not errors and counts["sessions"] > 0 and counts["events"] > 0
    print(json.dumps({
        "valid": valid,
        "counts": counts,
        "record_digest": loaded["record_digest"],
        "errors": errors,
        "warnings": mirror_warnings(loaded),
    }, sort_keys=True, indent=2))
    return 0 if valid else 1


def cmd_reservations(args: argparse.Namespace) -> int:
    loaded = load_mirror(_mirrors(args))
    rows = compile_reservations(loaded, parse_now(args.now))
    print(json.dumps(rows, sort_keys=True, indent=2))
    return 0


def cmd_conflicts(args: argparse.Namespace) -> int:
    loaded = load_mirror(_mirrors(args))
    rows = compile_reservations(loaded, parse_now(args.now))
    conflicts = find_conflicts(rows)
    lifetime = find_conflicts(rows, lifetime=True)
    print(json.dumps({
        "status": "OPEN" if conflicts else "CLEAR",
        "items": conflicts,
        "lifetime_status": "OVERLAP" if lifetime else "CLEAR",
        "lifetime_items": lifetime,
    }, sort_keys=True, indent=2))
    # The live view is empty once every lane is terminal; the exit code must
    # still fail on a lifetime overlap or CI would pass over real overlap.
    return 1 if (conflicts or lifetime) else 0


def cmd_index(args: argparse.Namespace) -> int:
    index = build_index(_mirrors(args))
    payload = json.dumps(index, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(payload, encoding="utf-8")
        print(f"wrote {target} ({len(index['sessions'])} sessions, {len(index['events'])} events)")
    else:
        print(payload, end="")
    return 0


def cmd_refs(args: argparse.Namespace) -> int:
    if args.check:
        document = load_json(Path(args.check))
        if not isinstance(document, dict):
            raise ValueError("--check must contain a JSON object")
        problems = check_refs(Path("."), document, args.base)
        print(json.dumps({
            "ok": not problems,
            "check": args.check,
            "issues": problems,
        }, sort_keys=True, indent=2))
        return 1 if problems else 0
    snapshot = snapshot_refs(Path("."), args.base or "HEAD")
    payload = json.dumps(snapshot, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(payload, encoding="utf-8")
        print(f"wrote {target} ({snapshot['outside_head']['commits']} outside HEAD)")
    else:
        print(payload, end="")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    reproduction: list[Mapping[str, Any]] = []
    if args.reproduction:
        value = load_json(Path(args.reproduction))
        if not isinstance(value, list):
            raise ValueError("--reproduction must contain a JSON array")
        reproduction = value
    heads = None
    if args.heads:
        value = load_json(Path(args.heads))
        if not isinstance(value, dict):
            raise ValueError("--heads must contain a JSON object")
        heads = value
    packet = audit(
        _mirrors(args),
        reproduction=reproduction,
        now=parse_now(args.now),
        heads=heads,
    )
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(packet, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    _print_packet(packet, args.format)
    # The exit status must reflect every check the packet prints, not just schema
    # compatibility: a live conflict, a lifetime overlap, a failed reproduction,
    # a reservation written only as ``paths`` (which the lifetime scan cannot see)
    # or a record that claims execution authority is a failed audit. Role gaps are
    # reported, not exit-failing, because an absent lane is a campaign fact the
    # lead must decide about, not a tool error.
    failed = (
        packet["compatibility"]["status"] != "VALID"
        or packet["conflicts"]["status"] == "OPEN"
        or packet["conflicts"]["lifetime_status"] == "OVERLAP"
        or bool(packet["compatibility"].get("warnings"))
        or bool(packet["authority_violations"])
        or bool(packet["reproduction_failures"])
        or bool(packet["incomplete_sessions"])
        or bool(packet["unevidenced_sessions"])
        or bool(packet["blocked_sessions"])
    )
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="icarus-integration-audit",
        description=(
            "Read-only audit of the local ICARUS coordination-bus mirror. "
            "Never authorizes execution, merge or publication."
        ),
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--mirror",
        action="append",
        default=None,
        help=f"mirror root (repeatable; default {DEFAULT_MIRROR})",
    )
    common.add_argument("--now", default=None, help="override the audit clock (ISO-8601)")
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate", parents=[common], help="bus-compatibility of the mirror")
    validate.set_defaults(fn=cmd_validate)

    reservations = sub.add_parser("reservations", parents=[common], help="compiled live reservations")
    reservations.set_defaults(fn=cmd_reservations)

    conflicts = sub.add_parser("conflicts", parents=[common], help="reservation conflicts")
    conflicts.set_defaults(fn=cmd_conflicts)

    index = sub.add_parser("index", parents=[common], help="build a multi-session mirror index")
    index.add_argument("--out", default=None)
    index.set_defaults(fn=cmd_index)

    refs = sub.add_parser("refs", help="snapshot or check refs outside HEAD")
    refs.add_argument("--base", default=None, help="base revision for ahead/behind (default HEAD)")
    refs.add_argument("--check", default=None, help="compare a HISTORY.json snapshot and exit 1 on drift")
    refs.add_argument("--out", default=None)
    refs.set_defaults(fn=cmd_refs)

    report = sub.add_parser("report", parents=[common], help="write the integration packet")
    report.add_argument("--out", default=None)
    report.add_argument("--reproduction", default=None, help="JSON array of reproduction receipts")
    report.add_argument("--heads", default=None, help="JSON object of external head pins to embed")
    report.add_argument("--format", choices=("text", "json"), default="text")
    report.set_defaults(fn=cmd_report)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.fn(args) or 0)
    except (OSError, CanonicalizationError, ValueError) as exc:
        print(f"icarus-integration-audit: {exc}", file=sys.stderr)
        return 2
