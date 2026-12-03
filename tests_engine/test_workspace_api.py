"""Real HTTP workspace reads and controls cannot select the parent portfolio."""
import copy
import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections import deque
from http.client import HTTPConnection

import pytest

from icarus_engine import paper_workspaces
from icarus_engine.assets import REGISTRY
from icarus_engine.pine.timeframe import Bar
from icarus_engine.runtime import Journal, Portfolio
from icarus_engine.server import serve


class _NoNetwork:
    def ticker(self, *_args, **_kwargs):
        raise AssertionError("workspace HTTP tests must not fetch quotes")

    def candles(self, *_args, **_kwargs):
        raise AssertionError("workspace HTTP tests must not fetch history")


def test_runtime_power_metadata_and_main_stay_responsive_under_workspace_lock(workspace_http):
    server, _, request = workspace_http
    with server.command_centers.configuration_lock('cc1'):
        started = time.monotonic()
        code, data, _ = request('/api/workspace-runtime')
        assert code == 200
        assert data['schema_version'] == 'icarus.workspace-power.v1'
        assert {row['id'] for row in data['workspaces']} == {'cc1', 'cc2', 'cc3', 'cc4'}
        assert data['execution_authorized'] is False
        assert request('/status/public')[0] == 200
        assert time.monotonic() - started < 1.5, 'a busy sibling must not block power metadata or Main'


def test_runtime_off_is_selected_preserves_settings_and_does_not_stop_main(workspace_http):
    server, parent, request = workspace_http
    manager = server.command_centers
    settings = {key: manager._path(key).read_bytes() for key in ('cc1', 'cc2', 'cc3', 'cc4')}
    siblings = {key: manager.portfolios[key] for key in ('cc2', 'cc3', 'cc4')}
    selected = manager.portfolios['cc1']
    code, metadata, _ = request('/api/workspace-runtime')
    assert code == 200
    revision = next(row['revision'] for row in metadata['workspaces'] if row['id'] == 'cc1')
    code, _, _ = request('/admin/command-centers/cc1/runtime', body={'enabled': False, 'expected_revision': revision})
    assert code == 202
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        _, metadata, _ = request('/api/workspace-runtime')
        row = next(row for row in metadata['workspaces'] if row['id'] == 'cc1')
        if row['runtime_state'] == 'OFF':
            break
        time.sleep(.01)
    assert row['runtime_state'] == 'OFF'
    assert row['desired_enabled'] is False
    assert selected._stop.is_set()
    assert all(not thread.is_alive() for thread in selected._threads.values())
    assert {key: manager._path(key).read_bytes() for key in settings} == settings
    assert all(manager.portfolios[key] is port for key, port in siblings.items())
    assert not parent._stop.is_set()
    assert request('/status/public')[0] == 200
    assert request('/api/command-centers/cc1/status')[0] == 503


@pytest.mark.parametrize('body', [
    {'enabled': 'false', 'expected_revision': 0},
    {'enabled': False, 'expected_revision': True},
    {'enabled': False},
    {'enabled': False, 'expected_revision': 0, 'workspace': 'cc2'},
])
def test_runtime_power_rejects_ambiguous_or_untyped_mutations(workspace_http, body):
    server, _, request = workspace_http
    original = dict(server.command_centers.portfolios)
    assert request('/admin/command-centers/cc1/runtime', body=body)[0] == 400
    assert server.command_centers.portfolios == original


def test_runtime_power_keeps_owner_and_canonical_scope_guards(workspace_http):
    _, _, request = workspace_http
    body = {'enabled': False, 'expected_revision': 0}
    assert request('/admin/command-centers/cc1/runtime', body=body, token=None)[0] == 401
    assert request('/admin/command-centers/cc1/runtime', body=body,
                   extra_headers={'X-Icarus-Workspace': 'cc2'})[0] == 409
    assert request('/admin/command-centers/cc1/runtime?profile=cc2', body=body)[0] == 400
    assert request('/admin/command-centers/cc1/runtime/extra', body=body)[0] == 404


def _seed(runner, price, label):
    runner._init_strategy(price)
    runner.warm = True
    runner.last_price = price
    runner.last_price_ts = time.time()
    runner.bars = deque([Bar(i * 60, price, price, price, price, 1) for i in range(60)], maxlen=60)
    runner.em.process_bar(Bar(60, price, price, price, price, 1), 0)
    runner.em.entry(label, 1, 1)
    runner.em.process_bar(Bar(120, price, price, price, price, 1), 1)
    runner.em.close(label)
    runner.em.process_bar(Bar(180, price + 10, price + 10, price + 10, price + 10, 1), 2)
    runner.live_from_ts = 0
    runner.live_closed_start = 0
    with runner.lock:
        runner.publish_read_views()


@pytest.fixture
def workspace_http(tmp_path, monkeypatch):
    monkeypatch.setenv("ICARUS_FEED", "file")
    monkeypatch.setattr(paper_workspaces, "_PROFILE_DEFAULTS", tuple(
        {**p, "assets": ["NQ"]} for p in paper_workspaces._PROFILE_DEFAULTS))
    feed = _NoNetwork()
    parent = Portfolio(Journal(":memory:"), str(tmp_path), feeds={"yahoo": feed, "coinbase": feed})
    parent.pts_ref_price = 100
    for symbol in ("NQ", "ES"):
        _seed(parent.add_asset(copy.deepcopy(REGISTRY[symbol]), start=False), 900, "main-entry")
    server = serve(parent, 0, token="api-owner", start=False)
    journals = []
    for index, profile_id in enumerate(("cc1", "cc2", "cc3", "cc4"), 1):
        profile = server.command_centers.profiles[profile_id]
        profile["inputs"] = {"tp1_pts": index * 10}
        server.command_centers._save(profile)
        journal = Journal(":memory:")
        journals.append(journal)
        portfolio = paper_workspaces.WorkspacePortfolio(journal, str(tmp_path), workspace=profile,
                                                       feeds={"yahoo": feed, "coinbase": feed})
        portfolio.pts_ref_price = 100
        _seed(portfolio.add_asset(copy.deepcopy(REGISTRY["NQ"]), start=False), index * 100, profile_id + "-entry")
        server.command_centers.portfolios[profile_id] = portfolio
    (tmp_path / "inputs.NQ.json").write_text('{"tp1_pts":999}')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(path, *, body=None, token="api-owner", raw=False, extra_headers=None):
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        headers.update(extra_headers or {})
        try:
            connection.request("GET" if body is None else "POST", path,
                               body=None if body is None else json.dumps(body), headers=headers)
            response = connection.getresponse()
            payload = response.read()
            return response.status, (payload.decode() if raw else json.loads(payload)), dict(response.getheaders())
        finally:
            connection.close()

    try:
        yield server, parent, request
    finally:
        server.shutdown()
        thread.join(5)
        server.server_close()
        for journal in journals:
            journal.close()
        parent.journal.close()


@pytest.mark.parametrize("profile_id,price,tp1", [("cc1", 100, 10), ("cc2", 200, 20), ("cc3", 300, 30), ("cc4", 400, 40)])
def test_scoped_status_and_inputs_are_real_selected_runtime(workspace_http, profile_id, price, tp1):
    _, _, request = workspace_http
    code, status, _ = request(f"/api/command-centers/{profile_id}/status")
    assert code == 200
    assert status["workspace_id"] == profile_id and status["config_revision"] == 0
    assert status["assets"][0]["price"] == price
    assert status["paper_only"] is True and status["execution_authorized"] is False
    code, inputs, _ = request(f"/api/command-centers/{profile_id}/inputs/NQ")
    assert code == 200
    assert inputs["workspace_id"] == profile_id and inputs["config_revision"] == 0
    assert inputs["base"]["tp1_pts"] == tp1
    assert inputs["effective"]["tp1_pts"] == tp1
    assert inputs["overrides"] == {}
    assert not any("inputs.NQ.json" in source for source in inputs["sources"])


