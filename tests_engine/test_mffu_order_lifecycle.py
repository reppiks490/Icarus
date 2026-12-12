from pathlib import Path
import os
import sqlite3
import subprocess

import pytest

from icarus_engine.runtime import Journal, Portfolio
from icarus_engine.server import serve


def test_ninjatrader_addon_retries_transient_errors_without_discarding_session():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")
    run = source.split("private void Run()", 1)[1].split("private static bool IsUnauthorized", 1)[0]

    assert "if(IsUnauthorized(ex))" in run
    assert "stopping=true;" in run
    assert "transient connection error; retrying with the current session." in run
    assert "bridgeToken=null; baseUrl=null;" not in run


def test_ninjatrader_order_executor_is_present_but_compile_time_disabled():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")

    assert "private const bool SimulationCommandDispatchEnabled = false;" in source
    assert "account.CreateOrder(" in source
    assert "account.Submit(" in source
    assert "account.Cancel(" in source
    assert "account.Change(" in source
    assert 'case "flatten":' in source
    flatten = source.split('case "flatten":', 1)[1].split("default:", 1)[0]
    assert "Instrument-wide flatten lacks an operation-specific broker observation." in flatten
    assert "account.Flatten(" not in flatten


def test_ninjatrader_addon_selects_and_reports_only_simulation_mode():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")

    assert "a.Connection.Options.Mode==Mode.Simulation" in source
    assert "if(!IsSimulationMode(a)) return false;" in source
    assert "if(!IsSimulationMode(source)) { MarkLifecycleReadbackFault(); return; }" in source
    assert "\\\"connection_mode\\\":" in source
    assert "\\\"execution_count\\\":" in source


def test_mffu_pairing_requires_exact_variant_and_downloads_the_retry_fixed_addon():
    ui = Path(__file__).resolve().parents[1] / "icarus_engine" / "connections-ui.js"
    source = ui.read_text(encoding="utf-8")

    assert "Choose the exact MFFU risk/add-on variant from the account agreement before pairing." in source
    assert "variant:selectedVariant" in source
    assert "https://raw.githubusercontent.com/reppiks490/Icarus/74bdfc093027b46fc261058416ee063c7dd0bebb/integration/mffu-ninjatrader/" in source
    assert "6ae433e696d3a594ff091bd188c6b442dec033aa" not in source



def test_mffu_panel_shows_public_instrument_preview_and_latest_preflight_blockers():
    ui = Path(__file__).resolve().parents[1] / "icarus_engine" / "connections-ui.js"
    source = ui.read_text(encoding="utf-8")

    assert "limits.publicly_tradeable_instruments.join(', ')" in source
    assert "bridge.last_strategy_intent" in source
    assert "proposal.preflight_blockers" in source
    assert "bridge.last_account_lifecycle_event" in source
    assert "Latest NinjaTrader order/execution readback · not reconciled" in source
    assert "lifecycle.execution_quantity" in source
    assert "no live MFFU release calendar or auto-flatten route is active" in source
    assert "Confirm any friend/account-copy arrangement with MFFU" in source
    assert "collaborative identical/opposite strategies across unconnected accounts" in source
    assert "Last strategy proposal · orders remain blocked" in source



def test_mffu_pairing_is_local_loopback_only():
    ui = Path(__file__).resolve().parents[1] / "icarus_engine" / "connections-ui.js"
    source = ui.read_text(encoding="utf-8")

    assert "globalThis.location?.protocol!=='http:'" in source
    assert "['localhost','127.0.0.1'].includes(host)" in source
    assert "hosted, HTTPS, or non-loopback dashboards cannot pair with the NinjaTrader AddOn." in source


def test_mffu_loopback_documentation_matches_the_engine_default_port():
    root = Path(__file__).resolve().parents[1]
    guide = (root / "docs" / "integrations" / "MFFU.md").read_text(encoding="utf-8")
    cli = (root / "icarus_engine" / "cli.py").read_text(encoding="utf-8")
    installer = (root / "integration" / "mffu-ninjatrader" / "Install-IcarusMffuBridge.ps1").read_text(encoding="utf-8")
    readme = (root / "integration" / "mffu-ninjatrader" / "README.md").read_text(encoding="utf-8")

    assert 'add_argument("--port", type=int, default=8791)' in cli
    assert "server_url=http://127.0.0.1:8791" in guide
    assert "default port is http://127.0.0.1:8791" in installer
    assert "-ServerUrl 'http://127.0.0.1:8791'" in readme
    assert "8765" not in guide + installer + readme


