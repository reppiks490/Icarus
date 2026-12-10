"""Export and independently reopen a portable Atlas research checkpoint."""

import argparse
import json
from pathlib import Path
import re
import sys

from . import blackbox, blackbox_horizon


SCHEMA = "icarus-atlas-case-handoff-v1"
SOURCE_REVISION = "d4df5cd032ec3e68599efc09d8a2d84fe9996390"
RIOS_SHA256 = "388869173f456dc7466b7a0c4f656e219e2ed138c04c4b1c956827c8af71ffc6"
MAX_BYTES = 8192
CASE_ID = re.compile(r"[a-z][a-z0-9_]{0,62}:[0-9]{1,6}")
HEX_SHA = re.compile(r"[0-9a-f]{64}")
OUTCOMES = {"correct", "incorrect", "abstained"}
VERDICTS = {"REJECTED", "ACCEPTED", "INCONCLUSIVE"}
FENCE = chr(96) * 3
START = f"\n{FENCE}json\n".encode("ascii")
END = f"\n{FENCE}\n".encode("ascii")


class HandoffError(ValueError):
    """A bounded diagnostic that can be shown without copying input data."""


def _identifier(pattern, value, diagnostic):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise HandoffError(diagnostic)
    return value


def _single(items, absent, repeated):
    if not items:
        raise HandoffError(absent)
    if len(items) != 1:
        raise HandoffError(repeated)
    return items[0]


def _receipt_id(row, field):
    return _identifier(HEX_SHA, row.get(field), "Invalid receipt identity")


def _case_results(experiment, case_id):
    results = {}
    for name in ("candidate", "rival"):
        result = _single(
            [row for group in experiment["domains"] for row in group[name]["results"]
             if row["case_id"] == case_id],
            "Case absent from the qualified transfer receipt", "Duplicate transfer case identity",
        )
        if result["outcome"] not in OUTCOMES or type(result["expected"]) is not bool:
            raise HandoffError("Invalid transfer result summary")
        results[name] = result
    if results["candidate"]["expected"] != results["rival"]["expected"]:
        raise HandoffError("The paired cases disagree on the expected label")
    return {name: result["outcome"] for name, result in results.items()}


def _source(filename, digest):
    return {
        "repository": "reppiks490/Icarus",
        "revision": SOURCE_REVISION,
        "path": f"icarus_engine/{filename}",
        "sha256": digest,
    }


def _selected_case(case_id, current):
    case_id = _identifier(CASE_ID, case_id, "Invalid Atlas case identifier")
    if current.get("status") != "AVAILABLE":
        raise HandoffError("Blackbox transfer receipt unavailable")
    experiment = current["experiment"]
    paired = _case_results(experiment, case_id)
    parent_id = _receipt_id(experiment, "receipt_id")
    horizon = current["horizon"]
    if horizon.get("status") != "AVAILABLE":
        raise HandoffError("Qualified Horizon receipt unavailable")
    transfer = horizon["receipt"]["source_transfer"]
    if transfer["parent_receipt_id"] != parent_id:
        raise HandoffError("Horizon names a different Blackbox parent")
    family = _single(
        [row for row in transfer["groups"] if case_id in row["members"]],
        "Horizon family absent for the selected case", "Duplicate Horizon case membership",
    )
    grade = experiment["evidence_grade"]
    if grade != "SYNTHETIC_FIXTURE":
        raise HandoffError("Unsupported Blackbox evidence grade")
    audit = {"status": "unavailable"}
    if current.get("rios_audit_status") == "AVAILABLE":
        receipt = current["rios_audit"]
        if receipt["parent_receipt_id"] != parent_id:
            raise HandoffError("RIOS names a different Blackbox parent")
        verdict = receipt["result"]["verdict"]
        if verdict not in VERDICTS:
            raise HandoffError("Unsupported RIOS verdict")
        audit = {"status": "archived", "id": _receipt_id(receipt, "audit_id"), "verdict": verdict}
    return {
        "schema": SCHEMA,
        "case": {"id": case_id, "parent_id": parent_id, "horizon_id": _receipt_id(horizon["receipt"], "receipt_id"),
                 "family_signature": _receipt_id(family, "family")},
        "evidence_grade": grade,
        "paired_outcomes": paired,
        "rios": audit,
        "sources": [
            _source("blackbox-release.json", blackbox.RELEASE_SHA256),
            _source("blackbox-horizon-release.json", blackbox_horizon.RELEASE_SHA256),
            _source("blackbox-rios-audit.json", RIOS_SHA256),
        ],
    }