@pytest.mark.parametrize("profile_id", ["cc1", "cc2", "cc3", "cc4"])
def test_scoped_trade_rows_and_csv_use_selected_runner_only(workspace_http, profile_id):
    _, _, request = workspace_http
    code, payload, _ = request(f"/api/command-centers/{profile_id}/trades/NQ?limit=10")
    assert code == 200
    assert payload["workspace_id"] == profile_id and payload["config_revision"] == 0
    assert len(payload["trades"]) == 1
    assert profile_id + "-entry" in json.dumps(payload["trades"])
    assert "main-entry" not in json.dumps(payload)
    code, csv, headers = request(f"/api/command-centers/{profile_id}/export/NQ.csv", raw=True)
    assert code == 200 and profile_id + "-entry" in csv and "main-entry" not in csv
    assert headers["X-Icarus-Workspace"] == profile_id
    assert headers["X-Icarus-Config-Revision"] == "0"
    assert profile_id + "_NQ" in headers["Content-Disposition"]


def test_assets_and_chart_keep_selected_identity_and_running_selection(workspace_http):
    _, _, request = workspace_http
    code, payload, _ = request("/api/command-centers/cc2/assets")
    assert code == 200 and payload["workspace_id"] == "cc2"
    assert payload["running"] == ["NQ"]
    assert payload["registry_scope"] == "shared"
    code, payload, _ = request("/api/command-centers/cc2/chart/NQ?n=20&offset=20")
    assert code == 200
    assert payload["workspace_id"] == "cc2" and payload["config_revision"] == 0
    assert {r[4] for r in payload["bars"]} == {200}
    assert payload["history"]["offset"] == 20


@pytest.mark.parametrize("resource", ["status", "assets", "inputs/NQ", "trades/NQ", "export/NQ.csv"])
def test_missing_runtime_does_not_fall_back_to_healthy_parent(workspace_http, resource):
    server, _, request = workspace_http
    absent = server.command_centers.portfolios.pop("cc4")
    try:
        code, payload, _ = request("/api/command-centers/cc4/" + resource)
        assert code == 503
        assert payload["workspace_id"] == "cc4"
        assert payload["execution_authorized"] is False
    finally:
        server.command_centers.portfolios["cc4"] = absent


@pytest.mark.parametrize("resource", ["inputs/ES", "trades/ES", "export/ES.csv", "inputs/nq", "inputs/NQ%2FES", "inputs//NQ", "status/extra"])
def test_missing_asset_and_malformed_path_never_select_parent(workspace_http, resource):
    _, _, request = workspace_http
    assert request("/api/command-centers/cc1/" + resource)[0] == 404


def test_scoped_status_matches_main_read_auth_and_rejects_foreign_selector(workspace_http):
    _, _, request = workspace_http
    assert request("/api/command-centers/cc1/status", token=None)[0] == 401
    assert request("/api/command-centers/cc1/status?workspace=cc2")[0] == 400
    assert request("/api/command-centers/cc1/chart/NQ?workspace=cc2")[0] == 400


def test_scoped_performance_identifies_configuration_revision(workspace_http):
    _, _, request = workspace_http
    code, payload, _ = request("/api/command-centers/cc3/performance")
    assert code == 200
    assert payload["workspace_id"] == "cc3" and payload.get("config_revision") == 0


@pytest.mark.parametrize("resource", ["status", "chart/NQ"])
def test_initially_busy_status_returns_structured_unavailable(workspace_http, resource):
    from http.client import RemoteDisconnected
    server, _, request = workspace_http
    runner = server.command_centers.portfolios["cc1"].runners["NQ"]
    runner._public_views = None
    entered, release = threading.Event(), threading.Event()

    def hold():
        with runner.lock:
            entered.set()
            release.wait(5)

    worker = threading.Thread(target=hold)
    worker.start()
    assert entered.wait(3)
    try:
        try:
            code, payload, _ = request("/api/command-centers/cc1/" + resource)
        except RemoteDisconnected:
            code, payload = 0, {}
        assert code == 503, "busy initial status must return JSON unavailable, not disconnect"
        assert payload["workspace_id"] == "cc1" and payload["execution_authorized"] is False
    finally:
        release.set()
        worker.join(5)


def test_busy_sibling_does_not_make_selected_healthy_workspace_unavailable(workspace_http):
    server, _, request = workspace_http
    busy = server.command_centers.portfolios["cc4"].runners["NQ"]
    busy._public_views = None
    entered, release = threading.Event(), threading.Event()

    def hold():
        with busy.lock:
            entered.set()
            release.wait(5)

    worker = threading.Thread(target=hold)
    worker.start()
    assert entered.wait(3)
    try:
        code, selected, _ = request("/api/command-centers/cc1/status")
        assert code == 200
        assert selected["workspace_id"] == "cc1" and selected["assets"][0]["price"] == 100
        code, unavailable, _ = request("/api/command-centers/cc4/status")
        assert code == 503 and unavailable["workspace_id"] == "cc4"
    finally:
        release.set()
        worker.join(5)


def test_trade_read_waits_for_complete_runner_cutover_state(workspace_http):
    from concurrent.futures import ThreadPoolExecutor
    server, _, request = workspace_http
    runner = server.command_centers.portfolios["cc1"].runners["NQ"]
    entered, release, reader_started, reader_done = (threading.Event() for _ in range(4))

    def change_cutover():
        with runner.lock:
            runner.live_from_ts = None
            entered.set()
            assert release.wait(5)
            runner.live_from_ts = 0

    def read_trades():
        reader_started.set()
        result = request("/api/command-centers/cc1/trades/NQ")
        reader_done.set()
        return result

    with ThreadPoolExecutor(max_workers=2) as executor:
        writer = executor.submit(change_cutover)
        assert entered.wait(3)
        reader = executor.submit(read_trades)
        assert reader_started.wait(3)
        try:
            assert not reader_done.wait(.2), "trade read escaped an unfinished runner cutover"
        finally:
            release.set()
        writer.result(timeout=5)
        code, payload, _ = reader.result(timeout=5)
    assert code == 200 and payload["trades"][0]["live"] is True


def _unaffected_state(server, parent):
    import hashlib
    journals = {"main": parent.journal, **{k: p.journal for k, p in server.command_centers.portfolios.items() if k != "cc1"}}
    result = {key: hashlib.sha256("\n".join(journal.con.iterdump()).encode()).hexdigest()
              for key, journal in journals.items()}
    result.update({key + "-settings": server.command_centers._path(key).read_bytes()
                   for key in ("cc2", "cc3", "cc4")})
    result["parent-inputs"] = (server.command_centers.root.parent / "inputs.NQ.json").read_bytes()
    return result


def _add_second_asset(server):
    manager = server.command_centers
    manager.update("cc1", {"expected_revision": 0, "assets": ["NQ", "ES"]})
    runner = manager.portfolios["cc1"].runners["ES"]
    _seed(runner, 500, "cc1-es-entry")
    return runner


def _open_live(runner):
    runner.em.entry("new-live-" + runner.symbol, 1, 1)
    runner.em.process_bar(Bar(240, 100, 100, 100, 100, 1), 3)
    runner.last_price = 110
    runner.last_price_ts = time.time()
    runner._closed_seen = len(runner.em.closed)
    runner._fills_seen = len(runner.em.fills)


def test_revisioned_asset_config_http_preserves_sibling_and_parent(workspace_http):
    server, parent, request = workspace_http
    es = _add_second_asset(server)
    before_es = es.inputs_base.to_dict()
    before = _unaffected_state(server, parent)
    path = "/admin/command-centers/cc1/assets/NQ/config"
    code, result, _ = request(path, body={"expected_revision": 1, "inputs": {"tp1_pts": 17}})
    assert code == 200 and result["workspace_id"] == "cc1" and result["asset"] == "NQ"
    assert result["config_revision"] == 2
    assert server.command_centers.portfolios["cc1"].runners["NQ"].inputs_base.tp1_pts == 17
    assert es.inputs_base.to_dict() == before_es
    assert _unaffected_state(server, parent) == before
    saved = server.command_centers._path("cc1").read_bytes()
    assert request(path, body={"expected_revision": 1, "inputs": {"tp1_pts": 19}})[0] == 409
    assert server.command_centers._path("cc1").read_bytes() == saved
    assert request(path, body={"inputs": {"tp1_pts": 19}})[0] == 400


