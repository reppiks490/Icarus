'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { projectEvidenceAdmission, fingerprintObservation } = require('../icarus_engine/evidence-admission.js');

const observation = (delta = {}) => ({
  version: 'icarus-observation-v1',
  workspace: 'Main',
  engine_epoch: 'engine-12',
  configuration_sha256: 'a'.repeat(64),
  session_scope_sha256: 'b'.repeat(64),
  cursor_ms: 5000,
  equity_observation_sha256: 'c'.repeat(64),
  ...delta,
});
const validVerdict = async (obs = observation()) => ({
  status: 'LINKED_RESEARCH_ONLY',
  observation_sha256: await fingerprintObservation(obs),
  research_receipt_sha256: 'd'.repeat(64),
  research_repo: 'reppiks490/Icarus',
  research_commit: 'e'.repeat(40),
  decision_id: 'synthetic_case_1',
  evidence_grade: 'SYNTHETIC_FIXTURE',
  execution_authorized: false,
  production_decision_authorized: false,
});

test('canonical digest matches node crypto and ignores object insertion order', async () => {
  const obs = observation();
  const reversed = Object.fromEntries(Object.entries(obs).reverse());
  const canonical = JSON.stringify(Object.fromEntries(Object.entries(obs).sort(([a],[b]) => a < b ? -1 : a > b ? 1 : 0)));
  const expected = crypto.createHash('sha256').update(canonical).digest('hex');
  assert.equal(await fingerprintObservation(obs), expected);
  assert.equal(await fingerprintObservation(reversed), expected);
  assert.notEqual(await fingerprintObservation(observation({ cursor_ms: 5001 })), expected);
});

test('default unlinked observation is not execution authority', async () => {
  const x = await projectEvidenceAdmission(observation());
  assert.equal(x.status, 'UNLINKED_OBSERVATION');
  assert.equal(x.execution_authorized, false);
  assert.equal(x.production_decision_authorized, false);
  assert.equal(Object.hasOwn(x, 'research_receipt_sha256'), false);
});

test('server-admitted read-only match projects a research label', async () => {
  const obs = observation();
  const x = await projectEvidenceAdmission(obs, await validVerdict(obs));
  assert.equal(x.status, 'LINKED_RESEARCH_ONLY');
  assert.equal(x.research_receipt_sha256, 'd'.repeat(64));
  assert.equal(x.evidence_grade, 'SYNTHETIC_FIXTURE');
  assert.equal(x.execution_authorized, false);
  assert.equal(x.production_decision_authorized, false);
});

test('changed workspace, epoch, config, session, cursor and equity cannot replay a verdict', async () => {
  const v = await validVerdict();
  for (const delta of [
    { workspace: 'CC1' }, { engine_epoch: 'engine-13' },
    { configuration_sha256: 'f'.repeat(64) },
    { session_scope_sha256: 'f'.repeat(64) },
    { cursor_ms: 5001 },
    { equity_observation_sha256: 'f'.repeat(64) },
  ]) {
    const x = await projectEvidenceAdmission(observation(delta), v);
    assert.equal(x.status, 'STALE_SERVER_VERDICT');
    assert.equal(Object.hasOwn(x, 'research_receipt_sha256'), false);
  }
});

test('browser cannot promote a claim without a linked backend verdict', async () => {
  const v = await validVerdict();
  for (const status of ['UNVERIFIED_CANDIDATE', 'EXPIRED_CLAIM', 'INVALID_CLAIM', 'UNLINKED_OBSERVATION', 'TRADING_AUTHORIZED']) {
    const x = await projectEvidenceAdmission(observation(), { ...v, status });
    assert.equal(x.status, 'UNLINKED_OBSERVATION');
  }
});

test('malformed, authority-claiming and future schema verdicts fail closed', async () => {
  const v = await validVerdict();
  for (const bad of [
    { ...v, execution_authorized: true },
    { ...v, production_decision_authorized: true },
    { ...v, evidence_grade: 'PRODUCTION_VALIDATED' },
    { ...v, research_receipt_sha256: 'x' },
    { ...v, research_repo: 'unknown/repo' },
    { ...v, research_commit: 'bad' },
    { ...v, decision_id: '../oops' },
    { ...v, added: 'unrecognized' },
  ]) {
    const x = await projectEvidenceAdmission(observation(), bad);
    assert.equal(x.status, 'UNLINKED_OBSERVATION');
  }
});

