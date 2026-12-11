import json
import os
from pathlib import Path
import subprocess
from unittest import SkipTest


def test_addon_derives_simulation_mode_from_ninjatrader_connection():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")
    snapshot = source.split("private bool SendSnapshot(Account a)", 1)[1].split("private static string OptionalQuote", 1)[0]

    assert "if(!IsSimulationMode(a)) return false;" in snapshot
    assert "int executionCount; lock(a.Executions) executionCount=a.Executions.Count;" in snapshot
    assert 'a.Connection.Options.Mode.ToString()' in snapshot
    assert '\\"execution_count\\\":"+executionCount.ToString(CultureInfo.InvariantCulture)' in snapshot


def test_addon_command_executor_is_simulation_only_and_fail_closed_for_blocked_responses():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")
    executor = source.split("private void ProcessCommands(", 1)[1].split("private static void DispatchSimulationCommand", 1)[0]
    dispatch = source.split("private static void DispatchSimulationCommand", 1)[1].split("private static Order FindWorkingOrder", 1)[0]

    assert "private const bool SimulationCommandDispatchEnabled = false;" in source
    assert "!envelope.ExecutionAuthorized||!SimulationCommandDispatchEnabled" in executor
    assert "if(envelope.Commands.Count!=0) throw" in executor
    assert "!IsSimulationMode(account)" in executor
    assert 'case "submit":' in dispatch and "account.Submit(new[] { order });" in dispatch
    assert 'case "cancel":' in dispatch and "account.Cancel(new[] { cancelled });" in dispatch
    assert 'case "change":' in dispatch and "account.Change(new[] { changed });" in dispatch
    flatten = dispatch.split('case "flatten":', 1)[1].split('default:', 1)[0]
    assert 'case "flatten":' in dispatch
    assert 'throw new InvalidDataException("Instrument-wide flatten lacks an operation-specific broker observation.");' in flatten
    assert "account.Flatten(" not in flatten


def test_addon_dispatch_receipt_claims_before_call_and_drains_before_fault_stop():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")
    executor = source.split("private void ProcessCommands(", 1)[1].split("private static void ValidateReceiptLabel", 1)[0]
    dispatch = source.split("private static void DispatchSimulationCommand", 1)[1].split("private static Order FindWorkingOrder", 1)[0]
    run = source.split("private void Run()", 1)[1].split("private static bool IsUnauthorized", 1)[0]

    assert executor.index("processedCommandIds.Add(command.CommandId)") < executor.index("DispatchSimulationCommand(account,command,")
    assert "account.Connection.Status!=ConnectionStatus.Connected" in executor
    assert "!Object.ReferenceEquals(account,subscribedAccount)" in executor
    assert "!String.Equals(account.Name,accountName,StringComparison.Ordinal)" in executor
    assert 'dispatchStartedAtUtc.HasValue?"OUTCOME_UNKNOWN":"REJECTED_BEFORE_CALL"' in executor
    assert '"CALL_RETURNED",dispatchStartedAtUtc,DateTime.UtcNow' in executor
    assert executor.count("EnqueueLifecycleEvent(account,BuildCommandDispatchResult(") == 2
    assert "catch\n                {\n                    commandDispatchFault=true;" in executor
    assert run.index("FlushLifecycleEvents();") < run.index("if(commandDispatchFault)")
    assert 'else ProcessCommands(account,Call("GET"' in run
    assert 'baseUrl+"/api/mffu-bridge/event"' in source
    for api in ("Submit", "Cancel", "Change"):
        assert f"dispatchStartedAtUtc=DateTime.UtcNow;\n                    account.{api}(" in dispatch
    flatten = dispatch.split('case "flatten":', 1)[1].split('default:', 1)[0]
    assert "dispatchStartedAtUtc=DateTime.UtcNow" not in flatten
    assert "account.Flatten(" not in flatten
    assert dispatch.index("targetOrderIds.Add(cancelled.OrderId)") < dispatch.index("account.Cancel(")
    assert dispatch.index("targetOrderIds.Add(changed.OrderId)") < dispatch.index("changed.QuantityChanged=")
    assert 'case "flatten":' in dispatch
    assert dispatch.index('case "flatten":') < dispatch.index('throw new InvalidDataException("Instrument-wide flatten lacks an operation-specific broker observation.");')
    observation = source.split("private void ObservePendingOperation(", 1)[1].split("private static string BuildOperationObservation", 1)[0]
    assert "new SortedSet<string>(StringComparer.Ordinal)" in observation
    assert "seen.Count!=pending.Targets.Count" in observation
    assert "order.Instrument.FullName!=command.Instrument" in observation
    assert "changed.Name=" not in dispatch and "cancelled.Name=" not in dispatch


