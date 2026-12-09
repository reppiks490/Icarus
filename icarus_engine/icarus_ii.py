"""Validate and inspect the packaged Icarus II program catalog."""
from __future__ import annotations

import argparse
import json
import re
from graphlib import TopologicalSorter
from pathlib import Path

CATALOG = Path(__file__).with_name("icarus-ii-catalog.json")
STAGES = {"planned", "prototype", "verified"}
DOMAINS = {"Composition", "Research", "Observability", "Evidence", "Runtime"}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate catalog key {key}")
        result[key] = value
    return result


def _indexed(rows, prefix, size):
    expected = {f"{prefix}{index:02}" for index in range(1, size + 1)}
    if not isinstance(rows, list) or len(rows) != size:
        raise ValueError(f"catalog requires exactly {size} {prefix} records")
    indexed = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("catalog records must be objects")
        identifier = row.get("id")
        if not isinstance(identifier, str) or identifier not in expected or identifier in indexed:
            raise ValueError(f"invalid or repeated catalog ID {identifier}")
        _required_text(row, "stage")
        if row["stage"] not in STAGES:
            raise ValueError(f"{identifier}: unsupported delivery stage")
        if row["stage"] == "verified":
            _required_text(row, "evidence")
        indexed[identifier] = row
    return indexed


def _required_text(row, *fields):
    for field in fields:
        value = row.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{row['id']}: {field} must contain text")


def validate_catalog(catalog):
    if not isinstance(catalog, dict) or type(catalog.get("schema")) is not int or catalog["schema"] != 1:
        raise ValueError("unsupported Icarus II catalog schema")
    builds = _indexed(catalog.get("builds"), "B", 20)
    integrations = _indexed(catalog.get("integrations"), "I", 50)
    covered_builds = set()
    for row in integrations.values():
        _required_text(row, "route", "acceptance", "build")
        if row["build"] not in builds:
            raise ValueError(f"{row['id']}: unknown build {row['build']}")
        covered_builds.add(row["build"])
    if covered_builds != builds.keys():
        raise ValueError("every build must have an integration contract")

    graph = {}
    for identifier, row in builds.items():
        _required_text(row, "title", "domain", "objective")
        if row["domain"] not in DOMAINS:
            raise ValueError(f"{identifier}: unknown build domain")
        dependencies = row.get("requires")
        if not isinstance(dependencies, list) or any(
            not isinstance(dependency, str) or dependency not in builds
            for dependency in dependencies
        ):
            raise ValueError(f"{identifier}: unknown prerequisite")
        if len(set(dependencies)) != len(dependencies):
            raise ValueError(f"{identifier}: repeated prerequisite")
        graph[identifier] = dependencies
    list(TopologicalSorter(graph).static_order())

    sources = catalog.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("catalog requires pinned repository references")
    repositories = set()
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("repository reference must be an object")
        repository, revision = source.get("repository"), source.get("revision")
        if not isinstance(repository, str) or not re.fullmatch(r"reppiks490/[A-Za-z0-9_.-]+", repository):
            raise ValueError("invalid repository reference")
        if repository in repositories or not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ValueError(f"{repository}: duplicate repository or invalid revision")
        repositories.add(repository)


def load_catalog(path=CATALOG):
    catalog = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    validate_catalog(catalog)
    return catalog


def render_workbench(catalog):
    template = CATALOG.with_name("icarus-ii.html").read_text(encoding="utf-8")
    # A JSON string can contain an HTML closing tag. Encode '<' before embedding.
    payload = json.dumps(catalog, separators=(",", ":")).replace("<", "\\u003c")
    return template.replace("__ICARUS_II_CATALOG__", payload, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument("--html", type=Path, help="write a self-contained offline workbench")
    args = parser.parse_args()
    try:
        catalog = load_catalog(args.catalog)
        if args.html is not None:
            args.html.write_text(render_workbench(catalog), encoding="utf-8")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    builds = catalog["builds"]
    verified = {row["id"] for row in builds if row["stage"] == "verified"}
    print(f"Catalog valid: {len(builds)} builds and {len(catalog['integrations'])} integration contracts")
    for row in builds:
        if row["id"] not in verified and verified.issuperset(row["requires"]):
            print(f"{row['id']}  {row['title']} [{row['stage']}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
