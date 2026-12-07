"""Real HTTP/SQLite/local-thread integration; all price history is synthetic."""
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
import hashlib
import hmac
from http.client import HTTPConnection
import json
import logging
import os
from pathlib import Path
import threading
import time

import pytest

from icarus_engine.assets import AssetSpec
from icarus_engine.pine.timeframe import Bar
from icarus_engine.runtime import AssetRunner, Journal, Portfolio, RunnerConfig
from icarus_engine.strategy.inputs import Inputs
from icarus_engine.research_service import ResearchWorkspace
from icarus_engine.server import serve
from icarus_engine.access_control import AccessRegistry
from icarus_engine.phone_access_proxy import create_handler
from icarus_engine import research_service
from icarus_engine.research import Policy, Windows, run_search


@pytest.fixture
def portfolio(tmp_path):
    journal = Journal(":memory:")
    port = Portfolio(journal, str(tmp_path))
    spec = AssetSpec("NQ", "Synthetic fixture", "yahoo", "NQ", "crypto", .25, 1,
                     chart_tf="1", capital=100000, commission=1, roll="none")
    r = AssetRunner(RunnerConfig(spec, Inputs(use_tide=False, use_eod_flat=False),
                                pts_ref_price=0, fixed_pts_scale=1, mintick=.25), journal)
    r.paused = True
    for i in range(60):
        r.on_sub_bar(Bar(i * 60, 100, 102, 99, 101, 1), 1, live=False)
    r.warm = True
    port.runners["NQ"], port.order = r, ["NQ"]
    with r.lock:
        r.publish_read_views()
    journal.publish_dashboard_views()
    yield port
    journal.con.close()


def body():
    return {"asset": "NQ", "grid": {"conf_min_votes": [5]},
            "windows": {"train_start": 0, "train_end": 600, "validation_start": 660,
                        "validation_end": 1800, "holdout_start": 1860, "holdout_end": 3600},
            "policy": {"max_trials": 1, "max_seconds": 10}}


def wait_job(ws, job_id):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        job = ws.job(job_id)
        # "finished" is stamped by work()'s finally block, after its last save. Waiting for it
        # means the worker thread has actually left, so a persistence failure is reported
        # against the test that started the worker instead of leaking into whichever test runs
        # next as a PytestUnhandledThreadExceptionWarning.
        if job["status"] != "running" and "finished" in job:
            return job
        time.sleep(.01)
    pytest.fail("research job did not finish")


def test_real_frozen_study_does_not_change_live_runner(portfolio):
    ws = ResearchWorkspace(portfolio)
    r = portfolio.runners["NQ"]
    before = (r.inputs_base.to_dict(), r.em, len(r.em.fills), r.paused)
    job = wait_job(ws, ws.start(body())["job"])
    assert job["status"] == "no_candidate" and job["result"]["holdout"] is None
    assert "save_error" not in job
    assert (r.inputs_base.to_dict(), r.em, len(r.em.fills), r.paused) == before
    assert not list(ws.root.parent.glob("inputs*.json"))
    assert ResearchWorkspace(portfolio).job(job["id"]) == job


