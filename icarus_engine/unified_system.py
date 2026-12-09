"""Compose the existing research registry, journal and receipt readers."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from .brain import SUBSYSTEMS, _check_journal_file, _journal_path, _stored_event
from .subsystem_realization import EVIDENCE, REGISTRY_ONLY_REASONS
from .unified_intelligence import IntelligenceClaim, UnifiedIntelligenceSpine

SCHEMA = "icarus-unified-system-v1"
CLAIM_SCHEMA = "icarus-comparable-claim-v1"
FLAGS = {"execution_authorized": False, "production_decision_authorized": False}
JOURNAL_BYTES = 2 * 1024 * 1024
MAX_GROUPS = 64
MAX_GROUP_CLAIMS = 64
REPLAY_FILE = Path(__file__).with_name("unified-replay.json")
REPLAY_SHA256 = "8dfeb532a08b0ed88e7976141da4a7c47fa4f1b05a76334e61c52ad4d61508e0"
ATLAS = {"blackbox": "Blackbox", "horizon": "Horizon", "rios": "RIOS",
         "oracle-phase22": "Oracle Phase XXII", "blackbox-science": "Blackbox Science",
         "causal-router": "Causal Research Router"}
_ID = re.compile(r"[A-Za-z0-9_.:/-]{1,96}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_LINKS = {"apex-omega": "/#apex", "learning-fabric": "/#learning", "daedalus": "/#research",
          "parallax": "/#parallax", "dreamstate": "/#parallax", "omnigenesis": "/#omnigenesis",
          "data": "/#evidence", "blackbox": "/blackbox#transfer", "horizon": "/blackbox#horizon",
          "rios": "/blackbox#rios", "oracle-phase22": "/blackbox#oracle-benchmark",
          "blackbox-science": "/blackbox#science", "causal-router": "#replay"}


def _instant(value):
    if not isinstance(value, str) or not 10 <= len(value) <= 40:
        raise ValueError("a timezone-aware ISO timestamp is required")
    result = datetime.fromisoformat(value.removesuffix("Z") + ("+00:00" if value.endswith("Z") else ""))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("a timezone-aware ISO timestamp is required")
    return result.astimezone(timezone.utc)


def _iso(instant):
    return instant.isoformat().replace("+00:00", "Z")


def _journal(base_dir, boundary):
    """Read the bounded journal tail through one checked, read-only descriptor."""
    path = _journal_path(base_dir)
    try:
        metadata = path.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
            raise ValueError("journal is not a private regular file")
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0)
                             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(descriptor, "rb") as stream:
            _check_journal_file(path, stream.fileno())
            size = os.fstat(stream.fileno()).st_size
            begin = max(0, size - JOURNAL_BYTES)
            stream.seek(begin)
            raw = stream.read(size - begin)
            _check_journal_file(path, stream.fileno())
            if len(raw) != size - begin:
                raise ValueError("journal shrank while reading")
        limited = begin > 0
    except FileNotFoundError:
        return [], {"status": "AVAILABLE", "window_limited": False, "rejected": 0, "records": 0}
    except (OSError, ValueError):
        return [], {"status": "UNAVAILABLE", "window_limited": False, "rejected": 0, "records": 0}
    if limited:
        raw = raw.partition(b"\n")[2]
    lines = raw.split(b"\n")
    rejected = int(bool(lines.pop()))
    events = {}
    for line in lines:
        try:
            item = _stored_event(json.loads(line.decode("utf-8")))
            stamp = _instant(item["recorded_at"])
            if stamp <= boundary:
                previous = events.get(item["id"])
                if previous is None or stamp < previous[0]:
                    events[item["id"]] = stamp, item
        except (ValueError, TypeError, RecursionError, OverflowError):
            rejected += 1
    rows = sorted(events.values(), key=lambda pair: (pair[0], pair[1]["id"]))
    return [item for _, item in rows], {
        "status": "PARTIAL" if rejected or limited else "AVAILABLE",
        "window_limited": limited, "rejected": rejected, "records": len(rows),
    }


def _member_rows():
    members = {}
    for item in SUBSYSTEMS:
        key = item["id"]
        members[key] = {
            **item,
            "realization": "REFERENCED" if key in EVIDENCE else
                           "REGISTRY_ONLY" if key in REGISTRY_ONLY_REASONS else "UNVERIFIED",
            "detail": REGISTRY_ONLY_REASONS.get(key, ""),
            "provenance": "Adaptive Brain subsystem registry",
        }
    for key, title in ATLAS.items():
        members[key] = {"id": key, "title": title, "owner": "research",
                        "job": "Research evidence and reproducible diagnostics.",
                        "realization": "RESEARCH_COMPONENT", "detail": "", "provenance": "Research integration"}
    for key, member in members.items():
        member.update(status="NO_RECEIPT", recorded_at=None, contribution_count=0, receipts=[],
                      link=_LINKS.get(key))
    return members


def _receipt(key, status, scope, summary, reference=None):
    return {"id": key, "status": status, "scope": scope, "summary": summary, "reference": reference}


def _current_receipts(root, monitor, replay):
    from .blackbox import snapshot as blackbox_snapshot
    from .corpus_evidence import snapshot as corpus_snapshot
    from .discovery_registry.receipts import snapshot as discovery_snapshot
    from .oracle_benchmark_receipt import oracle_benchmark_snapshot

    try:
        native = monitor.snapshot() if monitor else {}
    except (OSError, ValueError):
        native = {}
    if native.get("workspace_id") != "main" or any(native.get(k) is not False for k in FLAGS):
        native = {}
    status = native.get("state", "UNAVAILABLE")
    for key, title, count in (
        ("nexus", "source-health streams", native.get("nexus", {}).get("stream_count")),
        ("aion", "journal observations", native.get("aion", {}).get("event_count")),
    ):
        detail = f"{count} {title} in the last main-workspace snapshot." if type(count) is int else "No main-workspace observation."
        if key == "aion" and native.get("aion", {}).get("chain_verified") is True:
            detail += " The journal chain was verified by the monitor."
        yield _receipt(key, status, "Native monitoring cache", detail, native.get("source_revision"))
    corpus = corpus_snapshot()
    yield _receipt("data", corpus["status"], "Engine corpus consumption",
                   f"{len(corpus['corpora'])} pinned corpus receipts.", corpus.get("source_commit"))
    discovery = discovery_snapshot(root)
    yield _receipt("supermesh-x", discovery["status"], "Provider catalog metadata",
                   f"{discovery['catalogs_available']} of {discovery['catalogs_expected']} catalog receipts available.")
    atlas = blackbox_snapshot()
    transfer = atlas.get("experiment") or {}
    yield _receipt("blackbox", atlas["status"], "Synthetic transfer fixture",
                   f"{len(transfer.get('domains', ())) } evaluated domains.", transfer.get("receipt_id"))
    for key, label in (("science", "blackbox-science"), ("horizon", "horizon")):
        wrapped = atlas[key]
        receipt = wrapped.get("receipt") or {}
        yield _receipt(label, wrapped["status"], "Synthetic research fixture",
                       "Packaged research receipt.", receipt.get("receipt_id"))
    rios = atlas.get("rios_audit") or {}
    verdict = rios.get("result", {}).get("verdict", "UNAVAILABLE")
    yield _receipt("rios", verdict, "Synthetic retrospective audit", "Published R5 audit verdict.", rios.get("audit_id"))
    oracle = atlas["oracle"]
    yield _receipt("oracle", "HISTORICAL", "Original-method cohort",
                   f"{oracle['windows_scored']} of {oracle['windows_frozen']} frozen windows scored.",
                   oracle.get("source_commit"))
    benchmark = oracle_benchmark_snapshot()
    dates = (benchmark.get("receipt") or {}).get("target_dates", [])
    yield _receipt("oracle-phase22", benchmark["status"], "Retrospective aggregate benchmark",
                   f"{len(dates)} registered benchmark dates.", benchmark.get("sha256"))
    if replay["receipt"]:
        for key, detail in (
            ("causal-router", "Fold-local development feedback and frozen holdout decisions."),
            ("csv-evidence-lab", "Structure and input identity of the synthetic CSV."),
            ("daedalus", "Purged walk-forward folds and embargo."),
            ("aion", "As-of feature admission and a paired availability control."),
            ("horizon", "Paired correctness bounds on the full opportunity set."),
        ):
            yield _receipt(key, "AVAILABLE", "Cross-repository synthetic replay", detail,
                           replay["receipt"]["receipt_id"])
    else:
        yield _receipt("causal-router", "UNAVAILABLE", "Cross-repository synthetic replay",
                       "Packaged replay is unavailable.")


def _load_replay():
    unavailable = {"status": "UNAVAILABLE", "receipt": None}
    try:
        if REPLAY_FILE.is_symlink() or not REPLAY_FILE.is_file():
            return unavailable
        with REPLAY_FILE.open("rb") as file:
            raw = file.read(65537)
        normalized = raw.replace(b"\r\n", b"\n")
        if len(raw) > 65536 or hashlib.sha256(normalized).hexdigest() != REPLAY_SHA256:
            return unavailable
        receipt = json.loads(raw)
        if (receipt.get("schema") != "icarus-unified-replay-v1"
                or receipt.get("evidence_grade") != "SYNTHETIC_REPLAY"
                or any(receipt.get(k) is not False for k in FLAGS)):
            return unavailable
        return {"status": "AVAILABLE", "receipt": receipt, "sha256": REPLAY_SHA256}
    except (OSError, ValueError, TypeError, AttributeError):
        return unavailable


def _claim(event, source):
    details = event["details"]
    if not isinstance(details, dict) or "unified_claim" not in details:
        return None
    claim = details["unified_claim"]
    fields = {"schema", "question", "context", "horizon_seconds", "stance", "confidence", "observed_at"}
    if (not isinstance(claim, dict) or set(claim) != fields or claim.get("schema") != CLAIM_SCHEMA
            or any(not isinstance(claim[key], str) or not _ID.fullmatch(claim[key])
                   for key in ("question", "context"))
            or not event["evidence"] or any(not _DIGEST.fullmatch(item) for item in event["evidence"])):
        raise ValueError("invalid comparable claim")
    observed = _iso(_instant(claim["observed_at"]))
    return IntelligenceClaim(
        source, "experiment", claim["question"], claim["stance"], claim["confidence"], "derived",
        observed, event["recorded_at"], regime=claim["context"], horizon_seconds=claim["horizon_seconds"],
        lineage=tuple(event["evidence"]),
    ).normalized()


def _families(rows):
    """Connect overlapping evidence and repeat reports by one subsystem transitively."""
    clusters = []
    for row in rows:
        lineage = {"evidence:" + key for key in row["lineage"]} | {"source:" + row["source"]}
        linked = [cluster for cluster in clusters if lineage & cluster[0]]
        group = [row]
        for cluster in linked:
            lineage |= cluster[0]
            group.extend(cluster[1])
            clusters.remove(cluster)
        clusters.append((lineage, group))
    return [group for _, group in clusters]


def _finding(key, rows, journal):
    question, context, horizon = key
    spine = UnifiedIntelligenceSpine()
    families = _families(rows)
    for group in families:
        representative = max(group, key=lambda row: (row["confidence"], row["source"]))
        spine.ingest(representative)
    fused = spine.snapshot()["fused_state"][0]
    signs = {(row["stance"] > 0) for row in rows if row["stance"] != 0 and row["confidence"] > 0}
    conflict = len(signs) == 2
    status = ("PARTIAL_JOURNAL" if journal["status"] != "AVAILABLE" else
              "DISPUTED" if conflict else "NO_WEIGHT" if fused["consensus_stance"] is None else "COMPOSED")
    return {
        "question": question, "context": context, "horizon_seconds": horizon,
        "consensus_stance": fused["consensus_stance"] if status == "COMPOSED" else None,
        "weighted_disagreement": fused["weighted_disagreement"] if status == "COMPOSED" else None,
        "directional_conflict": conflict, "status": status,
        "family_count": len(families), "source_count": len({row["source"] for row in rows}),
        "contributors": [
            {"source": row["source"], "stance": row["stance"], "confidence": row["confidence"],
             "evidence": row["lineage"], "recorded_at": row["received_at"], "observed_at": row["observed_at"]}
            for row in rows
        ],
    }


def snapshot(base_dir, repository_root, monitor=None, *, as_of=None, now=None):
    """Return one owner-visible, read-only projection. Historical reads use journal data only."""
    latest = now or datetime.now(timezone.utc)
    boundary = _instant(as_of) if as_of is not None else latest
    if boundary > latest:
        raise ValueError("journal cutoff is in the future")
    events, journal = _journal(base_dir, boundary)
    members = _member_rows()
    latest_claims = {}
    for item in events:
        key = item["subject"].lower()
        if item["kind"] != "subsystem" or key not in members:
            continue
        members[key].update(status="REPORTED", recorded_at=item["recorded_at"], detail=item["summary"])
        try:
            claim = _claim(item, key)
            if claim:
                group = claim["semantic_key"], claim["regime"], claim["horizon_seconds"]
                # Historical cutoffs select an earlier revision without blending
                # superseded reports from the same subsystem into the finding.
                received = _instant(claim["received_at"])
                previous = latest_claims.get((group, key))
                if previous is None or received > previous[0]:
                    latest_claims[(group, key)] = received, [claim]
                elif received == previous[0]:
                    previous[1].append(claim)
        except (ValueError, TypeError, OverflowError):
            journal["rejected"] += 1
            journal["status"] = "PARTIAL"
    groups = defaultdict(list)
    for (group, _source), (_received, claims) in latest_claims.items():
        groups[group].extend(claims)
    if len(groups) > MAX_GROUPS or any(len(rows) > MAX_GROUP_CLAIMS for rows in groups.values()):
        journal.update(status="PARTIAL", window_limited=True)
    def last_report(key):
        return max(_instant(row["received_at"]) for row in groups[key])
    keys = sorted(groups, key=lambda key: (last_report(key), key), reverse=True)[:MAX_GROUPS]
    findings = [_finding(key, groups[key][-MAX_GROUP_CLAIMS:], journal) for key in keys]
    counts = Counter(item["source"] for finding in findings for item in finding["contributors"])
    for key, count in counts.items():
        members[key].update(status="CONTRIBUTING", contribution_count=count)
    replay = {"status": "CURRENT_ONLY", "receipt": None} if as_of is not None else _load_replay()
    if as_of is None:
        for receipt in _current_receipts(repository_root, monitor, replay):
            member = members[receipt["id"]]
            member["receipts"].append(receipt)
            if member["status"] == "NO_RECEIPT" and receipt["status"] not in {"STARTING", "UNAVAILABLE", "STOPPED"}:
                member["status"] = "RECEIPT"
    rows = sorted(members.values(), key=lambda row: row["title"].casefold())
    return {
        "schema_version": SCHEMA, "scope": "MAIN_ENGINE_RESEARCH",
        "mode": "AS_OF" if as_of is not None else "CURRENT", "as_of": _iso(boundary),
        "members": rows, "journal": journal, "findings": findings, "replay": replay,
        "coverage": {"members": len(rows), "with_receipts": sum(row["status"] == "RECEIPT"
                     or any(receipt["status"] not in {"UNAVAILABLE", "STARTING", "STOPPED"} for receipt in row["receipts"])
                     for row in rows), "with_contributions": len(counts),
                     "registry_only": sum(row["realization"] == "REGISTRY_ONLY" for row in rows)},
        **FLAGS,
    }
