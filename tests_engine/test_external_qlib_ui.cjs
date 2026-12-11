'use strict';

// Exercise the shipped controller, with HTTP projections supplied as test inputs.
// These fixtures do not represent or publish a native Qlib execution result.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../icarus_engine/ascendancy-ui.js'), 'utf8');
const producer = '1'.repeat(40);
const upstream = 'da920b7f954f48ab1bb64117c976710de198373e';

function evidence(overrides = {}) {
  return {
    status: 'PASS', evidence_state: 'VERIFIED_RECEIPT', error_code: null,
    dataset_kind: 'synthetic', evidence_kind: 'SYNTHETIC_INTEROPERABILITY',
    native_runtime_executed: true, structural_binary_parity: true,
    model_trained: true, model_approved: false, forecasting_validated: false,
    market_validated: false, execution_authorized: false,
    production_decision_authorized: false, authority_granted: 'NONE',
    freshness: 'FRESH', age_seconds: 60, created_at_utc: '2026-12-10T01:59:00Z',
    fixture_id: 'icarus-qlib-synthetic-bars-v1', rows: 24, train_rows: 16, test_rows: 8,
    producer_revision: producer, qlib_revision: upstream, receipt_sha256: 'a'.repeat(64),
    artifact_count: 21, bytes_verified: 4096, ...overrides,
  };
}

function harness(initial) {
  const el = {innerHTML: ''};
  const requests = [];
  let current = initial;
  const context = {
    window: {}, document: {querySelector: () => el}, localStorage: {getItem: () => 'test-token'},
    IcarusClient: {request: async (url, options) => {
      requests.push({url, options});
      assert.equal(options.headers.Authorization, 'Bearer test-token');
      assert.equal(options.cache, 'no-store');
      assert.ok(!options.method || options.method === 'GET');
      if (!url.endsWith('/capabilities')) return {ok: true, json: async () => ({})};
      const observed = current;
      if (typeof observed === 'function') return observed();
      if (observed instanceof Error) throw observed;
      return {ok: true, json: async () => ({provider_count: 23, verified_count: 7,
        providers: [], external_research: {qlib: observed}})};
    }},
  };
  vm.runInNewContext(source, context, {filename: 'ascendancy-ui.js'});
  return {
    load: () => context.window.loadAscendancy(),
    set: value => { current = value; }, requests,
    html: () => el.innerHTML,
    qlib: () => el.innerHTML.match(/<section[^>]*id="nativeQlibEvidence"[\s\S]*?<\/section>/)?.[0] || '',
  };
}

