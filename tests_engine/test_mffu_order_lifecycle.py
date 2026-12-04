from pathlib import Path


def test_ninjatrader_addon_retries_transient_errors_without_discarding_session():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")
    run = source.split("private void Run()", 1)[1].split("private static bool IsUnauthorized", 1)[0]

    assert "if(IsUnauthorized(ex))" in run
    assert "stopping=true;" in run
    assert "transient connection error; retrying with the current session." in run
    assert "bridgeToken=null; baseUrl=null;" not in run


def test_ninjatrader_addon_remains_readback_only_until_lifecycle_is_qualified():
    addon = Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader" / "IcarusMffuBridge.cs"
    source = addon.read_text(encoding="utf-8")

    assert "Account.CreateOrder(" not in source
    assert "account.Submit(" not in source
    assert "account.Cancel(" not in source
    assert "account.Change(" not in source
    assert "account.Flatten(" not in source
