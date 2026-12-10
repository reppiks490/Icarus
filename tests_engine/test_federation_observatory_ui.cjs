'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const REPO = path.resolve(__dirname, '..');
const DASHBOARD = path.join(REPO, 'icarus_engine', 'dashboard.html');
const MODULE_ID = 'icarus-federation-observatory-module';

function loadObservatory() {
  const html = fs.readFileSync(DASHBOARD, 'utf8');
  const marker = '<script id="' + MODULE_ID + '">';
  const start = html.indexOf(marker);
  assert.notEqual(start, -1, 'observatory module script is present in the dashboard');
  const bodyStart = start + marker.length;
  const end = html.indexOf('</script>', bodyStart);
  assert.notEqual(end, -1, 'observatory module script closes');
  const timers = new Set();
  const context = {
    window: {},
    setInterval(callback, delay) {
      const timer = {callback, delay};
      timers.add(timer);
      return timer;
    },
    clearInterval(timer) { timers.delete(timer); },
    AbortController
  };
  vm.createContext(context);
  vm.runInContext(html.slice(bodyStart, end), context, {filename: 'icarus-federation-observatory-module.js'});
  return {api: context.window.IcarusFederationObservatory, timers};
}

function plane(body, sampledAt='2026-12-10T00:00:00.000Z') {
  return {body, sampled_at_utc:sampledAt};
}

test('renders separate evidence planes and discloses the structural boundary', () => {
  const {api} = loadObservatory();
  const html = api.render({
    runtime: plane({ok:true,warm:false,assets:['NQ','ES']}),
    main: plane({state:'captured',observed_at:'2026-12-10T00:00:00Z',capture_age_seconds:12,source_revision:'abc123',assets:['NQ'],warnings:[]}),
    audit: plane({repository:'reppiks490/Icarus',status:'green',recorded_at:'2026-12-10T00:00:00Z',main:{sha:'def456',linux:'success',windows:'success'},summary:{current_head_failures:0},checks:[]})
  }, Date.parse('2026-12-10T00:00:20Z'));

  for (const name of ['runtime','main','audit','structure']) {
    assert.ok(html.includes('data-plane="' + name + '"'), 'plane ' + name + ' is rendered separately');
  }
  assert.ok(html.includes('RESPONDING · NOT WARM'));
  assert.ok(html.includes('Main subsystem snapshot'));
  assert.ok(html.includes('Repository &amp; CI audit'));
  assert.ok(html.includes('Structural index boundary'));
  assert.ok(html.includes('NOT OBSERVED'));
  assert.ok(html.includes('Structural only'));
  assert.ok(html.includes('NO AGGREGATE VERDICT'));
  assert.doesNotMatch(html, /overall readiness score|aggregate green score/i);
});

test('escapes endpoint-controlled strings before adding them to the page', () => {
  const {api} = loadObservatory();
  const html = api.render({
    runtime: plane({ok:true,warm:true,assets:[]}),
    main: plane({state:'<img src=x onerror=alert(1)>',capture_age_seconds:1,source_revision:'<script>bad</script>',warnings:['<b>warning</b>']}),
    audit: plane({repository:'<svg onload=alert(2)>',status:'unknown',recorded_at:'2026-12-10T00:00:00Z',main:{sha:'<script>'}})
  }, Date.parse('2026-12-10T00:00:20Z'));

  assert.doesNotMatch(html, /<img src=x onerror=alert\(1\)>|<svg onload=alert\(2\)>|<script>bad<\/script>|<b>warning<\/b>/i);
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(html, /&lt;svg onload=alert\(2\)&gt;/);
  assert.match(html, /&lt;b&gt;warning&lt;\/b&gt;/);
});

test('marks old panel samples and source captures stale, and failed routes unavailable', () => {
  const {api} = loadObservatory();
  const old = '2026-12-10T00:00:00.000Z';
  const html = api.render({
    runtime: plane({ok:true,warm:true,assets:[]},old),
    main: plane({state:'captured',capture_age_seconds:600,assets:[]},'2026-12-10T00:09:50.000Z'),
    audit: plane({status:'green',recorded_at:old,main:{},checks:[]},'2026-12-10T00:09:50.000Z')
  }, Date.parse('2026-12-10T00:10:00.000Z'));
  assert.equal((html.match(/data-freshness="stale"/g)||[]).length,3);

  const failed = api.render({
    runtime: {error:'HTTP 503',sampled_at_utc:'2026-12-10T00:10:00Z'},
    main: {error:'authentication required',sampled_at_utc:'2026-12-10T00:10:00Z'},
    audit: null
  }, Date.parse('2026-12-10T00:10:00Z'));
  assert.equal((failed.match(/data-freshness="unavailable"/g)||[]).length,2);
  assert.ok(failed.includes('authentication required'));
  assert.ok(failed.includes('data-freshness="unknown"'));
});

test('the navigation and live snapshot are restricted to Main', () => {
  const html = fs.readFileSync(DASHBOARD, 'utf8');
  assert.match(html, /if \(IcarusClient\.context\.id === 'main'\) t\.push\([^;]*data-v="federation-observatory"/);
  assert.match(html, /view === 'federation-observatory' && IcarusClient\.context\.id === 'main'/);
  assert.match(html, /Main federation evidence view is available from the Main dashboard/);
});

test('mount reads only the three existing evidence routes and disposes its timer', async () => {
  const {api,timers} = loadObservatory();
  const calls = [];
  const now = new Date().toISOString();
  const payloads = {
    '/healthz': {ok:true,warm:true,assets:['NQ']},
    '/api/subsystem-connections': {state:'captured',observed_at:now,capture_age_seconds:2,source_revision:'abc123',assets:['NQ'],warnings:[]},
    '/api/system/audit': {repository:'reppiks490/Icarus',status:'green',recorded_at:now,main:{sha:'abcdef',linux:'success',windows:'success'},summary:{current_head_failures:0},checks:[]}
  };
  const target = {
    innerHTML: '',
    attributes: {},
    listeners: {},
    setAttribute(name,value) { this.attributes[name]=value; },
    addEventListener(name,handler) { this.listeners[name]=handler; },
    removeEventListener(name) { delete this.listeners[name]; }
  };
  const client = {
    async request(route, options) {
      calls.push({route,options});
      return {ok:true,status:200,json:async()=>payloads[route]};
    }
  };
  const mounted = api.mount(target,client);
  await mounted.refresh();
  mounted.dispose();

  const allowed = new Set(Object.keys(payloads));
  assert.ok(calls.length >= 3);
  assert.ok(calls.every(call => allowed.has(call.route)), 'no unregistered or mutating route is called');
  assert.ok(calls.every(call => call.options.cache === 'no-store'));
  assert.ok(calls.every(call => !call.options.method || call.options.method === 'GET'));
  assert.deepEqual(Array.from(timers), []);
  assert.equal(target.attributes['aria-busy'],'false');
  assert.ok(target.innerHTML.includes('data-plane="structure"'));
  assert.doesNotMatch(target.innerHTML, /data-fo-(?:arm|execute|restart|deploy)/i);
});
