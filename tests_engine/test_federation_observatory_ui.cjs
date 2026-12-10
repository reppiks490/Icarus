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

function nativeSnapshot(observedAt, overrides={}) {
  return {
    schema_version:'icarus-nexus-aion-v1', workspace_id:'main', state:'OBSERVING',
    observed_at_ns:Date.parse(observedAt) * 1e6, capture_age_seconds:12,
    source_revision:'abc123', assets:[{symbol:'NQ'}], warnings:[],
    execution_authorized:false, production_decision_authorized:false,
    ...overrides
  };
}

function cardFor(html, name) {
  const card = html.match(new RegExp('<article[^>]*data-plane="' + name + '"[^>]*>.*?</article>', 's'));
  assert.ok(card, name + ' card is rendered');
  return card[0];
}

const mainCard = html => cardFor(html,'main');

test('renders separate evidence planes and discloses the structural boundary', () => {
  const {api} = loadObservatory();
  const html = api.render({
    runtime: plane({ok:true,warm:false,assets:['NQ','ES']}),
    main: plane(nativeSnapshot('2026-12-10T00:00:00Z')),
    audit: plane({repository:'reppiks490/Icarus',status:'green',recorded_at:'2026-12-10T00:00:00Z',main:{sha:'def456',linux:'success',windows:'success'},summary:{current_head_failures:0},checks:[]})
  }, Date.parse('2026-12-10T00:00:20Z'));

  for (const name of ['runtime','main','audit','structure','sentinel','cl-delivery']) {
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

test('shows the native source timestamp separately from the panel sample', () => {
  const {api} = loadObservatory();
  const observed = '2026-12-10T00:00:03Z';
  const sampled = '2026-12-10T00:00:09Z';
  const main = mainCard(api.render({
    main: plane(nativeSnapshot(observed), sampled)
  }, Date.parse(sampled)));
  assert.ok(main.includes('data-freshness="observed">OBSERVING'));
  assert.ok(main.includes('<b>Panel observed:</b> ' + new Date(sampled).toLocaleString()));
  assert.ok(main.includes('<b>Source reported:</b> ' + new Date(observed).toLocaleString()));
});

test('presents stale native observations even when the panel poll is current', () => {
  const {api} = loadObservatory();
  const observed = '2026-12-10T00:00:00Z';
  const sampled = '2026-12-10T00:05:01Z';
  for (const captureAge of [null, 2]) {
    const main = mainCard(api.render({
      main: plane(nativeSnapshot(observed, {capture_age_seconds:captureAge}), sampled)
    }, Date.parse(sampled)));
    assert.ok(main.includes('data-freshness="stale">STALE'));
    assert.ok(main.includes('<b>Source reported:</b> ' + new Date(observed).toLocaleString()));
  }
});

test('keeps missing and invalid native times unknown with legacy timestamp compatibility', () => {
  const {api} = loadObservatory();
  const sampled = '2026-12-10T00:00:09Z';
  for (const invalid of [null, -1, NaN, Infinity, '1765324800000000000', (Date.parse(sampled) + 6000) * 1e6]) {
    const main = mainCard(api.render({
      main: plane(nativeSnapshot(sampled, {observed_at_ns:invalid, observed_at:sampled}), sampled)
    }, Date.parse(sampled)));
    assert.ok(main.includes('data-freshness="unknown">UNKNOWN'));
    assert.ok(main.includes('<b>Source reported:</b> Not supplied'));
  }
  const legacyDate = '2026-12-10T00:00:01Z';
  const old = mainCard(api.render({
    main: plane({state:'OBSERVING', observed_at:legacyDate, capture_age_seconds:2}, sampled)
  }, Date.parse(sampled)));
  assert.ok(old.includes('data-freshness="observed">OBSERVING'));
  assert.ok(old.includes('<b>Source reported:</b> ' + new Date(legacyDate).toLocaleString()));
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

test('keeps historical verdict, pinned identities and panel time separate', () => {
  const {api} = loadObservatory();
  const checked = '2026-12-09T22:42:00+00:00';
  const sampled = '2026-12-10T00:00:00.000Z';
  const generated = '2026-12-09T22:41:00+00:00';
  const producer = 'a'.repeat(40);
  const html = api.render({engine:plane({
    status:'AVAILABLE', producer_commit:producer, sentinel_sha256:'b'.repeat(64),
    sentinel_generated_at_utc:generated,
    sentinel_counts:{OK:31,STALE:40,FAILING:4,INVALID:-1,UNDEFINED:null},
    recorded_cl_delivery:{
      status:'RECORDED', verdict:'RED', producer_commit:producer, checked_at_utc:checked,
      sha256:'c'.repeat(64), reasons:['Gap above limit', '<img src=x onerror=alert(1)>']
    }
  },sampled)},Date.parse(sampled));
  const sentinel = cardFor(html,'sentinel');
  const cl = cardFor(html,'cl-delivery');
  assert.match(sentinel, /data-freshness="recorded" data-verdict="">RECORDED/);
  assert.match(sentinel, /<dt>STALE<\/dt><dd>40<\/dd>/);
  assert.doesNotMatch(sentinel, /INVALID|UNDEFINED/);
  assert.ok(sentinel.includes(producer) && sentinel.includes('b'.repeat(64)));
  assert.ok(sentinel.includes('<time datetime="' + generated + '">' + generated + '</time>'));
  assert.ok(cl.includes('data-verdict="RED">RECORDED RED'));
  assert.ok(cl.includes('<b>Panel observed:</b> ' + new Date(sampled).toLocaleString()));
  assert.ok(cl.includes('<time datetime="' + checked + '">' + checked + '</time>'));
  assert.ok(cl.includes(producer) && cl.includes('c'.repeat(64)));
  assert.ok(cl.includes('<li>Gap above limit</li><li>&lt;img'));
  assert.doesNotMatch(cl, /<img src=x/);
});

test('keeps an invalid CL report separate from the pinned Sentinel observation', () => {
  const {api} = loadObservatory();
  const html = api.render({engine:plane({
    status:'AVAILABLE', sentinel_counts:{OK:0},
    recorded_cl_delivery:{status:'INVALID',reason:'REPORT_TIME_INVALID',verdict:'GREEN',reasons:['stale content']}
  })});
  assert.match(cardFor(html,'sentinel'), /<dt>OK<\/dt><dd>0<\/dd>/);
  assert.match(cardFor(html,'sentinel'), /<b>Source checked:<\/b> Not supplied/);
  const cl = cardFor(html,'cl-delivery');
  assert.match(cl, /data-freshness="unavailable" data-verdict="">INVALID/);
  assert.match(cl, /REPORT_TIME_INVALID/);
  assert.doesNotMatch(cl, /GREEN|stale content/);
  const blocked = api.render({engine:plane({status:'BLOCKED',reason:'ENGINE_EVIDENCE_VALIDATION_FAILED'})});
  for (const name of ['sentinel','cl-delivery']) {
    assert.match(cardFor(blocked,name), /data-freshness="unavailable" data-verdict="">BLOCKED/);
  }
});

test('mount reads only the four evidence routes and disposes its timer', async () => {
  const {api,timers} = loadObservatory();
  const calls = [];
  const now = new Date().toISOString();
  const payloads = {
    '/healthz': {ok:true,warm:true,assets:['NQ']},
    '/api/subsystem-connections': nativeSnapshot(now, {capture_age_seconds:2}),
    '/api/system/audit': {repository:'reppiks490/Icarus',status:'green',recorded_at:now,main:{sha:'abcdef',linux:'success',windows:'success'},summary:{current_head_failures:0},checks:[]},
    '/api/federation/engine-evidence': {status:'UNAVAILABLE',reason:'ENGINE_EVIDENCE_CHECKOUT_NOT_CONFIGURED'}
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
  assert.deepEqual(new Set(calls.map(call => call.route)), allowed);
  assert.ok(calls.every(call => allowed.has(call.route)), 'no unregistered or mutating route is called');
  assert.ok(calls.every(call => call.options.cache === 'no-store'));
  assert.ok(calls.every(call => !call.options.method || call.options.method === 'GET'));
  assert.deepEqual(Array.from(timers), []);
  assert.equal(target.attributes['aria-busy'],'false');
  assert.ok(target.innerHTML.includes('data-plane="structure"'));
  assert.ok(cardFor(target.innerHTML,'sentinel').includes('ENGINE_EVIDENCE_CHECKOUT_NOT_CONFIGURED'));
  assert.doesNotMatch(target.innerHTML, /data-fo-(?:arm|execute|restart|deploy)/i);
});
