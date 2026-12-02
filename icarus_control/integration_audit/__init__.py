"""Read-only integration audit for the ICARUS multi-agent coordination mirror.

Workers that cannot write to ``reppiks490/icarus-owner-actions`` publish their session,
event and summary records under ``coordination/bus``. This package audits that local
mirror for a lead before anything is relayed or merged, reproducing the canonical
fabric's compiled-view rules. It never writes coordination records, mutates the
runtime, or authorizes execution, trading, merge or publication.
"""
from __future__ import annotations

from .index import build_index
from .packet import (
    audit,
    build_parser,
    cmd_conflicts,
    cmd_index,
    cmd_report,
    cmd_reservations,
    cmd_validate,
    main,
    parse_now,
)
from .records import (
    DEFAULT_MIRROR,
    EVENT_SCHEMA,
    EVENT_TYPES,
    REPO_RE,
    ROLES,
    SCHEMA_VERSION,
    SESSION_ID_RE,
    SESSION_SCHEMA,
    SUMMARY_RESULTS,
    SUMMARY_SCHEMA,
    TERMINAL_TYPES,
    authority_declarations,
    load_mirror,
    mirror_warnings,
    validate_mirror,
)
from .refs import check_refs, snapshot_refs
from .reservations import compile_reservations, find_conflicts
from .roles import role_receipts

__all__ = [
    "DEFAULT_MIRROR",
    "EVENT_SCHEMA",
    "EVENT_TYPES",
    "REPO_RE",
    "ROLES",
    "SCHEMA_VERSION",
    "SESSION_ID_RE",
    "SESSION_SCHEMA",
    "SUMMARY_RESULTS",
    "SUMMARY_SCHEMA",
    "TERMINAL_TYPES",
    "audit",
    "authority_declarations",
    "build_index",
    "build_parser",
    "check_refs",
    "cmd_conflicts",
    "cmd_index",
    "cmd_report",
    "cmd_reservations",
    "cmd_validate",
    "compile_reservations",
    "find_conflicts",
    "load_mirror",
    "main",
    "mirror_warnings",
    "parse_now",
    "role_receipts",
    "snapshot_refs",
    "validate_mirror",
]
