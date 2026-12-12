"""Windows preflight negative fixtures; never genuine SDK qualification."""
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

PS=shutil.which("pwsh") or shutil.which("powershell")
WINDOWS_ROOT=Path(os.environ.get("WINDIR",r"C:\Windows"))
CSC=next((path for path in (WINDOWS_ROOT/"Microsoft.NET"/"Framework64"/"v4.0.30319"/"csc.exe",
                            WINDOWS_ROOT/"Microsoft.NET"/"Framework"/"v4.0.30319"/"csc.exe") if path.is_file()),None)
pytestmark=pytest.mark.skipif(os.name!="nt" or not PS,reason="Windows PowerShell required")


def _open_without_delete_sharing(path):
    kernel32=ctypes.WinDLL("kernel32",use_last_error=True)
    create_file=kernel32.CreateFileW
    create_file.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,wintypes.LPVOID,
                          wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    create_file.restype=wintypes.HANDLE
    handle=create_file(str(path),0x80000000,0x00000001|0x00000002,None,3,0x00000080,None)
    if ctypes.cast(handle,ctypes.c_void_p).value==ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_last_error(),"could not hold pairing config without delete sharing")
    return kernel32,handle


def _close_file_handle(kernel32, handle):
    close_handle=kernel32.CloseHandle
    close_handle.argtypes=[wintypes.HANDLE]
    close_handle.restype=wintypes.BOOL
    if not close_handle(handle):
        raise OSError(ctypes.get_last_error(),"could not close pairing config handle")


def _write_healthy_sdk_fixture(tmp_path, install_root):
    if CSC is None:
        pytest.skip(".NET Framework C# compiler is required to build synthetic managed-assembly fixtures")
    source=tmp_path/"Fixture.cs"
    source.write_text("public sealed class Fixture { }\n",encoding="utf-8")
    binpath=install_root/"bin"
    binpath.mkdir(parents=True)
    for name in ("NinjaTrader.Core","NinjaTrader.Gui"):
        output=binpath/(name+".dll")
        result=subprocess.run([str(CSC),"/nologo","/target:library",f"/out:{output}",str(source)],
                              capture_output=True,text=True,timeout=120)
        assert result.returncode==0,result.stdout+result.stderr
        assert output.is_file()


def _make_directory_junction(tmp_path, link, target):
    script=tmp_path/"create-junction.ps1"
    script.write_text(
        "param([string]$Link,[string]$Target)\n$ErrorActionPreference='Stop'\n"
        "New-Item -ItemType Junction -Path $Link -Target $Target | Out-Null\n",
        encoding="utf-8")
    result=subprocess.run([PS,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(script),
                          "-Link",str(link),"-Target",str(target)],capture_output=True,text=True,timeout=30)
    if result.returncode:
        pytest.skip(f"directory junction creation unavailable: {result.stderr}")

def test_placeholder_sdk_cannot_qualify_and_source_hash_mismatch_reported(tmp_path):
    root=tmp_path/"fake-install"
    binpath=root/"bin";binpath.mkdir(parents=True)
    for name in ("NinjaTrader.Core.dll","NinjaTrader.Gui.dll"):
        (binpath/name).write_bytes(b"not a managed assembly")
    docs=tmp_path/"docs"
    addon=docs/"NinjaTrader 8"/"bin"/"Custom"/"AddOns"
    addon.mkdir(parents=True)
    source=addon/"IcarusMffuBridge.cs";source.write_bytes(b"fixture source")
    script=Path(__file__).resolve().parents[1]/"integration"/"mffu-ninjatrader"/"Test-IcarusMffuPrerequisites.ps1"
    p=subprocess.run([PS,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(script),
                      "-InstallRoot",str(root),"-DocumentsRoot",str(docs),"-ExpectedSourceSha256","0"*64],
                     capture_output=True,text=True,timeout=30)
    assert p.returncode==2,p.stderr
    r=json.loads(p.stdout)
    assert r["candidate_sdk_files_present"] is True
    assert r["managed_assembly_metadata_present"] is False
    assert r["addon_source_sha256"].lower()==hashlib.sha256(b"fixture source").hexdigest()
    assert r["addon_source_matches_expected"] is False
    assert r["legacy_addon_source_present"] is False
    assert r["addon_source_layout_conflict"] is False
    assert r["windows"] is True
    assert r["actual_sdk_compile_verified"] is False
    assert r["account_owner_simulation_verified"] is False
    assert r["execution_authorized"] is False
    assert str(tmp_path) not in p.stdout