@pytest.mark.parametrize("action,body", [("config", {"expected_revision": 0, "inputs": {"tp1_pts": 17}}),
                                          ("pause", {"paused": True}), ("flatten", {"confirm": True}),
                                          ("rewarm/async", {"expected_revision": 0})])
def test_workspace_mutations_require_owner_and_viewer_can_read(workspace_http, action, body):
    server, parent, request = workspace_http
    code, created, _ = request("/admin/access/add", body={"label": "test-viewer"})
    assert code == 201
    viewer = created["user"]["token"]
    before = _unaffected_state(server, parent)
    selected = server.command_centers._path("cc1").read_bytes()
    path = "/admin/command-centers/cc1/assets/NQ/" + action
    assert request(path, body=body, token=None)[0] == 401
    assert request(path, body=body, token=viewer)[0] == 403
    assert request("/api/command-centers/cc1/status", token=viewer)[0] == 200
    assert server.command_centers._path("cc1").read_bytes() == selected
    assert _unaffected_state(server, parent) == before
    assert not server.command_centers.portfolios["cc1"].runners["NQ"].paused


def test_asset_pause_resume_does_not_change_workspace_or_other_runners(workspace_http):
    server, parent, request = workspace_http
    es = _add_second_asset(server)
    portfolio = server.command_centers.portfolios["cc1"]
    before = _unaffected_state(server, parent)
    path = "/admin/command-centers/cc1/assets/NQ/pause"
    code, result, _ = request(path, body={"paused": True})
    assert code == 200 and result["asset"] == "NQ" and result["scope"] == "asset"
    assert portfolio.runners["NQ"].paused and not es.paused and not portfolio.paused
    assert request(path, body={"paused": False})[0] == 200
    assert not portfolio.runners["NQ"].paused
    assert _unaffected_state(server, parent) == before


@pytest.mark.parametrize("suffix,body", [
    ("pause", {"paused": True, "asset": "NQ"}),
    ("flatten", {"confirm": True, "asset": "NQ"}),
    ("pause", {"paused": True, "symbol": "NQ"}),
    ("pause", {"paused": True, "workspace": "cc2"}),
])
def test_whole_workspace_controls_reject_misleading_selectors(workspace_http, suffix, body):
    server, parent, request = workspace_http
    before = _unaffected_state(server, parent)
    assert request("/admin/command-centers/cc1/" + suffix, body=body)[0] == 400
    assert not server.command_centers.portfolios["cc1"].paused
    assert not server.command_centers.portfolios["cc1"].runners["NQ"].paused
    assert _unaffected_state(server, parent) == before


@pytest.mark.parametrize("suffix,body", [("pause", {"paused": True}), ("flatten", {"confirm": True}),
                                        ("assets/NQ/pause", {"paused": True})])
@pytest.mark.parametrize("query", ["asset=NQ", "symbol=NQ", "workspace=cc2", "profile=cc2"])
def test_workspace_controls_reject_query_scope_before_any_mutation(workspace_http, suffix, body, query):
    server, parent, request = workspace_http
    es = _add_second_asset(server)
    nq = server.command_centers.portfolios["cc1"].runners["NQ"]
    before = _unaffected_state(server, parent)
    assert request("/admin/command-centers/cc1/" + suffix + "?" + query, body=body)[0] == 400
    assert not nq.paused and not es.paused
    assert _unaffected_state(server, parent) == before


@pytest.mark.parametrize("resource", ["cc1//pause", "cc1/pause/", "cc1/assets/NQ//pause", "cc1/assets/NQ%2FES/pause", "cc1/assets/ES/pause"])
def test_malformed_or_unadmitted_control_routes_fail_without_parent_mutation(workspace_http, resource):
    server, parent, request = workspace_http
    before = _unaffected_state(server, parent)
    assert request("/admin/command-centers/" + resource, body={"paused": True})[0] == 404
    assert not server.command_centers.portfolios["cc1"].runners["NQ"].paused
    assert _unaffected_state(server, parent) == before


def test_asset_flatten_closes_only_selected_paper_position(workspace_http):
    server, parent, request = workspace_http
    es = _add_second_asset(server)
    nq = server.command_centers.portfolios["cc1"].runners["NQ"]
    _open_live(nq); _open_live(es)
    before = _unaffected_state(server, parent)
    code, result, _ = request("/admin/command-centers/cc1/assets/NQ/flatten", body={"confirm": True})
    assert code == 200 and result["flattened_positions"] == 1
    assert result["workspace_id"] == "cc1" and result["asset"] == "NQ"
    assert result["execution_authorized"] is False
    assert nq.em.position_size == 0 and es.em.position_size == 1
    assert nq.paused and not es.paused
    assert _unaffected_state(server, parent) == before


def test_asset_flatten_without_mark_reports_unavailable_without_touching_sibling(workspace_http):
    server, _, request = workspace_http
    es = _add_second_asset(server)
    nq = server.command_centers.portfolios["cc1"].runners["NQ"]
    _open_live(nq); _open_live(es)
    nq.last_price = None
    code, result, _ = request("/admin/command-centers/cc1/assets/NQ/flatten", body={"confirm": True})
    assert code == 409 and result["flattened_positions"] == 0
    assert result["partial"] is False and result["positions_remain_open"] is True
    assert nq.em.position_size == 1 and es.em.position_size == 1
    assert not es.paused


def test_asset_flatten_receipt_reports_actual_close_if_later_step_raises(workspace_http, monkeypatch):
    server, _, request = workspace_http
    nq = server.command_centers.portfolios["cc1"].runners["NQ"]
    _open_live(nq)
    flatten = nq.flatten

    def close_then_fail(*args, **kwargs):
        flatten(*args, **kwargs)
        raise OSError("injected post-close receipt failure")

    monkeypatch.setattr(nq, "flatten", close_then_fail)
    code, result, _ = request("/admin/command-centers/cc1/assets/NQ/flatten", body={"confirm": True})
    assert code == 409 and result["flattened_positions"] == 1
    assert result["partial"] is True and result["positions_remain_open"] is False
    assert nq.em.position_size == 0


def _finished_job(request, workspace, receipt):
    deadline = time.monotonic() + 4
    while True:
        code, row, _ = request(f"/api/command-centers/{workspace}/jobs/{receipt['job']}")
        assert code == 200, row
        if row["status"] != "running":
            assert row["status"] == "done", row
            return row
        assert time.monotonic() < deadline, row
        time.sleep(.01)


def _job_tape(server, workspace):
    runner = server.command_centers.portfolios[workspace].runners["NQ"]
    # Runner.subbars republishes the immutable read views itself, so the native
    # dashboard sees the injected tape's cached timeframes without this helper
    # having to publish (and without enabling unsupported timeframes).
    runner.spec.calendar = "crypto"
    runner.spec.session = "eth"
    runner.subbars = [(Bar(1_700_000_000 // 60 * 60 + k * 60,
                          runner.last_price + k, runner.last_price + k + 2,
                          runner.last_price + k - 1, runner.last_price + k + 1, 1), 1)
                      for k in range(30)]