test('invalid observation or missing crypto cannot yield linked display', async () => {
  const v = await validVerdict();
  for (const bad of [null, [], observation({ cursor_ms: true }), observation({ workspace: 'CC9' }), observation({ added: 'x' })]) {
    assert.equal((await projectEvidenceAdmission(bad, v)).status, 'INVALID_OBSERVATION');
  }
  const descriptor = Object.getOwnPropertyDescriptor(globalThis, 'crypto');
  try {
    Object.defineProperty(globalThis, 'crypto', { configurable: true, value: undefined });
    assert.equal((await projectEvidenceAdmission(observation(), v)).status, 'UNLINKED_OBSERVATION');
  } finally {
    if (descriptor) Object.defineProperty(globalThis, 'crypto', descriptor);
  }
});

const { createEvidenceAdmissionSession } = require('../icarus_engine/evidence-admission.js');

function deferred() {
  let resolve, reject;
  const promise = new Promise((a, b) => { resolve = a; reject = b; });
  return { promise, resolve, reject };
}

test('session clears prior link immediately and rejects out-of-order older response', async () => {
  const a = deferred(), b = deferred(), changes = [];
  let count = 0;
  const session = createEvidenceAdmissionSession(
    () => ++count === 1 ? a.promise : b.promise,
    state => changes.push(state.status)
  );
  const firstObservation = observation();
  const secondObservation = observation({ workspace: 'CC1' });
  const older = session.select(firstObservation);
  const newer = session.select(secondObservation);
  b.resolve(await validVerdict(secondObservation));
  assert.equal((await newer).status, 'LINKED_RESEARCH_ONLY');
  a.resolve(await validVerdict(firstObservation));
  assert.equal((await older).status, 'STALE_REQUEST');
  assert.deepEqual(changes, ['UNLINKED_OBSERVATION', 'UNLINKED_OBSERVATION', 'LINKED_RESEARCH_ONLY']);
});

test('session invalidation prevents a late result even with same observation bytes', async () => {
  const pending = deferred(), changes = [];
  const session = createEvidenceAdmissionSession(() => pending.promise, state => changes.push(state.status));
  const result = session.select(observation());
  session.invalidate();
  pending.resolve(await validVerdict());
  assert.equal((await result).status, 'STALE_REQUEST');
  assert.deepEqual(changes, ['UNLINKED_OBSERVATION', 'UNLINKED_OBSERVATION']);
});

test('session never calls backend for invalid observations, and rejects backend errors', async () => {
  let requests = 0;
  const changes = [];
  const session = createEvidenceAdmissionSession(async () => { requests++; throw new Error('private backend response'); },
    state => changes.push(state));
  assert.equal((await session.select(observation({workspace: 'CC5'}))).status, 'INVALID_OBSERVATION');
  assert.equal(requests, 0);
  assert.equal((await session.select(observation())).status, 'UNLINKED_OBSERVATION');
  assert.equal(requests, 1);
  assert.equal(changes.some(x => JSON.stringify(x).includes('private backend response')), false);
});

test('session closing prevents late callback and future requests', async () => {
  const pending = deferred(), changes = [];
  let requests = 0;
  const session = createEvidenceAdmissionSession(() => {requests++; return pending.promise;},
    state => changes.push(state.status));
  const beforeClose = session.select(observation());
  session.close();
  pending.resolve(await validVerdict());
  assert.equal((await beforeClose).status, 'STALE_REQUEST');
  assert.equal((await session.select(observation())).status, 'SESSION_CLOSED');
  assert.equal(requests, 1);
  assert.deepEqual(changes, ['UNLINKED_OBSERVATION', 'UNLINKED_OBSERVATION']);
});

test('session ignores response when original observation object changes during request', async () => {
  const pending = deferred();
  const states = [];
  const session = createEvidenceAdmissionSession(() => pending.promise, value => states.push(value.status));
  const original = observation();
  const wait = session.select(original);
  original.workspace = 'CC1';
  pending.resolve(await validVerdict(original));
  const result = await wait;
  assert.equal(result.status, 'STALE_REQUEST');
  assert.deepEqual(states, ['UNLINKED_OBSERVATION']);
});