def test_reparse_point_policy_allows_only_cloud_files_tag_family():
    root=Path(__file__).resolve().parents[1]/"integration"/"mffu-ninjatrader"
    for name in ("Install-IcarusMffuBridge.ps1","Test-IcarusMffuPrerequisites.ps1"):
        source=(root/name).read_text(encoding="utf-8")
        assert "FindFirstFileW" in source
        assert "GetTagHex($current)" in source
        assert "^9000[0-9A-F]01A$" in source


def test_preflight_rejects_duplicate_legacy_addon_source(tmp_path):
    install=tmp_path/"healthy-install"
    _write_healthy_sdk_fixture(tmp_path,install)
    docs=tmp_path/"docs"
    custom=docs/"NinjaTrader 8"/"bin"/"Custom"
    addon=custom/"AddOns"
    addon.mkdir(parents=True)
    (addon/"IcarusMffuBridge.cs").write_bytes(b"fixture source")
    script=Path(__file__).resolve().parents[1]/"integration"/"mffu-ninjatrader"/"Test-IcarusMffuPrerequisites.ps1"
    expected=hashlib.sha256(b"fixture source").hexdigest()
    command=[PS,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(script),
             "-InstallRoot",str(install),"-DocumentsRoot",str(docs),"-ExpectedSourceSha256",expected]
    helper=addon/"MffuLifecycleSpool.cs"
    helper.write_bytes(b"fixture helper")
    helper_hash=hashlib.sha256(helper.read_bytes()).hexdigest()
    primary_only=subprocess.run(command,capture_output=True,text=True,timeout=30)
    assert primary_only.returncode==2,primary_only.stderr
    assert json.loads(primary_only.stdout)["source_set_matches_expected"] is False
    command.extend(["-ExpectedSpoolSha256",helper_hash])
    p=subprocess.run(command,
                     capture_output=True,text=True,timeout=30)
    assert p.returncode==0,p.stderr
    healthy=json.loads(p.stdout)
    assert healthy["candidate_sdk_files_present"] is True
    assert healthy["managed_assembly_metadata_present"] is True
    assert healthy["addon_source_matches_expected"] is True
    assert healthy["spool_source_matches_expected"] is True
    assert healthy["source_set_matches_expected"] is True
    assert healthy["actual_sdk_compile_verified"] is False
    assert healthy["account_owner_simulation_verified"] is False
    assert healthy["execution_authorized"] is False

    helper.unlink()
    for state in ("missing", "stale", "legacy"):
        if state=="stale":
            helper.write_bytes(b"stale helper")
        if state=="legacy":
            helper.write_bytes(b"fixture helper")
            (custom/helper.name).write_bytes(b"duplicate")
        failed=subprocess.run(command,capture_output=True,text=True,timeout=30)
        assert failed.returncode==2,failed.stderr
        report=json.loads(failed.stdout)
        assert report["addon_source_matches_expected"] is True
        assert report["spool_source_present"] is (state!="missing")
        assert report["spool_source_matches_expected"] is (state=="legacy")
        assert report["legacy_spool_source_present"] is (state=="legacy")
        assert report["source_set_matches_expected"] is False
        assert report["execution_authorized"] is False
    (custom/helper.name).unlink()

    (custom/"IcarusMffuBridge.cs").write_bytes(b"older root source")
    p=subprocess.run(command,
                     capture_output=True,text=True,timeout=30)
    assert p.returncode==2,p.stderr
    r=json.loads(p.stdout)
    assert r["addon_source_matches_expected"] is True
    assert r["legacy_addon_source_present"] is True
    assert r["addon_source_layout_conflict"] is True
    assert r["execution_authorized"] is False
    assert str(tmp_path) not in p.stdout