def test_runner_subbars_change_republishes_status_capabilities(workspace_http):
    # Replacing the cached tape directly (no helper, no explicit publish) must
    # make the status advertise the rebuilt timeframes, so a caller cannot leave
    # the backtest timeframe control disabled with stale capabilities.
    server, _, request = workspace_http
    runner = server.command_centers.portfolios["cc1"].runners["NQ"]
    assert runner.chart_capability_view()["cached_source_resolutions_minutes"] == []
    runner.subbars = [(Bar(1_700_000_000 // 60 * 60 + k * 60,
                           runner.last_price + k, runner.last_price + k + 2,
                           runner.last_price + k - 1, runner.last_price + k + 1, 1), 1)
                      for k in range(30)]
    code, status, _ = request("/api/command-centers/cc1/status")
    assert code == 200, status
    asset = next(a for a in status["assets"] if a["symbol"] == "NQ")
    caps = asset["chart_capabilities"]
    assert caps["cached_source_resolutions_minutes"] == [1], caps
    assert {"1", "2", "5", "10", "20", "30"}.issubset(set(caps["available_from_cache"])), caps
    # Replacing with a 5m tape narrows the cache to what 5m can rebuild.
    runner.subbars = [(Bar(1_700_000_000 // 60 * 60 + k * 300,
                           runner.last_price + k, runner.last_price + k + 2,
                           runner.last_price + k - 1, runner.last_price + k + 1, 1), 5)
                      for k in range(6)]
    assert runner.chart_capability_view()["cached_source_resolutions_minutes"] == [5]
    code, status, _ = request("/api/command-centers/cc1/status")
    asset = next(a for a in status["assets"] if a["symbol"] == "NQ")
    assert asset["chart_capabilities"]["cached_source_resolutions_minutes"] == [5]


@pytest.mark.parametrize("suffix,settings", [
    ("assets/NQ/config/async", {"inputs": {"tp1_pts": 17}}),
    ("config/async", {"inputs": {"tp1_pts": 17}}),
])
def test_workspace_config_jobs_commit_and_report_both_revisions(workspace_http, suffix, settings):
    server, parent, request = workspace_http
    before = _unaffected_state(server, parent)
    code, receipt, _ = request("/admin/command-centers/cc1/" + suffix,
                               body={"expected_revision": 0, **settings})
    assert code == 202, receipt
    assert receipt["workspace_id"] == "cc1" and receipt["config_revision"] == 0
    row = _finished_job(request, "cc1", receipt)
    assert row["kind"] == "config" and row["config_revision"] == 0
    assert row["result"]["config_revision"] == 1
    code, inputs, _ = request("/api/command-centers/cc1/inputs/NQ")
    assert code == 200 and inputs["config_revision"] == 1 and inputs["base"]["tp1_pts"] == 17
    assert _unaffected_state(server, parent) == before


@pytest.mark.parametrize("workspace", ["cc1", "cc2", "cc3", "cc4"])
def test_workspace_backtest_job_csv_and_compare_use_frozen_selected_source(workspace_http, workspace):
    server, parent, request = workspace_http
    _job_tape(server, workspace)
    before = _unaffected_state(server, parent)
    code, receipt, _ = request(f"/admin/command-centers/{workspace}/assets/NQ/backtest",
                               body={"expected_revision": 0})
    assert code == 202, receipt
    row = _finished_job(request, workspace, receipt)
    assert row["workspace_id"] == workspace and row["config_revision"] == 0
    result = row["result"]
    assert result["workspace_id"] == workspace and result["paper_only"] is True
    assert result["execution_authorized"] is False and result["bars"] > 0
    source = result["config"]["reproducibility"]["source_config"]["base_inputs"]
    assert source["tp1_pts"] == int(workspace[-1]) * 10
    job_path = f"/api/command-centers/{workspace}/jobs/{receipt['job']}"
    assert "result" not in request(job_path + "?full=0")[1]
    # Historical downloads retain the accepted revision after current settings change.
    server.command_centers.update_asset(workspace, "NQ", {"expected_revision": 0, "inputs": {"tp1_pts": 71}})
    code, csv_text, headers = request(job_path + "/trades.csv", raw=True)
    assert code == 200 and csv_text.startswith("Trade number,")
    assert headers["X-Icarus-Workspace"] == workspace and headers["X-Icarus-Config-Revision"] == "0"
    assert workspace in headers["Content-Disposition"] and receipt["job"] in headers["Content-Disposition"]
    code, comparison, _ = request(f"/admin/command-centers/{workspace}/jobs/{receipt['job']}/compare",
                                  body={"csv": csv_text, "tol": 1})
    assert code == 200 and comparison["workspace_id"] == workspace
    assert comparison["config_revision"] == 0 and "report" in comparison
    # The cc1 helper includes its selected file, so compare unrelated state only for cc1.
    if workspace == "cc1":
        assert _unaffected_state(server, parent) == before


def test_workspace_job_ownership_precedes_read_export_and_compare(workspace_http, monkeypatch):
    from icarus_engine import backtest
    server, _, request = workspace_http
    _job_tape(server, "cc1")
    code, receipt, _ = request("/admin/command-centers/cc1/assets/NQ/backtest", body={"expected_revision": 0})
    assert code == 202
    _finished_job(request, "cc1", receipt)
    monkeypatch.setitem(backtest.JOBS, "parent-forged", {"private": "must not read parent jobs"})
    for workspace, job in (("cc2", receipt["job"]), ("cc1", "parent-forged")):
        path = f"/api/command-centers/{workspace}/jobs/{job}"
        assert request(path)[0] == 404
        assert request(path + "/trades.csv")[0] == 404
        assert request(f"/admin/command-centers/{workspace}/jobs/{job}/compare", body={"csv": "invalid"})[0] == 404


def test_workspace_jobs_preserve_auth_and_reject_config_csv(workspace_http):
    server, _, request = workspace_http
    code, created, _ = request("/admin/access/add", body={"label": "job-reader"})
    assert code == 201
    viewer = created["user"]["token"]
    route = "/admin/command-centers/cc1/assets/NQ/config/async"
    body = {"expected_revision": 0, "inputs": {"tp1_pts": 17}}
    assert request(route, body=body, token=None)[0] == 401
    assert request(route, body=body, token=viewer)[0] == 403
    code, receipt, _ = request(route, body=body)
    assert code == 202
    _finished_job(request, "cc1", receipt)
    path = f"/api/command-centers/cc1/jobs/{receipt['job']}"
    assert request(path, token=None)[0] == 401
    assert request(path, token=viewer)[0] == 200
    assert request(path + "/trades.csv", token=None)[0] == 401
    assert request(path + "/trades.csv")[0] == 409
    assert request(f"/admin/command-centers/cc1/jobs/{receipt['job']}/compare", body={"csv": "invalid"})[0] == 409


@pytest.mark.parametrize("resource", ["config/async", "assets/NQ/config/async", "assets/NQ/backtest", "jobs/missing/compare", "rewarm/async", "assets/NQ/rewarm/async"])
def test_workspace_jobs_reject_query_scope_before_acceptance(workspace_http, resource):
    server, parent, request = workspace_http
    before = _unaffected_state(server, parent)
    body = {"expected_revision": 0, "inputs": {"tp1_pts": 17}}
    assert request("/admin/command-centers/cc1/" + resource + "?asset=", body=body)[0] == 400
    assert _unaffected_state(server, parent) == before


@pytest.mark.parametrize("body,status", [({}, 400), ({"expected_revision": 9}, 409),
                                        ({"expected_revision": 0, "asset": "ES"}, 400)])
def test_workspace_backtest_rejects_invalid_admission(workspace_http, body, status):
    server, parent, request = workspace_http
    before = _unaffected_state(server, parent)
    assert request("/admin/command-centers/cc1/assets/NQ/backtest", body=body)[0] == status
    assert _unaffected_state(server, parent) == before


@pytest.mark.parametrize("resource", ["config/async", "backtest", "rewarm/async"])
def test_workspace_job_admission_io_failure_is_sanitized_unavailable(workspace_http, monkeypatch, resource):
    server, parent, request = workspace_http
    manager = server.command_centers
    preset = manager.root.parent / "presets" / "unreadable.json"
    preset.parent.mkdir(exist_ok=True)
    preset.write_text("{}")
    body = {"expected_revision": 0, "preset": "unreadable"}
    if resource == "rewarm/async":
        manager.update_asset("cc1", "NQ", body)
        body = {"expected_revision": 1}
    saved = manager._path("cc1").read_bytes()
    before = _unaffected_state(server, parent)

    def inaccessible(*_args, **_kwargs):
        raise PermissionError("private-filesystem-path-must-not-leak")

    monkeypatch.setattr(paper_workspaces, "resolve_inputs", inaccessible)
    code, error, _ = request("/admin/command-centers/cc1/assets/NQ/" + resource,
                              body=body)
    assert code == 503 and error["workspace_id"] == "cc1"
    assert "private-filesystem-path" not in json.dumps(error)
    assert not server.workspace_jobs._jobs
    assert manager._path("cc1").read_bytes() == saved
    assert manager.profiles["cc1"]["config_revision"] == body["expected_revision"]
    assert _unaffected_state(server, parent) == before


