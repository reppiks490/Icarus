from __future__ import annotations

import json

from icarus_engine.evolution.cli import main

REV = "a" * 40


def test_cli_initializes_ingests_mcp_and_reads_snapshot(tmp_path, capsys):
    ledger = str(tmp_path / "evolution.sqlite3")
    event_path = tmp_path / "event.json"
    event_path.write_text(
        json.dumps(
            {
                "schema_version": "icarus-interface-event-v1",
                "event_id": "cli-event-1",
                "category": "EVOLUTION",
                "subsystems": ["data"],
                "title": "CLI evolution receipt",
                "summary": "CLI receipt for the board.",
                "source_commit": REV,
                "execution_authorized": False,
                "production_decision_authorized": False,
            }
        ),
        encoding="utf-8",
    )
    assert main(["init", "--ledger", ledger]) == 0
    capsys.readouterr()
    assert main(
        [
            "ingest-mcp",
            "--ledger",
            ledger,
            "--created-at",
            "100",
            str(event_path),
        ]
    ) == 0
    decision = json.loads(capsys.readouterr().out)
    assert decision["decision"] == "DEFERRED"
    assert decision["execution_authorized"] is False

    assert main(["snapshot", "--ledger", ledger]) == 0
    snapshot = json.loads(capsys.readouterr().out)
    assert snapshot["total"] == 1
    assert snapshot["by_lane"]["data"] == 1
    assert snapshot["missing_lanes"] == [
        "epistemic",
        "research",
        "runtime",
        "interface",
        "coordination",
        "execution_boundary",
    ]
    assert snapshot["execution_authorized"] is False


def test_cli_ingests_apex_envelope_and_rejects_bad_input(tmp_path, capsys):
    ledger = str(tmp_path / "evolution.sqlite3")
    envelope = tmp_path / "apex.json"
    envelope.write_text(
        json.dumps(
            {
                "body": {
                    "proposal_id": "apex-cli",
                    "title": "CLI APEX proposal",
                    "claim": "Bounded change",
                    "independent_information_gain": 1.0,
                    "reliability_gain": 1.0,
                    "compute_cost": 0.1,
                    "dependency_cost": 0.1,
                    "failure_surface_cost": 0.1,
                    "reversible": True,
                    "requested_authority": "research_only",
                },
                "result": {"decision": "ACCEPT_FOR_SANDBOX"},
            }
        ),
        encoding="utf-8",
    )
    assert main(
        [
            "ingest-apex",
            "--ledger",
            ledger,
            "--source-revision",
            REV,
            "--created-at",
            "100",
            str(envelope),
        ]
    ) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "READY_FOR_SANDBOX"
    assert main(["init", "--ledger", ledger]) == 0
    capsys.readouterr()
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"not": "an envelop"}), encoding="utf-8")
    assert main(
        [
            "ingest-apex",
            "--ledger",
            ledger,
            "--source-revision",
            REV,
            str(bad),
        ]
    ) == 2
    assert "body and result" in capsys.readouterr().err