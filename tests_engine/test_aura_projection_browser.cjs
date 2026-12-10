// Exercise the actual self-contained export produced from measured native runs.
'use strict';
const assert = require('node:assert/strict');
const {existsSync, mkdirSync} = require('node:fs');
const {pathToFileURL} = require('node:url');
const path = require('node:path');
let chromium;
try { ({chromium} = require('playwright')); }
catch (error) { process.stderr.write('Optional Playwright runtime unavailable: ' + error.message); process.exit(77); }

(async () => {
  const input = process.argv[2], output = process.argv[3];
  assert.ok(input && output, 'Pass the generated HTML path and proof directory.');
  mkdirSync(output, {recursive: true});
  let browser;
  try {
    browser = await chromium.launch({headless: true,
      executablePath: process.env.ICARUS_BROWSER_BINARY || (existsSync('/usr/lib/chromium/chromium') ? '/usr/lib/chromium/chromium' : undefined),
      args: ['--no-sandbox']});
  } catch (error) {
    if (/Executable doesn't exist|browserType.launch:.*not found/.test(String(error))) {
      process.stderr.write('Optional Chromium unavailable: ' + error.message); process.exitCode = 77; return;
    }
    throw error;
  }
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 1080}, reducedMotion: 'reduce'});
    const errors = [], network = [];
    page.on('pageerror', error => errors.push(String(error)));
    page.on('request', request => { if (/^https?:/i.test(request.url())) network.push(request.url()); });
    await page.route(/^https?:/, route => route.abort());
    await page.goto(pathToFileURL(path.resolve(input)).href, {waitUntil: 'load'});
    await page.waitForFunction(() => document.documentElement.dataset.auraReady === 'true');
    assert.equal(await page.locator('#candidate-body tr').count(), 5);
    assert.equal(await page.locator('#snapshot-status').innerText(), 'READY');
    assert.match(await page.locator('header').innerText(), /execution authority: false/i);
    await page.getByLabel('Find a candidate').fill('null_association');
    assert.equal(await page.locator('#candidate-body tr').count(), 1);
    assert.match(await page.locator('#candidate-body').innerText(), /HALTED_FAILED/);
    await page.getByLabel('Find a candidate').fill('');
    await page.getByLabel('Native state', {exact: true}).selectOption('HALTED_FAILED');
    assert.equal(await page.locator('#candidate-body tr').count(), 3);
    await page.getByLabel('Native state', {exact: true}).selectOption('ALL');
    await page.getByLabel('First candidate', {exact: true}).selectOption({label: 'positive_signal'});
    await page.getByLabel('Second candidate', {exact: true}).selectOption({label: 'duplicate_score'});
    const first = await page.locator('#comparison-left').innerText();
    const second = await page.locator('#comparison-right').innerText();
    assert.match(first, /Next stage: OOS/);
    assert.match(first, /WALK_FORWARD[\s\S]*PASS/);
    assert.match(first, /candidate_net_profit/);
    assert.match(second, /ABLATION[\s\S]*FAIL/);
    assert.match(second, /additional_feature_contribution_supported[\s\S]*false/);
    await page.locator('#candidate-body button').first().focus();
    await page.keyboard.press('Enter');
    assert.equal(await page.locator('#compare-left').evaluate(el => el === document.activeElement), true);
    assert.equal(await page.evaluate(() => globalThis.auraInjected), undefined);
    assert.equal(await page.locator('img').count(), 0);
    assert.equal(await page.locator('script[src],link[href],form').count(), 0);
    await page.screenshot({path: path.join(output, 'aura-desktop.png')});
    await page.setViewportSize({width: 390, height: 844});
    await page.evaluate(() => scrollTo(0, 0));
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
    await page.screenshot({path: path.join(output, 'aura-mobile.png')});
    assert.deepEqual(errors, []);
    assert.deepEqual(network, []);
    process.stdout.write(JSON.stringify({candidate_count: 5, network_requests: network.length,
      errors, comparison_verified: true, keyboard_inspection_verified: true, script_injection_executed: false,
      desktop_screenshot: 'aura-desktop.png', mobile_screenshot: 'aura-mobile.png'}));
  } finally { await browser.close(); }
})().catch(error => { process.stderr.write(error.stack + '\n'); process.exitCode = 1; });
