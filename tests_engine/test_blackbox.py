from pathlib import Path
import json
import math
import pytest
from icarus_engine import blackbox as bb

def test_compiler_bounded_and_scale_invariant():
    model = bb.compile_expression("abs(delta) / scale")
    assert model({"delta": -6, "scale": 2}) == 3
    assert model({"delta": -60, "scale": 20}) == 3
    for expr in ("__import__('os')", "delta.__class__", "delta**100", "delta[0]", "foo", "1/0"):
        with pytest.raises(ValueError):
            bb.compile_expression(expr)({"delta": 1, "scale": 1})
    for values in ({"delta": math.inf, "scale": 1}, {"delta": True, "scale": 1}, {"delta": 1, "scale": 0}):
        with pytest.raises(ValueError):
            model(values)

def test_robust_shift_and_abstention():
    a = [-2,-1,0,0,1,2]
    assert bb.shift_score(a, [x+6 for x in a]) == 6
    assert bb.shift_score([x*10+5 for x in a], [(x+6)*10+5 for x in a]) == 6
    assert bb.shift_score(a, [-2,-1,0,0,1,100]) == 0
    assert bb.shift_score([1]*6, [2]*6) is None
    with pytest.raises(ValueError):
        bb.shift_score(a,[0,0,0,0,0,float("nan")])
    with pytest.raises(ValueError):
        bb.shift_score(a,[0]*257)

def test_transfer_receipt_is_reproducible_and_cannot_promote():
    a = bb.demo_receipt()
    b = bb.demo_receipt()
    assert a == b
    assert bb.verify_demo(a)
    assert a["evidence_grade"] == "SYNTHETIC_FIXTURE"
    assert a["execution_authorized"] is False
    assert a["production_decision_authorized"] is False
    assert len(a["domains"]) == 3
    assert all(row["cases"] == 4 for row in a["domains"])
    assert any(row["candidate"]["abstained"] for row in a["domains"])
    assert sum(row["candidate"]["incorrect"] for row in a["domains"]) > 0
    assert all(row["candidate"]["correct"]+row["candidate"]["incorrect"]+row["candidate"]["abstained"] == row["cases"] for row in a["domains"])
    a["domains"][0]["candidate"]["correct"] += 1
    assert not bb.verify_demo(a)


def test_replay_uses_canonical_json_for_numeric_types():
    receipt = json.loads(json.dumps(bb.demo_receipt()))
    assert bb.verify_demo(receipt)
    receipt["domains"][0]["cases"] = float(receipt["domains"][0]["cases"])
    assert not bb.verify_demo(receipt)
    receipt["receipt_id"] = bb.identity({k: v for k, v in receipt.items() if k != "receipt_id"})
    assert not bb.verify_demo(receipt)

def test_replay_returns_false_for_noncanonical_receipt():
    receipt = bb.demo_receipt()
    receipt["threshold"] = math.nan
    assert not bb.verify_demo(receipt)

def test_release_snapshot_has_separate_historical_and_fixture_evidence():
    report = bb.snapshot()
    assert report["status"] == "AVAILABLE"
    assert report["execution_authorized"] is False
    assert report["research_active"] is False
    assert report["oracle"]["windows_scored"] == 0
    assert report["oracle"]["windows_frozen"] == 15
    assert report["rios"]["reported_tests"] == 167
    assert report["rios"]["runtime_integrated"] is False
    assert report["experiment"]["evidence_grade"] == "SYNTHETIC_FIXTURE"
    assert report["experiment"]["domains"]
    assert report["genome"][0]["id"] == report["experiment"]["primitive_id"]

def test_missing_and_corrupt_receipt_fail_closed(tmp_path):
    p = tmp_path / "receipt.json"
    assert bb.snapshot(p)["status"] == "UNAVAILABLE"
    p.write_text("{}")
    assert bb.snapshot(p)["status"] == "UNAVAILABLE"
    p.write_bytes(b"x" * 65537)
    assert bb.snapshot(p)["status"] == "UNAVAILABLE"

def test_held_out_cases_have_unique_identity_and_both_classes():
    cases = bb.demo_cases()
    assert len({c["id"] for c in cases}) == len(cases)
    for domain in {c["domain"] for c in cases}:
        assert {c["truth"] for c in cases if c["domain"] == domain} == {False, True}


