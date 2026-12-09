"""Windows preflight negative fixtures; never genuine SDK qualification."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

PS=shutil.which("pwsh") or shutil.which("powershell")
pytestmark=pytest.mark.skipif(os.name!="nt" or not PS,reason="Windows PowerShell required")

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
    assert r["actual_sdk_compile_verified"] is False
    assert r["account_owner_simulation_verified"] is False
    assert r["execution_authorized"] is False
    assert str(tmp_path) not in p.stdout