test('native ASCENDANCY renders separately scoped execution, structural parity, source and denied authority', async () => {
  const ui = harness(evidence());
  await ui.load();
  const html = ui.qlib();
  assert.match(html, /Receipt integrity verified/);
  assert.match(html, /SYNTHETIC/);
  assert.match(html, /NATIVE QLIB/);
  assert.match(html, /EXECUTED/);
  assert.match(html, /STRUCTURAL CHECK/);
  assert.match(html, /PARITY CHECKED/);
  assert.match(html, /NOT APPROVED/);
  assert.match(html, /does not validate market forecasting, approve a model, or authorize trading/);
  assert.match(html, /not market-data freshness or this device&#?[^ ]*|not market-data freshness or this device's runtime/);
  assert.match(html, /24 \(16 training \/ 8 test\)/);
  assert.match(html, /Age: 60 seconds/);
  assert.ok(html.includes('https://github.com/reppiks490/Icarus/commit/' + producer));
  assert.ok(html.includes('https://github.com/microsoft/qlib/commit/' + upstream));
  assert.ok(html.includes('a'.repeat(64)));
  assert.equal(ui.requests.length, 15);
  assert.equal(ui.requests.filter(request => request.url.endsWith('/capabilities')).length, 1);
  assert.ok(ui.requests.every(request => request.url.startsWith('/api/')));
  assert.match(ui.html(), /CAPABILITY TRUTH/);
  assert.match(ui.html(), /PROVIDERS/);
});

test('stale receipt retains historical execution without claiming freshness', async () => {
  const ui = harness(evidence({freshness: 'STALE', age_seconds: 90000}));
  await ui.load();
  assert.match(ui.qlib(), /Stale receipt — historical execution only/);
  assert.doesNotMatch(ui.qlib(), /Recent receipt/);
  assert.match(ui.qlib(), /Receipt integrity verified/);
  assert.match(ui.qlib(), /NOT APPROVED/);
});

test('Qlib status grid reserves readable tile width without changing other native panels', async () => {
  const ui = harness(evidence());
  await ui.load();
  const panel = ui.qlib();
  const grids = [...panel.matchAll(/<div\b[^>]*data-qlib-status-tiles="true"[^>]*>/g)];
  assert.equal(grids.length, 1);
  const style = grids[0][0].match(/style="([^"]+)"/)?.[1] || '';
  assert.match(style, /grid-template-columns:\s*repeat\(auto-fit,\s*minmax\(min\(220px,\s*100%\),\s*1fr\)\)/);
  assert.equal((panel.match(/class="tile"/g) || []).length, 4);
  for (const label of ['SYNTHETIC', 'EXECUTED', 'PARITY CHECKED', 'NOT APPROVED']) {
    assert.ok(panel.includes('<div class="v">' + label + '</div>'));
  }
  // The responsive override belongs only to this evidence panel. The existing
  // provider and native-validation grids retain their own layout contracts.
  const otherPanels = ui.html().replace(panel, '');
  assert.doesNotMatch(otherPanels, /data-qlib-status-tiles|grid-template-columns:repeat\(auto-fit,minmax\(min\(220px/);
  assert.match(otherPanels, /<div class="tiles">/);
});

test('unconfigured, rejected, and failed refresh clear any earlier execution evidence', async () => {
  const ui = harness(evidence());
  await ui.load();
  assert.match(ui.qlib(), /Receipt integrity verified/);
  ui.set({status: 'REJECTED', error_code: 'RECEIPT_DIGEST_MISMATCH'});
  await ui.load();
  assert.match(ui.qlib(), /Native Qlib receipt rejected/);
  assert.match(ui.qlib(), /RECEIPT_DIGEST_MISMATCH/);
  assert.doesNotMatch(ui.qlib(), /Receipt integrity verified|>EXECUTED</);
  ui.set({status: 'NOT_CONFIGURED'});
  await ui.load();
  assert.match(ui.qlib(), /No native Qlib receipt configured/);
  assert.doesNotMatch(ui.qlib(), /RECEIPT_DIGEST_MISMATCH|>EXECUTED</);
  ui.set({status: 'CONFIGURATION_ERROR'});
  await ui.load();
  assert.match(ui.qlib(), /configuration is incomplete/);
  ui.set(new Error('capability fetch failed'));
  await ui.load();
  assert.equal(ui.qlib(), '');
  assert.match(ui.html(), /capability state did not load/);
  assert.doesNotMatch(ui.html(), /Receipt integrity verified/);
});

test('structural-only, unknown, coercible booleans, and authority escalation never render native success', async () => {
  for (const override of [
    {native_runtime_executed: false}, {native_runtime_executed: 'true'},
    {structural_binary_parity: false}, {model_trained: 1}, {model_approved: true},
    {forecasting_validated: true}, {market_validated: true}, {execution_authorized: true},
    {production_decision_authorized: true}, {authority_granted: 'LIVE'},
    {dataset_kind: 'market'}, {evidence_kind: 'STRUCTURAL_PARITY'}, {evidence_state: 'UNAVAILABLE'},
  ]) {
    const ui = harness(evidence(override));
    await ui.load();
    assert.match(ui.qlib(), /Native Qlib evidence unavailable/);
    assert.doesNotMatch(ui.qlib(), /Receipt integrity verified|>EXECUTED</);
  }
});

test('untrusted text is escaped and source URLs cannot be supplied by receipt text', async () => {
  const payload = '<img src=x onerror="bad()"><script>bad()</script>';
  const ui = harness(evidence({fixture_id: payload, created_at_utc: payload,
    rows: payload, receipt_sha256: payload, producer_revision: 'javascript:bad()',
    qlib_revision: payload, producer_repository: 'evil.invalid'}));
  await ui.load();
  assert.ok(ui.qlib().includes('&lt;img src=x onerror=&quot;bad()&quot;&gt;'));
  assert.doesNotMatch(ui.qlib(), /<img|<script|javascript:|href=|evil.invalid/);
  assert.match(ui.qlib(), /Icarus producer: unavailable/);
  assert.match(ui.qlib(), /Qlib source: unavailable/);
  ui.set({status: 'REJECTED', error_code: payload});
  await ui.load();
  assert.ok(ui.qlib().includes('&lt;script&gt;bad()&lt;/script&gt;'));
  assert.doesNotMatch(ui.qlib(), /<img|<script/);
});

test('out-of-order refresh cannot restore older verified evidence after a rejection', async () => {
  let release;
  const pending = new Promise(resolve => { release = resolve; });
  const ui = harness(() => pending);
  const older = ui.load();
  ui.set({status: 'REJECTED', error_code: 'ARTIFACT_DIGEST_MISMATCH'});
  await ui.load();
  release({ok: true, json: async () => ({external_research: {qlib: evidence()}})});
  await older;
  assert.match(ui.qlib(), /ARTIFACT_DIGEST_MISMATCH/);
  assert.doesNotMatch(ui.qlib(), /Receipt integrity verified|>EXECUTED</);
});
