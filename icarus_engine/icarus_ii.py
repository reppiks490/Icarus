"""Validate and inspect the packaged Icarus II program catalog."""
from __future__ import annotations

import argparse
import copy
from datetime import datetime
import json
import re
from graphlib import TopologicalSorter
from pathlib import Path

CATALOG = Path(__file__).with_name("icarus-ii-catalog.json")
STAGES = {"planned", "prototype", "verified"}
DOMAINS = {"Composition", "Research", "Observability", "Evidence", "Runtime"}
REPOSITORY = r"reppiks490/[A-Za-z0-9_.-]+"
SHA = r"[0-9a-f]{40}"
SOURCE_PATH = r"(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*"
CHECK_PATH = r"/actions/runs/[1-9][0-9]*/job/[1-9][0-9]*"
VALIDATION_SCOPES = {"source-review", "offline-fixture", "pinned-artifact", "loopback-fixture", "dom-fixture"}
CHECKS = {"Checks passed", "Checks failed", "Checks pending", "Checks unknown"}


def _matches(pattern, value):
    return isinstance(value, str) and bool(re.fullmatch(pattern, value))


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


def _validate_delivery(identifier, row):
    if not isinstance(row, dict):
        raise ValueError(f"{identifier}: invalid delivery evidence")
    status = row.get("status")
    if status == "blueprint" and row.keys() == {"status"}:
        return
    required = {"status", "repository", "number", "head", "landed",
                "implementation", "test", "validation", "scope", "check"}
    if row.keys() != required or status not in ("merged", "draft"):
        raise ValueError(f"{identifier}: invalid delivery fields")
    if (not _matches(REPOSITORY, row["repository"]) or not _matches(SHA, row["head"])
            or type(row["number"]) is not int or row["number"] <= 0):
        raise ValueError(f"{identifier}: delivery requires revision-bound PR evidence")
    if not _matches(CHECK_PATH, row["check"]):
        raise ValueError(f"{identifier}: invalid hosted check path")
    if ((status == "merged" and not _matches(SHA, row["landed"]))
            or (status == "draft" and row["landed"] is not None)):
        raise ValueError(f"{identifier}: delivery merge state disagrees with revision")
    if any(not _matches(SOURCE_PATH, row[field]) for field in ("implementation", "test")):
        raise ValueError(f"{identifier}: delivery requires repository-relative source and test paths")
    if (not isinstance(row["validation"], str) or row["validation"] not in VALIDATION_SCOPES
            or not isinstance(row["scope"], str) or not 0 < len(row["scope"].strip()) <= 500):
        raise ValueError(f"{identifier}: invalid delivery validation scope")


def validate_catalog(catalog):
    if not isinstance(catalog, dict) or type(catalog.get("schema")) is not int or catalog["schema"] != 1:
        raise ValueError("unsupported Icarus II catalog schema")
    builds = _indexed(catalog.get("builds"), "B", 20)
    integrations = _indexed(catalog.get("integrations"), "I", 50)
    covered_builds = set()
    has_delivery = any("delivery" in row for row in integrations.values())
    for row in integrations.values():
        _required_text(row, "route", "acceptance", "build")
        if row["build"] not in builds:
            raise ValueError(f"{row['id']}: unknown build {row['build']}")
        covered_builds.add(row["build"])
        if has_delivery:
            _validate_delivery(row["id"], row.get("delivery"))
    if covered_builds != builds.keys():
        raise ValueError("every build must have an integration contract")

    graph = {}
    for identifier, row in builds.items():
        _required_text(row, "title", "domain", "objective")
        if row["domain"] not in DOMAINS:
            raise ValueError(f"{identifier}: unknown build domain")
        if "verification_ref" in row:
            ref = row["verification_ref"]
            if (not isinstance(ref, dict) or not _matches(REPOSITORY, ref.get("repository"))
                    or type(ref.get("number")) is not int or ref["number"] <= 0
                    or not _matches(SHA, ref.get("head"))):
                raise ValueError(f"{identifier}: invalid PR verification reference")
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
        if not _matches(REPOSITORY, repository):
            raise ValueError("invalid repository reference")
        if repository in repositories or not _matches(SHA, revision):
            raise ValueError(f"{repository}: duplicate repository or invalid revision")
        repositories.add(repository)


def load_catalog(path=CATALOG):
    catalog = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    validate_catalog(catalog)
    return catalog


def attach_operator_evidence(catalog, report):
    """Project observed open-PR checks without treating them as build acceptance."""
    if not isinstance(report, dict) or not isinstance(report.get("repositories"), dict):
        raise ValueError("operator report requires repository observations")
    observed = report.get("observed_through")
    if not isinstance(observed, str) or datetime.fromisoformat(observed.replace("Z", "+00:00")).tzinfo is None:
        raise ValueError("operator report requires a timezone-aware observation")

    result = copy.deepcopy(catalog)
    for build in result["builds"]:
        ref = build.get("verification_ref")
        if ref is None:
            continue
        build["check_observation"] = {"observed_through": observed, "result": _observed_check(report, ref)}
    return result


def _observed_check(report, ref):
    repository = report["repositories"].get(ref["repository"])
    if not isinstance(repository, dict) or repository.get("coverage") != "observed":
        return "Repository coverage unavailable"
    rows = repository.get("open_prs")
    if not isinstance(rows, list):
        return "Open PR evidence unavailable"
    matches = [row for row in rows if isinstance(row, dict)
               and type(row.get("number")) is int and row["number"] == ref["number"]]
    if len(matches) != 1:
        return "PR not uniquely observed"
    if matches[0].get("head") != ref["head"]:
        return "Report references a different PR head"
    status = matches[0].get("status")
    return status if isinstance(status, str) and status in CHECKS else "Checks unknown"


def load_operator_evidence(path):
    with path.open("rb") as stream:
        limit = 2 * 1024 * 1024
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("operator report exceeds 2 MiB")
    return json.loads(raw, object_pairs_hook=_unique_object)


def load_operator_checks(path):
    catalog = attach_operator_evidence(load_catalog(), load_operator_evidence(path))
    return {
        "checks": [
            {"build": row["id"], "reference": row["verification_ref"], **row["check_observation"]}
            for row in catalog["builds"] if "check_observation" in row
        ],
    }


def render_workbench(catalog):
    template = CATALOG.with_name("icarus-ii.html").read_text(encoding="utf-8")
    # A JSON string can contain an HTML closing tag. Encode '<' before embedding.
    payload = json.dumps(catalog, separators=(",", ":")).replace("<", "\\u003c")
    return template.replace("__ICARUS_II_CATALOG__", payload, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument("--html", type=Path, help="write a self-contained offline workbench")
    parser.add_argument("--operator-report", type=Path, help="join exact PR head checks from an offline report")
    args = parser.parse_args()
    if args.operator_report is not None and args.html is None:
        parser.error("--operator-report requires --html")
    try:
        catalog = load_catalog(args.catalog)
        if args.operator_report is not None:
            catalog = attach_operator_evidence(catalog, load_operator_evidence(args.operator_report))
        if args.html is not None:
            for source in (args.catalog, args.operator_report):
                if source is not None and args.html.exists() and args.html.samefile(source):
                    raise ValueError("HTML output would overwrite an input")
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
