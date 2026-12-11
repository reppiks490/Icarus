"""Sim101 practice route tests. All outbound actions use a fake transport."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import threading

import pytest

from icarus_engine import nt_sim101 as sim


def args(action="place", **changes):
    fields = dict(action=action, request_id="practice-1", instrument="MES 03-27",
                  side="BUY", limit_price="100.5", submit=True)
    return argparse.Namespace(**{**fields, **changes})


class SimulatedATI:
    def __init__(self):
        self.requests = []
        self.working = False

    def __call__(self, request):
        self.requests.append(request)
        action = request["action"]
        if action == "place":
            self.working = True
        elif action == "cancel":
            self.working = False
        result = {"account": "Sim101", "action": action, "ok": True}
        if action in {"status", "position"}:
            result["position"] = 0
        if action == "status":
            result.update(observed=True, filled=0, avg_fill_price=0.0,
                          broker_state="Working" if self.working else "Cancelled")
        return result


def test_order_lifecycle(tmp_path):
    client, journal = SimulatedATI(), tmp_path / "orders.sqlite"
    def run(action, **kw):
        return sim.run(args(action, **kw), transport=client, journal=journal)

    sent = run("place")
    assert sent["dispatch"] == "sent" and sent["limit_price"] == "100.50"
    order_id = sent["order_id"]
    assert client.requests == [{"action": "place", "order_id": order_id, "side": "BUY",
                                "instrument": "MES 03-27", "limit_price": "100.50"}]
    assert run("place", limit_price="100.50")["duplicate"]
    with pytest.raises(ValueError, match="different order"):
        run("place", side="SELL")
    working = run("status")
    assert working["last_observation"]["broker_state"] == "Working"
    assert working["dispatch"] == "sent"
    assert run("cancel")["cancel_dispatch"] == "sent"
    assert run("cancel")["duplicate"]
    assert run("status")["broker_state"] == "Cancelled"
    assert run("position")["position"] == 0
    assert [r["action"] for r in client.requests] == ["place","status","cancel","status","position"]
    with pytest.raises(ValueError, match="Unknown"):
        run("cancel", request_id="other")


@pytest.mark.parametrize("overrides", [
    {"instrument": "ES 03-27"}, {"instrument": "MES 03-27\n"},
    {"side": "SELL;BUY"}, {"request_id": "ENTRY*"}, {"submit": False},
    {"limit_price": "NaN"}, {"limit_price": "0"}, {"limit_price": "100.10"},
    {"limit_price": "1e5"}, {"limit_price": "10000000"}, {"limit_price":"-1"},
])
def test_invalid_order_never_dispatched(overrides, tmp_path):
    def must_not_call(_):
        pytest.fail("invalid order reached transport")
    with pytest.raises(ValueError):
        sim.run(args(**overrides), transport=must_not_call, journal=tmp_path / "journal")


def test_transport_failure_retry_and_unknown_outcome(tmp_path):
    journal = tmp_path / "journal"
    client = SimulatedATI()
    def run(transport):
        return sim.run(args(), transport=transport, journal=journal)

    def disconnected(_):
        return {"ok": False, "attempted": False, "error": "ATI unavailable"}

    assert run(disconnected)["dispatch"] == "not_sent"

    def response_lost(_):
        raise subprocess.TimeoutExpired("adapter", 40)

    assert run(response_lost)["dispatch"] == "unknown"
    duplicate = run(client)
    assert duplicate["duplicate"] and not duplicate["ok"] and client.requests == []


def test_process_crash_and_concurrent_submit_do_not_resend(tmp_path):
    journal = tmp_path / "journal"
    entered, release = threading.Event(), threading.Event()

    def lost(_):
        entered.set()
        assert release.wait(10)
        raise SystemExit()

    def race(transport):
        return sim.run(args(), transport=transport, journal=journal)
    client = SimulatedATI()
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(race, lost)
        assert entered.wait(10)
        second = executor.submit(race, client).result(10)
        assert second["dispatch"] == "attempted" and second["duplicate"] and not second["ok"]
        release.set()
        with pytest.raises(SystemExit):
            first.result(10)
    assert race(client)["duplicate"] and client.requests == []


def test_cancel_retry_after_unobserved_order(tmp_path):
    journal = tmp_path / "journal"
    client = SimulatedATI()
    sim.run(args(), transport=client, journal=journal)
    denied = sim.run(args("cancel"), transport=lambda _: {"ok":False, "attempted":False},
                     journal=journal)
    assert denied["cancel_dispatch"] == "not_sent"
    assert sim.run(args("cancel"), transport=client, journal=journal)["cancel_dispatch"] == "sent"


def test_readback_keeps_historical_observation_separate(tmp_path):
    journal, client = tmp_path / "journal", SimulatedATI()
    sim.run(args(), journal=journal, transport=client)
    sim.run(args("status"), journal=journal, transport=client)
    missing = sim.run(args("status"), journal=journal,
                      transport=lambda _: {"ok":True, "observed":False, "broker_state":None})
    assert missing["broker_state"] is None and missing["last_observation"]["broker_state"] == "Working"


def test_request_keys_do_not_share_broker_ids_across_journals(tmp_path):
    client = SimulatedATI()
    first = sim.run(args(), journal=tmp_path / "first", transport=client)
    other = sim.run(args(), journal=tmp_path / "other", transport=client)
    assert first["order_id"] != other["order_id"]


def test_existing_broker_order_is_never_adopted(tmp_path):
    journal = tmp_path / "journal"
    def collision(_):
        return {"ok": False, "attempted": False, "id_conflict": True}
    assert sim.run(args(), journal=journal, transport=collision)["dispatch"] == "id_conflict"
    client = SimulatedATI()
    assert not sim.run(args(), journal=journal, transport=client)["ok"]
    for action in ("status", "cancel"):
        with pytest.raises(ValueError, match="does not own"):
            sim.run(args(action), journal=journal, transport=client)
    assert client.requests == []


def test_stale_status_cannot_replace_a_confirmed_fill(tmp_path):
    journal = tmp_path / "journal"
    client = SimulatedATI()
    sim.run(args(), journal=journal, transport=client)
    started, release = threading.Event(), threading.Event()
    def working(_):
        return dict(ok=True, observed=True, broker_state="Working", filled=0, avg_fill_price=0, position=0)
    def slow(request):
        started.set()
        assert release.wait(10)
        return working(request)
    def filled(_):
        return dict(ok=True, observed=True, broker_state="Filled", filled=1, avg_fill_price=100.5, position=1)
    def read(transport):
        return sim.run(args("status"), journal=journal, transport=transport)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(read, slow)
        try:
            assert started.wait(10)
            assert read(filled)["broker_state"] == "Filled"
        finally:
            release.set()
        stale = first.result(10)
    assert not stale["ok"] and "broker_state" not in stale and stale["last_observation"]["filled"] == 1
    assert not read(working)["ok"]
    with pytest.raises(ValueError, match="no cancellable"):
        sim.run(args("cancel"), journal=journal, transport=client)


def test_ps_adapter_calls(tmp_path):
    # Exercise actual command construction and account scoping without loading NinjaTrader.
    pwsh = shutil.which("pwsh") or shutil.which("powershell")
    if pwsh is None:
        pytest.skip("PowerShell unavailable")
    script = Path(sim.__file__).with_name("nt_sim101_transport.ps1")
    fixture = tmp_path / "contract.ps1"
    fixture.write_text(r'''
param([string]$Transport)
. $Transport
class ClientFixture {
    [string] $phase = 'new'
    [string] $knownId
    [bool] $disconnected = $false
    [bool] $attempted = $false
    [int] SetUp([string]$hostName,[int]$port) {
        if ($hostName -cne '127.0.0.1' -or $port -ne 36973) {throw 'wrong peer'}
        return 0
    }
    [int] Connected([int]$show) {
        if ($this.disconnected) {return -1}
        return 0
    }
    [string] Orders([string]$account) {
        if ($account -cne 'Sim101') {throw 'wrong account'}
        $this.phase='bound'
        return $this.knownId
    }
    [string] OrderStatus([string]$id) {
        if ($this.phase -ne 'bound') {throw 'unbound account'}
        if ($id -ceq $this.knownId) {return 'Working'}
        return ''
    }
    [int] MarketPosition([string]$instrument,[string]$account) {
        if ($account -cne 'Sim101' -or $instrument -cne 'MES 03-27') {throw 'wrong position'}
        return 0
    }
    [int] Filled([string]$id) {return 0}
    [double] AvgFillPrice([string]$id) {return 0}
    [int] Command([string]$operation,[string]$account,[string]$instrument,[string]$side,[int]$quantity,[string]$type,[double]$price,[double]$stop,[string]$tif,[string]$oco,[string]$id,[string]$strategy,[string]$strategyId) {
        $this.attempted = $true
        if ($this.phase -ne 'bound' -or $account -cne 'Sim101' -or $instrument -cne 'MES 03-27' -or
            $id -cne 'IC000000000000000000000000000001' -or $stop -ne 0 -or $oco -or $strategy -or $strategyId) {throw 'invalid command'}
        if ($operation -ceq 'PLACE') {
            if ($side -cne 'BUY' -or $quantity -ne 1 -or $type -cne 'LIMIT' -or $tif -cne 'DAY' -or $price -ne 100.25) {throw 'invalid place'}
            $this.knownId = $id
        } elseif ($operation -ceq 'CANCEL') {
            if ($this.knownId -cne $id -or $quantity -ne 0 -or $side -or $price -ne 0 -or $type) {throw 'invalid cancel'}
        } else {throw 'unsupported operation'}
        return 0
    }
    [int] TearDown() {return 0}
    [void] Dispose() {}
}
$fixture = [ClientFixture]::new()
function New-Sim101AtiClient { return $fixture }
$request = @{action='cancel';order_id='IC000000000000000000000000000001';instrument='MES 03-27';side='BUY';limit_price='100.25'}
$denied = Invoke-Sim101Request $request
if ($denied.ok -or $denied.attempted -or $fixture.attempted) {throw 'unowned cancellation'}
$request.action='place'
$placed=Invoke-Sim101Request $request
if (!$placed.ok -or !$fixture.attempted) {throw "place $($placed.error)"}
$duplicate=Invoke-Sim101Request $request
if ($duplicate.ok -or $duplicate.attempted) {throw 'duplicate placed'}
$request.action='status'
$status=Invoke-Sim101Request $request
if (!$status.ok -or !$status.observed -or $status.broker_state -ne 'Working') {throw "status $($status.error)"}
$request.action='cancel'
$cancel=Invoke-Sim101Request $request
if (!$cancel.ok) {throw "cancel $($cancel.error)"}
$status | ConvertTo-Json -Compress
''', encoding="utf-8")
    run = subprocess.run([pwsh, "-NoProfile", "-NonInteractive", "-File", str(fixture), str(script)],
                         capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)["account"] == "Sim101"