def test_one_job_cancel_and_interrupted_disk_recovery(portfolio, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    def search(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return {"status": "cancelled" if kwargs["cancelled"]() else "complete"}
    monkeypatch.setattr(research_service, "run_search", search)
    ws = ResearchWorkspace(portfolio)
    try:
        job_id = ws.start(body())["job"]
        assert entered.wait(5)
        with pytest.raises(ValueError, match="one research"):
            ws.start(body())
        assert ResearchWorkspace(portfolio).job(job_id)["status"] == "interrupted"
        ws.cancel(job_id)
    finally:
        release.set()
    assert wait_job(ws, job_id)["status"] == "cancelled"


def _sharing_conflict(winerror, source=None):
    """A PermissionError shaped the way Windows reports an open destination.

    POSIX builds of OSError have no winerror member at all -- a real failed rename() carries
    none -- so it is attached explicitly to reach the Windows-only branch from any host.
    """
    error = PermissionError(13, "Access is denied", None if source is None else str(source))
    error.winerror = winerror
    return error


def test_study_save_retries_windows_delete_sharing_conflicts(portfolio, monkeypatch):
    """A reader holding the study file open must not lose the save on Windows.

    MoveFileExW(REPLACE_EXISTING) reports ERROR_ACCESS_DENIED/SHARING_VIOLATION while a handle
    to the destination lacks FILE_SHARE_DELETE, and ResearchWorkspace.job() reading the same
    record is enough. POSIX rename(2) never fails that way, so the conflict is injected here.
    """
    ws = ResearchWorkspace(portfolio)
    real = os.replace
    denials = [_sharing_conflict(5), _sharing_conflict(32)]
    attempts = []

    def replace(source, destination, **kwargs):
        attempts.append(str(destination))
        if denials:
            raise denials.pop(0)
        return real(source, destination, **kwargs)

    monkeypatch.setattr(os, "replace", replace)
    ws._save({"id": "c" * 16, "status": "complete", "finished": 1.0})

    assert not denials and len(attempts) == 3
    path = ws.root / "studies" / ("c" * 16 + ".json")
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "complete"
    assert not path.with_suffix(".tmp").exists()


def test_study_save_does_not_retry_non_windows_errors(portfolio, monkeypatch):
    """POSIX rename(2) cannot hit a delete-sharing conflict, so it must not be retried."""
    ws = ResearchWorkspace(portfolio)
    attempts = []

    def replace(source, destination, **kwargs):
        attempts.append(str(destination))          # a real POSIX OSError, no winerror member
        raise PermissionError(13, "Permission denied", str(source))

    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(PermissionError):
        ws._save({"id": "d" * 16, "status": "complete"})

    assert len(attempts) == 1
    assert not (ws.root / "studies" / ("d" * 16 + ".json")).exists()


def test_study_worker_reports_an_unpersistable_terminal_state(portfolio, monkeypatch, caplog):
    """A save that still fails after every retry must be recorded, not swallowed."""
    entered, release = threading.Event(), threading.Event()

    def search(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return {"status": "complete"}

    monkeypatch.setattr(research_service, "run_search", search)
    real = os.replace
    blocked = {"left": True}

    def replace(source, destination, **kwargs):
        # Only work()'s closing save carries the finished stamp; everything else succeeds,
        # so this is exactly the reported finally-block failure, retried to exhaustion.
        if blocked["left"] and b'"finished"' in Path(source).read_bytes():
            raise _sharing_conflict(5, source)
        return real(source, destination, **kwargs)

    monkeypatch.setattr(os, "replace", replace)
    escaped = []
    monkeypatch.setattr(threading, "excepthook", lambda args: escaped.append(args.exc_value))
    caplog.set_level(logging.ERROR)
    ws = ResearchWorkspace(portfolio)
    try:
        job_id = ws.start(body())["job"]
        assert entered.wait(5)
    finally:
        release.set()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and "save_error" not in ws.job(job_id):
        time.sleep(.01)
    worker = next((t for t in threading.enumerate() if t.name == f"research-{job_id}"), None)
    if worker is not None:
        worker.join(10)
        assert not worker.is_alive()

    job = ws.job(job_id)
    assert job["status"] == "complete" and "finished" in job
    assert "PermissionError" in job["save_error"]
    assert ws._active is None
    assert escaped == [], "the worker thread swallowed a persistence failure"
    assert any("could not persist" in record.getMessage() for record in caplog.records)
    # The result itself reached disk in the earlier save; only the finished stamp is behind.
    saved = json.loads((ws.root / "studies" / (job_id + ".json")).read_text(encoding="utf-8"))
    assert saved["status"] == "complete" and "finished" not in saved


def test_bad_study_does_not_start_or_write(portfolio):
    ws = ResearchWorkspace(portfolio)
    for change in ({"windows": {}}, {"grid": {"tp1_pts": [True]}}, {"asset": "MISSING"},
                   {"policy": {"max_trials": 1001}}):
        with pytest.raises((ValueError, TypeError)):
            ws.start({**body(), **change})
    with pytest.raises(ValueError, match="requires"):
        ws.start({})
    assert ws._active is None and not ws.root.exists()


def test_champion_grid_is_an_exact_single_configuration(portfolio):
    from icarus_engine.research_service import _champion_input_grid

    runner = portfolio.runners["NQ"]
    current = runner.inputs_base.to_dict()
    champion = dict(current)
    champion["conf_min_votes"] = current["conf_min_votes"] + 1
    grid = _champion_input_grid(champion, current)
    assert grid == {"conf_min_votes": [champion["conf_min_votes"]]}


def test_champion_grid_rejects_unchanged_or_invalid_snapshot(portfolio):
    from icarus_engine.research_service import _champion_input_grid

    current = portfolio.runners["NQ"].inputs_base.to_dict()
    with pytest.raises(ValueError, match="no changed inputs"):
        _champion_input_grid(current, current)
    with pytest.raises(ValueError, match="input snapshot"):
        _champion_input_grid({**current, "not_a_pine_input": 1}, current)


def test_champion_grid_rejects_context_changes(portfolio):
    from icarus_engine.research_service import _champion_input_grid

    current = portfolio.runners["NQ"].inputs_base.to_dict()
    champion = {**current, "conf_min_votes": current["conf_min_votes"] + 1}
    with pytest.raises(ValueError, match="context"):
        _champion_input_grid(champion, current, chart_type="heikin_ashi", session=None,
                             current_chart_type="real", current_session=None)


def test_champion_study_handoff_keeps_normal_qualification_path(portfolio, monkeypatch):
    ws = ResearchWorkspace(portfolio)
    ws.adaptation.configure({"train_bars": 5, "validation_bars": 5, "holdout_bars": 5})
    evidence = ws.ledger.ingest_event(event())
    current = portfolio.runners["NQ"].inputs.to_dict()
    candidate = dict(current)
    candidate["conf_min_votes"] = current["conf_min_votes"] + 1
    champion = {"id": "champion-1", "asset": "NQ", "inputs": candidate,
                "chart_type": portfolio.runners["NQ"].spec.chart_type,
                "session": None, "tested_at": time.time(),
                "regime_context": {"label": "TRANSITION"}}
    started = {}

    def fake_start(request, *, promotion=None):
        started.update(request)
        ws._jobs["study-1"] = {"id": "study-1", **request, "status": "running", **promotion}
        ws._active = "study-1"
        return {"ok": True, "job": "study-1", "note": "started"}

    monkeypatch.setattr(ws, "start", fake_start)
    result = ws.start_champion_study({"asset": "NQ", "champion_id": "champion-1"}, champion)
    assert result["job"] == "study-1"
    assert started["grid"] == {"conf_min_votes": [candidate["conf_min_votes"]]}
    job = ws._jobs["study-1"]
    assert job["promotion_source"]["champion_id"] == "champion-1"
    assert job["promotion_source"]["champion_regime"]["label"] == "TRANSITION"
    assert job["evidence_ids"] == [evidence["event_id"]]
    assert "does not activate" in result["next_step"]


def test_champion_study_handoff_launches_normal_frozen_replay(portfolio, monkeypatch):
    ws = ResearchWorkspace(portfolio)
    ws.adaptation.configure({"train_bars": 5, "validation_bars": 5, "holdout_bars": 5})
    ws.ledger.ingest_event(event())
    current = portfolio.runners["NQ"].inputs.to_dict()
    candidate = dict(current)
    candidate["conf_min_votes"] += 1
    champion = {"id": "champion-real-launch", "asset": "NQ", "inputs": candidate,
                "chart_type": "real", "session": None,
                "regime_context": {"label": "TRANSITION"}}
    called = {}

    def fake_search(asset, grid, windows, evaluate, **kwargs):
        called.update(asset=asset, grid=grid, windows=windows, evaluate=evaluate)
        return {"status": "no_candidate", "research_qualified": False, "trials": []}

    monkeypatch.setattr(research_service, "run_search", fake_search)
    response = ws.start_champion_study({"asset": "NQ", "champion_id": champion["id"]}, champion)
    job = wait_job(ws, response["job"])
    assert job["status"] == "no_candidate"
    assert called["asset"] == "NQ"
    assert called["grid"] == {"conf_min_votes": [candidate["conf_min_votes"]]}
    assert job["promotion_source"]["champion_id"] == champion["id"]
    assert job["evidence_ids"] and job["rationale"]


def test_champion_study_handoff_rejects_stale_or_missing_evidence(portfolio):
    ws = ResearchWorkspace(portfolio)
    ws.adaptation.configure({"train_bars": 5, "validation_bars": 5, "holdout_bars": 5})
    inputs = portfolio.runners["NQ"].inputs.to_dict()
    inputs["conf_min_votes"] += 1
    champion = {"id": "champion-1", "asset": "NQ", "inputs": inputs,
                "chart_type": "real", "session": None}
    with pytest.raises(ValueError, match="stale"):
        ws.start_champion_study({"asset": "NQ", "champion_id": "older"}, champion)
    with pytest.raises(ValueError, match="source evidence"):
        ws.start_champion_study({"asset": "NQ", "champion_id": "champion-1"}, champion)


def qualified(ws):
    # Deterministic workflow fixture, never represented as a market result.
    frozen, dataset, baseline, config = ws.fingerprints("NQ", 3600)
    def evaluate(patch, start, end, **costs):
        # Actual replay provenance; injected returns ONLY for workflow-state tests.
        result = research_service.run_backtest(frozen, "NQ", inputs=patch, fill_on="real",
                                              window_start=start, window_end=end, **costs)
        pnl = (60 if patch else 1) - max(0, costs.get("commission", 1) - 1) - costs.get("slippage_ticks", 0)
        result.update(trades=[{"type": "long", "entry_ts": start + i * 2, "entry_px": 100,
                               "entry_signal": "L", "exit_ts": start + i * 2 + 1,
                               "pnl": pnl, "open": False} for i in range(30)],
                      summary={"max_drawdown": {"all": 1}},
                      equity=[[start, 100000], [end, 100000 + 30 * pnl]])
        return result
    ws.root.mkdir(exist_ok=True)
    result = run_search("NQ", {"conf_min_votes": [5]}, Windows(**body()["windows"]), evaluate,
                        dataset_hash=dataset, baseline_hash=baseline,
                        holdout_ledger=ws.root / "holdouts.sqlite3", policy=Policy(), stress_evaluate=evaluate)
    job = {"id": "a" * 16, "status": "complete", "asset": "NQ", "baseline": config,
           "dataset_hash": dataset, "baseline_hash": baseline, "result": result, "data_cutoff": 3600}
    ws._save(job)
    return job


def event():
    now = time.time()
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
    return {"schema_version": 1, "source": "cftc", "source_event_id": "fixture", "revision_id": "1",
            "source_url": "https://publicreporting.cftc.gov/fixture", "event_type": "cot",
            "asset_ids": ["NQ"], "instrument_id": "000001", "observed_at": iso(now - 86400),
            "published_at": iso(now - 60), "values": {"net": 3}, "units": {"net": "contracts"},
            "report_family": "fixture-only"}


def test_proposal_binds_qualified_study_and_current_source(portfolio):
    ws = ResearchWorkspace(portfolio)
    job = qualified(ws)
    evidence = ws.ledger.ingest_event(event())
    request = {"job": job["id"], "evidence_ids": [evidence["event_id"]], "rationale": "Test fixture"}
    p = ws.propose_study(request)
    assert p["candidate"]["inputs"] == job["result"]["selected"]
    assert p["candidate"]["validation"]["study_id"] == job["id"] and p["state"] == "proposed"
    with pytest.raises(ValueError, match="requires.*approval"):
        ws.export(p["proposal_id"])
    with pytest.raises(ValueError, match="only"):
        ws.propose_study({**request, "inputs": {"tp1_pts": 9}})
    portfolio.runners["NQ"].inputs_base.tp1_pts += 1
    with pytest.raises(ValueError, match="differs"):
        ws.propose_study(request)


def test_champion_provenance_survives_into_qualified_proposal(portfolio):
    ws = ResearchWorkspace(portfolio)
    job = qualified(ws)
    job["promotion_source"] = {"kind": "tactical_autopilot_champion", "champion_id": "champion-7",
                                "champion_regime": {"label": "TREND"}}
    ws._save(job)
    evidence = ws.ledger.ingest_event(event())
    proposal = ws.propose_study({"job": job["id"], "evidence_ids": [evidence["event_id"]],
                                 "rationale": "Fresh champion qualification"})
    assert proposal["candidate"]["validation"]["promotion_source"] == job["promotion_source"]


@pytest.mark.parametrize("clock_value", [1789596961.6983159, 1789596993.3191075])
def test_claimed_model_validation_cannot_replace_study(portfolio, monkeypatch, clock_value):
    # A frozen sub-microsecond clock must not round the decision into the future.
    monkeypatch.setattr(time, "time", lambda: clock_value)
    ws = ResearchWorkspace(portfolio)
    job = qualified(ws)
    evidence = ws.ledger.ingest_event(event())
    p = ws.propose_study({"job": job["id"], "evidence_ids": [evidence["event_id"]], "rationale": "Fixture"})
    job["result"]["research_qualified"] = False
    ws._save(job)
    with pytest.raises(ValueError, match="qualified study"):
        ws.export(p["proposal_id"])


@pytest.fixture
def http(portfolio):
    srv = serve(portfolio, 0, "test-token", start=False)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    def request(method, path, raw=None, headers=None):
        conn = HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
        try:
            conn.request(method, path, body=raw, headers=headers or {})
            response = conn.getresponse()
            content = response.read()
            return response.status, content
        finally:
            conn.close()
    yield request
    srv.shutdown(); srv.server_close(); thread.join(5)


def test_status_public_survives_nan_and_never_empty_replies(http, portfolio):
    r = portfolio.runners["NQ"]
    r.state["hurst"] = float("nan")
    r.last_price = float("inf")
    with r.lock:
        r.publish_read_views()
    assert http("GET", "/status/public", headers={"Authorization": "Bearer wrong-token"})[0] == 401
    auth = {"Authorization": "Bearer test-token"}
    status, data = http("GET", "/status/public", headers=auth)
    assert data, "empty reply is what paints ENGINE UNREACHABLE"
    assert status == 200
    assert json.loads(data)["assets"][0]["symbol"] == "NQ"

    def boom():
        raise RuntimeError("synthetic summary failure")
    portfolio.runners["NQ"].summary = boom
    status, data = http("GET", "/status/public", headers=auth)
    assert data
    json.loads(data)
    assert status in (200, 500)


def test_phone_proxy_preflight_does_not_duplicate_access_activity(portfolio):
    engine = serve(portfolio, 0, "test-token", start=False)
    engine_thread = threading.Thread(target=engine.serve_forever, daemon=True)
    engine_thread.start()
    proxy = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(
        engine_port=engine.server_port, gateway_port=engine.server_port,
    ))
    proxy_thread = threading.Thread(target=proxy.serve_forever, daemon=True)

    def request(port, path, token):
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("GET", path, headers={"Authorization": f"Bearer {token}"})
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    proxy_thread.start()
    registry = AccessRegistry(portfolio.base_dir, "test-token")
    try:
        before = registry.snapshot()
        owner_before = next(user for user in before["users"] if user["id"] == "owner")

        status, _ = request(proxy.server_port, "/status/public", "test-token")
        assert status == 200
        assert engine.access_registry.flush(), "drain asynchronous activity before persisted readback"
        after_valid = registry.snapshot()
        owner_after_valid = next(user for user in after_valid["users"] if user["id"] == "owner")
        assert owner_after_valid["request_count"] == owner_before["request_count"] + 1
        assert after_valid["activity_summary"]["authenticated_requests_24h"] == before["activity_summary"]["authenticated_requests_24h"] + 1

        status, _ = request(proxy.server_port, "/status/public", "invalid-token")
        assert status == 401
        after_proxy_invalid = registry.snapshot()
        assert after_proxy_invalid["activity_summary"]["failed_auth_24h"] == after_valid["activity_summary"]["failed_auth_24h"]
        owner_after_proxy_invalid = next(user for user in after_proxy_invalid["users"] if user["id"] == "owner")
        assert owner_after_proxy_invalid["request_count"] == owner_after_valid["request_count"]

        status, _ = request(engine.server_port, "/status/public", "invalid-token")
        assert status == 401
        assert engine.access_registry.flush(), "drain asynchronous rejected-auth activity"
        after_direct_invalid = registry.snapshot()
        assert after_direct_invalid["activity_summary"]["failed_auth_24h"] == after_proxy_invalid["activity_summary"]["failed_auth_24h"] + 1
        owner_after_direct_invalid = next(user for user in after_direct_invalid["users"] if user["id"] == "owner")
        assert owner_after_direct_invalid["request_count"] == owner_after_proxy_invalid["request_count"]
    finally:
        proxy.shutdown()
        proxy.server_close()
        proxy_thread.join(timeout=5)
        engine.shutdown()
        engine.server_close()
        engine_thread.join(timeout=5)


def test_champion_study_admin_route_requires_auth_and_exact_payload(http):
    raw = json.dumps({"asset": "NQ", "champion_id": "x"})
    assert http("POST", "/admin/research/champion-study", raw,
                {"Content-Type": "application/json"})[0] == 401
    auth = {"Authorization": "Bearer test-token", "Content-Type": "application/json"}
    status, data = http("POST", "/admin/research/champion-study", json.dumps({"asset": "NQ"}), auth)
    assert status == 400
    assert "champion_id" in json.loads(data)["detail"]


def test_http_auth_static_json_validation_and_no_provider_calls(http, monkeypatch):
    import icarus_engine.advisory as advisory
    monkeypatch.setattr(advisory, "_provider_review", lambda *a: pytest.fail("unexpected model call"))
    assert http("GET", "/api/research")[0] == 401
    status, data = http("GET", "/api/research", headers={"Authorization": "Bearer test-token"})
    assert status == 200
    data = json.loads(data)
    assert data["execution_authorized"] is False and data["assets"][0]["warm"] is True
    assert http("GET", "/research-ui.js")[0] == 200
    assert http("GET", "/", headers={"Host": "evil.example"})[0] == 403
    auth = {"Authorization": "Bearer test-token", "Content-Type": "application/json"}
    for raw in (b'{}', b'{"asset":"NQ","asset":"NQ"}', b'[]'):
        assert http("POST", "/admin/research/studies", raw, auth)[0] == 400
    assert http("POST", "/admin/research/proposals", b'{"validation":{"approved":true}}', auth)[0] == 400


def test_http_adaptation_lifecycle_is_authenticated_and_opt_in(http, monkeypatch):
    from icarus_engine.advisory import _PROVIDERS
    for _, key, _ in _PROVIDERS.values():
        monkeypatch.delenv(key, raising=False)
    auth = {"Authorization": "Bearer test-token", "Content-Type": "application/json"}
    assert http("GET", "/api/research/adaptation")[0] == 401
    code, raw = http("GET", "/api/research/adaptation", headers=auth)
    assert code == 200 and json.loads(raw)["running"] is False
    assert http("POST", "/admin/research/adaptation", b'{"enabled":true}')[0] == 401
    code, raw = http("POST", "/admin/research/adaptation", b'{"enabled":true}', auth)
    assert code == 200 and json.loads(raw)["running"] is True
    code, raw = http("POST", "/admin/research/adaptation", b'{"enabled":false}', auth)
    assert code == 200 and json.loads(raw)["running"] is False
    assert http("POST", "/admin/research/adaptation", b'{"enabled":"true"}', auth)[0] == 400
    assert http("GET", "/sources-ui.js")[0] == 200


def test_http_signed_ingestion_replay_and_unconfigured_receiver(http, monkeypatch):
    monkeypatch.delenv("ICARUS_INGEST_SECRET", raising=False)
    raw = json.dumps(event()).encode()
    assert http("POST", "/research/events", raw)[0] == 503
    secret, timestamp = "x" * 32, str(int(time.time()))
    monkeypatch.setenv("ICARUS_INGEST_SECRET", secret)
    assert http("POST", "/research/events", raw)[0] == 401
    signature = hmac.new(secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    headers = {"X-Icarus-Timestamp": timestamp, "X-Icarus-Signature": signature}
    status, data = http("POST", "/research/events", raw, headers)
    assert status == 200 and json.loads(data)["execution_authorized"] is False
    assert http("POST", "/research/events", raw, headers)[0] == 400
    assert http("GET", "/api/research/events?asset=NQ")[0] == 401
    status, data = http("GET", "/api/research/events?asset=NQ", headers={"Authorization": "Bearer test-token"})
    assert status == 200
    record = json.loads(data)["events"][0]
    assert record["source_event_id"] == "fixture" and record["received_at"]


def test_early_rejections_read_the_body_so_the_client_gets_its_answer(http, monkeypatch):
    # Claude (Opus 5.5) 2026-09-27. Answering before reading the body and then closing resets the connection:
    # 3 in 500 unconfigured POSTs lost their 503 (WinError 10053) before the receiver drained the body.
    raw = json.dumps(event()).encode()
    monkeypatch.delenv("ICARUS_INGEST_SECRET", raising=False)
    assert [http("POST", "/research/events", raw)[0] for _ in range(600)] == [503] * 600
    monkeypatch.setenv("ICARUS_INGEST_SECRET", "x" * 32)
    assert [http("POST", "/research/events", raw)[0] for _ in range(300)] == [401] * 300


def test_operator_status_does_not_initialize_lazy_research_services(tmp_path):
    from icarus_engine.research_service import ResearchWorkspace
    from icarus_engine.runtime import Portfolio, Journal

    port=Portfolio(Journal(":memory:"),str(tmp_path))
    research=ResearchWorkspace(port)
    before={
        "ledger":research._ledger,
        "analysis":research._analysis,
        "activation":research._activation,
        "market_sources":research._market_sources,
        "adaptation":research._adaptation,
        "source_watch":research._source_watch,
    }
    status=research.operator_status()
    assert status["schema_version"]=="icarus-research-operator-status-v1"
    assert status["execution_authorized"] is False
    assert all(v is False for v in status["initialized_services"].values())
    assert research._ledger is before["ledger"] is None
    assert research._analysis is before["analysis"] is None
    assert research._activation is before["activation"] is None
    assert research._market_sources is before["market_sources"] is None
    assert research._adaptation is before["adaptation"] is None
    assert research._source_watch is before["source_watch"] is None


def test_research_workspace_owns_continuous_learning_lifecycle(portfolio):
    ws = ResearchWorkspace(portfolio)
    before = ws.operator_status()
    assert before["initialized_services"]["learning"] is False

    learning = ws.learning
    status = learning.configure({"enabled": False})
    assert status["config"]["enabled"] is False
    assert status["execution_authorized"] is False

    after = ws.operator_status()
    assert after["initialized_services"]["learning"] is True
    ws.close()
    assert learning.status()["background"]["running"] is False


def test_http_continuous_learning_surface_is_authenticated_and_research_only(http):
    auth = {"Authorization": "Bearer test-token", "Content-Type": "application/json"}
    assert http("GET", "/api/learning")[0] == 401

    code, raw = http("GET", "/api/learning", headers=auth)
    assert code == 200
    state = json.loads(raw)
    assert state["execution_authorized"] is False
    assert state["authority"]["automatic_production_promotion"] is False

    code, raw = http("POST", "/admin/learning/config", b'{"enabled":false}', auth)
    assert code == 200
    assert json.loads(raw)["config"]["enabled"] is False

    prediction = {
        "producer": "fixture",
        "asset": "NQ",
        "target": "direction",
        "prediction": "up",
        "probability": 0.8,
        "reference_value": 100.0,
        "emitted_at": "2026-10-01T14:00:00Z",
        "horizon_seconds": 300,
        "regime": "test",
        "evidence_ids": ["fixture:e1"],
        "source_commit": "a" * 40,
    }
    code, raw = http("POST", "/admin/learning/prediction", json.dumps(prediction).encode(), auth)
    assert code == 200
    pred = json.loads(raw)["prediction"]

    outcome = {
        "prediction_id": pred["prediction_id"],
        "observed_at": pred["resolves_at"],
        "actual_value": 101.0,
        "evidence": ["fixture:bar"],
    }
    code, raw = http("POST", "/admin/learning/outcome", json.dumps(outcome).encode(), auth)
    assert code == 200
    assert json.loads(raw)["outcome"]["success"] is True

    code, raw = http("GET", "/api/learning/scorecards", headers=auth)
    assert code == 200
    cards = json.loads(raw)["scorecards"]
    assert cards[0]["producer"] == "fixture"

    assert http("POST", "/admin/learning/config", b'{"cycle_seconds":0}', auth)[0] == 400


def test_http_manual_learning_cycle_is_authenticated_and_research_only(http):
    auth = {"Authorization": "Bearer test-token", "Content-Type": "application/json"}
    assert http("POST", "/admin/learning/tick", b"{}")[0] == 401
    code, raw = http("POST", "/admin/learning/tick", b"{}", auth)
    assert code == 200
    cycle = json.loads(raw)
    assert cycle["status"] in {"ok", "partial"}
    assert cycle["cycle_id"].startswith("cycle-")
    assert cycle["execution_authorized"] is False
    assert cycle["production_decision_authorized"] is False


def test_http_learning_experience_surface_is_authenticated(http):
    auth = {"Authorization": "Bearer test-token"}
    assert http("GET", "/api/learning/experience")[0] == 401
    code, raw = http("GET", "/api/learning/experience", headers=auth)
    assert code == 200
    body = json.loads(raw)
    assert body["count"] == 0
    assert body["summary"] == []
    assert body["execution_authorized"] is False
    assert body["production_decision_authorized"] is False


def test_http_learning_health_surface_is_authenticated(http):
    auth = {"Authorization": "Bearer test-token"}
    assert http("GET", "/api/learning/health")[0] == 401
    code, raw = http("GET", "/api/learning/health", headers=auth)
    assert code == 200
    body = json.loads(raw)
    assert body["status"] in {"WARMING", "HEALTHY", "DEGRADED", "STALE"}
    assert "backlog" in body
    assert body["execution_authorized"] is False
    assert body["production_decision_authorized"] is False