def test_preflight_rejects_reparse_point_addon_path(tmp_path):
    docs=tmp_path/"docs"
    custom=docs/"NinjaTrader 8"/"bin"/"Custom"
    addon=custom/"AddOns"
    custom.mkdir(parents=True)
    target=tmp_path/"redirected-addons"
    target.mkdir()
    (target/"IcarusMffuBridge.cs").write_bytes(b"fixture source")
    _make_directory_junction(tmp_path,addon,target)
    script=Path(__file__).resolve().parents[1]/"integration"/"mffu-ninjatrader"/"Test-IcarusMffuPrerequisites.ps1"
    expected=hashlib.sha256(b"fixture source").hexdigest()
    p=subprocess.run([PS,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(script),
                      "-InstallRoot",str(tmp_path/"no-sdk"),"-DocumentsRoot",str(docs),"-ExpectedSourceSha256",expected],
                     capture_output=True,text=True,timeout=30)
    assert p.returncode==2,p.stderr
    result=json.loads(p.stdout)
    assert result["addon_source_path_redirected"] is True
    assert result["spool_source_path_redirected"] is True
    assert result["spool_source_sha256"] is None
    assert result["source_set_matches_expected"] is False
    assert result["addon_source_matches_expected"] is False
    assert str(tmp_path) not in p.stdout


def test_installer_archives_legacy_source_and_preflight_matches_installed_addon(tmp_path):
    root=Path(__file__).resolve().parents[1]
    integration=root/"integration"/"mffu-ninjatrader"
    installer=integration/"Install-IcarusMffuBridge.ps1"
    preflight=integration/"Test-IcarusMffuPrerequisites.ps1"
    source=integration/"IcarusMffuBridge.cs"
    expected=hashlib.sha256(source.read_bytes()).hexdigest()
    docs=tmp_path/"docs"
    custom=docs/"NinjaTrader 8"/"bin"/"Custom"
    custom.mkdir(parents=True)
    legacy=custom/"IcarusMffuBridge.cs"
    legacy_bytes=b"legacy AddOn source that must be preserved outside the compile path"
    legacy.write_bytes(legacy_bytes)
    pair_code="simulation-only-test-pair-code-001"
    p=subprocess.run([PS,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(installer),
                      "-ServerUrl","http://127.0.0.1:8791","-PairingCode",pair_code,"-AccountName","Sim101",
                      "-DocumentsRoot",str(docs)],capture_output=True,text=True,timeout=30)
    assert p.returncode==0,p.stderr
    installed=custom/"AddOns"/"IcarusMffuBridge.cs"
    assert installed.read_bytes()==source.read_bytes()
    assert not legacy.exists()
    backups=list(custom.glob("IcarusMffuBridge.cs.legacy-*.bak"))
    assert len(backups)==1
    assert backups[0].read_bytes()==legacy_bytes
    config=custom/"IcarusMffuBridge.txt"
    assert config.is_file()
    assert pair_code not in p.stdout
    assert list(custom.glob("*.stage-*.tmp"))==[]
    assert list(installed.parent.glob("*.stage-*.tmp"))==[]

    expected_spool=hashlib.sha256((integration/"MffuLifecycleSpool.cs").read_bytes()).hexdigest()
    p=subprocess.run([PS,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(preflight),
                      "-InstallRoot",str(tmp_path/"no-sdk"),"-DocumentsRoot",str(docs),"-ExpectedSourceSha256",expected,
                      "-ExpectedSpoolSha256",expected_spool],
                     capture_output=True,text=True,timeout=30)
    assert p.returncode==2,p.stderr
    result=json.loads(p.stdout)
    assert result["addon_source_sha256"].lower()==expected
    assert result["spool_source_sha256"].lower()==expected_spool
    assert result["source_set_matches_expected"] is True
    assert result["addon_source_matches_expected"] is True
    assert result["legacy_addon_source_present"] is False
    assert result["addon_source_layout_conflict"] is False
    assert result["windows"] is True

    second_pair_code="simulation-only-test-pair-code-reinstall"
    p=subprocess.run([PS,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(installer),
                      "-ServerUrl","http://127.0.0.1:8791","-PairingCode",second_pair_code,"-AccountName","Sim101",
                      "-DocumentsRoot",str(docs)],capture_output=True,text=True,timeout=30)
    assert p.returncode==0,p.stderr
    config_text=config.read_text(encoding="utf-8")
    assert second_pair_code in config_text
    assert pair_code not in config_text
    assert list(custom.glob("IcarusMffuBridge.txt.*.bak"))==[]
    assert list(custom.glob("*.stage-*.tmp"))==[]
    assert list(installed.parent.glob("*.stage-*.tmp"))==[]


