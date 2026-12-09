"""Small same-origin observer for the private mobile gateway; no cloud relay."""

CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"

HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>ICARUS | Private observer</title>
<link rel="stylesheet" href="/observe.css"><script src="/observe.js" defer></script></head>
<body><main><header><p class="kicker">PRIVATE GATEWAY · OBSERVATION ONLY</p><h1>ICARUS</h1>
<p>Device-scoped monitoring. No trading controls. Use the existing gateway pairing secret, not broker or engine credentials.</p></header>
<section id="pair"><h2>Pair this browser</h2><form id="pair-form" autocomplete="off">
<label for="secret">Gateway pairing secret</label><input id="secret" type="password" minlength="16" maxlength="1024" required autocomplete="off">
<button type="submit" id="connect">Connect observer</button></form>
<p class="muted">Session credentials stay in this tab's memory. Reloading loses the session. Disconnect before closing to revoke this browser's device registration.</p></section>
<p id="notice" role="status" aria-live="polite">Not connected.</p>
<section id="monitor" hidden><div class="heading"><h2>Engine observation</h2><button id="disconnect" type="button">Disconnect &amp; revoke</button></div>
<div class="stats"><div><span>Snapshot</span><strong id="freshness">Unknown</strong></div><div><span>Assets observed</span><strong id="total">—</strong></div><div><span>Warm assets</span><strong id="warm">—</strong></div></div>
<p class="muted" id="timestamp"></p><div class="tablewrap"><table><thead><tr><th>Asset</th><th>Warmup</th><th>Feed status</th></tr></thead><tbody id="assets"></tbody></table></div>
<div id="report" hidden><h3>Archived operator report</h3><p id="report-coverage"></p><p id="report-verdict"></p></div>
<h3>System audit</h3><p id="audit">Unknown</p><p class="muted">Only cached telemetry is requested; background tabs pause polling. Snapshot freshness is not proof of live execution readiness.</p></section>
</main></body></html>"""

CSS = """*{box-sizing:border-box}html{color-scheme:dark}body{margin:0;background:#090b11;color:#edf0f6;font:15px/1.5 system-ui,sans-serif}main{max-width:900px;margin:auto;padding:30px 16px}header{border-bottom:1px solid #374151;margin-bottom:18px}.kicker{letter-spacing:.14em;font-size:11px;color:#ff9b9b}h1{font-size:clamp(2rem,9vw,4rem);letter-spacing:.08em;margin:0}h2{font-size:1.2rem}section{padding:18px;border:1px solid #394251;border-radius:12px;background:#151922}input,button{font:inherit;padding:12px;border:1px solid #667185;border-radius:8px}input{display:block;width:100%;max-width:480px;margin:8px 0;background:#0d1017;color:#fff}button{background:#7f252d;color:#fff;cursor:pointer}button:disabled{opacity:.6;cursor:wait}.muted{color:#b0bac9;font-size:.85rem}.heading{display:flex;gap:12px;align-items:center;justify-content:space-between;flex-wrap:wrap}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px}.stats div{padding:12px;background:#0c1119;border-radius:8px}.stats span,.stats strong{display:block}.stats span{font-size:.8rem;color:#b0bac9}.stats strong{font-size:1.2rem}.tablewrap{overflow:auto}table{width:100%;border-collapse:collapse;text-align:left}td,th{padding:9px;border-bottom:1px solid #374151}th{color:#b0bac9;font-size:.8rem}[hidden]{display:none!important}#notice{min-height:2em}"""

JS = r"""(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  let session = null, timer = null, generation = 0, busy = false;
  const notice = text => { byId("notice").textContent = text; };
  function clearTelemetry() {
    byId("freshness").textContent = "Unavailable";
    byId("total").textContent = "—";
    byId("warm").textContent = "—";
    byId("timestamp").textContent = "";
    byId("audit").textContent = "Unknown";
    byId("assets").replaceChildren();
    byId("report").hidden = true;
    byId("report-coverage").textContent = "";
    byId("report-verdict").textContent = "";
  }
  function reset(message) {
    generation++; clearTimeout(timer); session = null; busy = false;
    clearTelemetry(); byId("monitor").hidden = true;
    byId("pair").hidden = false; byId("connect").disabled = false;
    byId("disconnect").disabled = false; byId("secret").value = ""; notice(message);
  }
  async function api(path, {method = "GET", body, token} = {}) {
    const headers = {"Accept":"application/json"};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (token) headers.Authorization = "Bearer " + token;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(path, {method, headers, body: body === undefined ? undefined : JSON.stringify(body),
        credentials:"omit", cache:"no-store", redirect:"error", signal:controller.signal});
      if (!response.ok) { const err = new Error("Request failed"); err.status = response.status; throw err; }
      return await response.json();
    } finally { clearTimeout(timeout); }
  }
  function validSession(p) {
    return p && typeof p.device_id === "string" && typeof p.refresh_token === "string" &&
      typeof p.session_token === "string" && Number.isFinite(p.session_expires_at);
  }
  function observationTime(value, aged) {
    if (typeof value !== "string" || value.length > 40) return null;
    const time = Date.parse(value), age = Date.now() - time;
    if (!Number.isFinite(time) || age < 0 || typeof aged !== "boolean") return null;
    return new Date(time).toISOString() + (aged || age > 86400000 ? " (over 24 hours old)" : "");
  }
  function renderReport(report) {
    if (!report) return;
    byId("report").hidden = false;
    const coverage = byId("report-coverage"), verdict = byId("report-verdict");
    coverage.textContent = "Operator report unavailable.";
    if (report.version !== 1 || report.available !== true) return;
    const time = observationTime(report.observed_at, report.older_than_24h);
    const count = report.repositories_observed;
    if (!time || report.repositories_expected !== 6 || !Number.isInteger(count) || count < 0 || count > 6 ||
        !Number.isSafeInteger(report.artifact_id) || report.artifact_id <= 0) return;
    coverage.textContent = count + " of 6 repositories observed at " + time + ". Artifact " + report.artifact_id + ".";
    const fed = report.federation;
    const checked = fed && observationTime(fed.checked_at, fed.older_than_24h);
    verdict.textContent = checked && ["RED", "GREEN", "UNKNOWN"].includes(fed.verdict)
      ? "Recorded federation verdict " + fed.verdict + " at " + checked + "."
      : "Federation verdict unavailable.";
  }
  function render(p) {
    clearTelemetry();
    renderReport(p?.operator_report);
    if (!p || p.error || p.cursor === "starting" || !Number.isFinite(p.generated_at)) {
      notice("Engine snapshot unavailable or warming."); return;
    }
    const age = Date.now()/1000 - p.generated_at;
    if (age > 30 || age < -30) { notice("Snapshot stale or clock mismatch. Values withheld."); return; }
    const status = p.status;
    if (!status || !Array.isArray(status.assets)) { notice("Snapshot incomplete."); return; }
    const assets = status.assets.filter(x => x && typeof x === "object").slice(0,500);
    byId("freshness").textContent = "Recent";
    byId("total").textContent = String(assets.length);
    byId("warm").textContent = String(assets.filter(x => x.warm === true).length);
    byId("timestamp").textContent = "Snapshot time: " + new Date(p.generated_at*1000).toLocaleString();
    const rows = document.createDocumentFragment();
    for (const asset of assets) {
      const tr = document.createElement("tr");
      for (const value of [typeof asset.symbol === "string" ? asset.symbol.slice(0,32) : "Unknown",
        asset.warm === true ? "Warm" : asset.warm === false ? "Warming" : "Unknown",
        asset.last_error ? "Reported issue" : "No issue reported"]) {
        const td = document.createElement("td"); td.textContent = value; tr.append(td);
      }
      rows.append(tr);
    }
    byId("assets").append(rows);
    byId("audit").textContent = typeof p.audit?.status === "string" ? p.audit.status.slice(0,80) : "Unknown";
    notice("Connected to private observation gateway.");
  }
  async function refreshIfNeeded(current, g) {
    if (current.session_expires_at - Date.now()/1000 > 60) return current;
    const p = await api("/v1/session", {method:"POST",body:{device_id:current.device_id,refresh_token:current.refresh_token}});
    const next = {...p,device_id:current.device_id};
    if (!validSession(next)) throw new Error("Invalid session");
    if (g !== generation) throw new Error("Session changed");
    session = next; return next;
  }
  async function poll() {
    clearTimeout(timer);
    if (!session || document.hidden || busy) return;
    const g = generation; busy = true; byId("disconnect").disabled = true;
    try {
      const current = await refreshIfNeeded(session,g);
      const p = await api("/v1/snapshot",{token:current.session_token});
      if (g === generation && !document.hidden) render(p);
    } catch(e) {
      if (g === generation) {
        if (e.status === 401) { reset("Session ended. Pair again after revoking any abandoned device."); return; }
        clearTelemetry(); notice("Gateway unavailable; will retry.");
      }
    } finally {
      if (g === generation) { busy = false; byId("disconnect").disabled = false; if (session && !document.hidden) timer = setTimeout(poll,10000); }
    }
  }
  byId("pair-form").addEventListener("submit", async e => {
    e.preventDefault(); if (busy || session) return;
    if (location.protocol !== "https:" && !["localhost","127.0.0.1","[::1]"].includes(location.hostname)) {
      notice("HTTPS is required outside loopback."); return;
    }
    busy=true; const g=++generation; byId("connect").disabled=true;
    const secret=byId("secret").value; byId("secret").value="";
    try {
      const p=await api("/v1/observe/pair",{method:"POST",body:{device_name:"ICARUS browser observer",pairing_secret:secret}});
      if (!validSession(p)) throw new Error("Invalid session");
      if(g!==generation)return;
      session=p; byId("pair").hidden=true; byId("monitor").hidden=false; busy=false; poll();
    } catch(e) {
      if(g===generation)reset(e.status===429?"Pairing temporarily rate limited.":"Pairing unsuccessful.");
    }
  });
  byId("disconnect").addEventListener("click",async()=>{
    if(!session || busy)return;
    clearTimeout(timer); busy=true; byId("disconnect").disabled=true;
    const g=generation;
    try {
      const current=await refreshIfNeeded(session,g);
      await api("/v1/revoke",{method:"POST",body:{},token:current.session_token});
      reset("Disconnected. Browser device revoked.");
    } catch(e) {
      reset("Disconnected locally. Server revocation not confirmed; revoke this device using the gateway device manager.");
    }
  });
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden){clearTimeout(timer);clearTelemetry();}
    else if(session)poll();
  });
})();"""

ASSETS = {
    "/observe": ("text/html", HTML.encode("utf-8")),
    "/observe.js": ("application/javascript", JS.encode("utf-8")),
    "/observe.css": ("text/css", CSS.encode("utf-8")),
}
