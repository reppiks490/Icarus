'use strict';

const assert = require('node:assert/strict');
const { test } = require('node:test');
const {
  normalizeEngineUrl,
  isAllowedNavigation,
  isExternalWebUrl,
} = require('../src/security');

test('normalizes loopback engine origins', () => {
  assert.equal(normalizeEngineUrl('http://127.0.0.1:8791'), 'http://127.0.0.1:8791');
  assert.equal(normalizeEngineUrl(' http://localhost:8791/ '), 'http://localhost:8791');
  assert.equal(normalizeEngineUrl('https://localhost:9443'), 'https://localhost:9443');
  assert.equal(normalizeEngineUrl('http://[::1]:8791'), 'http://[::1]:8791');
});

test('refuses non-loopback and ambiguous engine URLs', () => {
  assert.throws(() => normalizeEngineUrl('http://192.168.1.20:8791'), /loopback/);
  assert.throws(() => normalizeEngineUrl('http://engine.example.com'), /loopback/);
  assert.throws(() => normalizeEngineUrl('file:///etc/passwd'), /http/);
  assert.throws(() => normalizeEngineUrl('http://user:secret@127.0.0.1:8791'), /credentials/);
  assert.throws(() => normalizeEngineUrl('http://127.0.0.1:8791/admin'), /path/);
  assert.throws(() => normalizeEngineUrl('http://127.0.0.1:8791/?token=x'), /query/);
  assert.throws(() => normalizeEngineUrl(''), /required/);
});

test('navigation stays inside the configured engine origin', () => {
  const base = 'http://127.0.0.1:8791';
  assert.equal(isAllowedNavigation('http://127.0.0.1:8791/#overview', base), true);
  assert.equal(isAllowedNavigation('http://127.0.0.1:8791/api/status', base), true);
  assert.equal(isAllowedNavigation('http://127.0.0.1:8792/', base), false);
  assert.equal(isAllowedNavigation('https://127.0.0.1:8791/', base), false);
  assert.equal(isAllowedNavigation('javascript:alert(1)', base), false);
  assert.equal(isAllowedNavigation('http://127.0.0.1:8791/', ''), false);
});

test('only http and https URLs may leave the shell', () => {
  assert.equal(isExternalWebUrl('https://example.com/docs'), true);
  assert.equal(isExternalWebUrl('http://127.0.0.1:8791/'), true);
  assert.equal(isExternalWebUrl('file:///etc/passwd'), false);
  assert.equal(isExternalWebUrl('javascript:alert(1)'), false);
  assert.equal(isExternalWebUrl('not a url'), false);
});