def test_installer_rejects_invalid_config_before_moving_legacy_source(tmp_path):
    root=Path(__file__).resolve().parents[1]
    installer=root/"integration"/"mffu-ninjatrader"/"Install-IcarusMffuBridge.ps1"
    docs=tmp_path/"docs"
    custom=docs/"NinjaTrader 8"/"bin"/"Custom"
    custom.mkdir(parents=True)
    legacy=custom/"IcarusMffuBridge.cs"
    legacy_bytes=b"legacy source that must survive a rejected installation"
    legacy.write_bytes(legacy_bytes)
    (custom/"IcarusMffuBridge.txt").mkdir()
    p=subprocess.run([PS,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(installer),
                      "-ServerUrl","http://127.0.0.1:8791","-PairingCode","simulation-only-test-pair-code-002",
                      "-AccountName","Sim101","-DocumentsRoot",str(docs)],
                     capture_output=True,text=True,timeout=30)
    assert p.returncode!=0
    assert legacy.read_bytes()==legacy_bytes
    assert not (custom/"AddOns"/"IcarusMffuBridge.cs").exists()
    assert list(custom.glob("*.stage-*.tmp"))==[]


def test_installer_rolls_back_addon_and_legacy_if_config_replace_is_blocked(tmp_path):
    root=Path(__file__).resolve().parents[1]
    installer=root/"integration"/"mffu-ninjatrader"/"Install-IcarusMffuBridge.ps1"
    docs=tmp_path/"docs"
    custom=docs/"NinjaTrader 8"/"bin"/"Custom"
    addon=custom/"AddOns"
    addon.mkdir(parents=True)
    installed=addon/"IcarusMffuBridge.cs"
    installed_bytes=b"previous AddOn bytes to restore after failed config replacement"
    installed.write_bytes(installed_bytes)
    legacy=custom/"IcarusMffuBridge.cs"
    legacy_bytes=b"legacy source bytes to restore after failed config replacement"
    legacy.write_bytes(legacy_bytes)
    config=custom/"IcarusMffuBridge.txt"
    config_bytes=b"server_url=http://127.0.0.1:8791\r\npairing_code=old-test-pair-code\r\naccount_name=Sim101\r\n"
    config.write_bytes(config_bytes)
    try:
        kernel32,handle=_open_without_delete_sharing(config)
    except OSError as exc:
        pytest.skip(f"could not create a Windows share-mode lock: {exc}")
    try:
        p=subprocess.run([PS,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(installer),
                          "-ServerUrl","http://127.0.0.1:8791","-PairingCode","simulation-only-test-pair-code-004",
                          "-AccountName","Sim101","-DocumentsRoot",str(docs)],
                         capture_output=True,text=True,timeout=30)
    finally:
        _close_file_handle(kernel32,handle)
    assert p.returncode!=0
    assert installed.read_bytes()==installed_bytes
    assert legacy.read_bytes()==legacy_bytes
    assert config.read_bytes()==config_bytes
    assert list(installed.parent.glob("IcarusMffuBridge.cs.previous-*.bak"))==[]
    assert list(custom.glob("IcarusMffuBridge.cs.legacy-*.bak"))==[]
    assert list(custom.glob("*.stage-*.tmp"))==[]
    assert list(addon.glob("*.stage-*.tmp"))==[]


def test_installer_rejects_redirected_addon_directory_before_writing(tmp_path):
    root=Path(__file__).resolve().parents[1]
    installer=root/"integration"/"mffu-ninjatrader"/"Install-IcarusMffuBridge.ps1"
    docs=tmp_path/"docs"
    custom=docs/"NinjaTrader 8"/"bin"/"Custom"
    custom.mkdir(parents=True)
    redirected=tmp_path/"redirected-addons"
    redirected.mkdir()
    addon=custom/"AddOns"
    _make_directory_junction(tmp_path,addon,redirected)
    p=subprocess.run([PS,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(installer),
                      "-ServerUrl","http://127.0.0.1:8791","-PairingCode","simulation-only-test-pair-code-003",
                      "-AccountName","Sim101","-DocumentsRoot",str(docs)],
                     capture_output=True,text=True,timeout=30)
    assert p.returncode!=0
    assert not (redirected/"IcarusMffuBridge.cs").exists()
    assert not (custom/"IcarusMffuBridge.txt").exists()
    assert list(redirected.glob("*.stage-*.tmp"))==[]
