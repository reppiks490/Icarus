"""Transferable source-qualified scientific primitives, research only.

Reuses APEX identity/time contracts and ancestry. Adapted from the Phase XXII
causal anchor and adverse-path concepts without copying market observations.
No provider access, worker start, strategy mutation, or execution authority.
"""
from __future__ import annotations

import hashlib
import json
import re
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from .apex.contracts import normalize_evidence, evidence_id, parse_utc
from .apex.ancestry import EvidenceAncestry

MAX_RECORDS = 64
MAX_SAMPLES = 256
MAX_BYTES = 65536
RELEASE_SHA256 = "2d8941252d81643fee8a7791178d960d31709b8b7dafba60e57f2601f0962ede"
FLAGS = {"execution_authorized": False, "production_decision_authorized": False}
SOURCE_PINS = {
    "phase22_concepts": "1a8409c982e1da67ca8dcc40ba9db988f3cd7b79",
    "apex_contracts": "5a50d43ed2ec4445776ba66b9498f48feb998b93",
    "engine_manifest": "1ce5c66892020ebd2831dfc78242dee525c6c2bc",
}
# The source pins identify historical code/metadata inputs, not authenticated
# data, a provider entitlement, or a current runtime observation.


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")


def _digest(value):
    return hashlib.sha256(_canonical(value)).hexdigest()


def _number(value):
    if type(value) is int:
        if abs(value) > 10**12:
            raise ValueError("numeric magnitude exceeds bound")
    elif type(value) is not str or len(value) > 40 or not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+|/[1-9][0-9]*)?", value):
        raise ValueError("bounded exact integer or decimal/rational text required")
    try:
        result = Fraction(value)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError("invalid rational") from exc
    if abs(result) > 10**12 or result.denominator > 10**9:
        raise ValueError("rational exceeds bounds")
    return result


def _family(row):
    source = row["source"]
    # Copies/revisions of a source record do not manufacture new families.
    return source["source_repo"], source["source_record_id"]


def _records(records):
    if not isinstance(records, list) or len(records) > MAX_RECORDS:
        raise ValueError("invalid evidence population size")
    rows = {}
    for raw in records:
        if not isinstance(raw, dict):
            raise ValueError("invalid evidence record")
        if (raw.get("execution_authorized") is not False
                or raw.get("production_decision_authorized") is not False):
            raise ValueError("research authority required")
        normalized = normalize_evidence(raw)
        eid = raw.get("evidence_id")
        if eid != evidence_id(normalized) or eid in rows:
            raise ValueError("evidence identity mismatch or duplicate")
        if {k:v for k,v in raw.items() if k not in ("evidence_id","local_received_at")} != normalized:
            raise ValueError("noncanonical evidence record")
        local = parse_utc(raw.get("local_received_at"), "local_received_at")
        if local < parse_utc(normalized["calculated_at"], "calculated_at"):
            raise ValueError("invalid local receipt chronology")
        rows[eid] = {**normalized, "evidence_id": eid, "local_received_at": raw["local_received_at"]}
    if len(_canonical(rows)) > MAX_BYTES:
        raise ValueError("evidence exceeds byte bound")
    return rows


def _known(row):
    return parse_utc(row["local_received_at"], "local_received_at")


def _valid(row, cutoff):
    return (_known(row) <= cutoff and parse_utc(row["valid_from"], "valid_from") <= cutoff
            and (row["valid_until"] is None or cutoff < parse_utc(row["valid_until"], "valid_until")))


def anchor_state(records, cutoff, subject, max_age_seconds):
    """Select the latest available exact-subject observed anchor; abstain on conflict."""
    rows = _records(records)
    cut = parse_utc(cutoff, "cutoff")
    if not isinstance(subject, str) or not subject.strip() or len(subject)>300 or type(max_age_seconds) is not int or not 0<=max_age_seconds<=31536000:
        raise ValueError("invalid anchor policy")
    eligible = []
    for row in rows.values():
        obs = parse_utc(row["observed_at"], "observed_at")
        if (row["subject"]==subject and row["kind"]=="observed"
                and not row["dependencies"] and _valid(row, cut)
                and 0 <= (cut-obs).total_seconds() <= max_age_seconds):
            eligible.append((obs, _number(row["value"]), row))
    if not eligible:
        return {"status":"UNAVAILABLE","value":None,"root_families":0,"evidence_ids":[],**FLAGS}
    latest = max(x[0] for x in eligible)
    top = [x for x in eligible if x[0]==latest]
    values = {x[1] for x in top}
    conflict = len(values)!=1 or any(x[2]["contradictions"] for x in top)
    return {"status":"CONFLICT" if conflict else "QUALIFIED",
            "value":None if conflict else str(next(iter(values))),
            "root_families":len({_family(x[2]) for x in top}),
            "evidence_ids":sorted(x[2]["evidence_id"] for x in top),**FLAGS}


