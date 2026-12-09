"""Real CLI integration demonstration on a loopback owned application."""
import json
from icarus_operational_arsenal.__main__ import main


def test_demo_runs_real_application_and_exports_qualified_skill(tmp_path,capsys):
    exit_code=main(["demo","--state-dir",str(tmp_path)])
    assert exit_code==0
    receipt=json.loads(capsys.readouterr().out)
    assert receipt["first_attempt"]=="expected_failure"
    assert receipt["qualified_skill"]=="fixture-transform"
    assert receipt["first_output"]=="ICARUS ALPHA"
    assert receipt["second_output"]=="ICARUS BRAVO"
    assert (tmp_path/"skills"/"fixture-transform.json").exists()