def test_main_dashboard_bootstrap_precedes_every_ui_module_without_exposing_token(workspace_http):
    _, _, request = workspace_http
    code, html, _ = request("/", raw=True)
    assert code == 200
    bootstrap = re.search(r'<script id="icarus-workspace-bootstrap">([\s\S]*?)</script>', html)
    assert bootstrap, "main page must receive server-owned identity before UI scripts"
    assert html.index(bootstrap.group(0)) < html.index('src="/workspace-client.js"') < html.index('src="/research-ui.js"')
    assert html.index('window.IcarusClient') < html.index('src="/research-ui.js"')
    assert "api-owner" not in html
    if shutil.which("node"):
        script = "const vm=require('node:vm'),assert=require('node:assert/strict'),w={};w.window=w;vm.runInNewContext(" + json.dumps(bootstrap.group(1)) + ",w);assert.equal(w.IcarusWorkspace.id,'main');assert(Object.isFrozen(w.IcarusWorkspace));assert(Object.isFrozen(w.IcarusWorkspace.capabilities));assert.equal(Object.getOwnPropertyDescriptor(w,'IcarusWorkspace').writable,false);"
        result = subprocess.run([shutil.which("node"), "-e", script], capture_output=True, text=True, timeout=10)
        assert result.returncode == 0, result.stderr


def test_client_static_route_and_common_pages_bind_selected_server_identity(workspace_http):
    _, _, request = workspace_http
    code, source, headers = request("/workspace-client.js", raw=True)
    assert code == 200 and "IcarusWorkspaceClient" in source and "javascript" in headers["Content-Type"]
    for profile in ("cc1", "cc2", "cc3", "cc4"):
        code, html, _ = request("/dashboards/" + profile, raw=True)
        assert code == 200 and 'src="/workspace-client.js"' in html
        match=re.search(r'const icContext=(.*?);Object.freeze',html)
        assert match and json.loads(match.group(1))['id']==profile


def test_selected_market_panel_reads_only_actual_runner_cached_symbol(workspace_http):
    from tests_engine.test_workspace_market_data import owner
    from icarus_engine.paper_workspaces import SharedFeed
    from icarus_engine.feeds.databento import TradeTick
    _, parent, request=workspace_http
    server=workspace_http[0];feed=owner()
    selected=server.command_centers.portfolios['cc1'].runners['NQ']
    selected.spec.ticker='NQ_SELECTED'
    selected.feed=SharedFeed(feed)
    feed._trades['NQ_SELECTED']=deque([TradeTick(100,100_000_000_000,141,1)])
    feed._trades['NQ_PARENT']=deque([TradeTick(100,100_000_000_000,941,1)])
    parent.runners['NQ'].spec.ticker='NQ_PARENT'
    parent.runners['NQ'].feed=SharedFeed(feed)
    code,payload,_=request('/api/command-centers/cc1/panels/market-data?asset=NQ&resource=ticks&limit=1')
    assert code==200,payload
    assert payload['workspace_id']=='cc1' and payload['config_revision']==0
    assert payload['provider_symbol']=='NQ_SELECTED' and payload['ticks'][0]['price']==141
    assert payload['cached_only'] and payload['acquisition_requested'] is False
    assert request('/api/command-centers/cc1/panels/market-data?asset=ES&resource=ticks')[0]==404


@pytest.mark.parametrize('query',['asset=NQ&resource=snapshot','asset=NQ&resource=ticks&workspace=cc2',
                                 'asset=NQ&asset=ES&resource=ticks','resource=ticks'])
def test_selected_market_panel_refuses_ambiguous_or_unsupported_reads(workspace_http,query):
    _,_,request=workspace_http
    assert request('/api/command-centers/cc1/panels/market-data?'+query)[0]==400


def test_selected_market_panel_retains_viewer_auth_and_unavailable_provider_truth(workspace_http):
    _,_,request=workspace_http
    viewer=request('/admin/access/add',body={'label':'cached-market-viewer'})[1]['user']['token']
    path='/api/command-centers/cc2/panels/market-data?asset=NQ&resource=capabilities'
    assert request(path,token=None)[0]==401
    code,payload,_=request(path,token=viewer)
    assert code==200 and payload['workspace_id']=='cc2'
    assert payload['available'] is False and payload['metadata']=={}
    assert payload['reason']=='LOCKED_PROVIDER_CACHE_UNAVAILABLE'


@pytest.mark.parametrize('scope,profit',[('main',90),('cc1',10),('cc2',20),('cc3',30),('cc4',40)])
def test_persisted_performance_has_five_distinct_journal_sources(workspace_http,scope,profit):
    server,parent,request=workspace_http
    now=int(time.time())
    for identity,amount in [('main',90),('cc1',10),('cc2',20),('cc3',30),('cc4',40)]:
        journal=parent.journal if identity=='main' else server.command_centers.portfolios[identity].journal
        with journal._lock:
            journal.con.execute('INSERT INTO trades(symbol,entry_id,direction,qty,entry_price,entry_ts,exit_price,exit_ts,profit,live) VALUES(?,?,?,?,?,?,?,?,?,?)',
                                ('REMOVED',identity+'-persisted',1,1,100.0,now-60,101.0,now-1,amount,1))
            journal.con.commit()
    path='/api/performance' if scope=='main' else '/api/command-centers/'+scope+'/performance'
    code,payload,_=request(path)
    assert code==200,payload
    assert payload['workspace_id']==scope and payload['realized_pnl']==profit
    assert payload['trades'][0]['entry_id']==scope+'-persisted'
    if scope=='main':assert request(path,token=None)[0]==401


