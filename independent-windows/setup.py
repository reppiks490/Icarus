"""Install and run the included original ICARUS paper source on Windows."""
from __future__ import annotations
import argparse, json, os, secrets, shutil, socket, stat, struct, subprocess, sys, urllib.request
from pathlib import Path

SOURCE=Path(__file__).resolve().parent.parent
PIN="a21507b8b9bb46ec418a0a9b89fae448fb3eae96"
PORT=8791
BASE="http://127.0.0.1:8791"
STANDARD="NQ,ES,YM,GC,SI,BTC"
ALL="NQ,BTC,MNQ,MES,ES,YM,MYM,RTY,M2K,GC,MGC,SI,SIL,PL,PA,MBT,ETH,SOL,CL,NG,HG,6E,6J,6B,6A,ZN,ZB,BTCF,MHG,MCL,MNG,M6E,MJY,M6B,M6A"
MARKER=".independent-paper-v2"
MARK="ICARUS independent paper v2\n"

def ordinary(p):
    if p.exists() or p.is_symlink():
        if not p.is_dir() or p.is_symlink() or getattr(p.lstat(),"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0):
            raise RuntimeError("Unexpected directory or junction: "+str(p))

def own_root(root,create):
    ordinary(root)
    marker=root/MARKER
    if marker.is_file() and not marker.is_symlink() and marker.read_text(encoding="ascii")==MARK:
        return
    if root.exists() and any(root.iterdir()):
        raise RuntimeError("Unmarked installation directory; nothing overwritten.")
    if not create:
        raise RuntimeError("Run Install-ICARUS.cmd first.")
    root.mkdir(parents=True,exist_ok=True)
    with marker.open("x",encoding="ascii") as f:f.write(MARK)

def token(root):
    p=root/"local-dashboard-token.txt"
    if p.is_symlink():raise RuntimeError("Unexpected token link.")
    if not p.exists():
        with p.open("x",encoding="ascii") as f:f.write(secrets.token_urlsafe(32)+"\n")
    t=p.read_text(encoding="ascii").strip()
    if len(t)<32 or not all(c.isascii() and (c.isalnum() or c in "-_") for c in t):
        raise RuntimeError("Invalid dashboard token; preserve existing state.")
    return t

def environment(state,source=None):
    source=os.environ if source is None else source
    excluded=("ICARUS_","MFFU_","NINJATRADER_","TRADOVATE_","TOPSTEP_","RITHMIC_","ALPACA_","APCA_","DATABENTO_","IBKR_")
    env={k:v for k,v in source.items() if not k.upper().startswith(excluded) and k.upper() not in {"PYTHONPATH","PYTHONHOME","VIRTUAL_ENV","WEBHOOK_SECRET","SETUPTOOLS_USE_DISTUTILS"}}
    env.update(ICARUS_HOME=str(state.resolve()),ICARUS_FEED="yahoo",PYTHONUTF8="1")
    return env

def launch_args(state,t,all_assets):
    return ["-m","icarus_plant","start","--root",str(state.resolve()),"--assets",ALL if all_assets else STANDARD,"--preset","NQ-20m-ultracoded","--feed","yahoo","--engine-port",str(PORT),"--no-downloads","--token",t]

def run(*args,env=None):
    subprocess.run([str(x) for x in args],cwd=SOURCE,env=env,check=True)

def python(root):
    return root/"venv"/"Scripts"/"python.exe"

def check_source():
    for name in ("LICENSE.md","pyproject.toml","icarus_engine/server.py","icarus_plant/cli.py","presets/NQ-20m-ultracoded.json"):
        if not (SOURCE/name).is_file():raise RuntimeError("Incomplete source archive: "+name)
    if (SOURCE/".git").exists():
        status=subprocess.check_output(["git","-C",str(SOURCE),"status","--porcelain","--untracked-files=no"],text=True)
        if status.strip():raise RuntimeError("Tracked source changes; use the verified distribution archive.")

def check_imports(root):
    run(python(root),"-c","import sys; from pathlib import Path; import icarus_engine,icarus_plant; p=Path(sys.argv[1]).resolve(); assert all(Path(m.__file__).resolve().parent.parent==p for m in (icarus_engine,icarus_plant))",SOURCE,env=environment(root/"state"))

def install(root):
    check_source();own_root(root,True)
    for p in (root/"venv",root/"state"):ordinary(p)
    if shutil.disk_usage(root).free<8*1024**3:raise RuntimeError("At least 8 GiB free disk space required before setup.")
    state=root/"state";state.mkdir(exist_ok=True)
    if not (state/".env").exists():
        (state/".env").write_text("# Fresh independent paper workspace. No broker credentials.\n",encoding="utf-8")
    if not python(root).is_file():
        if (root/"venv").exists():raise RuntimeError("Incomplete venv; preserve it and diagnose setup.")
        run(sys.executable,"-m","venv",root/"venv")
    env=environment(state);env["SETUPTOOLS_USE_DISTUTILS"]="stdlib"
    run(python(root),"-m","pip","install","--upgrade","pip","setuptools>=68","wheel",env=env)
    run(python(root),"-m","pip","install","--no-build-isolation","-e",".[bridge,ml,databento]","cryptography>=44,<47",env=env)
    run(python(root),"-m","pip","check",env=env)
    check_imports(root)
    run(python(root),"-m","icarus_plant","init","--root",state,env=environment(state))
    run(python(root),"-m","icarus_plant","start","--help",env=environment(state))
    token(root)
    (root/"installed-source.txt").write_text(str(SOURCE)+"\n"+PIN+"\n",encoding="utf-8")
    print("Installed original ICARUS paper source. Run Start-ICARUS.cmd.")

def require(root):
    own_root(root,False);check_source()
    for p in (root/"venv",root/"state"):ordinary(p)
    marker=root/"installed-source.txt"
    if not marker.is_file() or marker.read_text(encoding="utf-8").splitlines()!=[str(SOURCE),PIN] or not python(root).is_file():
        raise RuntimeError("Run Install-ICARUS.cmd from this extracted source folder.")

def start(root,all_assets):
    require(root)
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        s.bind(("127.0.0.1",PORT))
    check_imports(root)
    t=token(root)
    print("Local dashboard: "+BASE+"/")
    print("Your private local OWNER token (do not share): "+t,flush=True)
    run(python(root),*launch_args(root/"state",t,all_assets),env=environment(root/"state"))

def check_owner(status,inputs):
    if status.get("permissions",{}).get("can_write") is not True:raise RuntimeError("Owner editing permission not confirmed.")
    if not isinstance(inputs.get("effective"),dict) or not inputs["effective"] or not inputs.get("chart"):
        raise RuntimeError("Editable input and chart schema not confirmed.")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise RuntimeError("Unexpected local redirect.")

def verify(root):
    require(root)
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    t=token(root)
    def get(path,as_json=False):
        req=urllib.request.Request(BASE+path,headers={"Authorization":"Bearer "+t})
        with op.open(req,timeout=10) as res:
            if res.status!=200:raise RuntimeError(path+" did not return HTTP 200")
            data=res.read(16*1024*1024+1)
            if len(data)>16*1024*1024:raise RuntimeError("Unexpected large response")
            print("HTTP 200 "+path)
            return json.loads(data) if as_json else None
    health=get("/healthz",True)
    if not health.get("ok") or not health.get("assets"):raise RuntimeError("Engine not ready")
    status=get("/status/public",True)
    inputs=get("/api/inputs/NQ",True)
    check_owner(status,inputs)
    for path in ("/","/dashboards/cc1","/dashboards/cc2","/dashboards/cc3","/dashboards/cc4","/dashboards/connections"):get(path)
    print("Owner editing permission and NQ input schema verified; no settings changed.")
    if health.get("warm") is not True:raise RuntimeError("Market-data warmup incomplete; inspect local logs.")
    print("Warm health passed. Actual UI edit/save and visual parity still require local testing.")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["install","start","verify"])
    p.add_argument("--all-assets",action="store_true")
    a=p.parse_args()
    if os.name!="nt" or sys.version_info[:2]!=(3,11) or struct.calcsize("P")!=8:
        print("Requires Windows and 64-bit Python 3.11.")
        return 2
    if not os.environ.get("LOCALAPPDATA"):return 2
    root=Path(os.environ["LOCALAPPDATA"])/"ICARUS-Independent-Paper"
    try:
        if a.command=="install":install(root)
        elif a.command=="start":start(root,a.all_assets)
        else:verify(root)
    except KeyboardInterrupt:return 130
    except (RuntimeError,OSError,ValueError,subprocess.CalledProcessError) as e:
        print("ICARUS: "+str(e),file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":raise SystemExit(main())