def test_receipt_identity_survives_checkout_line_endings_but_not_rehashed_edits(tmp_path):
    source = Path(bb.__file__).with_name("blackbox-release.json")
    raw = source.read_bytes().replace(b"\r\n", b"\n")
    copy = tmp_path / "receipt.json"
    copy.write_bytes(raw.replace(b"\n", b"\r\n"))
    assert bb.snapshot(copy)["status"] == "AVAILABLE"
    data = json.loads(raw)
    data["domains"][0]["candidate"]["correct"] += 1
    data["receipt_id"] = bb.identity({k:v for k,v in data.items() if k != "receipt_id"})
    copy.write_text(json.dumps(data), encoding="utf8")
    assert bb.snapshot(copy)["status"] == "UNAVAILABLE"

def test_lattice_aliases_abstain_instead_of_selecting_the_finest_grid():
    report=bb.lattice_identifiability([0, 8, 16, 24], [2, 4, 8], tolerance=0)
    assert report["status"] == "AMBIGUOUS"
    assert report["selected_spacing"] is None
    assert report["admissible_spacings"] == [2, 4, 8]
    unique=bb.lattice_identifiability([0, 5, 10, 15], [4, 5, 6], tolerance=.01)
    assert unique["status"] == "UNIQUE_WITHIN_CANDIDATES" and unique["selected_spacing"] == 5
    none=bb.lattice_identifiability([0, 3, 7, 11], [4, 5], tolerance=.01)
    assert none["status"] == "NO_FIT" and none["selected_spacing"] is None

def test_lattice_fixed_anchor_uncertainty_and_bounds():
    a=bb.lattice_identifiability([100,108,116,124],[2,4,8],tolerance=.1)
    b=bb.lattice_identifiability([1000,1080,1160,1240],[20,40,80],tolerance=1)
    assert a["status"]==b["status"]=="AMBIGUOUS"
    for spacings in ([0,4],[4,4],[float("inf")],[1]*65):
        with pytest.raises(ValueError):
            bb.lattice_identifiability([0,8,16,24],spacings,tolerance=.1)
    with pytest.raises(ValueError):
        bb.lattice_identifiability([0,8,8,24],[4],tolerance=.1)
    with pytest.raises(ValueError):
        bb.lattice_identifiability([0,8,16,24],[4],tolerance=2)

def test_release_contains_second_genome_and_review_only_proposal():
    s=bb.snapshot()
    assert len(s["genome"]) == 2
    assert s["geometry"]["evidence_grade"] == "SYNTHETIC_FIXTURE"
    assert [x["result"]["status"] for x in s["geometry"]["cases"]] == ["AMBIGUOUS","UNIQUE_WITHIN_CANDIDATES","NO_FIT"]
    p=s["next_proposal"]
    assert p["state"]=="REVIEW_REQUIRED" and p["execution_authorized"] is False
    assert p["parent_receipt_id"]==s["experiment"]["receipt_id"]
    assert p["requires_independent_evidence"] is True

def test_transfer_requires_frozen_population_and_distinct_case_identity():
    cases=bb.demo_cases()
    pin=bb.identity(cases)
    assert bb.evaluate_transfer(cases,pin)==bb.demo_receipt()["domains"]
    modified=bb.demo_cases()
    modified[0]["truth"]=False
    with pytest.raises(ValueError):
        bb.evaluate_transfer(modified,pin)
    duplicate=bb.demo_cases()
    duplicate[1]["id"]=duplicate[0]["id"]
    with pytest.raises(ValueError):
        bb.evaluate_transfer(duplicate,bb.identity(duplicate))
    invalid=bb.demo_cases()
    invalid[0]["truth"]=1
    with pytest.raises(ValueError):
        bb.evaluate_transfer(invalid,bb.identity(invalid))

def test_reported_score_precision_is_explicit_and_repeatable():
    receipt=bb.demo_receipt()
    assert receipt["score_decimal_places"]==12
    for domain in receipt["domains"]:
        for model in ("candidate","rival"):
            for row in domain[model]["results"]:
                score=row["score"]
                if score is not None:
                    assert score == round(score,12)

def test_actual_rios_receipt_is_bound_to_the_exact_blackbox_experiment(tmp_path):
    s=bb.snapshot()
    audit=s["rios_audit"]
    assert s["rios_audit_status"]=="AVAILABLE"
    assert audit["parent_receipt_id"]==s["experiment"]["receipt_id"]
    assert audit["evidence_grade"]=="SYNTHETIC_RETROSPECTIVE_REPLAY"
    assert audit["result"]["verdict"]=="REJECTED"
    assert audit["result"]["n"]==4 and audit["result"]["total"]==0
    assert audit["research_active"] is False and audit["execution_authorized"] is False
    path=tmp_path/"tampered.json"
    path.write_text(json.dumps(audit))
    assert bb.snapshot(audit_path=path)["rios_audit_status"]=="UNAVAILABLE"