def test_addon_actual_receipt_helper_serializes_bounded_protocol_without_ninjatrader_runtime(tmp_path):
    # Compile only the actual pure helper/model source: no SDK stubs, Account, AddOn,
    # NinjaTrader assembly loading, installation, or dispatch method invocation.
    compiler = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    if os.name != "nt" or not compiler.is_file():
        raise SkipTest("Windows .NET Framework C# compiler is unavailable")
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")
    model = source.split("    [DataContract]\n    internal sealed class MffuSimulationCommand", 1)[1].split("    public class IcarusMffuBridge", 1)[0]
    helpers = source.split("        private static void ValidateReceiptLabel", 1)[1].split("        private static string BuildCommandNameTag", 1)[0]
    quote = source.split("        private static string Quote(", 1)[1].rsplit("\n    }", 1)[0]
    harness = r'''
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Text;
MODEL
internal static class ReceiptHarness
{
HELPERS
QUOTE
    private static int rejected;
    private static void Reject(Action action)
    {
        try { action(); }
        catch(InvalidDataException) { rejected++; return; }
        throw new Exception("Invalid receipt accepted.");
    }
    public static void Main()
    {
        var command=new MffuSimulationCommand { CommandId="operation-2", Operation="cancel", Instrument="MNQ 03-27" };
        var targets=new List<string> { "a\"1", "b\\2" };
        var started=new DateTime(2026,12,11,15,0,0,DateTimeKind.Utc);
        var observed=started.AddSeconds(1);
        Console.WriteLine(BuildCommandDispatchResult("SIM\"\\101",command,targets,"CALL_RETURNED",started,observed));
        Console.WriteLine(BuildCommandDispatchResult("SIM101",command,targets,"OUTCOME_UNKNOWN",started,observed));
        command.Operation="submit";
        Console.WriteLine(BuildCommandDispatchResult("SIM101",command,new List<string>(),"REJECTED_BEFORE_CALL",null,observed));
        Reject(()=>BuildCommandDispatchResult("SIM101",command,new List<string> { "b", "a" },"CALL_RETURNED",started,observed));
        Reject(()=>BuildCommandDispatchResult("SIM101",command,new List<string> { "a", "a" },"CALL_RETURNED",started,observed));
        Reject(()=>BuildCommandDispatchResult("SIM101",command,Enumerable.Range(0,129).Select(i=>i.ToString("D3")).ToList(),"CALL_RETURNED",started,observed));
        Reject(()=>BuildCommandDispatchResult("SIM101",command,new List<string> { new string('a',129) },"CALL_RETURNED",started,observed));
        Reject(()=>BuildCommandDispatchResult("SIM101",command,new List<string> { " padded" },"CALL_RETURNED",started,observed));
        Reject(()=>BuildCommandDispatchResult("SIM101",command,new List<string> { "a\nb" },"CALL_RETURNED",started,observed));
        Reject(()=>BuildCommandDispatchResult("SIM101",command,targets,"FILLED",started,observed));
        Reject(()=>BuildCommandDispatchResult("SIM101",command,targets,"CALL_RETURNED",null,observed));
        Reject(()=>BuildCommandDispatchResult("SIM101",command,targets,"REJECTED_BEFORE_CALL",started,observed));
        Reject(()=>BuildCommandDispatchResult("SIM101",command,targets,"OUTCOME_UNKNOWN",observed.AddSeconds(1),observed));
        Reject(()=>BuildCommandDispatchResult("SIM101",command,targets,"CALL_RETURNED",started,DateTime.SpecifyKind(observed,DateTimeKind.Unspecified)));
        Console.WriteLine("rejected="+rejected);
    }
}
'''
    harness = harness.replace("MODEL", "[DataContract]\ninternal sealed class MffuSimulationCommand" + model)
    harness = harness.replace("HELPERS", "private static void ValidateReceiptLabel" + helpers)
    harness = harness.replace("QUOTE", "private static string Quote(" + quote)
    cs_path = tmp_path / "ReceiptHarness.cs"
    exe_path = tmp_path / "ReceiptHarness.exe"
    cs_path.write_text(harness, encoding="utf-8")
    compiled = subprocess.run(
        [str(compiler), "/nologo", "/target:exe", f"/out:{exe_path}", "/reference:System.Runtime.Serialization.dll", str(cs_path)],
        capture_output=True, text=True, timeout=30,
    )
    assert compiled.returncode == 0, compiled.stdout + compiled.stderr
    executed = subprocess.run([str(exe_path)], capture_output=True, text=True, timeout=15)
    assert executed.returncode == 0, executed.stdout + executed.stderr
    lines = executed.stdout.splitlines()
    receipts = [json.loads(line) for line in lines[:3]]
    assert lines[3:] == ["rejected=11"]
    assert len({receipt["event_id"] for receipt in receipts}) == 3
    for receipt in receipts:
        assert set(receipt) == {
            "schema_version", "event_id", "kind", "account_name", "connection_mode", "command_id", "operation",
            "instrument", "target_order_ids", "dispatch_status", "dispatch_started_at_utc", "observed_at_utc",
        }
        assert receipt["schema_version"] == "icarus.mffu-command-result/1"
        assert receipt["kind"] == "COMMAND_DISPATCH_RESULT"
        assert len(receipt["event_id"]) == 32 and int(receipt["event_id"], 16) >= 0
        assert receipt["command_id"] == "operation-2"
        assert receipt["connection_mode"] == "Simulation"
        assert receipt["instrument"] == "MNQ 03-27"
        assert receipt["observed_at_utc"] == "2026-12-11T15:00:01.0000000Z"
    assert receipts[0]["account_name"] == 'SIM"\\101'
    assert receipts[0]["target_order_ids"] == ['a"1', "b\\2"]
    assert [receipt["dispatch_status"] for receipt in receipts] == ["CALL_RETURNED", "OUTCOME_UNKNOWN", "REJECTED_BEFORE_CALL"]
    assert receipts[0]["dispatch_started_at_utc"] == receipts[1]["dispatch_started_at_utc"] == "2026-12-11T15:00:00.0000000Z"
    assert receipts[2]["dispatch_started_at_utc"] is None and receipts[2]["target_order_ids"] == []