def test_mffu_downloads_include_hash_pinned_ninjatrader_preflight():
    root=Path(__file__).resolve().parents[1]
    ui=(root/"icarus_engine"/"connections-ui.js").read_text(encoding="utf-8")
    source_base=next(line.strip() for line in ui.splitlines() if "const sourceBase=" in line)
    pin=source_base.split("/Icarus/",1)[1].split("/integration/",1)[0]
    assert len(pin)==40 and all(char in "0123456789abcdef" for char in pin)
    assert pin=="74bdfc093027b46fc261058416ee063c7dd0bebb"
    assert "['Download NinjaTrader SDK preflight','Test-IcarusMffuPrerequisites.ps1']" in ui
    package_blobs = {
        "integration/mffu-ninjatrader/IcarusMffuBridge.cs": "d46902c07423153c3b7aae77ac5eceab49409b20",
        "integration/mffu-ninjatrader/MffuLifecycleSpool.cs": "519a92b271b4d14a7f603091195d0a9cc4556bd8",
        "integration/mffu-ninjatrader/IcarusMffuBridge.csproj": "09d5900075566ae1da511e92356bf7d554d7161c",
        "integration/mffu-ninjatrader/Install-IcarusMffuBridge.ps1": "3a0906a9f9a2bf14f2a524e2b9b745f3d827c83e",
        "integration/mffu-ninjatrader/Test-IcarusMffuPrerequisites.ps1": "197309ac022feaae1195323ff6ee0e74cd67e248",
        "integration/mffu-ninjatrader/README.md": "d65ec020a27b14ec96a9d0ce52a77e08a99a4d74",
    }
    for path, expected_blob in package_blobs.items():
        assert f",'{Path(path).name}']" in ui
        current_blob=subprocess.check_output(["git","rev-parse",f"{pin}:{path}"],cwd=root,text=True).strip()
        assert current_blob==expected_blob



def test_mffu_lifecycle_event_route_is_loopback_and_session_gated():
    server = Path(__file__).resolve().parents[1] / "icarus_engine" / "server.py"
    source = server.read_text(encoding="utf-8")

    assert '"/api/mffu-bridge/event"' in source
    assert "mffu_bridge.ingest_event(token, bridge_body)" in source
    assert 'if p.query or not ipaddress.ip_address(self.client_address[0]).is_loopback' in source


def test_server_close_closes_durable_mffu_journal(tmp_path):
    portfolio = Portfolio(Journal(":memory:"), str(tmp_path))
    audit = tmp_path / "audit"
    assert not audit.exists()
    server = serve(portfolio, 0, token="test-token", start=False)
    try:
        bridge = server.mffu_bridge
        assert bridge is not None
        assert bridge._journal is not None
        database = audit / "mffu_bridge.sqlite3"
        assert Path(bridge._journal.path) == database
        assert (audit / "performance_proof.sqlite3").is_file()
        if os.name == "nt":
            from icarus_engine.account_connections import ConnectionManager
            ConnectionManager._windows_key_acl(audit)
            ConnectionManager._windows_key_acl(database)
        else:
            assert audit.stat().st_mode & 0o077 == 0
            assert database.stat().st_mode & 0o077 == 0
        bridge._journal._db.execute("SELECT 1")
    finally:
        server.server_close()
        portfolio.journal.con.close()

    with pytest.raises(sqlite3.ProgrammingError):
        bridge._journal._db.execute("SELECT 1")


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory mode contract")
def test_server_refuses_existing_broad_audit_directory_without_modifying_journal(tmp_path):
    audit = tmp_path / "audit"
    audit.mkdir()
    audit.chmod(0o755)
    database = audit / "mffu_bridge.sqlite3"
    database.touch(mode=0o600)
    database.chmod(0o600)
    portfolio = Portfolio(Journal(":memory:"), str(tmp_path))
    server = serve(portfolio, 0, token="test-token", start=False)
    try:
        assert server.mffu_bridge is None
        assert audit.stat().st_mode & 0o777 == 0o755
        # An empty SQLite file would be initialized if the parent check were bypassed.
        assert database.read_bytes() == b""
        assert not list(audit.glob("mffu_bridge.sqlite3-*"))
    finally:
        server.server_close()
        portfolio.journal.con.close()


