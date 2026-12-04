// Provider-neutral, no-secret static portal release verifier.
import { readdir, readFile } from "node:fs/promises";
import { resolve, join } from "node:path";
import { pathToFileURL } from "node:url";

export function validatePortal(files) {
  const expected=["healthz.json","index.html","release.json"];
  const fail=(message)=>{throw new Error(message)};
  if(JSON.stringify(Object.keys(files).sort())!==JSON.stringify(expected))fail("unexpected public files");
  for(const name of expected) {
    if(typeof files[name]!=="string"||files[name].length===0||files[name].length>65536)fail("invalid artifact size");
  }
  const read=(name)=>{const data=JSON.parse(files[name]);if(!data||Array.isArray(data)||typeof data!=="object")fail("invalid manifest");return data};
  const release=read("release.json"),health=read("healthz.json");
  const exact=(obj,keys)=>{if(Object.keys(obj).sort().join(",")!==keys.slice().sort().join(","))fail("unexpected manifest fields")};
  exact(release,["surface","schema_version","release","transport","engine_health","execution_authorized","production_decision_authorized","cloud_relay_enabled"]);
  exact(health,["ok","surface","check","runtime_health","execution_authorized","production_decision_authorized"]);
  if(release.surface!=="icarus-static-portal"||health.surface!==release.surface||release.schema_version!==1||typeof release.release!=="string"||!/^\d{4}-\d{2}-\d{2}\.\d+$/.test(release.release))fail("release identity mismatch");
  if(release.transport!=="private-device-gateway"||release.engine_health!=="not_observed"||health.runtime_health!=="not_observed"||health.ok!==true||health.check!=="static_artifact_available")fail("static health cannot assert runtime status");
  for(const obj of [release,health])if(obj.execution_authorized!==false||obj.production_decision_authorized!==false)fail("authority must be disabled");
  if(release.cloud_relay_enabled!==false)fail("cloud relay must be disabled");
  const html=files["index.html"];
  if(!/<meta\s+http-equiv="Content-Security-Policy"\s+content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"\s*>/i.test(html))fail("missing strict static content policy");
  if(/<(?:script|iframe|frame|object|embed|form|input|img|video|audio|svg|link)\b|\bon[a-z]+\s*=|javascript:|data:|@import|url\s*\(/i.test(html))fail("active content not allowed");
  if(/<meta\b[^>]*http-equiv\s*=\s*["']?refresh/i.test(html))fail("automatic redirect not allowed");
  const links=[...html.matchAll(/\bhref\s*=\s*["']([^"']+)["']/gi)].map(m=>m[1]);
  const permitted=new Set(["./release.json","./healthz.json","https://github.com/reppiks490/Icarus/blob/main/docs/PHONE_ACCESS.md"]);
  if(links.length!==3||new Set(links).size!==3||links.some(x=>!permitted.has(x)))fail("unexpected portal link");
  const cleaned=html.replaceAll("https://github.com/reppiks490/Icarus/blob/main/docs/PHONE_ACCESS.md","");
  if(/https?:\/\/|(?:[a-z0-9-]+\.)+ts\.net\b|127\.0\.0\.1|localhost\b|(?:\d{1,3}\.){3}\d{1,3}\b|(?:api[_-]?key|admin[_-]?token|pairing[_-]?secret)\s*[:=]/i.test(cleaned))fail("private address or credential-like value");
  if(!html.includes("This website is not a live trading dashboard."))fail("missing status boundary");
  return release.release;
}

export async function loadPortal(dir) {
  const entries=await readdir(dir,{withFileTypes:true});
  const files={};
  for(const e of entries){
    if(!e.isFile()||e.isSymbolicLink())throw new Error("unexpected portal entry");
    const bytes=await readFile(join(dir,e.name));
    if(bytes.length>65536)throw new Error("oversize portal artifact");
    files[e.name]=new TextDecoder("utf-8",{fatal:true}).decode(bytes);
  }
  return files;
}
export async function verifyHosted(origin,files){
  const url=new URL(origin);
  if(url.protocol!=="https:"||url.username||url.password||url.pathname!=="/"||url.search||url.hash)throw new Error("expected bare HTTPS origin");
  for(const [name,expected] of Object.entries(files)){
    const path=name==="index.html"?"/":"/"+name;
    const r=await fetch(new URL(path,url),{redirect:"error",signal:AbortSignal.timeout(10000),cache:"no-store"});
    if(r.status!==200||!r.body)throw new Error("hosted response not successful: "+path);
    const type=r.headers.get("content-type")||"";
    if(!(name.endsWith(".json")?type.includes("application/json"):type.includes("text/html")))throw new Error("unexpected hosted content type: "+path);
    const reader=r.body.getReader();let total=0;const chunks=[];
    try{for(;;){const {done,value}=await reader.read();if(done)break;total+=value.length;if(total>65536)throw new Error("oversize hosted response");chunks.push(value);}}
    finally{await reader.cancel().catch(()=>{});}
    if(!Buffer.concat(chunks).equals(Buffer.from(expected)))throw new Error("hosted artifact mismatch: "+path);
  }
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
  try{const files=await loadPortal(process.argv[2]||"portal");const release=validatePortal(files);if(process.argv[3])await verifyHosted(process.argv[3],files);console.log(JSON.stringify({ok:true,release,hosted_verified:!!process.argv[3],runtime_health:"not_observed",execution_authorized:false}));}
  catch(e){console.error("Portal verification failed: "+e.message);process.exitCode=1;}
}
