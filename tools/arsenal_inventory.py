"""Audit an Arsenal inventory export and explicit current tool observations."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

MASTER = "ORIGINAL MASTER LIST — ALL CATEGORIES"
PLUGINS = "PLUGINS —"
CONNECTORS = "CONNECTORS — REGISTERED NAMESPACES"
SKILLS = "REGISTERED SKILLS — INDIVIDUAL NAMES"
WINDOWS = "WINDOWS SKILL ROOTS"
MAX_BYTES = 2_000_000
STATES = {"available", "used", "blocked", "failed"}


def read_bounded(path):
    with path.open("rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"{path.name}: exceeds {MAX_BYTES} bytes")
    return data


def section(document, start, end):
    _, found, remaining = document.partition(start)
    if not found:
        raise ValueError(f"missing inventory section: {start}")
    content, found, _ = remaining.partition(end)
    if not found:
        raise ValueError(f"missing inventory section: {end}")
    return content


def csv_section(document, start, end, fields):
    rows = csv.DictReader(line for line in section(document, start, end).splitlines()
                          if line.startswith('"'))
    if not rows.fieldnames or not set(fields).issubset(rows.fieldnames):
        raise ValueError(f"{start}: unexpected CSV header")
    result = []
    for row in rows:
        if None in row or any(not isinstance(row.get(field), str) for field in fields):
            raise ValueError(f"{start}: malformed CSV row")
        result.append({field: row[field] for field in fields})
    return result


def normalize(name):
    return " ".join(name.casefold().replace("_", " ").replace("-", " ").split())


def historical_inventory(raw):
    document = raw.decode("utf-8-sig")
    inventory = {"master": [], "plugins": [], "connectors": [], "skills": []}
    inventory["master"] = [
        {"name": name} for name in re.findall(r"^- (.+)$", section(document, MASTER, PLUGINS), re.M)
    ]
    inventory["plugins"] = csv_section(document, PLUGINS, CONNECTORS,
                                        ("display_name", "historical_installed", "historical_enabled"))
    inventory["connectors"] = csv_section(document, CONNECTORS, SKILLS,
                                           ("namespace", "declared_operation_count"))
    for row in inventory["connectors"]:
        count = int(row["declared_operation_count"])
        if count < 0:
            raise ValueError("declared operation count must be nonnegative")
        row["declared_operation_count"] = count
    package = None
    for line in section(document, SKILLS, WINDOWS).splitlines():
        header = re.fullmatch(r"(\S+) \(\d+\)", line)
        if header:
            package = header.group(1)
        if line.startswith("  - "):
            if package is None:
                raise ValueError("skill record has no package")
            inventory["skills"].append({"name": line[4:], "package": package})
    return inventory


def observations(document):
    if not isinstance(document, list):
        raise ValueError("observations must be an array")
    indexed = {}
    fields = ("name", "state", "route", "scope", "result")
    for row in document:
        if not isinstance(row, dict) or any(not isinstance(row.get(field), str) or not row[field].strip()
                                            for field in fields):
            raise ValueError("each observation requires name, state, route, scope and result")
        key = normalize(row["name"])
        if row["state"] not in STATES or key in indexed:
            raise ValueError(f"{row['name']}: invalid state or repeated observation")
        indexed[key] = {field: row[field] for field in fields}
    return indexed


def audit(raw, selected, current):
    inventory = historical_inventory(raw)
    observed = observations(current)
    counts = {group: len(rows) for group, rows in inventory.items()}
    counts["declared_connector_operations"] = sum(
        row["declared_operation_count"] for row in inventory["connectors"]
    )
    routes = []
    for name in selected:
        key = normalize(name)
        if not key:
            raise ValueError("selected capability name must not be blank")
        matches = {}
        for group, rows in inventory.items():
            field = {"plugins": "display_name", "connectors": "namespace"}.get(group, "name")
            matches[group] = [
                row for row in rows
                if normalize(row[field]) == key or normalize(row[field]).startswith(key + " (")
            ]
        routes.append({"name": name, "historical_matches": matches, "current_observation": observed.get(key)})
    return {"schema": 1, "inventory_sha256": hashlib.sha256(raw).hexdigest(),
            "counts": counts, "selected_routes": routes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--select", action="append", default=[], metavar="CAPABILITY")
    parser.add_argument("--observations", type=Path, help="JSON array of explicit observed routes")
    args = parser.parse_args()
    try:
        observed = json.loads(read_bounded(args.observations)) if args.observations else []
        output = audit(read_bounded(args.inventory), args.select, observed)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(output, indent=2, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