def _document(record):
    case = record["case"]
    rios = record["rios"]
    outcomes = record["paired_outcomes"]
    sources = "\n".join(
        f"- [{source['path']}](https://github.com/{source['repository']}/blob/{source['revision']}/{source['path']})"
        f" (SHA-256 {source['sha256']})"
        for source in record["sources"]
    )
    archive = rios.get("verdict", "Unavailable")
    body = f"""# Atlas checkpoint draft for {case['id']}

## Claim and evidence

- Evidence grade: {record['evidence_grade']}
- Candidate outcome: {outcomes['candidate']}
- Rival outcome: {outcomes['rival']}
- Archived RIOS parent verdict: {archive}

## Reproduce the selection

Run `python -m icarus_engine.atlas_handoff reopen CHECKPOINT.md` from a checkout with the packaged receipts.
Expected result: the case and structural family resolve against the named Blackbox and Horizon receipts.
Limitations: these are synthetic transfer fixtures. The archive verdict applies to the parent receipt.
The command compares packaged evidence and produces no forecasting or execution decision.

## Next reviewer action

Compare the selected case with its structural family and record whether its stated outcome survives a fresh review.

## Pinned sources

{sources}
"""
    return body.encode("utf-8") + START + blackbox.canonical(record) + END


def export_handoff(case_id, *, current=None):
    """Return Markdown bytes built only from the qualified receipt projection."""
    return _document(_selected_case(case_id, blackbox.snapshot() if current is None else current))


def reopen_handoff(document, *, current=None):
    """Resolve the exported case from fresh receipts and detect stale relations."""
    if len(document) > MAX_BYTES:
        raise HandoffError("Atlas checkpoint exceeds the byte limit")
    document = document.replace(b"\r\n", b"\n")
    body, separator, payload = document.partition(START)
    if not body or not separator or not payload.endswith(END):
        raise HandoffError("Atlas checkpoint is incomplete")
    try:
        record = json.loads(payload[:-len(END)])
        if record["schema"] != SCHEMA:
            raise KeyError("schema")
        case = record["case"]
        archived_parent = _receipt_id(case, "parent_id")
        case_id = case["id"]
    except (KeyError, TypeError, ValueError) as exc:
        raise HandoffError("Invalid Atlas checkpoint record") from exc

    observed = blackbox.snapshot() if current is None else current
    if observed.get("status") != "AVAILABLE":
        raise HandoffError("Blackbox transfer receipt unavailable")
    if archived_parent != _receipt_id(observed["experiment"], "receipt_id"):
        raise HandoffError("Blackbox parent receipt changed")
    resolved = _selected_case(case_id, observed)
    if case.get("horizon_id") != resolved["case"]["horizon_id"]:
        raise HandoffError("Horizon receipt changed")
    if case.get("family_signature") != resolved["case"]["family_signature"]:
        raise HandoffError("Horizon family signature changed")
    if record.get("rios") != resolved["rios"]:
        if resolved["rios"]["status"] == "unavailable":
            raise HandoffError("Archived RIOS audit unavailable")
        raise HandoffError("Archived RIOS audit changed")
    if document != _document(resolved):
        raise HandoffError("Atlas checkpoint differs from the qualified case")
    return resolved


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    export = commands.add_parser("export", help="write one checkpoint")
    export.add_argument("case_id")
    export.add_argument("--output", type=Path, help="create a new UTF-8 file instead of using stdout")
    commands.add_parser("reopen", help="verify a saved checkpoint").add_argument("checkpoint", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "export":
            document = export_handoff(args.case_id)
            if args.output is None:
                sys.stdout.buffer.write(document)
            else:
                with args.output.open("xb") as destination:
                    destination.write(document)
        else:
            with args.checkpoint.open("rb") as source:
                resolved = reopen_handoff(source.read(MAX_BYTES + 1))
            print(f"Verified {resolved['case']['id']} against {resolved['case']['parent_id']}.")
    except (HandoffError, OSError) as exc:
        parser.exit(1, f"Atlas handoff: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