def independence_report(records, selected, cutoff):
    """Connected overlap groups, not proof of statistical independence.

    Uses APEX ancestry for graph integrity and a stricter root-family rule
    that collapses revisions, copied subsystem labels, and transitive overlap.
    """
    rows = _records(records)
    cut = parse_utc(cutoff,"cutoff")
    if not isinstance(selected,list) or not 1<=len(selected)<=32 or any(not isinstance(e,str) for e in selected) or len(set(selected))!=len(selected):
        raise ValueError("invalid selected evidence")
    graph = EvidenceAncestry()
    for row in rows.values():
        graph.add(row)
    @lru_cache(maxsize=MAX_RECORDS*(MAX_RECORDS+1))
    def roots(eid, asof):
        row = rows.get(eid)
        if row is None or not _valid(row,asof) or row["kind"]=="unavailable" or row["contradictions"]:
            raise ValueError("missing, unavailable or temporally invalid dependency")
        deps = row["dependencies"]
        if not deps:
            if row["kind"]!="observed":
                raise ValueError("unobserved leaf cannot provide independent support")
            return {_family(row)}
        if row["kind"]=="observed":
            raise ValueError("observed root cannot hide dependencies")
        # Dependency must already be locally available when the child is
        # calculated, not merely by the current retrospective cutoff.
        child_time=parse_utc(row["calculated_at"],"calculated_at")
        out=set()
        for dep in deps:
            out.update(roots(dep,child_time))
        return out
    claim_roots={}
    for eid in sorted(selected):
        graph.roots(eid)  # validates missing dependencies and cycles first
        claim_roots[eid]=roots(eid,cut)
    remaining=set(selected)
    components=[]
    while remaining:
        component={min(remaining)}
        families=set(claim_roots[next(iter(component))])
        remaining-=component
        while True:
            linked={e for e in remaining if claim_roots[e] & families}
            if not linked:
                break
            for e in linked:
                families.update(claim_roots[e])
            component.update(linked)
            remaining-=linked
        components.append(sorted(component))
    return {"nominal_claims":len(selected),"root_families":len(set().union(*claim_roots.values())),
            "disjoint_components":len(components),"components":components,
            "independence_proven":False,"meaning":"SOURCE_FAMILY_OVERLAP_ONLY",**FLAGS}


def sampled_adverse_bounds(entry, direction, samples, expected):
    """Exact bounds on adverse deviation at declared samples, never between them.

    direction='long' measures downward deviation; 'short' upward. This
    abstraction also applies to throughput degradation and resource overshoot.
    Missing samples remove the upper bound rather than imply no adverse move.
    """
    base=_number(entry)
    if direction not in ("long","short"):
        raise ValueError("invalid deviation direction")
    if not isinstance(expected,list) or not 1<=len(expected)<=MAX_SAMPLES or any(type(x) is not int or not 0<=x<=10**12 for x in expected) or expected!=sorted(set(expected)):
        raise ValueError("invalid expected sample schedule")
    if not isinstance(samples,list) or len(samples)>len(expected):
        raise ValueError("invalid sample count")
    observed={}
    wanted=set(expected)
    for sample in samples:
        if not isinstance(sample,(list,tuple)) or len(sample)!=3:
            raise ValueError("invalid sample shape")
        t,low,high=sample
        if type(t) is not int or t not in wanted or t in observed:
            raise ValueError("unexpected or duplicate sample")
        low,high=_number(low),_number(high)
        if low>high:
            raise ValueError("invalid interval")
        observed[t]=(max(Fraction(0),base-high if direction=="long" else low-base),
                     max(Fraction(0),base-low if direction=="long" else high-base))
    missing=sorted(wanted-set(observed))
    return {"lower":str(max(x[0] for x in observed.values())) if observed else None,
            "upper":str(max(x[1] for x in observed.values())) if not missing else None,
            "coverage":"MISSING_SAMPLES" if missing else "COMPLETE_SAMPLES",
            "expected_samples":len(expected),"observed_samples":len(observed),
            "missing_samples":missing,"continuous_path_bound":False,**FLAGS}


