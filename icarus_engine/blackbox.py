"""Bounded offline Blackbox research and read-only receipt projection.

No provider, account, scheduler, order, or production authority. The demo
uses deliberately constructed synthetic cases, not historical market evidence.
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
import operator
import re
from pathlib import Path
from statistics import mean, median, pstdev

MAX_WINDOW = 256
MAX_MAGNITUDE = 1e12
MAX_RESULT = 1e15
MAX_RECEIPT = 65536
THRESHOLD = 3.0
SCORE_DECIMAL_PLACES = 12
EXPRESSION = "abs(delta) / scale"
PRIMITIVE = {
    "name": "Robust standardized location change",
    "expression": EXPRESSION,
    "domain": "bounded finite numeric windows with nonzero reference MAD",
    "invariants": ["translation", "positive scale"],
    "limitations": ["zero-scale abstention", "small shifts can be missed",
                    "not a causal inference or trading signal"],
    "candidate_status": "RESEARCH_ONLY",
}
GEOMETRY_PRIMITIVE = {
    "name": "Fixed-anchor lattice identifiability",
    "expression": "abs(offset - round(offset / spacing) * spacing)",
    "domain": "bounded ordered observations and predeclared candidate spacings",
    "invariants": ["translation", "positive scale with scaled tolerance"],
    "limitations": ["identifiability only within enumerated candidates",
                    "does not establish causality or forecasting accuracy"],
    "candidate_status": "RESEARCH_ONLY",
}
ORACLE = {
    "source_commit": "0feca1e0324caf32b34658b2f07be844932ab06f",
    "source_blob": "98f70d4618e9df50580d2a6bee4c7f3c0de15997",
    "source_path": "dispatch/coordination.md",
    "source_repository": "reppiks490/icarus-context-ledger",
    "as_of": "2026-12-07",
    "original_method_gates_passed": 2, "original_method_gates_expected": 10,
    "windows_scored": 0, "windows_frozen": 15,
    "grade": "HISTORICAL_REPORTED_HANDOFF", "live_status": "UNKNOWN",
}
RIOS = {
    "source_commit": "630ad6f365d4aa3a6787a81ced3367d91338af9d",
    "source_blob": "31801a50deadda748e7c16c2051bbff58bc0f69f",
    "source_path": "fixtures/rios_r5/README.md",
    "source_repository": "reppiks490/icarus-context-ledger",
    "reported_tests": 167, "revision": "R5",
    "grade": "HISTORICAL_REPORTED_ISOLATED_LINUX",
    "runtime_integrated": False, "independent_review": "PENDING",
    "live_status": "UNKNOWN",
}
# Updated only by a reviewed release, not from a request or local state.
RELEASE_SHA256 = "06d627d0fb2cffced5a9b19c8de4aa0630dc0860e2cec2a9032f47ad8957c553"

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def identity(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _number(value, bound=MAX_RESULT):
    if type(value) not in (int, float) or abs(value) > bound or not math.isfinite(value):
        raise ValueError("nonfinite or out-of-range numeric value")
    return float(value)


def compile_expression(expression):
    """Compile a tiny arithmetic AST into closures; never eval or exec text."""
    if not isinstance(expression, str) or len(expression) > 160:
        raise ValueError("expression exceeds bound")
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("invalid expression") from exc
    if sum(1 for _ in ast.walk(tree)) > 32:
        raise ValueError("expression exceeds node bound")
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv}
    def build(node):
        if isinstance(node, ast.Constant):
            value = _number(node.value, MAX_MAGNITUDE)
            return lambda _: value
        if isinstance(node, ast.Name) and node.id in ("delta", "scale"):
            key = node.id
            return lambda values: _number(values[key], MAX_MAGNITUDE)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            operand = build(node.operand)
            sign = -1 if isinstance(node.op, ast.USub) else 1
            return lambda values: _number(sign * operand(values))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "abs" and len(node.args) == 1 and not node.keywords:
            operand = build(node.args[0])
            return lambda values: abs(operand(values))
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            left, right, operation = build(node.left), build(node.right), ops[type(node.op)]
            return lambda values: _number(operation(left(values), right(values)))
        raise ValueError("unsupported mathematical operation")
    fn = build(tree.body)
    def run(values):
        if not isinstance(values, dict) or set(values) != {"delta", "scale"}:
            raise ValueError("explicit input variables required")
        try:
            return _number(fn(values))
        except (ArithmeticError, KeyError, OverflowError) as exc:
            raise ValueError("undefined mathematical result") from exc
    return run


def _window(values):
    if not isinstance(values, (list, tuple)) or not 6 <= len(values) <= MAX_WINDOW:
        raise ValueError("window must contain 6 to 256 values")
    return [_number(x, MAX_MAGNITUDE) for x in values]


def shift_score(reference, observed, *, robust=True):
    a, b = _window(reference), _window(observed)
    center = median if robust else mean
    location = center(a)
    scale = median([abs(x-location) for x in a]) if robust else pstdev(a)
    if scale == 0:
        return None
    return compile_expression(EXPRESSION)({"delta": center(b)-location, "scale": scale})


def lattice_identifiability(observations, spacings, *, tolerance):
    """Compare every declared grid at the first observed anchor, never tune it."""
    if not isinstance(observations, (list, tuple)) or not 4 <= len(observations) <= MAX_WINDOW:
        raise ValueError("invalid observation count")
    points = [_number(x, MAX_MAGNITUDE) for x in observations]
    if any(b <= a for a, b in zip(points, points[1:])):
        raise ValueError("strictly increasing distinct observations required")
    if not isinstance(spacings, (list, tuple)) or not 1 <= len(spacings) <= 64:
        raise ValueError("invalid candidate count")
    candidates = sorted(_number(x, MAX_MAGNITUDE) for x in spacings)
    uncertainty = _number(tolerance, MAX_MAGNITUDE)
    if candidates[0] <= 0 or len(set(candidates)) != len(candidates) or not 0 <= uncertainty < candidates[0]/2:
        raise ValueError("non-identifiable candidate or tolerance")
    offsets = [x-points[0] for x in points]
    if offsets[-1]/candidates[0] > 1e9:
        raise ValueError("lattice ratio exceeds numerical bound")
    fits = []
    for spacing in candidates:
        residuals = [abs(x-round(x/spacing)*spacing) for x in offsets]
        worst = max(residuals)
        fits.append({"spacing": spacing, "maximum_residual": worst, "admissible": worst <= uncertainty})
    valid = [x["spacing"] for x in fits if x["admissible"]]
    return {"status": "NO_FIT" if not valid else "AMBIGUOUS" if len(valid)>1 else "UNIQUE_WITHIN_CANDIDATES",
            "admissible_spacings": valid, "selected_spacing": valid[0] if len(valid)==1 else None,
            "anchor": points[0], "tolerance": uncertainty, "candidates": fits}


def geometry_demo():
    cases = [
        ("alias", [0,8,16,24], [2,4,8], 0),
        ("unique", [0,5,10,15], [4,5,6], .01),
        ("no_fit", [0,3,7,11], [4,5], .01),
    ]
    return {"primitive_id": identity(GEOMETRY_PRIMITIVE), "evidence_grade": "SYNTHETIC_FIXTURE",
            "cases": [{"id": name, "observations": obs, "spacings": grid, "tolerance": tol,
                       "result": lattice_identifiability(obs,grid,tolerance=tol)}
                      for name,obs,grid,tol in cases],
            "execution_authorized": False}


def demo_cases():
    """Construct fixed synthetic stress cases; no tuning or real held-out evidence."""
    base = [-2, -1, 0, 0, 1, 2]
    cases = []
    for domain, multiplier, offset in (("market_regime", 10, 1000),
                                       ("provider_latency", 2, 40),
                                       ("worker_resource", 100, 4000)):
        pairs = [
            (base, [x+6 for x in base], True),
            (base, list(base), False),
            (base, [-2,-1,0,0,1,100], False),
            (base, [x+1 for x in base], True),
        ]
        if domain == "worker_resource":
            pairs[3] = ([0]*6, [1]*6, True)
        for i, (reference, observed, truth) in enumerate(pairs):
            transform = lambda seq: [x*multiplier+offset for x in seq]
            cases.append({"id": f"{domain}:{i}", "domain": domain,
                          "reference": transform(reference), "observed": transform(observed),
                          "truth": truth})
    return cases


def _metrics(cases, robust):
    counts = {"correct": 0, "incorrect": 0, "abstained": 0, "false_positive": 0,
              "false_negative": 0}
    results = []
    for case in cases:
        score = shift_score(case["reference"], case["observed"], robust=robust)
        # Canonical reporting and decision precision are fixed before replay.
        score = None if score is None else round(score, SCORE_DECIMAL_PLACES)
        predicted = None if score is None else score >= THRESHOLD
        outcome = "abstained" if predicted is None else "correct" if predicted == case["truth"] else "incorrect"
        counts[outcome] += 1
        if predicted is not None and predicted != case["truth"]:
            counts["false_positive" if predicted else "false_negative"] += 1
        results.append({"case_id": case["id"], "expected": case["truth"],
                        "predicted": predicted, "score": score, "outcome": outcome})
    return {**counts, "results": results}


def evaluate_transfer(cases, population_sha256):
    """Replay an explicit bounded population; a digest is not external authentication."""
    if not isinstance(cases, list) or not 2 <= len(cases) <= 48:
        raise ValueError("invalid population size")
    normalized = []
    for case in cases:
        if not isinstance(case, dict) or set(case) != {"id", "domain", "reference", "observed", "truth"}:
            raise ValueError("invalid case shape")
        if (not isinstance(case["id"], str) or not re.fullmatch(r"[a-zA-Z0-9_:-]{1,80}",case["id"])
                or not isinstance(case["domain"], str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}",case["domain"])
                or type(case["truth"]) is not bool):
            raise ValueError("invalid case identity or label")
        _window(case["reference"])
        _window(case["observed"])
        normalized.append(case)
    # The entire exact case population, including labels, is fixed before replay.
    if identity(normalized) != population_sha256 or len({c["id"] for c in normalized}) != len(normalized):
        raise ValueError("population pin or identity mismatch")
    domains = []
    for name in sorted({c["domain"] for c in normalized}):
        group = [c for c in normalized if c["domain"] == name]
        if {c["truth"] for c in group} != {False, True}:
            raise ValueError("both outcome classes required per domain")
        domains.append({"domain": name, "cases": len(group),
                        "candidate": _metrics(group, True), "rival": _metrics(group, False)})
    return domains


def next_proposal(receipt):
    # Propose further evidence for the worst observed domain, not autonomous work.
    rows = sorted(receipt["domains"],
                  key=lambda r: (-(r["candidate"]["incorrect"]+r["candidate"]["abstained"])/r["cases"],r["domain"]))
    target = rows[0]
    payload = {"state": "REVIEW_REQUIRED", "parent_receipt_id": receipt["receipt_id"],
               "target_domain": target["domain"], "requires_independent_evidence": True,
               "falsifier": "Reject transfer if a frozen independent population fails to improve on the rival with abstentions counted as misses",
               "incremental_spend_authorized": False, "execution_authorized": False}
    return {**payload, "proposal_id": identity(payload)}


def demo_receipt():
    cases = demo_cases()
    domains = evaluate_transfer(cases, identity(cases))
    payload = {"schema": "icarus-blackbox-transfer-v1", "primitive_id": identity(PRIMITIVE),
               "population_sha256": identity(cases), "threshold": THRESHOLD,
               "score_decimal_places": SCORE_DECIMAL_PLACES,
               "evidence_grade": "SYNTHETIC_FIXTURE",
               "evaluation": "FIXED_CONSTRUCTED_STRESS_CASES_NOT_INDEPENDENT_HOLDOUT",
               "domains": domains, "geometry": geometry_demo(), "execution_authorized": False,
               "production_decision_authorized": False}
    return {**payload, "receipt_id": identity(payload)}


def verify_demo(receipt):
    """Independent invocation replays the fixed population, not personnel review."""
    if not isinstance(receipt, dict):
        return False
    try:
        observed = canonical(receipt)
    except (TypeError, ValueError, OverflowError, RecursionError):
        return False
    return observed == canonical(demo_receipt())


def _load_rios_audit(source, experiment):
    """Project only the exact isolated R5 audit; never invoke the research runtime."""
    try:
        if source.is_symlink() or not source.is_file() or source.stat().st_size > MAX_RECEIPT:
            return None
        with source.open("rb") as handle:
            raw = handle.read(MAX_RECEIPT + 1)
        if len(raw) > MAX_RECEIPT or hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != "388869173f456dc7466b7a0c4f656e219e2ed138c04c4b1c956827c8af71ffc6":
            return None
        audit = json.loads(raw)
        if (audit["audit_id"] != identity({k:v for k,v in audit.items() if k != "audit_id"})
                or audit["parent_receipt_id"] != experiment["receipt_id"]
                or audit["source_sha256"] != RELEASE_SHA256
                or audit["rios_commit"] != RIOS["source_commit"]
                or audit["evidence_grade"] != "SYNTHETIC_RETROSPECTIVE_REPLAY"
                or audit["state"] != "COMPLETED"
                or audit["research_active"] is not False
                or audit["execution_authorized"] is not False
                or audit["production_decision_authorized"] is not False
                or audit["result"]["execution_authorized"] is not False
                or audit["result"]["production_decision_authorized"] is not False):
            return None
        return audit
    except (OSError, ValueError, KeyError, TypeError, UnicodeError):
        return None


def snapshot(path=None, *, audit_path=None):
    """Only read the packaged immutable release receipt; do not run experiments."""
    result = {"status": "UNAVAILABLE", "schema": "icarus-blackbox-observatory-v1",
              "research_active": False, "execution_authorized": False,
              "production_decision_authorized": False, "oracle": dict(ORACLE),
              "rios": dict(RIOS), "genome": [], "experiment": None, "geometry": None, "next_proposal": None,
              "authority": "READ_ONLY_RESEARCH_OBSERVABILITY", "rios_audit_status": "UNAVAILABLE", "rios_audit": None,
              "science": {"status": "UNAVAILABLE", "receipt": None},
              "horizon": {"status": "UNAVAILABLE", "receipt": None}}
    source = Path(path) if path is not None else Path(__file__).with_name("blackbox-release.json")
    try:
        if source.is_symlink() or not source.is_file() or source.stat().st_size > MAX_RECEIPT:
            raise ValueError("receipt unavailable")
        with source.open("rb") as handle:
            raw = handle.read(MAX_RECEIPT + 1)
        if len(raw) > MAX_RECEIPT or hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != RELEASE_SHA256:
            raise ValueError("release receipt identity mismatch")
        receipt = json.loads(raw)
        if (receipt["primitive_id"] != identity(PRIMITIVE)
                or receipt["evidence_grade"] != "SYNTHETIC_FIXTURE"
                or receipt["execution_authorized"] is not False
                or receipt["production_decision_authorized"] is not False):
            raise ValueError("invalid receipt")
        result.update(status="AVAILABLE", genome=[{"id": identity(PRIMITIVE), **PRIMITIVE},
                      {"id": identity(GEOMETRY_PRIMITIVE), **GEOMETRY_PRIMITIVE}],
                      experiment=receipt, geometry=receipt["geometry"], next_proposal=next_proposal(receipt))
        from .blackbox_science import science_snapshot
        result["science"] = science_snapshot()
        from .blackbox_horizon import horizon_snapshot
        horizon = horizon_snapshot()
        if horizon["status"] == "AVAILABLE" and horizon["receipt"]["source_transfer"]["parent_receipt_id"] == receipt["receipt_id"]:
            result["horizon"] = horizon
        audit_source = Path(audit_path) if audit_path is not None else Path(__file__).with_name("blackbox-rios-audit.json")
        audit = _load_rios_audit(audit_source, receipt)
        if audit is not None:
            result.update(rios_audit_status="AVAILABLE", rios_audit=audit)
    except (OSError, ValueError, TypeError, KeyError, UnicodeError):
        result["reason"] = "MISSING_OR_INVALID_RELEASE_RECEIPT"
    return result


if __name__ == "__main__":
    # Explicit offline stdout only; no provider or runtime side effects.
    print(json.dumps(demo_receipt(), sort_keys=True, indent=2, allow_nan=False))