def test_sqlite_initialization_failure_warns_and_disables_mffu(monkeypatch, tmp_path):
    import icarus_engine.mffu_ninjatrader_bridge as bridge_module

    def fail_journal(*_args, **_kwargs):
        raise sqlite3.OperationalError("database unavailable")

    monkeypatch.setattr(bridge_module, "MffuCommandJournal", fail_journal)
    portfolio = Portfolio(Journal(":memory:"), str(tmp_path))
    server = serve(portfolio, 0, token="test-token", start=False)

    assert server.mffu_bridge is None
    assert any(
        row["level"] == "WARN" and "MFFU bridge disabled: SQLite receipt journal unavailable" in row["msg"]
        for row in portfolio.journal.log_tail
    )
    server.server_close()
    portfolio.journal.con.close()


def test_ninjatrader_addon_streams_account_lifecycle_events_without_order_actions():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")
    spool = addon.with_name("MffuLifecycleSpool.cs").read_text(encoding="utf-8")

    assert "subscribedAccount.OrderUpdate += OnOrderUpdate;" in source
    assert "subscribedAccount.ExecutionUpdate += OnExecutionUpdate;" in source
    assert "subscribedAccount.OrderUpdate -= OnOrderUpdate;" in source
    assert "subscribedAccount.ExecutionUpdate -= OnExecutionUpdate;" in source
    assert 'baseUrl+"/api/mffu-bridge/event"' in source
    run_pair = source.split('if(bridgeToken==null)', 1)[1].split('Account account=null;', 1)[0]
    assert run_pair.index('MffuLifecycleSpool.AcquireOwnerLease') < run_pair.index('baseUrl+"/api/mffu-bridge/pair"')
    assert 'MffuLifecycleSpool.CreateAfterPairing' in run_pair
    assert 'paired.ReadbackBindingId,lifecycleOwnerLease,ConsumePairCode' in run_pair
    assert 'if(bridgeToken!=null&&lifecycleSpool==null)' in source
    assert "finally" in source.split('private void Run()', 1)[1].split('private bool StopLifecycleCapture()', 1)[0]
    run_finally = source.split('private void Run()', 1)[1].split('private bool StopLifecycleCapture()', 1)[0]
    assert run_finally.index('StopLifecycleCapture()') < run_finally.index('ReleaseLifecycleResources()')
    stop_capture = source.split('private bool StopLifecycleCapture()', 1)[1].split('private void ReleaseLifecycleResources()', 1)[0]
    assert stop_capture.index('stopping = true;') < stop_capture.index('SetSubscribedAccount(null)')
    assert 'lifecycleReadbackFault = true;' in stop_capture
    unauthorized = source.split('if(IsUnauthorized(ex))', 1)[1].split('else if(IsPermanentClientError(ex))', 1)[0]
    assert 'lifecycleReadbackFault=true;' in unauthorized
    termination = source.split('else if (State == State.Terminated)', 1)[1].split('private string ConfigPath', 1)[0]
    assert "worker.Join(1500)" in termination
    assert "if (workerExited) ReleaseLifecycleResources();" in termination
    assert "lifecycleOwnerLease.Dispose()" not in termination
    assert "lifecycleSpool.Enqueue(json)" in source
    assert "lifecycleSpool.Peek()" in source
    assert "lifecycleSpool.Acknowledge(pending.EventId,reply)" in source
    assert "lifecycleEvents" not in source
    assert "DefaultMaxEvents = 512" in spool
    assert "DefaultMaxBytes = 8L * 1024L * 1024L" in spool
    assert "stream.Flush(true)" in spool
    assert "File.Replace(temporary, path, null)" in spool
    assert "event_id" in spool and "execution_authorized" in spool
    assert "if(snapshotConnected) FlushLifecycleEvents();" in source
    order_callback = source.split("private void OnOrderUpdate", 1)[1].split("private void OnExecutionUpdate", 1)[0]
    execution_callback = source.split("private void OnExecutionUpdate", 1)[1].split("private void FlushLifecycleEvents", 1)[0]
    assert "Call(" not in order_callback
    assert "Call(" not in execution_callback
    assert "execution_quantity" in execution_callback
    assert 'GetProperty("Operation")' in execution_callback
    assert "GetValue(e,null)" in execution_callback
    assert "e.Operation.ToString()" not in execution_callback



