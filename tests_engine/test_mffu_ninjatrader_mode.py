from pathlib import Path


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
    assert 'case "cancel":' in dispatch and "account.Cancel(new[] { FindWorkingOrder(account,command) });" in dispatch
    assert 'case "change":' in dispatch and "account.Change(new[] { changed });" in dispatch
    assert 'case "flatten":' in dispatch and "account.Flatten(new[] { instrument });" in dispatch