def test_main_context_initializes_in_real_browser_before_status_reads(workspace_http):
    playwright = pytest.importorskip("playwright.sync_api")
    server, _, _ = workspace_http
    errors = []
    base = f"http://127.0.0.1:{server.server_port}"
    with playwright.sync_playwright() as runtime:
        try:
            browser = runtime.chromium.launch(headless=True, executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"))
        except playwright.Error as error:
            if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER")=="1":raise
            pytest.skip("optional Chromium unavailable: " + str(error).splitlines()[0])
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
            page.add_init_script("localStorage.setItem('icarus-engine-token','api-owner')")
            page.goto(base + "/", wait_until="load")
            state = page.evaluate("""async () => ({
              id: window.IcarusClient.context.id,
              frozen: Object.isFrozen(window.IcarusWorkspace) && Object.isFrozen(window.IcarusClient),
              status: await window.IcarusClient.read('status'),
            })""")
            assert state["id"] == "main" and state["frozen"]
            assert next(a for a in state["status"]["assets"] if a["symbol"] == "NQ")["price"] == 900
            assert not errors, errors
        finally:
            browser.close()


@pytest.mark.parametrize("scope,expected", [("assets/NQ/rewarm/async", ["NQ"]), ("rewarm/async", ["NQ", "ES"])])
def test_explicit_workspace_rewarm_job_is_selected_and_revisioned(workspace_http, scope, expected):
    server, parent, request = workspace_http
    es = _add_second_asset(server)
    engines = {symbol: runner.em for symbol, runner in server.command_centers.portfolios["cc1"].runners.items()}
    before = _unaffected_state(server, parent)
    code, receipt, _ = request("/admin/command-centers/cc1/" + scope, body={"expected_revision": 1})
    assert code == 202 and receipt["config_revision"] == 1
    row = _finished_job(request, "cc1", receipt)
    assert row["kind"] == "config" and row["config_revision"] == 1
    assert row["result"]["config_revision"] == 2 and row["result"]["rewarmed_assets"] == expected
    for symbol, runner in server.command_centers.portfolios["cc1"].runners.items():
        assert (runner.em is not engines[symbol]) == (symbol in expected)
    assert _unaffected_state(server, parent) == before


@pytest.mark.parametrize("body,status", [({}, 400), ({"expected_revision": 1}, 409),
                                        ({"expected_revision": 0, "asset": "ES"}, 400)])
def test_workspace_rewarm_refuses_invalid_revision_or_body_scope(workspace_http, body, status):
    server, parent, request = workspace_http
    before = _unaffected_state(server, parent)
    assert request("/admin/command-centers/cc1/assets/NQ/rewarm/async", body=body)[0] == status
    assert not server.workspace_jobs._jobs and _unaffected_state(server, parent) == before


def test_settings_desktop_placement_accounts_for_fixed_containing_header(workspace_http):
    playwright = pytest.importorskip("playwright.sync_api")
    server, _, _ = workspace_http
    with playwright.sync_playwright() as runtime:
        try:
            browser = runtime.chromium.launch(headless=True, executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"))
        except playwright.Error as error:
            if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER")=="1":raise
            pytest.skip("optional Chromium unavailable: " + str(error).splitlines()[0])
        try:
            page = browser.new_page(viewport={"width": 800, "height": 600}, reduced_motion="reduce")
            base = f"http://127.0.0.1:{server.server_port}"
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
            page.add_init_script("localStorage.setItem('icarus-engine-token','api-owner');sessionStorage.setItem('icarus-intro-seen','1')")
            page.goto(base + "/", wait_until="load")
            # A filtered/transformed header establishes the fixed drawer's
            # containing block. Its origin need not coincide with the viewport.
            page.add_style_tag(content=".top{position:relative!important;margin:41px 0 0 31px!important;transform:translateZ(0)!important}")
            page.locator(".experience-settings summary").click()
            page.wait_for_function("()=>document.querySelector('.experience-settings > div').style.getPropertyValue('--settings-left') !== ''")
            panel = page.locator(".experience-settings > div").bounding_box()
            trigger = page.locator(".experience-settings summary").bounding_box()
            assert panel and trigger
            assert panel["x"] >= 12 and panel["x"] + panel["width"] <= 788, panel
            assert panel["y"] >= 12 and panel["y"] + panel["height"] <= 588, panel
            assert panel["y"] >= trigger["y"] + trigger["height"] or panel["y"] + panel["height"] <= trigger["y"], (panel, trigger)
        finally:
            browser.close()


def test_settings_resize_uses_mobile_geometry_when_viewport_callbacks_are_delayed(workspace_http):
    playwright = pytest.importorskip("playwright.sync_api")
    server, _, _ = workspace_http
    with playwright.sync_playwright() as runtime:
        try:
            browser = runtime.chromium.launch(headless=True, executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"))
        except playwright.Error as error:
            if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER")=="1":raise
            pytest.skip("optional Chromium unavailable: " + str(error).splitlines()[0])
        try:
            page = browser.new_page(viewport={"width": 800, "height": 600}, reduced_motion="reduce")
            base = f"http://127.0.0.1:{server.server_port}"
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
            page.add_init_script("""localStorage.setItem('icarus-engine-token','api-owner');
              sessionStorage.setItem('icarus-intro-seen','1');window.holdPlacementEvents=false;
              const add=window.addEventListener.bind(window);
              window.addEventListener=(type,listener,options)=>add(type,
                ['resize','scroll'].includes(type)&&listener.name==='placeSettingsPanel'
                ? function(event){if(!window.holdPlacementEvents)listener.call(this,event);} : listener,options);
            """)
            page.goto(base + "/", wait_until="load")
            # Reproduce the fixed-containing-header condition independently of
            # Chromium's backdrop-filter implementation or runner theme.
            page.add_style_tag(content=".top{transform:translateZ(0)!important;backdrop-filter:blur(2px)!important}")
            page.locator(".experience-settings summary").click()
            page.wait_for_function("""()=>{const s=document.querySelector('.experience-settings > div').style;
              return Boolean(s.left||s.getPropertyValue('--settings-left'));}""")
            page.evaluate("window.holdPlacementEvents=true")
            page.set_viewport_size({"width": 390, "height": 844})
            geometry = page.locator(".experience-settings > div").evaluate("""el=>{
              const r=el.getBoundingClientRect();return {x:r.x,right:r.right,y:r.y,bottom:r.bottom,
              left:el.style.left,top:el.style.top,maxHeight:el.style.maxHeight};}""")
            assert geometry["x"] >= 12 and geometry["right"] <= 390, geometry
            assert geometry["y"] >= 0 and geometry["bottom"] <= 844, geometry
            assert geometry["left"] == geometry["top"] == geometry["maxHeight"] == "", geometry
            page.evaluate("window.holdPlacementEvents=false;window.dispatchEvent(new Event('resize'))")
            assert page.locator(".experience-settings").evaluate("el=>el.open")
        finally:
            browser.close()


@pytest.mark.parametrize("path,headers,status", [
    ("/admin/pause", {"X-Icarus-Workspace": "cc1"}, 409),
    ("/admin/pause", {"Referer": "http://127.0.0.1:PORT/dashboards/cc1"}, 409),
    ("/admin/command-centers/cc2/pause", {"X-Icarus-Workspace": "cc1"}, 409),
    ("/admin/pause", {"X-Icarus-Workspace": "main", "Referer": "http://127.0.0.1:PORT/dashboards/cc1"}, 409),
    ("/admin/pause", {"X-Icarus-Workspace": "invalid"}, 400),
])
def test_raw_workspace_context_cannot_mutate_parent_or_foreign_runtime(workspace_http, path, headers, status):
    server, parent, request = workspace_http
    headers = {key: value.replace("PORT", str(server.server_port)) for key, value in headers.items()}
    before = _unaffected_state(server, parent)
    body = {"paused": True} if "command-centers" in path else {"asset": "NQ"}
    assert request(path, body=body, extra_headers=headers)[0] == status
    assert not parent.runners["NQ"].paused
    assert not server.command_centers.portfolios["cc2"].runners["NQ"].paused
    assert _unaffected_state(server, parent) == before


def test_workspace_context_read_selection_and_auth_remain_explicit(workspace_http):
    server, parent, request = workspace_http
    selected = {"X-Icarus-Workspace": "cc1"}
    assert request("/status/public", extra_headers=selected)[0] == 503
    assert request("/api/command-centers/cc2/status", extra_headers=selected)[0] == 409
    code, status, _ = request("/api/command-centers/cc1/status", extra_headers=selected)
    assert code == 200 and status["workspace_id"] == "cc1"
    assert request("/api/presets", extra_headers=selected)[0] == 200
    viewer = request("/admin/access/add", body={"label": "context-reader"})[1]["user"]["token"]
    assert request("/admin/pause", body={"asset": "NQ"}, token=None, extra_headers=selected)[0] == 401
    assert request("/admin/pause", body={"asset": "NQ"}, token=viewer, extra_headers=selected)[0] == 403
    assert not parent.runners["NQ"].paused


def test_workspace_guard_rejects_parent_before_interpreting_write_body(workspace_http):
    server, parent, _ = workspace_http
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    try:
        connection.request("POST", "/admin/pause", body="{not-json", headers={
            "Authorization": "Bearer api-owner", "X-Icarus-Workspace": "cc1", "Content-Type": "application/json"})
        response = connection.getresponse()
        assert response.status == 409, response.read()
        assert json.loads(response.read())["workspace_id"] == "cc1"
    finally:
        connection.close()
    assert not parent.runners["NQ"].paused


def test_cached_page_lifecycle_does_not_permanently_close_its_context(workspace_http):
    playwright = pytest.importorskip("playwright.sync_api")
    server, _, _ = workspace_http
    with playwright.sync_playwright() as runtime:
        try:
            browser = runtime.chromium.launch(headless=True, executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"))
        except playwright.Error as error:
            if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER")=="1":raise
            pytest.skip("optional Chromium unavailable: " + str(error).splitlines()[0])
        try:
            page = browser.new_page(reduced_motion="reduce")
            base = f"http://127.0.0.1:{server.server_port}"
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
            page.add_init_script("localStorage.setItem('icarus-engine-token','api-owner');sessionStorage.setItem('icarus-intro-seen','1')")
            page.goto(base + "/", wait_until="load")
            result = page.evaluate("""async()=>{
              const original=window.IcarusClient;
              for(let n=0;n<2;n++){
                window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}));
                window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));
                await original.read('status');
              }
              return {same:original===window.IcarusClient,id:original.context.id};
            }""")
            assert result == {"same": True, "id": "main"}
        finally:
            browser.close()


def test_scoped_unavailable_panel_and_action_never_use_parent_service(workspace_http):
    server, parent, request = workspace_http
    context = {"X-Icarus-Workspace": "cc1"}
    before = _unaffected_state(server, parent)
    code, panel, _ = request("/api/command-centers/cc1/panels/unimplemented-panel", extra_headers=context)
    assert code == 503 and panel["workspace_id"] == "cc1" and panel["available"] is False
    code, action, _ = request("/admin/command-centers/cc1/unavailable",
                               body={"operation": "POST /admin/pause"}, extra_headers=context)
    assert code == 501 and action["reason"] == "WORKSPACE_ACTION_UNAVAILABLE"
    assert action["workspace_id"] == "cc1" and action["execution_authorized"] is False
    assert not server.workspace_jobs._jobs and not parent.runners["NQ"].paused
    assert _unaffected_state(server, parent) == before


@pytest.mark.parametrize("exception", [ConnectionAbortedError, ConnectionResetError, BrokenPipeError])
@pytest.mark.parametrize("failed_write", [1, 2])
def test_disconnected_response_closes_transport_without_second_error_response(workspace_http, exception, failed_write):
    server, _, request = workspace_http
    handler = object.__new__(server.RequestHandlerClass)
    handler.request_version = "HTTP/1.1"
    handler.requestline = "GET / HTTP/1.1"
    handler.command = "GET"
    handler.close_connection = False
    writes = []

    class DisconnectedWriter:
        def write(self, value):
            writes.append(value)
            if len(writes) == failed_write:
                raise exception("client disconnected")

    handler.wfile = DisconnectedWriter()
    handler._json(200, {"ok": True})
    assert handler.close_connection is True
    assert len(writes) == failed_write
    assert request('/api/command-centers/cc1/status')[0] == 200


def test_unrelated_response_io_failure_remains_visible(workspace_http):
    server, _, _ = workspace_http
    handler = object.__new__(server.RequestHandlerClass)
    handler.request_version = "HTTP/1.1"
    handler.requestline = "GET / HTTP/1.1"
    handler.command = "GET"
    class FailedWriter:
        def write(self, value):
            raise OSError("unrelated I/O error")
    handler.wfile = FailedWriter()
    with pytest.raises(OSError, match="unrelated I/O error"):
        handler._json(200, {"ok": True})


class _RequestInputSocket:
    """Deterministic native request-stream faults, including an idle keepalive."""
    def __init__(self, error=None, stage="request_line"):
        import io
        lines = ([b"GET /healthz HTTP/1.1\r\n", b"Host: 127.0.0.1\r\n", b"Expect: 100-continue\r\n"]
                 if stage == "headers_expect" else
                 [b"GET /healthz HTTP/1.1\r\n"] if stage == "headers" else
                 [b"GET /healthz HTTP/1.1\r\n", b"Host: 127.0.0.1\r\n", b"\r\n"]
                 if stage == "keepalive" else [])
        self.sent = []
        class Input(io.BytesIO):
            def readline(self, *args):
                if lines:
                    return lines.pop(0)
                if error is not None:
                    raise error("request stream fault")
                return b""
        self.input = Input()

    def makefile(self, *_args):
        return self.input

    def settimeout(self, *_args):
        pass

    def sendall(self, value):
        self.sent.append(value)


@pytest.mark.parametrize("exception", [ConnectionAbortedError, ConnectionResetError, BrokenPipeError])
@pytest.mark.parametrize("stage", ["request_line", "headers", "headers_expect", "keepalive"])
def test_disconnected_request_stream_is_eof_and_server_remains_available(workspace_http, monkeypatch, exception, stage):
    server, _, request = workspace_http
    dispatched = []
    original = server.RequestHandlerClass.do_GET
    def respond(handler):
        dispatched.append(True)
        handler._send(200, b"ok")
    monkeypatch.setattr(server.RequestHandlerClass, "do_GET", respond)
    transport = _RequestInputSocket(exception, stage)
    handler = server.RequestHandlerClass(transport, ("127.0.0.1", 0), server)
    assert handler.close_connection is True
    assert len(dispatched) == (1 if stage == "keepalive" else 0)
    assert bool(transport.sent) == (stage == "keepalive")
    monkeypatch.setattr(server.RequestHandlerClass, "do_GET", original)
    assert request('/healthz')[0] == 200


@pytest.mark.parametrize("exception", [ConnectionAbortedError, ConnectionResetError, BrokenPipeError])
def test_request_disconnect_guard_does_not_hide_application_transport_errors(workspace_http, monkeypatch, exception):
    server, _, _ = workspace_http
    def fail(_handler):
        raise exception("upstream application fault")
    monkeypatch.setattr(server.RequestHandlerClass, "do_GET", fail)
    with pytest.raises(exception, match="upstream application fault"):
        server.RequestHandlerClass(_RequestInputSocket(stage="keepalive"), ("127.0.0.1", 0), server)


def test_unrelated_request_stream_failure_remains_visible(workspace_http):
    server, _, _ = workspace_http
    with pytest.raises(OSError, match="request stream fault"):
        server.RequestHandlerClass(_RequestInputSocket(OSError), ("127.0.0.1", 0), server)


def test_real_keepalive_tcp_reset_closes_only_its_request_thread(workspace_http, monkeypatch):
    import socket
    import struct
    import sys
    server, _, request = workspace_http
    finished = threading.Event()
    errors = []
    disconnected = []
    original_finish = server.RequestHandlerClass.finish
    connection = HTTPConnection('127.0.0.1', server.server_port, timeout=3)
    connection.connect()
    client_port = connection.sock.getsockname()[1]

    def finish(handler):
        try:
            return original_finish(handler)
        finally:
            if handler.client_address[1] == client_port:
                disconnected.append(handler.rfile.disconnected)
                finished.set()

    monkeypatch.setattr(server.RequestHandlerClass, 'finish', finish)
    monkeypatch.setattr(server, 'handle_error', lambda *_args: errors.append(True))
    try:
        connection.request('GET', '/healthz', headers={'Host': '127.0.0.1'})
        response = connection.getresponse()
        assert response.status == 200
        response.read()
        linger_format = 'hh' if sys.platform == 'win32' else 'ii'
        connection.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack(linger_format, 1, 0))
    finally:
        connection.close()
    assert finished.wait(3), 'reset must release its idle request thread promptly'
    assert disconnected == [True]
    assert errors == [], 'known client reset must not reach the unhandled-request logger'
    assert request('/healthz')[0] == 200


def test_stopping_selected_reads_and_jobs_return_without_waiting_for_drain(workspace_http):
    server, _, request = workspace_http
    with server.command_centers.configuration_lock('cc1'):
        server.workspace_power.request('cc1', {'enabled': False, 'expected_revision': 0})
        began = time.monotonic()
        for path in ('/api/command-centers/cc1/status', '/api/command-centers/cc1/performance',
                     '/api/command-centers/cc1/chart/NQ', '/api/command-centers/cc1/panels/commissioning'):
            assert request(path)[0] == 503
        assert request('/admin/command-centers/cc1/assets/NQ/config',
                       body={'expected_revision': 0, 'inputs': {'tp1_pts': 10}})[0] == 503
        assert time.monotonic() - began < 1.5
        assert request('/status/public')[0] == 200


def test_busy_selected_read_is_bounded_without_affecting_main(workspace_http):
    server, _, request = workspace_http
    with server.command_centers.configuration_lock('cc1'):
        began = time.monotonic()
        assert request('/api/command-centers/cc1/performance')[0] == 409
        assert request('/api/command-centers/cc1/panels/commissioning')[0] == 409
        assert request('/status/public')[0] == 200
        assert time.monotonic() - began < 1.5


def test_selected_observations_share_a_lease_but_configuration_writes_do_not(workspace_http):
    server, _, request = workspace_http
    read_lock = server.command_centers.read_lock('cc1')
    assert read_lock.acquire_read(blocking=False)
    try:
        # A chart, ledger and panel read from this same workspace can overlap;
        # only a configuration/lifecycle writer should make the runtime busy.
        assert request('/api/command-centers/cc1/performance')[0] == 200
        assert request('/api/command-centers/cc1/chart/NQ')[0] == 200
        assert request('/api/command-centers/cc1/panels/possibility?asset=NQ')[0] == 200
    finally:
        read_lock.release_read()
    with server.command_centers.configuration_lock('cc1'):
        assert request('/api/command-centers/cc1/performance')[0] == 409


def test_off_refuses_contended_job_registry_without_blocking_main(workspace_http):
    server, _, request = workspace_http
    with server.workspace_jobs._lock:
        began = time.monotonic()
        assert request('/admin/command-centers/cc1/runtime',
                       body={'enabled': False, 'expected_revision': 0})[0] == 409
        assert request('/api/workspace-runtime')[0] == 200
        assert request('/status/public')[0] == 200
        assert time.monotonic()-began < 1.5


# ── published read-view contract ──
# The status endpoint reads only the runner's immutable published views. Every
# mutable input those views derive from is either covered by a test below that
# proves a change republishes (or is observed live), or carries a one-line
# reason in STATUS_INPUTS_THAT_CANNOT_GO_STALE. New derived inputs must land in
# one of the two places.
STATUS_INPUTS_THAT_CANNOT_GO_STALE = {
    "spec.chart_tf": "engine-construction input: ensure_configurable() refuses configuration changes once live, "
                     "so every supported path (_build_engine, rewarm, admin config) rebuilds and republishes",
    "em (trade book)": "mutated only by the runner's own feed path, which publishes at the end of each bar",
    "_performance_guard": "refreshed only inside the feed, warm and reset paths, each followed by publish_read_views()",
    "bars/overlays/recent_fills": "chart view: the feed path appends the tape and publishes together; replacing the "
                                  "tape outside the feed path is not a supported operation",
    "inputs_base/inputs": "configuration: rewarm and admin config rebuild the engine and republish",
    "chains/htf_tfs": "_build_engine() output, rebuilt and republished by rewarm",
}


def _status_asset(request, symbol='NQ'):
    code, status, _ = request('/api/command-centers/cc1/status')
    assert code == 200, status
    return next(a for a in status['assets'] if a['symbol'] == symbol)


def _minute_tape(runner, minutes, count):
    start = 1_700_000_000 // 60 * 60
    price = runner.last_price or 100
    return [(Bar(start + k * minutes * 60, price + k, price + k + 2,
                 price + k - 1, price + k + 1, 1), minutes)
            for k in range(count)]


@pytest.mark.parametrize('attribute, value, read', [
    ('subbars', (1, 30), lambda a: a['chart_capabilities']['cached_source_resolutions_minutes'] == [1]),
    ('state', {'rate_regime_str': 'TREND', 'cpi': 1}, lambda a: a['state']['rate_regime_str'] == 'TREND'),
    ('warm', False, lambda a: a['warm'] is False),
    ('rewarming', True, lambda a: a['rewarming'] is True),
    ('paused', True, lambda a: a['paused'] is True),
    ('errors', 3, lambda a: a['errors'] == 3),
    ('last_error', 'injected', lambda a: a['last_error'] == 'injected'),
])
def test_every_published_status_input_republishes_or_is_observed_live(workspace_http, attribute, value, read):
    # A plain assignment, no helper and no explicit publish. `subbars` is a
    # property that republishes; `state`, `warm`, `rewarming`, `paused`,
    # `errors` and `last_error` are observed live when the nonblocking status
    # reads a published view. None of them may leave /status stale.
    server, _, request = workspace_http
    runner = server.command_centers.portfolios['cc1'].runners['NQ']
    if attribute == 'subbars':
        minutes, count = value
        value = _minute_tape(runner, minutes, count)
    setattr(runner, attribute, value)
    assert read(_status_asset(request)), attribute


def test_read_view_inputs_without_a_republish_test_have_a_stated_reason():
    # The escape hatch is documentation, not silence: every entry must state why
    # it cannot leave the status stale, and none of them may duplicate a tested
    # attribute above.
    tested = {'subbars', 'state', 'warm', 'rewarming', 'paused', 'errors', 'last_error'}
    assert not tested & set(STATUS_INPUTS_THAT_CANNOT_GO_STALE)
    # Each reason must name the mechanism that republishes (or refuses to leave
    # the input mutable once live), not just assert that it is fine.
    mechanisms = ('publish_read_views', 'rewarm', '_build_engine', 'feed path', 'ensure_configurable')
    for attribute, reason in STATUS_INPUTS_THAT_CANNOT_GO_STALE.items():
        assert reason and len(reason) > 40, attribute
        assert '\n' not in reason, attribute
        assert any(word in reason for word in mechanisms), attribute


def test_unchanged_capabilities_publish_for_free(workspace_http):
    server, _, _ = workspace_http
    runner = server.command_centers.portfolios['cc1'].runners['NQ']
    runner.subbars = _minute_tape(runner, 1, 30)
    # An explicit publish always rebuilds, even when nothing changed.
    assert runner.publish_read_views() is True
    captured = runner._public_views[0][1]
    # An equivalent tape (a new list with the same rebuildable minutes) is free.
    runner.subbars = _minute_tape(runner, 1, 30)
    assert runner._published_capability_signature == (True, (1,))
    assert runner._public_views[0][1] == captured
    # Changed minutes are a real capability change: the setter rebuilds.
    runner.subbars = _minute_tape(runner, 5, 6)
    published = runner._public_views[0][0]['chart_capabilities']
    assert published['cached_source_resolutions_minutes'] == [5]
    assert '1' not in published['available_from_cache']


def test_concurrent_subbars_assignment_never_publishes_a_half_view(workspace_http):
    # One thread replaces the tape while another polls /status, including a
    # reentrant assignment from inside `with runner.lock:`. The published
    # capabilities must stay atomic (never a half-published view) and the
    # reentrant setter must not deadlock. Bounded joins make it CI-deterministic.
    server, _, request = workspace_http
    runner = server.command_centers.portfolios['cc1'].runners['NQ']
    one = _minute_tape(runner, 1, 30)
    five = _minute_tape(runner, 5, 6)
    stop = threading.Event()
    failures = []

    def writer():
        try:
            for k in range(60):
                if stop.is_set():
                    break
                runner.subbars = list(one if k % 2 == 0 else five)
                if k % 10 == 0:
                    with runner.lock:   # reentrant: the setter takes the same RLock
                        runner.subbars = list(five if k % 2 == 0 else one)
        except Exception as ex:
            failures.append(('writer', repr(ex)))

    def reader():
        try:
            for _ in range(60):
                caps = _status_asset(request)['chart_capabilities']
                minutes = caps['cached_source_resolutions_minutes']
                if minutes not in ([], [1], [5]):
                    failures.append(('minutes', minutes))
                if minutes == [1] and not {'1', '2', '5', '10', '20', '30'} <= set(caps['available_from_cache']):
                    failures.append(('half-published 1m', caps))
                if minutes == [5] and '1' in caps['available_from_cache']:
                    failures.append(('half-published 5m', caps))
        except Exception as ex:
            failures.append(('reader', repr(ex)))

    threads = [threading.Thread(target=writer, daemon=True),
               threading.Thread(target=reader, daemon=True)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    stop.set()
    assert all(not thread.is_alive() for thread in threads), 'assign-while-poll deadlocked'
    assert not failures, failures