def test_ninjatrader_addon_validates_the_loopback_url_as_an_origin():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")
    load = source.split("private void LoadConfig()", 1)[1].split("private static string ValidateLoopbackBaseUrl", 1)[0]
    validate = source.split("private static string ValidateLoopbackBaseUrl", 1)[1].split("private void Run()", 1)[0]

    assert "ValidateLoopbackBaseUrl(configuredUrl)" in load
    assert "uri.IsLoopback" in validate
    assert 'uri.Host,"127.0.0.1"' in validate
    assert 'uri.Host,"localhost"' in validate
    assert "uri.UserInfo" in validate
    assert 'uri.AbsolutePath!="/"' in validate
    assert "uri.Query" in validate
    assert "uri.Fragment" in validate
    assert "uri.GetLeftPart(UriPartial.Authority)" in validate
    assert "baseUrl.StartsWith(" not in load


def test_ninjatrader_command_id_is_fully_encoded_in_bounded_order_name():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")
    tag_builder = source.split("private static string BuildCommandNameTag", 1)[1].split(
        "private static string CommandIdFromName", 1
    )[0]
    name_reader = source.split("private static string CommandIdFromName", 1)[1].split(
        "private static void DispatchSimulationCommand", 1
    )[0]

    assert "private const bool SimulationCommandDispatchEnabled = false;" in source
    assert 'CommandNameTagPrefix = "ICARUS-CMD-"' in source
    assert "MaxNinjaTraderOrderNameLength = 50" in source
    assert "nameTag=CommandNameTagPrefix+commandId" in tag_builder
    assert "nameTag.Length>MaxNinjaTraderOrderNameLength" in tag_builder
    assert "Regex.IsMatch(commandId,@\"\\A[A-Za-z0-9._-]+\\z\"" in tag_builder
    assert "MFFU command ID exceeds the NinjaTrader order-name correlation limit." in tag_builder
    assert "nameTag.Substring(CommandNameTagPrefix.Length)" in name_reader
    assert "return commandId;" in name_reader
    assert "DispatchSimulationCommand(account,command,out targetOrderIds,out dispatchStartedAtUtc,out targets);" in source
    assert "String.Empty,nameTag," in source