def _fixture(name,value,*,obs=1,recv=2,calc=3,local=4,commit="a"*40,subsystem="fixture",kind="observed",deps=()):
    def t(n): return "2026-01-01T00:00:%02dZ" % n
    row=normalize_evidence(dict(kind=kind,subject="fixture:dated-1",value=value,
        source=dict(subsystem=subsystem,source_repo="fixture/source",source_commit=commit,source_record_id=name),
        observed_at=t(obs),received_at=t(recv),calculated_at=t(calc),valid_from=t(obs),valid_until=None,
        confidence=1.,quality=1.,dependencies=list(deps),contradictions=[],falsifiers=[]))
    return dict(row,evidence_id=evidence_id(row),local_received_at=t(local))


def science_demo():
    """Fixed, explicitly synthetic evidence and counterexamples."""
    a=_fixture("a","100.25")
    b=_fixture("b","101")
    copy=_fixture("a","100.25",commit="b"*40,subsystem="copy")
    c=_fixture("c","102")
    d=_fixture("d","103")
    late=_fixture("late","999",obs=5,recv=6,calc=7,local=8)
    ab=_fixture("ab","1",kind="derived",deps=(a["evidence_id"],b["evidence_id"]),obs=4,recv=5,calc=6,local=7)
    bc=_fixture("bc","1",kind="derived",deps=(b["evidence_id"],c["evidence_id"]),obs=4,recv=5,calc=6,local=7)
    cut="2026-01-01T00:00:05Z"
    payload={"schema":"icarus-blackbox-science-v1","evidence_grade":"SYNTHETIC_FIXTURE",
        "source_pins":SOURCE_PINS, "research_active":False, **FLAGS,
        "anchors":{"asof":anchor_state([a,late],cut,a["subject"],10),
                   "conflict":anchor_state([a,copy,b],cut,a["subject"],10)},
        "independence":independence_report([a,b,c,d,copy,ab,bc],[x["evidence_id"] for x in (copy,ab,bc,d)],"2026-01-01T00:00:08Z"),
        "path_domains":[
            {"domain":"market_deviation","result":sampled_adverse_bounds("100","long",[(1,"98","99"),(2,"95","96")],[1,2])},
            {"domain":"provider_latency","result":sampled_adverse_bounds("100","short",[(1,"101","102")],[1,2])},
            {"domain":"worker_resource","result":sampled_adverse_bounds("100","short",[(1,"101.25","102.5")],[1])}
        ]}
    return {**payload,"receipt_id":_digest(payload)}


def science_snapshot(path=None):
    """Read only the committed fixture receipt. No experiment runs in HTTP."""
    source=Path(path) if path is not None else Path(__file__).with_name("blackbox-science-release.json")
    denied={"status":"UNAVAILABLE","receipt":None,**FLAGS}
    try:
        if source.is_symlink() or not source.is_file() or source.stat().st_size>MAX_BYTES:
            return denied
        with source.open("rb") as handle:
            raw=handle.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES or hashlib.sha256(raw.replace(b"\r\n",b"\n")).hexdigest()!=RELEASE_SHA256:
            return denied
        data=json.loads(raw)
        if (data["receipt_id"]!=_digest({k:v for k,v in data.items() if k!="receipt_id"})
                or data["source_pins"]!=SOURCE_PINS or data["evidence_grade"]!="SYNTHETIC_FIXTURE"
                or data["research_active"] is not False
                or data["execution_authorized"] is not False or data["production_decision_authorized"] is not False):
            return denied
        return {"status":"AVAILABLE","receipt":data,**FLAGS}
    except (OSError,ValueError,TypeError,KeyError,UnicodeError):
        return denied
