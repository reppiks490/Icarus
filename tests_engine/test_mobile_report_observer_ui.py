"""Exercise the shipped observer script and its normal pairing/poll/reset handlers in Node."""
import shutil
import subprocess
import unittest

from icarus_mobile_gateway.browser_observer import HTML, JS


@unittest.skipUnless(shutil.which("node"), "requires Node for the observer script")
class ReportObserverUiTest(unittest.TestCase):
    def test_paired_poll_renders_only_dated_public_fields_and_clears_old_state(self):
        for element in ("report", "report-coverage", "report-verdict"):
            self.assertIn(f'id="{element}"', HTML)
        harness = r"""
const assert = require("node:assert/strict"), vm = require("node:vm"), fs = require("node:fs");
const js = fs.readFileSync(0, "utf8"), nodes = new Map(), listeners = new Map(), calls = [];
let nextPoll, snapshot;
function element(id) {
  if (!nodes.has(id)) nodes.set(id, {
    hidden:false, value:"", textContent:"",
    addEventListener(name, fn) { listeners.set(id + ":" + name, fn); },
    append() {}, replaceChildren() {},
    set innerHTML(value) { throw Error("unexpected HTML assignment"); }
  });
  return nodes.get(id);
}
const doc = {hidden:false, getElementById:element, addEventListener(name, fn){listeners.set(name,fn)},
  createDocumentFragment(){return {append(){}}}, createElement(){return {append(){}}}};
const session = {device_id:"dev", refresh_token:"refresh", session_token:"session",
  session_expires_at:Date.now()/1000+3600};
const ctx = {document:doc, location:{protocol:"http:",hostname:"localhost"}, AbortController,
  clearTimeout(){}, setTimeout(fn, delay){ if (delay === 10000) nextPoll=fn; return 1; },
  async fetch(path, opts) {
    calls.push(path);
    if (path !== "/v1/observe/pair") assert.equal(opts.headers.Authorization,"Bearer session");
    const output = path === "/v1/observe/pair" ? session : path === "/v1/snapshot" ? snapshot : {};
    return {ok:true, async json(){return output;}};
  }};
(async()=>{
  vm.runInNewContext(js, ctx);
  const summary={version:1,available:true,artifact_id:321,observed_at:"2025-01-01T00:00:00Z",
    older_than_24h:true,repositories_observed:5,repositories_expected:6,
    federation:{verdict:"RED",checked_at:"2025-01-01T02:00:00Z",older_than_24h:true}};
  snapshot={error:"engine unavailable",operator_report:summary};
  await listeners.get("pair-form:submit")({preventDefault(){}});
  await new Promise(setImmediate);
  assert.equal(element("report").hidden,false);
  assert.match(element("report-coverage").textContent,/5 of 6.*2025-01-01.*over 24 hours old.*321/);
  assert.match(element("report-verdict").textContent,/RED at 2025-01-01T02/);
  assert.match(element("notice").textContent,/Engine snapshot unavailable/);
  summary.federation.verdict="UNKNOWN";
  await nextPoll(); assert.match(element("report-verdict").textContent,/UNKNOWN/);
  summary.federation.verdict="<b>value</b>";
  await nextPoll(); assert.equal(element("report-verdict").textContent,"Federation verdict unavailable.");
  snapshot.operator_report={version:1,available:false};
  await nextPoll(); assert.equal(element("report-coverage").textContent,"Operator report unavailable.");
  assert.equal(element("report-verdict").textContent,"");
  delete snapshot.operator_report;
  await nextPoll(); assert.equal(element("report").hidden,true);
  assert.equal(element("report-coverage").textContent,"");
  snapshot.operator_report=summary;
  await nextPoll();
  doc.hidden=true; listeners.get("visibilitychange")();
  assert.equal(element("report").hidden,true);
  await listeners.get("disconnect:click")();
  assert.equal(element("report-verdict").textContent,"");
  assert.equal(calls[0],"/v1/observe/pair");
  assert.equal(calls.at(-1),"/v1/revoke");
  assert.ok(calls.slice(1,-1).every(x=>x==="/v1/snapshot"));
})().catch(err=>{console.error(err); process.exitCode=1});
"""
        subprocess.run(["node", "-e", harness], input=JS, text=True, check=True, timeout=10)
