"""Read-only existing-provider evidence, never a second acquisition engine."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Callable, Iterable
from urllib.parse import parse_qs, urlsplit

from .contracts import Candidate, ProviderLink, QualificationEvent, QualificationState, utc_iso
from .licensing import coverage as licensing_coverage
from .licensing import snapshot as licensing_snapshot
from .normalize import normalize_name, normalize_url


_MAX_CATALOG_BYTES = 20_000_000
_MAX_PROVENANCE_BYTES = 20_000_000


def _bounded_sha256(path: Path, limit: int) -> str | None:
    """Hash a file without reading an unbounded source into memory."""
    with path.open("rb") as handle:
        payload = handle.read(limit + 1)
    return None if len(payload) > limit else hashlib.sha256(payload).hexdigest()


PROVIDER_DOMAINS = {
    "massive": ("api.massive.com", "massive.com", "polygon.io"),
    "twelve": ("api.twelvedata.com", "twelvedata.com"),
    "fmp": ("financialmodelingprep.com",), "eodhd": ("eodhd.com",),
    "tiingo": ("api.tiingo.com", "tiingo.com"),
    "intrinio": ("api-v2.intrinio.com", "intrinio.com"),
    "quiver": ("api.quiverquant.com", "quiverquant.com"),
    "fred": ("api.stlouisfed.org", "fred.stlouisfed.org", "stlouisfed.org"),
    "alpaca": ("data.alpaca.markets", "alpaca.markets"),
    "bybit": ("api.bybit.com", "bybit.com"),
    "tickstream": ("api.tick-stream.xyz", "tick-stream.xyz"),
}
# Approved collector origins (tools/provider_exhaustive_collection.py:PROVIDERS).
# Marketing/identity aliases above establish ancestry, never API-origin access.
_PROVIDER_API_ORIGINS = {
    "massive": "https://api.massive.com", "twelve": "https://api.twelvedata.com",
    "fmp": "https://financialmodelingprep.com", "eodhd": "https://eodhd.com",
    "tiingo": "https://api.tiingo.com", "intrinio": "https://api-v2.intrinio.com",
    "quiver": "https://api.quiverquant.com", "fred": "https://api.stlouisfed.org",
    "alpaca": "https://data.alpaca.markets", "bybit": "https://api.bybit.com",
    "tickstream": "https://api.tick-stream.xyz",
}
_NAMES = {
    "massive": "massive", "polygon": "massive", "polygon.io": "massive",
    "twelve": "twelve", "twelve data": "twelve", "twelvedata": "twelve",
    "fmp": "fmp", "financial modeling prep": "fmp", "financialmodelingprep": "fmp",
    "eodhd": "eodhd", "tiingo": "tiingo", "intrinio": "intrinio",
    "quiver": "quiver", "quiver quantitative": "quiver", "fred": "fred",
    "alpaca": "alpaca", "bybit": "bybit", "tickstream": "tickstream", "tick stream": "tickstream",
}
_BLOCKERS = {"BLOCKED_MISSING_CREDENTIAL", "BLOCKED_AUTHENTICATION", "QUOTA_OR_RATE_LIMIT_PAUSED",
             "BLOCKED", "NO_READY_JOBS", "PENDING"}
_BLOCKER_CODES = {"401", "402", "403", "429", "REDIRECT_BLOCKED", "PAYLOAD_LIMIT_INCOMPLETE",
    "PROVIDER_ERROR", "UNSUPPORTED_RESPONSE_FORMAT", "PAGINATION_REPEAT_INCOMPLETE",
    "PAGINATION_DID_NOT_ADVANCE", "HTTPError", "URLError", "TimeoutError", "ConnectionError",
    "JSONDecodeError", "ValueError", "OSError", "SSLError", "IncompleteRead"}
FEDERATION_REVISION = "registry-federation-v4"
READINESS_SCHEMA = "icarus-provider-readiness-v1"
# Candidates are retrieval URL references: only GET operations can correspond.
# Mutation (POST) operations such as order placement must never become registry
# lineage, even when their path looks like a data endpoint.
_READ_METHODS = frozenset(("GET",))
_OWNER_STANDBY_SCHEMA = "icarus-provider-owner-standby-v1"
_OWNER_STANDBY_STATUS = "STANDBY_PREFERRED_OWNER"
# Provider ownership is defined by tools/provider_exhaustive_collection.py:main
# and AGENTS.md: intrinio is owned by reppiks490/Icarus, every other shared K1
# provider by reppiks490/Icarus-engine. A standby record that inverts this map
# would remove the duplicate-spend safeguard it exists to prove.
_PREFERRED_OWNER_BY_PROVIDER = {"intrinio": "reppiks490/Icarus"}
_DEFAULT_PREFERRED_OWNER = "reppiks490/Icarus-engine"
_OWNER_STANDBY_KEYS = frozenset((
    "schema_version", "run_id", "provider", "credential_present", "preferred_repository",
    "status", "execution_authorized", "chatgpt_tokens_used", "paid_model_calls",
    "databento_excluded"))
_MAX_EVIDENCE_AGE_SECONDS = 6 * 60 * 60
_RUN_ID = re.compile(r"[A-Za-z0-9_-]{1,160}\Z")


def _normalized_path(path: str) -> str:
    """Validate and retain the exact endpoint path, including a trailing slash."""
    if not isinstance(path, str) or not path.startswith("/"):
        raise ValueError("provider operation path must be absolute")
    return path


def _validate_catalog_path(path: str) -> None:
    """A catalog route is a path, never a URL, traversal or whitespace string."""
    if ("?" in path or "#" in path or "\\" in path
            or any(character.isspace() for character in path)):
        raise ValueError("provider operation path must be a route")
    parts = path.split("/")[1:]
    if any(part in {".", ".."} for part in parts):
        raise ValueError("provider operation path must not traverse")
    if any(part == "" for part in parts[:-1]):
        raise ValueError("provider operation path must not contain empty segments")


def _id_route_matches(operation_id_route: str, path: str) -> bool:
    """An id may name its route, append a query key, or omit trailing templates."""
    if operation_id_route == path or operation_id_route.startswith(path + ":"):
        return True
    if not path.startswith(operation_id_route):
        return False
    remainder = path[len(operation_id_route):]
    if operation_id_route.endswith("/"):
        segments = remainder.split("/")
    elif remainder.startswith("/"):
        segments = remainder[1:].split("/")
    else:
        return False
    return bool(segments) and all(
        re.fullmatch(r"\{[A-Za-z_][A-Za-z0-9_.-]*\}", segment) for segment in segments)


def _candidate_route_match(provider_operations, operation_path: str,
                           candidate_path: str) -> str | None:
    """Shared replay/link rule: an exact literal route dominates templates."""
    if any(operation["path"] == candidate_path for operation in provider_operations):
        return "EXACT" if operation_path == candidate_path else None
    return _operation_path_match(operation_path, candidate_path)


def _operation_path_match(operation_path: str, candidate_path: str) -> str | None:
    """Match literal OpenAPI paths or one-segment `{parameter}` templates."""
    operation_parts = operation_path.split("/")
    candidate_parts = candidate_path.split("/")
    if len(operation_parts) != len(candidate_parts):
        return None
    has_template = False
    for operation_part, candidate_part in zip(operation_parts, candidate_parts):
        if re.fullmatch(r"\{[A-Za-z_][A-Za-z0-9_.-]*\}", operation_part):
            if not candidate_part:
                return None
            has_template = True
        elif operation_part != candidate_part:
            return None
    return "TEMPLATE" if has_template else "EXACT"


def _strict_json(raw: bytes):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON field")
            result[key] = value
        return result
    def nonfinite(value):
        raise ValueError("nonfinite JSON value")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=nonfinite)


def _owner_standby(receipt, provider: str) -> dict:
    """Validate the collector's owner-deferral record: ownership, never access.

    A secondary repository writes this record instead of duplicating another
    repository's preferred provider lane. It carries no completion clock, page
    count or verified operation, so it can only describe readiness. It must stay
    distinguishable both from corrupt evidence and from successful collection.
    """
    if provider not in PROVIDER_DOMAINS:
        raise ValueError("owner standby provider is outside the shared provider catalog")
    if not isinstance(receipt, dict) or set(receipt) != _OWNER_STANDBY_KEYS:
        raise ValueError("malformed owner standby receipt")
    if (receipt["schema_version"] != _OWNER_STANDBY_SCHEMA
            or receipt["provider"] != provider
            or receipt["status"] != _OWNER_STANDBY_STATUS):
        raise ValueError("owner standby receipt identity mismatch")
    expected_owner = _PREFERRED_OWNER_BY_PROVIDER.get(provider, _DEFAULT_PREFERRED_OWNER)
    if receipt["preferred_repository"] != expected_owner:
        raise ValueError("owner standby preferred repository does not match provider ownership")
    if (type(receipt["credential_present"]) is not bool
            or receipt["execution_authorized"] is not False
            or type(receipt["chatgpt_tokens_used"]) is not int
            or receipt["chatgpt_tokens_used"] != 0
            or type(receipt["paid_model_calls"]) is not int
            or receipt["paid_model_calls"] != 0
            or receipt["databento_excluded"] is not True):
        raise ValueError("owner standby receipt carries unsupported authority or cost state")
    if not isinstance(receipt["run_id"], str) or not _RUN_ID.fullmatch(receipt["run_id"]):
        raise ValueError("malformed owner standby run id")
    return receipt


class ProviderFederator:
    def __init__(self, endpoint_catalog_path: Path, latest_dir: Path,
                 *, now: Callable[[], datetime] | None = None,
                 provenance_dir: Path | None = None):
        self.endpoint_catalog_path = Path(endpoint_catalog_path)
        self.latest_dir = Path(latest_dir)
        # Vendor source bytes stay outside the repository; an operator can point
        # at a downloaded source directory to verify the catalog's pins offline.
        self.provenance_dir = Path(provenance_dir) if provenance_dir is not None else None
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._operations_cache = None
        self._catalog_meta = None

    def _receipt(self, provider: str) -> dict:
        path = self.latest_dir / (provider + ".json")
        result = {"receipt_path": str(path), "receipt_sha256": None,
                  "status": "MISSING_PROVIDER_EVIDENCE", "receipt_status": None,
                  "receipt_fresh": None, "preferred_repository": None,
                  "credential_present": None, "completed_at_utc": None,
                  "collected_pages": 0, "substantive_work_performed": False,
                  "endpoint_count": None,
                  "verified_operations": (), "operation_blockers": {}}
        try:
            with path.open("rb") as handle:
                raw = handle.read(1_000_001)
            result["receipt_sha256"] = hashlib.sha256(raw).hexdigest()
            if len(raw) > 1_000_000:
                raise ValueError("provider receipt limit")
            receipt = _strict_json(raw)
            if isinstance(receipt, dict) and receipt.get("schema_version") == _OWNER_STANDBY_SCHEMA:
                standby = _owner_standby(receipt, provider)
                result.update(status=_OWNER_STANDBY_STATUS, receipt_status=_OWNER_STANDBY_STATUS,
                              preferred_repository=standby["preferred_repository"],
                              credential_present=standby["credential_present"])
                return result
            entry = receipt["providers"][provider]
            if not isinstance(entry, dict):
                raise ValueError("malformed provider entry")
            completed = utc_iso(receipt["completed_at_utc"])
            pages = entry["collected_pages"]
            substantive = entry.get("substantive_work_performed", False)
            if isinstance(pages, bool) or not isinstance(pages, int) or pages < 0:
                raise ValueError("malformed pages")
            if not isinstance(substantive, bool):
                raise ValueError("malformed substantive flag")
            endpoint_count = entry.get("endpoint_count")
            if endpoint_count is not None and (
                    isinstance(endpoint_count, bool) or not isinstance(endpoint_count, int)
                    or endpoint_count < 0):
                raise ValueError("malformed endpoint count")
            credential = entry.get("credential_present")
            if credential is not None and not isinstance(credential, bool):
                raise ValueError("malformed credential flag")
            verified = entry.get("verified_operations", [])
            if not isinstance(verified, list) or len(verified) > 10_000:
                raise ValueError("malformed verified operations")
            verified_operations = set()
            for operation in verified:
                if (not isinstance(operation, str) or not operation.startswith(provider + ":")
                        or len(operation) > 2048):
                    raise ValueError("wrong provider verified operation")
                verified_operations.add(operation)
            if endpoint_count is not None and len(verified_operations) > endpoint_count:
                raise ValueError("verified operations exceed endpoint count")
            status = entry["status"]
            if status not in _BLOCKERS | {"COLLECTED_PARTIAL"}:
                raise ValueError("unrecognized collector status")
            # A current collection receipt must account for its catalog rows;
            # otherwise deleting one field would bypass the provenance gate.
            if status == "COLLECTED_PARTIAL" and endpoint_count is None:
                raise ValueError("missing endpoint count")
            blocked = entry.get("blocked", [])
            if not isinstance(blocked, list) or len(blocked) > 10_000:
                raise ValueError("malformed operation blockers")
            operation_blockers = {}
            for blocker in blocked:
                if not isinstance(blocker, dict) or not isinstance(blocker.get("operation"), str):
                    raise ValueError("malformed operation blocker")
                operation = blocker["operation"]
                if not operation.startswith(provider + ":") or len(operation) > 2048:
                    raise ValueError("wrong provider operation blocker")
                code = blocker.get("failure_code")
                safe_code = str(code) if isinstance(code, (str, int)) and str(code) in _BLOCKER_CODES else "OTHER_PROVIDER_FAILURE"
                operation_blockers.setdefault(operation, set()).add(safe_code)
            age = (self._now() - datetime.fromisoformat(completed.replace("Z", "+00:00"))).total_seconds()
            if age < 0:
                raise ValueError("future receipt")
            result.update(completed_at_utc=completed, collected_pages=pages,
                          substantive_work_performed=substantive,
                          endpoint_count=endpoint_count,
                          credential_present=credential,
                          verified_operations=tuple(sorted(verified_operations)),
                          operation_blockers={operation: sorted(codes) for operation, codes in operation_blockers.items()},
                          receipt_status=status, receipt_fresh=age <= _MAX_EVIDENCE_AGE_SECONDS,
                          status="STALE_PROVIDER_EVIDENCE" if age > _MAX_EVIDENCE_AGE_SECONDS else status)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError):
            result["status"] = "MALFORMED_PROVIDER_EVIDENCE"
        return result

    def _operations(self) -> dict[str, tuple[dict, ...]]:
        # The catalog is read once per federator instance. Construct a new
        # federator to observe a changed catalog.
        if self._operations_cache is not None:
            return self._operations_cache
        with self.endpoint_catalog_path.open("rb") as handle:
            raw = handle.read(_MAX_CATALOG_BYTES + 1)
        if len(raw) > _MAX_CATALOG_BYTES:
            raise ValueError("provider catalog limit")
        catalog = _strict_json(raw)
        raw_operations = catalog["operations"]
        if not isinstance(raw_operations, list):
            raise ValueError("malformed provider catalog")
        result: dict[str, dict[str, dict]] = {}
        seen_ids = set()
        unmapped: dict[str, int] = {}
        rejected: list[str] = []
        raw_by_provider: dict[str, int] = {}
        for operation in raw_operations:
            if not isinstance(operation, dict):
                raise ValueError("malformed provider operation")
            operation_id = operation.get("id")
            if not isinstance(operation_id, str) or ":" not in operation_id:
                raise ValueError("malformed provider operation")
            if operation_id in seen_ids:
                # A duplicate id silently overwrites the earlier operation and
                # makes receipt verification ambiguous, so the catalog fails closed.
                raise ValueError("duplicate provider operation id")
            seen_ids.add(operation_id)
            provider = operation_id.split(":", 1)[0]
            raw_by_provider[provider] = raw_by_provider.get(provider, 0) + 1
            declared = operation.get("provider")
            if declared is not None and declared != provider:
                raise ValueError("provider operation identity mismatch")
            if provider not in PROVIDER_DOMAINS:
                # Out-of-scope providers are reported by the readiness census,
                # never silently treated as covered federation evidence.
                unmapped[provider] = unmapped.get(provider, 0) + 1
                continue
            # A malformed route or descriptor is quarantined, counted by the
            # census and never linkable. Duplicate ids and provider identity
            # corruption above remain catalog-fatal because they make receipt
            # verification ambiguous for the whole catalog.
            try:
                path = _normalized_path(operation.get("path"))
                _validate_catalog_path(path)
                method = operation.get("method")
                if not isinstance(method, str) or not method:
                    raise ValueError("malformed provider operation method")
                parts = operation_id.split(":", 2)
                if (len(parts) != 3 or parts[1] != method.lower()
                        or not parts[2].startswith("/")):
                    raise ValueError("malformed provider operation id")
                if not _id_route_matches(parts[2], path):
                    raise ValueError("provider operation id route mismatch")
                raw_parameters = operation.get("parameters", [])
                if not isinstance(raw_parameters, list) or not all(
                        isinstance(parameter, dict) for parameter in raw_parameters):
                    raise ValueError("malformed provider operation parameters")
                examples = {}
                for parameter in raw_parameters:
                    if parameter.get("location") != "query" or parameter.get("required") is not True:
                        continue
                    name = parameter["name"]
                    if not isinstance(name, str) or not name:
                        raise ValueError("malformed provider operation parameter")
                    value = parameter.get("example")
                    if isinstance(value, (str, int, float, bool)) and str(value).strip():
                        examples[name] = str(value)
            except (ValueError, TypeError, KeyError, AttributeError):
                rejected.append(operation_id)
                continue
            result.setdefault(provider, {})[operation_id] = {
                "path": path, "method": method.upper(), "query_examples": examples}
        for provider, entries in result.items():
            routes = {}
            for operation_id, details in entries.items():
                routes.setdefault((details["method"], details["path"]), []).append(operation_id)
            for (method, path), siblings in routes.items():
                names = {name for oid in siblings for name in entries[oid]["query_examples"]}
                discriminants = {name for name in names if len({
                    entries[oid]["query_examples"].get(name) for oid in siblings}) > 1}
                route = f"{provider}:{method.lower()}:{path}"
                for oid in siblings:
                    details = entries[oid]
                    examples = details.pop("query_examples")
                    # Only an id that appends a discriminator to this exact route
                    # is a query variant. An id that encodes a different path
                    # (the Quiver SDK routes carry a trailing slash instead of
                    # the catalog's `{symbol}` template) is matched by its route
                    # and must not be misread as ambiguous query descriptors.
                    query_qualified = oid.startswith(route + ":")
                    suffix = oid[len(route) + 1:] if query_qualified else ""
                    binding_names = discriminants or {
                        name for name, value in examples.items()
                        if query_qualified and value == suffix}
                    ambiguous = len(siblings) > 1 and not binding_names
                    unresolved = ambiguous or (query_qualified and not binding_names)
                    details["query_bindings"] = None if unresolved or not binding_names <= examples.keys() else {
                        name: examples[name] for name in sorted(binding_names)}
                    details["id_route_match"] = oid == route or query_qualified
                bindings = [entries[oid]["query_bindings"] for oid in siblings]
                for oid in siblings:
                    if bindings.count(entries[oid]["query_bindings"]) != 1:
                        entries[oid]["query_bindings"] = None
        gaps = catalog.get("coverage_gaps")
        provenance = catalog.get("provenance")
        provenance_sources = {}
        provenance_verified = []
        if isinstance(provenance, dict):
            for provider, entry in provenance.items():
                if not isinstance(entry, dict):
                    continue
                filename, digest = entry.get("file"), entry.get("sha256")
                if (not isinstance(filename, str) or Path(filename).name != filename
                        or not isinstance(digest, str)):
                    continue
                provenance_sources[provider] = filename
                try:
                    source_root = self.provenance_dir or self.endpoint_catalog_path.parent
                    source = source_root / filename
                    if (source.is_file()
                            and _bounded_sha256(source, _MAX_PROVENANCE_BYTES) == digest):
                        provenance_verified.append(provider)
                except OSError:
                    pass
        self._catalog_meta = {
            "schema_version": catalog.get("schema_version"),
            "completeness": catalog.get("completeness"),
            "coverage_gaps": [item for item in gaps if isinstance(item, str)][:20]
                              if isinstance(gaps, list) else [],
            "provenance_providers": sorted(provenance) if isinstance(provenance, dict) else [],
            "provenance_sources": dict(sorted(provenance_sources.items())),
            "provenance_verified": sorted(provenance_verified),
            "operations_total": len(raw_operations),
            "raw_operations_by_provider": dict(sorted(raw_by_provider.items())),
            "rejected_operations": len(rejected),
            "rejected_operation_ids": rejected[:20],
            "unmapped_operations": sum(unmapped.values()),
            "unmapped_providers": sorted(unmapped),
        }
        self._operations_cache = {provider: tuple(
            {"id": operation_id, **details}
            for operation_id, details in sorted(entries.items())
        ) for provider, entries in result.items()}
        return self._operations_cache

    def links_for(self, candidates: Iterable[Candidate]) -> tuple[ProviderLink, ...]:
        operations = self._operations()
        receipts = {}
        links = []
        now = self._now().astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        for candidate in sorted(candidates, key=lambda c: c.candidate_id):
            normalized = normalize_url(candidate.endpoint_or_tool_url)
            domain = normalized.domain
            transport = urlsplit(normalized.identity_url)
            provider = next((provider for provider, domains in PROVIDER_DOMAINS.items() if domain in domains), None)
            exact_domain = provider is not None
            if provider is None:
                provider = _NAMES.get(normalize_name(candidate.provider_name or candidate.canonical_name).casefold())
            if provider not in operations:
                continue
            if provider not in receipts:
                receipts[provider] = self._receipt(provider)
            receipt = receipts[provider]
            candidate_path = _normalized_path(urlsplit(normalized.identity_url).path or "/")
            candidate_origin = f"{transport.scheme}://{transport.netloc}"
            candidate_query = parse_qs(transport.query, keep_blank_values=True)
            metadata = {key: value for key, value in receipt.items() if key != "operation_blockers"} | {
                "match_basis": "EXACT_DOMAIN" if exact_domain else "CANONICAL_PROVIDER_NAME",
                "transport_access_evidence": exact_domain
                    and candidate_origin == _PROVIDER_API_ORIGINS[provider] and not candidate.capability_only,
                "api_origin": candidate_origin,
                "candidate_identity_url": normalized.identity_url,
                "qualification_scope": "operation_specific_access_only", "federation_revision": FEDERATION_REVISION}
            provider_operations = operations[provider]
            # An exact literal route dominates one-segment templates, so a
            # POST-only path (for example /securities/screen) is never re-read
            # as a GET path parameter and mis-attributed to a data operation.
            for operation in provider_operations:
                operation_id = operation["id"]
                if operation["method"] not in _READ_METHODS:
                    continue
                path_match = _candidate_route_match(
                    provider_operations, operation["path"], candidate_path)
                if path_match is None:
                    continue
                query_bindings = operation["query_bindings"]
                query_match = query_bindings is not None and all(
                    candidate_query.get(name) == [value] for name, value in query_bindings.items())
                query_values = {name: candidate_query[name]
                                for name in (query_bindings or {}) if name in candidate_query}
                operation_metadata = metadata | {
                    "candidate_path": candidate_path,
                    "operation_path": operation["path"],
                    "operation_method": operation["method"],
                    "operation_path_match": path_match,
                    "operation_query_bindings": query_bindings,
                    "operation_query_values": query_values,
                    "operation_query_match": query_match,
                    "operation_verified": operation_id in receipt["verified_operations"],
                    "operation_blockers": receipt["operation_blockers"].get(operation_id, []),
                }
                material = "\0".join((FEDERATION_REVISION, candidate.candidate_id, provider, operation_id,
                    candidate_path, candidate_origin, operation["method"], operation["path"],
                    json.dumps(query_bindings, sort_keys=True), json.dumps(query_values, sort_keys=True),
                    str(query_match),
                    receipt["receipt_sha256"] or "missing", receipt["status"], metadata["match_basis"]))
                links.append(ProviderLink(candidate_id=candidate.candidate_id, provider_id=provider,
                    operation_id=operation_id, linked_at=receipt["completed_at_utc"] or now,
                    evidence_ref=receipt["receipt_path"], link_id=hashlib.sha256(material.encode()).hexdigest(),
                    metadata=operation_metadata))
        return tuple(links)

    def _catalog_census(self, operations) -> dict:
        """Bounded catalog coverage: linkable GETs and non-GET operations."""
        entries = [operation for provider_entries in operations.values()
                   for operation in provider_entries]
        meta = self._catalog_meta or {}
        readable = [operation for operation in entries if operation["method"] in _READ_METHODS]
        linkable = [operation for operation in readable
                    if operation["query_bindings"] is not None]
        mismatches = sorted(operation["id"] for operation in entries
                            if operation.get("id_route_match") is False)
        methods: dict[str, int] = {}
        for operation in entries:
            methods[operation["method"]] = methods.get(operation["method"], 0) + 1
        raw_counts = dict(meta.get("raw_operations_by_provider") or {})
        for provider in PROVIDER_DOMAINS:
            raw_counts.setdefault(provider, 0)
        return {
            "schema_version": meta.get("schema_version"),
            "completeness": meta.get("completeness"),
            "coverage_gaps": list(meta.get("coverage_gaps") or []),
            "provenance_providers": list(meta.get("provenance_providers") or []),
            "provenance_sources": dict(meta.get("provenance_sources") or {}),
            "provenance_verified": list(meta.get("provenance_verified") or []),
            "raw_operations_by_provider": dict(sorted(raw_counts.items())),
            "raw_operations_total": meta.get("operations_total", len(entries)),
            "operations_total": len(entries),
            "rejected_operations": meta.get("rejected_operations", 0),
            "rejected_operation_ids": list(meta.get("rejected_operation_ids") or []),
            "operations_by_method": dict(sorted(methods.items())),
            "get_operations": len(readable),
            "linkable_get_operations": len(linkable),
            "unlinkable_get_operations": len(readable) - len(linkable),
            "non_get_operations": len(entries) - len(readable),
            "id_route_mismatches": len(mismatches),
            "id_route_mismatch_ids": mismatches[:20],
            "unmapped_operations": meta.get("unmapped_operations", 0),
            "unmapped_providers": list(meta.get("unmapped_providers") or []),
        }

    def readiness(self, licensing_path=None) -> dict:
        """Offline projection of the committed receipts, catalog and licensing ledger.

        It reports what the recorded evidence and stances would allow, never what
        is authorized. ``collection_fresh`` describes the receipt: a fresh,
        substantive, page-bearing collection. ``ready`` additionally requires at
        least one verified operation that still exists in the current catalog as
        a linkable GET route whose declared query bindings, if any, resolve
        exactly, and carries no recorded blocker, i.e. some candidate could reach
        the access gate at all. Neither is entitlement, authentication,
        present-day liveness or permission to collect; a credential-presence
        flag proves none of those. A candidate still needs its own matching link.
        The ``catalog`` census reports admission and coverage separately.
        """
        try:
            operations = self._operations()
            catalog_available = True
        except (OSError, ValueError, TypeError, KeyError):
            operations = {}
            catalog_available = False
        linkable = {operation["id"] for entries in operations.values()
                    for operation in entries
                    if operation["method"] in _READ_METHODS
                    and operation["query_bindings"] is not None}
        ledger = licensing_snapshot(licensing_path)
        stances = ledger["providers"]
        known = set(PROVIDER_DOMAINS)
        if ledger["status"] != "AVAILABLE":
            # Coverage was never assessed, so an empty list is not a pass.
            licensing_status, missing, unexpected = "UNAVAILABLE", [], []
        else:
            difference = licensing_coverage(ledger, known)
            missing, unexpected = difference["missing"], difference["extra"]
            licensing_status = "INCOMPLETE" if missing or unexpected else "AVAILABLE"
        providers = {}
        for provider in sorted(PROVIDER_DOMAINS):
            receipt = self._receipt(provider)
            collection_fresh = (receipt["status"] == "COLLECTED_PARTIAL"
                                and receipt["receipt_fresh"] is True
                                and receipt["substantive_work_performed"] is True
                                and receipt["collected_pages"] >= 1)
            catalog_raw = self._catalog_raw_count(provider) if catalog_available else None
            endpoint_match = self._endpoint_matches(provider, receipt)
            advanceable = [operation for operation in receipt["verified_operations"]
                           if operation in linkable
                           and not receipt["operation_blockers"].get(operation)]
            providers[provider] = {
                "status": receipt["status"],
                "receipt_status": receipt["receipt_status"],
                "receipt_fresh": receipt["receipt_fresh"],
                "receipt_sha256": receipt["receipt_sha256"],
                "completed_at_utc": receipt["completed_at_utc"],
                "credential_present": receipt["credential_present"],
                "preferred_repository": receipt["preferred_repository"],
                "collected_pages": receipt["collected_pages"],
                "substantive_work_performed": receipt["substantive_work_performed"],
                "verified_operations": len(receipt["verified_operations"]),
                "advanceable_operations": len(advanceable),
                "receipt_endpoint_count": receipt["endpoint_count"],
                "catalog_raw_operations": catalog_raw,
                "endpoint_count_matches_catalog": endpoint_match,
                "catalog_operations": len(operations.get(provider, ())),
                "catalog_linkable_operations": sum(
                    operation["method"] in _READ_METHODS
                    and operation["query_bindings"] is not None
                    for operation in operations.get(provider, ())),
                "operation_blockers": {operation: list(codes)
                                       for operation, codes in receipt["operation_blockers"].items()},
                "operation_blocker_count": sum(len(codes) for codes in receipt["operation_blockers"].values()),
                "collection_fresh": collection_fresh,
                "ready": collection_fresh and bool(advanceable) and endpoint_match is not False,
                "recorded_stance": None if provider not in stances else {
                    "license_class": stances[provider]["license_class"],
                    "redistribution_stance": stances[provider]["redistribution"],
                    "production_data_stance": stances[provider]["production_data"],
                    "review": stances[provider]["review"],
                    "review_evidence": stances[provider].get("review_evidence")},
            }
        return {
            "schema_version": READINESS_SCHEMA,
            "catalog_available": catalog_available,
            "catalog": self._catalog_census(operations),
            "licensing_status": licensing_status,
            "licensing_missing": missing,
            "licensing_unexpected": unexpected,
            "licensing_reviewed": sum(stances[provider]["review"] == "REVIEWED"
                                      for provider in known if provider in stances),
            "providers": providers,
            "summary": {
                "providers_total": len(providers),
                "ready": sum(item["ready"] for item in providers.values()),
                "collection_fresh": sum(item["collection_fresh"] for item in providers.values()),
                "blocked": sum(str(item["receipt_status"] or "").startswith("BLOCKED")
                               for item in providers.values()),
                "quota_paused": sum(item["receipt_status"] == "QUOTA_OR_RATE_LIMIT_PAUSED"
                                    for item in providers.values()),
                "standby": sum(item["status"] == _OWNER_STANDBY_STATUS for item in providers.values()),
                "stale": sum(item["status"] == "STALE_PROVIDER_EVIDENCE" for item in providers.values()),
                "missing_or_malformed": sum(item["status"] in {"MISSING_PROVIDER_EVIDENCE",
                                                             "MALFORMED_PROVIDER_EVIDENCE"}
                                           for item in providers.values()),
                "endpoint_counts_matched": sum(
                    item["endpoint_count_matches_catalog"] is True
                    for item in providers.values()),
                "endpoint_count_mismatches": sum(
                    item["endpoint_count_matches_catalog"] is False
                    for item in providers.values()),
            },
            "execution_authorized": False,
            "production_decision_authorized": False,
            "note": ("Credential presence is not authentication, entitlement or collection, "
                     "and a licensing stance is recorded rights metadata, not runtime authority."),
        }

    def _catalog_raw_count(self, provider: str) -> int | None:
        """Raw catalog rows for a provider; `None` only when no census exists."""
        raw = (self._catalog_meta or {}).get("raw_operations_by_provider")
        return None if not isinstance(raw, dict) else raw.get(provider, 0)

    def _endpoint_matches(self, provider: str, receipt: dict) -> bool | None:
        """Compare a receipt's count with the raw census; `None` is unverified."""
        raw = self._catalog_raw_count(provider)
        if receipt["endpoint_count"] is None or raw is None:
            return None
        return receipt["endpoint_count"] == raw

    def evidence_events(self, links: Iterable[ProviderLink]) -> tuple[QualificationEvent, ...]:
        links = tuple(links)
        if not links:
            return ()
        events, receipts = {}, {}
        # Re-resolve every persisted link against the current catalog: a replay
        # must not resurrect a link to an operation that is no longer a GET route
        # (or whose path has changed) just because the receipt verified it then.
        provider_operations = self._operations()
        catalog = {}
        for entries in provider_operations.values():
            for operation in entries:
                catalog[operation["id"]] = operation
        for link in links:
            operation = catalog.get(link.operation_id)
            if (link.provider_id not in PROVIDER_DOMAINS
                or operation is None
                or operation["method"] not in _READ_METHODS
                or link.metadata.get("operation_path") != operation["path"]
                or link.metadata.get("federation_revision") != FEDERATION_REVISION
                or link.metadata.get("transport_access_evidence") is not True
                or link.metadata.get("api_origin") != _PROVIDER_API_ORIGINS[link.provider_id]
                or link.metadata.get("operation_query_match") is not True
                or "operation_query_bindings" not in link.metadata):
                continue
            # The recorded candidate URL is the location evidence. Recompute its
            # origin, path match and stored location fields rather than trusting
            # metadata from a row that could have been rewritten after linking.
            identity = link.metadata.get("candidate_identity_url")
            if not isinstance(identity, str) or len(identity) > 4096:
                continue
            candidate = urlsplit(identity)
            candidate_origin = f"{candidate.scheme}://{candidate.netloc}"
            if candidate.scheme != "https" or candidate_origin != _PROVIDER_API_ORIGINS[link.provider_id]:
                continue
            candidate_path = candidate.path or "/"
            if not candidate_path.startswith("/"):
                continue
            entries = provider_operations[link.provider_id]
            path_match = _candidate_route_match(
                entries, operation["path"], candidate_path)
            if path_match is None:
                continue
            if (link.metadata.get("operation_path_match") != path_match
                    or link.metadata.get("candidate_path") != candidate_path
                    or link.metadata.get("api_origin") != candidate_origin):
                continue
            if link.provider_id not in receipts:
                receipts[link.provider_id] = self._receipt(link.provider_id)
            receipt = receipts[link.provider_id]
            if (receipt["receipt_sha256"] != link.metadata.get("receipt_sha256")
                or receipt["receipt_path"] != link.evidence_ref
                or receipt["status"] in _BLOCKERS
                or receipt["collected_pages"] < 1
                or receipt["substantive_work_performed"] is not True
                or receipt["status"] != "COLLECTED_PARTIAL"):
                continue
            # A counted receipt that contradicts the current catalog must not
            # promote access evidence, even if readiness is consulted separately.
            if self._endpoint_matches(link.provider_id, receipt) is False:
                continue
            if (link.metadata.get("operation_path_match") not in {"EXACT", "TEMPLATE"}
                or link.operation_id not in receipt["verified_operations"]
                or receipt["operation_blockers"].get(link.operation_id)):
                continue
            # The binding claim must be recomputable from the values the link
            # recorded and must equal the catalog's current binding set. A stored
            # `{}` cannot erase a required discriminator, and a stored variant
            # value cannot move a verified operation to another variant. Legacy
            # links without recorded values are re-linked rather than promoted.
            bindings = link.metadata.get("operation_query_bindings")
            if (not isinstance(bindings, dict) or operation["query_bindings"] is None
                    or bindings != operation["query_bindings"]):
                continue
            recorded = parse_qs(urlsplit(identity).query, keep_blank_values=True)
            if {name: recorded.get(name) for name in bindings} != {
                    name: [expected] for name, expected in bindings.items()}:
                continue
            material = "\0".join((FEDERATION_REVISION, link.candidate_id, link.provider_id, link.operation_id,
                                   receipt["receipt_sha256"], "ACCESS_TESTED"))
            events.setdefault(link.candidate_id, QualificationEvent(candidate_id=link.candidate_id,
                old_state=QualificationState.DISCOVERED, new_state=QualificationState.ACCESS_TESTED,
                occurred_at=receipt["completed_at_utc"], evidence_ref=receipt["receipt_path"],
                event_id=hashlib.sha256(material.encode()).hexdigest(), reason_code="EXISTING_PROVIDER_ACCESS_EVIDENCE",
                metadata={"provider_id": link.provider_id, "receipt_sha256": receipt["receipt_sha256"],
                          "operation_id": link.operation_id,
                          "api_origin": link.metadata["api_origin"],
                          "operation_query_bindings": link.metadata.get("operation_query_bindings"),
                          "qualification_scope": "operation_specific_access_only"}))
        return tuple(events[key] for key in sorted(events))


__all__ = ["ProviderFederator", "PROVIDER_DOMAINS", "READINESS_SCHEMA"]