def test_operation_observation_uses_fresh_native_objects_and_distinct_dispatch_id(tmp_path):
    """Run the actual observation code against synthetic collections without loading NinjaTrader."""
    import json
    import os

    compiler = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if os.name != "nt" or not compiler.is_file():
        pytest.skip("requires Windows .NET Framework compiler")
    source = (Path(__file__).resolve().parents[1] / "integration/mffu-ninjatrader/IcarusMffuBridge.cs").read_text()
    model = source[source.index("    [DataContract]\n    internal sealed class MffuSimulationCommand"):
                   source.index("    public class IcarusMffuBridge")]
    pending = source[source.index("        private sealed class PendingOperation"):
                     source.index("        protected override void OnStateChange")]
    methods = source[source.index("        private void ObservePendingOperation"):
                     source.index("        private static string BuildCommandNameTag")]
    quote = source[source.index("        private static string Quote("):source.rindex("\n    }")]
    harness = r'''
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Text;
MODEL
enum OrderState { Working, Cancelled, Filled, Rejected, CancelPending }
enum ConnectionStatus { Connected, Disconnected }
class Instrument { public string FullName="MNQ 03-27"; }
class Order {
    public Instrument Instrument=new Instrument(); public string OrderId="id-1";
    public OrderState OrderState=OrderState.CancelPending; public int Quantity=1;
    public double LimitPrice=10, StopPrice=0;
}
class Position { public Instrument Instrument=new Instrument(); public int Quantity=1; }
class Connection { public ConnectionStatus Status=ConnectionStatus.Connected; }
class Account {
    public string Name="Sim101"; public Connection Connection=new Connection();
    public List<Order> Orders=new List<Order>(); public List<Position> Positions=new List<Position>();
}
class Harness {
PENDING
METHODS
QUOTE
    private string accountName="Sim101";
    private Account subscribedAccount=new Account();
    private bool IsSimulationMode(Account a) { return a==subscribedAccount; }
    private bool HasLifecycleReadbackFault() { return false; }
    private void EnqueueLifecycleEvent(Account a,string json) { Console.WriteLine(json); }
    private void Probe() {
        var a=subscribedAccount;
        var target=new Order();
        var cmd=new MffuSimulationCommand { CommandId="cmd-1", Instrument="MNQ 03-27", Operation="cancel",
                                           Quantity=1, LimitPrice=11, StopPrice=0 };
        var bound=new PendingOperation { Account=a, Command=cmd, DispatchEventId="dispatch-1",
            Targets=new Dictionary<string,Order>{{"id-1",target}}, ReturnedUtc=DateTime.UtcNow.AddSeconds(-1) };
        pendingOperation=bound;
        ObservePendingOperation(a); // missing target
        a.Orders.Add(new Order { OrderState=OrderState.Cancelled });
        ObservePendingOperation(a); // reused ID on a different native object
        a.Orders[0]=target;
        ObservePendingOperation(a); // still pending
        target.OrderState=OrderState.Filled;
        ObservePendingOperation(a); // filled instead of cancelled
        target.OrderState=OrderState.Cancelled;
        ObservePendingOperation(a);
        if(pendingOperation!=null) throw new Exception("missing cancellation observation");
        pendingOperation=bound;
        cmd.Operation="change";
        target.OrderState=OrderState.Working;
        ObservePendingOperation(a); // old price
        target.LimitPrice=11;
        target.Quantity=2;
        ObservePendingOperation(a); // wrong quantity
        target.Quantity=1;
        ObservePendingOperation(a);
        if(pendingOperation!=null) throw new Exception("missing change observation");
        pendingOperation=bound;
        cmd.Operation="flatten";
        ObservePendingOperation(a);
        if(pendingOperation==null) throw new Exception("unsupported flatten emitted an observation");
    }
    public static void Main() { new Harness().Probe(); }
}
'''
    harness = harness.replace("MODEL", model).replace("PENDING", pending).replace("METHODS", methods).replace("QUOTE", quote)
    src, exe = tmp_path / "Observed.cs", tmp_path / "Observed.exe"
    src.write_text(harness, encoding="utf-8")
    compiled = subprocess.run([str(compiler), "/nologo", "/target:exe", f"/out:{exe}",
                               "/reference:System.Runtime.Serialization.dll", str(src)],
                              text=True, capture_output=True, timeout=30)
    assert compiled.returncode == 0, compiled.stdout + compiled.stderr
    observations = [json.loads(line) for line in subprocess.check_output([str(exe)], text=True, timeout=15).splitlines()]
    assert [item["operation"] for item in observations] == ["cancel", "change"]
    assert len({item["event_id"] for item in observations}) == 2
    for item in observations:
        assert item["schema_version"] == "icarus.mffu-operation-observation/1"
        assert item["kind"] == "OPERATION_STATE_OBSERVED" and item["connection_mode"] == "Simulation"
        assert item["account_name"] == "Sim101" and item["instrument"] == "MNQ 03-27"
        assert item["dispatch_event_id"] == "dispatch-1" and item["target_order_ids"] == ["id-1"]
        assert item["command_id"] == "cmd-1"
    assert observations[0]["target_order_state"] == "Cancelled"
    assert observations[1]["target_order_state"] == "Working" and observations[1]["limit_price"] == 11
    flatten = source.split('case "flatten":', 1)[1].split("default:", 1)[0]
    assert "Instrument-wide flatten lacks an operation-specific broker observation." in flatten
    assert "account.Flatten(" not in flatten


def test_ninjatrader_lifecycle_callbacks_echo_command_id_and_order_name_tag():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")
    order_callback = source.split("private void OnOrderUpdate", 1)[1].split("private void OnExecutionUpdate", 1)[0]
    execution_callback = source.split("private void OnExecutionUpdate", 1)[1].split("private void FlushLifecycleEvents", 1)[0]

    assert "CommandIdFromName(o.Name)" in order_callback
    assert "CommandIdFromName(o==null?null:o.Name)" in execution_callback
    assert 'icarus.mffu-ninjatrader-event/2' in order_callback
    assert 'icarus.mffu-ninjatrader-event/2' in execution_callback
    assert 'name_tag\\":\"+OptionalQuote(o.Name)' in order_callback
    assert 'name_tag\\":\"+OptionalQuote(o==null?null:o.Name)' in execution_callback
