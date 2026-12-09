"""Compare strategy-input inheritance for three paper workspace snapshots offline.

The context is an explicit, detached settings directory shared by the snapshots.
The preview reads the resolver's ordinary preset and template files there. It
does not create profiles, portfolios or runners. Output is written to stdout.
Run python -m icarus_engine.workspace_preview BASE CANDIDATE DESTINATION
--symbol NQ --context DETACHED_DIRECTORY --expected-revision REVISION.
Exit 0 indicates a clean comparison, 1 a field conflict and 2 invalid input.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from .assets import REGISTRY
from .restart_defaults import read_default_template
from .runtime import preset_path, resolve_inputs
from .workspace_config import WorkspaceRevisionConflict, normalize_workspace


def _digest(snapshot):
    data = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _resolve(snapshot, symbol, context, profile, preset, exception):
    spec = REGISTRY[symbol]
    override = snapshot["asset_overrides"].get(symbol, {})
    if symbol not in snapshot["assets"]:
        raise ValueError(f"{symbol} is outside workspace {snapshot['id']}")
    selected = override.get("preset", preset)
    if override.get("preset") and not Path(preset_path(str(context), selected)).is_file():
        raise ValueError(f"workspace preset {selected!r} not found")
    workspace = snapshot["inputs"]
    asset = override.get("inputs", {})
    owner = {key: exception[key] for key in ("qty_contracts", "use_session")} if exception else {}
    # Same layer order and workspace-only scope as WorkspacePortfolio._resolved.
    inputs, _, trace = resolve_inputs(
        spec, str(context), profile, selected, {**workspace, **owner, **asset},
        skip_asset_overrides=True, extra_label=f"command-center:{snapshot['id']}",
    )
    fields = {}
    for key, value in inputs.to_dict().items():
        if key in asset:
            origin = "asset"
        elif key in owner:
            origin = "owner_exception"
        elif key in workspace:
            origin = "workspace"
        else:
            origin = "inherited"
        fields[key] = {"value": value, "origin": origin}
    return fields, trace


def compare_inputs(base, candidate, destination, *, symbol, context, expected_revision,
                   profile="nq", preset=None):
    """Three-way typed preview. Inputs and revision numbers are never modified."""
    if symbol not in REGISTRY:
        raise ValueError("a canonical registered asset is required")
    if profile not in {"nq", "crypto"}:
        raise ValueError("profile must be nq or crypto")
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("expected_revision must be a nonnegative integer")
    context = Path(context)
    if not context.is_dir():
        raise ValueError("an existing detached settings directory is required")
    records = {}
    seen = {}
    for name, raw in (("base", base), ("candidate", candidate), ("destination", destination)):
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"]:
            raise ValueError("workspace id must be a nonempty string")
        if not isinstance(raw.get("assets"), list) or not all(isinstance(a, str) for a in raw["assets"]):
            raise ValueError("workspace assets must be a list of symbols")
        record = normalize_workspace(raw)
        ident = (record["id"], record["config_revision"])
        digest = _digest(record)
        if ident in seen and seen[ident] != digest:
            raise WorkspaceRevisionConflict(f"conflicting snapshots of {ident[0]} revision {ident[1]}")
        seen[ident] = digest
        records[name] = record
    original, proposed, current = records["base"], records["candidate"], records["destination"]
    if original["id"] != current["id"]:
        raise ValueError("base and destination must identify the same workspace")
    if current["config_revision"] != expected_revision or current["config_revision"] < original["config_revision"]:
        raise WorkspaceRevisionConflict("destination revision is stale")
    if proposed["id"] == original["id"] and proposed["config_revision"] < original["config_revision"]:
        raise WorkspaceRevisionConflict("candidate revision predates its base")
    template = read_default_template(str(context)) or {}
    exception = template.get("asset_exceptions", {}).get(symbol)
    snapshots, fields = {}, {}
    for name, record in records.items():
        fields[name], trace = _resolve(record, symbol, context, profile, preset, exception)
        snapshots[name] = {"id": record["id"], "revision": record["config_revision"],
                           "sha256": seen[(record["id"], record["config_revision"])],
                           "resolution_trace": trace}
    rows, conflicts = [], []
    for key in sorted(fields["base"]):
        old, incoming, present = (fields[name][key] for name in ("base", "candidate", "destination"))
        if incoming == old:
            status = "unchanged" if present == old else "destination_only"
        elif incoming == present:
            status = "converged"
        elif present == old:
            status = "candidate_only"
        else:
            status = "conflict"
            conflicts.append(key)
        rows.append({"input": key, "base": old, "candidate": incoming, "destination": present,
                     "status": status})
    return {"schema": "icarus-workspace-input-preview-v1", "symbol": symbol, "profile": profile,
            "snapshots": snapshots, "fields": rows, "conflicts": conflicts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "candidate", "destination"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--context", required=True, type=Path)
    parser.add_argument("--expected-revision", required=True, type=int)
    parser.add_argument("--profile", choices=("nq", "crypto"), default="nq")
    parser.add_argument("--preset")
    args = parser.parse_args()
    try:
        records = [json.loads(path.read_text(encoding="utf-8"))
                   for path in (args.base, args.candidate, args.destination)]
        result = compare_inputs(*records, symbol=args.symbol, context=args.context,
                                expected_revision=args.expected_revision, profile=args.profile,
                                preset=args.preset)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return int(bool(result["conflicts"]))


if __name__ == "__main__":
    raise SystemExit(main())
