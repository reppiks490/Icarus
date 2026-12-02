/* Node harness for PEPE ASCENSION: sprite geometry, frame budget, lifecycle.
 *
 * A stub 2D context records every call, so the renderer is exercised without a
 * browser and every coordinate can be checked for finiteness.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const EXPECTED = [
  'idle', 'deep_reasoning', 'terminal_execution', 'debugging', 'scientific_research',
  'collaboration', 'skill_acquisition', 'remote_computation', 'frustration', 'breakthrough'
];

const failures = [];
function check(condition, message) {
  if (!condition) failures.push(message);
}

const sandbox = {
  console: console,
  Math: Math,
  Date: Date,
  isFinite: isFinite,
  performance: { now: () => 0 },
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
sandbox.devicePixelRatio = 3;
vm.createContext(sandbox);
for (const file of ['icarus_engine/pepe-sprites.js', 'icarus_engine/pepe-ascension.js']) {
  vm.runInContext(fs.readFileSync(path.join(ROOT, file), 'utf8'), sandbox, { filename: file });
}

const sprites = sandbox.IcarusPepeSprites;
const factory = sandbox.IcarusPepeRenderer;
check(!!sprites, 'IcarusPepeSprites did not load');
check(!!factory && typeof factory.create === 'function', 'IcarusPepeRenderer.create missing');

function makeContext() {
  const target = Object.create(null);
  target.__calls = [];
  target.__numbers = [];
  return new Proxy(target, {
    get(object, property) {
      if (property in object) return object[property];
      return function () {
        object.__calls.push(property);
        for (let i = 0; i < arguments.length; i += 1) {
          if (typeof arguments[i] === 'number') object.__numbers.push(arguments[i]);
        }
      };
    },
    set(object, property, value) {
      object[property] = value;
      if (typeof value === 'number') object.__numbers.push(value);
      return true;
    }
  });
}

/* ── geometry: every behaviour, three phases, all coordinates finite ───── */
const keys = Object.keys(sprites.BEHAVIORS);
check(keys.length === EXPECTED.length, 'behaviour count ' + keys.length + ' != ' + EXPECTED.length);
for (const id of EXPECTED) check(keys.indexOf(id) >= 0, 'missing behaviour ' + id);

let totalOps = 0;
for (const id of EXPECTED) {
  for (const t of [0, 1.234, 2.5, 4.2]) {
    const ctx = makeContext();
    const drew = sprites.draw(ctx, { behavior: id, intensity: 0.9, rank: 6, t: t });
    check(drew === true, 'draw returned false for ' + id);
    check(ctx.__calls.length > 20, id + ' drew too little (' + ctx.__calls.length + ' ops)');
    for (const number of ctx.__numbers) {
      check(isFinite(number), id + ' produced non-finite coordinate ' + number);
    }
    totalOps += ctx.__calls.length;
  }
}

/* Rank accessories must actually change the drawing. */
const plain = makeContext();
const ascended = makeContext();
sprites.draw(plain, { behavior: 'idle', intensity: 0.2, rank: 0, t: 0 });
sprites.draw(ascended, { behavior: 'idle', intensity: 0.2, rank: 6, t: 0 });
check(ascended.__calls.length > plain.__calls.length, 'rank 6 draws no extra accessories');

/* Every rank must change the drawing, not just the top one. */
let previousRankOps = 0;
for (let rank = 0; rank <= 6; rank += 1) {
  const ranked = makeContext();
  sprites.draw(ranked, { behavior: 'idle', intensity: 0.2, rank: rank, t: 0 });
  check(ranked.__calls.length > previousRankOps,
    'rank ' + rank + ' has no accessory beyond rank ' + (rank - 1));
  previousRankOps = ranked.__calls.length;
}

/* Unknown behaviour must degrade to idle, never throw. */
const unknown = makeContext();
check(sprites.draw(unknown, { behavior: 'not-a-behaviour', t: 0 }) === true, 'unknown behaviour threw');
check(sprites.draw(null, { behavior: 'idle', t: 0 }) === false, 'null context must return false');

/* ── renderer: DPR cap, 30 fps budget, stop/destroy, reduced motion ───── */
function makeCanvas() {
  return { width: 0, height: 0, style: {}, getContext: () => makeContext() };
}

let queue = [];
let clock = 0;
const raf = (callback) => { queue.push(callback); return queue.length; };
const cancel = () => { queue = []; };

const canvas = makeCanvas();
const renderer = factory.create(canvas, { size: 100, raf: raf, cancel: cancel });
check(renderer.ok === true, 'renderer failed to initialise');
check(canvas.width === 150, 'DPR cap not applied: width ' + canvas.width);
check(canvas.height === 150, 'DPR cap not applied: height ' + canvas.height);

renderer.setState({
  behavior: { id: 'breakthrough', intensity: 0.9, mood: 'triumphant' },
  rank: { index: 4, label: 'Architect' }
});
renderer.pulse({ behavior: 'frustration', intensity: 0.7 });
renderer.start();
check(renderer.stats().running === true, 'renderer did not start');
check(queue.length === 1, 'start must schedule exactly one frame');

for (let frame = 0; frame < 31; frame += 1) {
  clock += 1000 / 30;
  const pending = queue.shift();
  check(typeof pending === 'function', 'frame ' + frame + ' was not scheduled');
  if (pending) pending(clock);
}
const produced = renderer.stats().frames;
check(produced >= 28 && produced <= 32, 'frame budget off: ' + produced + ' frames for 31 ticks');

renderer.stop();
const afterStop = renderer.stats().frames;
const trailing = queue.shift();
if (trailing) trailing(clock + 100);
check(renderer.stats().frames === afterStop, 'frames continued after stop');
check(renderer.stats().running === false, 'running flag stuck after stop');

renderer.destroy();
check(renderer.stats().running === false, 'destroy left the loop running');

/* Reduced motion: one frame, never a loop. */
const stillCanvas = makeCanvas();
const still = factory.create(stillCanvas, { size: 80, raf: raf, cancel: cancel, reducedMotion: true });
still.setState({ behavior: { id: 'deep_reasoning', intensity: 0.6 }, rank: { index: 1 } });
still.start();
check(still.stats().running === false, 'reduced motion must not start a loop');
check(still.stats().frames >= 1, 'reduced motion must still paint');

/* Leaving still mode resumes only a renderer that was explicitly started. */
const resume = factory.create(makeCanvas(), { size: 80, raf: raf, cancel: cancel, reducedMotion: true });
resume.start();
resume.setReducedMotion(false);
check(resume.stats().running === true, 'leaving still mode must resume a linked renderer');
resume.destroy();

/* An explicit stop is the owner's intent: a media change cannot restart it. */
const dormant = factory.create(makeCanvas(), { size: 80, raf: raf, cancel: cancel });
dormant.stop();
dormant.setReducedMotion(true);
dormant.setReducedMotion(false);
check(dormant.stats().running === false, 'motion change restarted an explicitly stopped renderer');
dormant.start();
check(dormant.stats().running === true, 'explicit start after a motion change must run');
dormant.destroy();

/* No canvas context: degrade quietly. */
const broken = factory.create({ width: 0, height: 0, getContext: () => null }, {});
check(broken.ok === false, 'missing context must report ok:false');
check(broken.frame() === false, 'missing context frame must return false');
/* The degraded renderer is still a renderer: the panel calls the full API on
   it (fabric reset, motion setting), so every method must exist. */
let degradedError = null;
try {
  broken.clear();
  broken.setReducedMotion(true);
  broken.pulse({ behavior: 'idle' });
  broken.start();
  broken.stop();
} catch (error) { degradedError = error; }
check(!degradedError, 'degraded renderer threw: ' + degradedError);
check(broken.stats().queued === 0, 'degraded renderer must report an empty queue');

/* ── cues: a burst plays in order, one at a time, then drains ─────────── */
const cueRenderer = factory.create(makeCanvas(), { size: 80, raf: raf, cancel: cancel });
cueRenderer.pulse({ behavior: 'deep_reasoning' });
cueRenderer.pulse({ behavior: 'debugging' });
cueRenderer.pulse({ behavior: 'breakthrough' });
const sequence = [];
for (const moment of [0, 1500, 3000, 4500]) {
  cueRenderer.frame(moment);
  sequence.push(cueRenderer.stats().cue);
}
check(JSON.stringify(sequence) === JSON.stringify(['deep_reasoning', 'debugging', 'breakthrough', null]),
  'cue order/expiry wrong: ' + JSON.stringify(sequence));
check(cueRenderer.pulse({ behavior: 'not-a-behaviour' }) === false, 'unknown cue must be rejected');
cueRenderer.destroy();

/* A deep burst must be retained, not spliced away. */
const burst = factory.create(makeCanvas(), { size: 80, raf: raf, cancel: cancel });
for (let i = 0; i < 20; i += 1) burst.pulse({ behavior: i % 2 ? 'debugging' : 'terminal_execution' });
check(burst.stats().queued === 20, 'burst dropped cues: ' + burst.stats().queued);
burst.destroy();

/* Still mode: no loop, so it must drain, paint the newest cue and leave the
   queue empty (polling stops at 16 queued cues). */
const stillBurst = factory.create(makeCanvas(), { size: 80, raf: raf, cancel: cancel, reducedMotion: true });
for (let i = 0; i < 30; i += 1) stillBurst.pulse({ behavior: i % 2 ? 'debugging' : 'terminal_execution' });
const stillStats = stillBurst.stats();
check(stillStats.queued === 0, 'still mode left cues queued: ' + stillStats.queued);
check(stillStats.cue === 'debugging', 'still mode did not paint the newest cue: ' + stillStats.cue);
check(stillStats.running === false, 'still mode must not start a loop');
check(stillStats.frames > 0, 'still mode never painted a frame');
stillBurst.destroy();

/* ── transport: cursor, identity, backpressure, response ordering ──────── */
(async function () {
  const make = sandbox.IcarusPepeTransport && sandbox.IcarusPepeTransport.create;
  check(typeof make === 'function', 'IcarusPepeTransport.create missing');
  const flush = () => new Promise((resolve) => setImmediate(resolve));

  if (typeof make === 'function') {
    const events = [];
    const statuses = [];
    const calls = [];
    const waits = [];
    let allow = true;
    const transport = make({
      fetch: function (url, init) {
        calls.push({ url: url, init: init });
        return new Promise(function (resolve, reject) { waits.push({ resolve: resolve, reject: reject }); });
      },
      canPoll: function () { return allow; },
      token: function () { return 'api-owner'; },
      onSnapshot: function (snapshot, cues, restarted, unavailable, booting) {
        events.push({
          snapshot: snapshot, cues: cues, restarted: restarted,
          unavailable: unavailable, booting: booting
        });
      },
      onStatus: function (text) { statuses.push(text); }
    });

    function settle(body, options) {
      const waiter = waits.shift();
      check(!!waiter, 'no request was waiting');
      if (waiter) {
        waiter.resolve({
          ok: !options || options.ok !== false,
          status: (options && options.status) || 200,
          json: function () { return Promise.resolve(body); }
        });
      }
    }

    check(transport.poll() === false, 'transport polled while inactive');
    transport.setActive(true);
    check(transport.poll() === true, 'transport refused an active poll');
    check(calls.length === 1 && /after=0$/.test(calls[0].url), 'first poll must start at 0: ' + (calls[0] || {}).url);
    check(calls[0].init.headers.Authorization === 'Bearer api-owner', 'poll must carry the workspace token');
    settle({
      fabric_id: 'f1', cursor: 5000, cue_cursor: 8, pending: true,
      cues: [{ behavior: 'debugging' }],
      available: true, behavior: { id: 'debugging', label: 'Debugging', intensity: 0.6 },
      rank: { index: 0, label: 'Hatchling' }, counters: { events: 5000 }
    });
    await flush();
    check(events.length === 1 && events[0].cues.length === 0, 'first link must not replay history cues');
    check(events[0].booting === true, 'first snapshot must be marked as the bootstrap');
    check(transport.state().cursor === 5000, 'first link must start at the fabric head');
    check(transport.state().restarts === 0, 'bootstrap is not a restart');
    const restartsAfterBootstrap = transport.state().restarts;

    check(transport.poll() === true, 'transport refused the resume poll');
    check(/after=5000$/.test(calls[1].url), 'resume poll used the wrong cursor: ' + calls[1].url);
    settle({
      fabric_id: 'f1', cursor: 5001, cue_cursor: 5001,
      cues: [{ behavior: 'breakthrough' }, { behavior: 'idle' }],
      available: true, behavior: { id: 'breakthrough', label: 'Verified breakthrough', intensity: 0.9 },
      rank: { index: 1, label: 'Scout' }, counters: { events: 5001 }
    });
    await flush();
    check(events.length === 2 && events[1].cues.length === 2, 'burst cues were not delivered');
    check(transport.state().cursor === 5001, 'cursor did not follow a multi-cue window');

    allow = false;
    check(transport.poll() === false, 'backpressure must stop polling');
    allow = true;

    /* An empty generation is "not established yet", not a replacement. */
    transport.accept({
      fabric_id: '', cursor: 5001, cue_cursor: 5001, cues: [], available: true,
      behavior: { id: 'idle', label: 'Idle' }, rank: { index: 0 }, counters: {}
    });
    check(events[events.length - 1].restarted === false, 'an empty generation must not restart');
    check(transport.state().fabricId === 'f1', 'an empty generation must not clear the known fabric');

    /* Appending extends the same fabric and still delivers its cue. */
    transport.accept({
      fabric_id: 'f1', cursor: 5002, cue_cursor: 5002, cues: [{ behavior: 'terminal_execution' }],
      available: true, behavior: { id: 'terminal_execution', label: 'Terminal execution' },
      rank: { index: 1 }, counters: { events: 5002 }
    });
    check(events[events.length - 1].restarted === false, 'an append must not restart the companion');
    check(events[events.length - 1].cues.length === 1, 'an appended cue must be delivered');
    check(transport.state().cursor === 5002, 'an append must advance the cursor');
    check(transport.state().restarts === restartsAfterBootstrap, 'an append must not count as a restart');

    /* A transient unreadable fabric keeps the cursor and the last earned state. */
    transport.accept({
      available: false, reason: 'fabric_unreadable', cursor: 0, cue_cursor: 0, cues: [],
      behavior: { id: 'idle', label: 'Idle' }, rank: { index: 0 }, counters: {}
    });
    check(transport.state().cursor === 5002, 'unavailable fabric must not rewind the cursor');
    check(events[events.length - 1].restarted === false, 'unavailable fabric must not restart');
    check(events[events.length - 1].unavailable === true, 'unavailable snapshots must be marked for status-only use');
    check(events[events.length - 1].cues.length === 0, 'unavailable snapshots must carry no cues');

    transport.accept({
      fabric_id: 'f2', cursor: 1, cue_cursor: 1, cues: [{ behavior: 'breakthrough' }],
      available: true, behavior: { id: 'idle', label: 'Idle', intensity: 0.2 },
      rank: { index: 0, label: 'Hatchling' }, counters: {}
    });
    check(events[events.length - 1].restarted === true, 'fabric identity change must restart');
    check(events[events.length - 1].cues.length === 0, 'cues from the replaced fabric must be dropped');
    check(transport.state().cursor === 1, 'a restart must adopt the new cursor without replay');
    check(transport.state().restarts === restartsAfterBootstrap + 1, 'a replacement must count as a restart');
    transport.accept({
      fabric_id: 'f2', cursor: 1, cue_cursor: 1, cues: [], available: true,
      behavior: { id: 'idle', label: 'Idle' }, rank: { index: 0 }, counters: {}
    });
    check(transport.state().cursor === 1, 'the new fabric cursor did not advance');

    transport.accept({
      fabric_id: 'f2', cursor: 0, cue_cursor: 0, cues: [], available: true,
      behavior: { id: 'idle', label: 'Idle' }, rank: { index: 0 }, counters: {}
    });
    check(events[events.length - 1].restarted === true, 'cursor regression must restart');
    check(transport.state().restarts === restartsAfterBootstrap + 2, 'a regression must count as a restart');

    /* Responses that land while unlinked are ignored entirely: no delivery,
       no cursor movement and no adopted generation. */
    const beforeLate = events.length;
    transport.poll();
    transport.setActive(false);
    settle({
      fabric_id: 'f3', cursor: 50, cue_cursor: 50, cues: [{ behavior: 'debugging' }], available: true,
      behavior: { id: 'debugging', label: 'Debugging' }, rank: { index: 0 }, counters: {}
    });
    await flush();
    check(events.length === beforeLate, 'an unlinked transport must not deliver or paint');
    check(transport.state().cursor === 0, 'a late snapshot must not move the cursor');
    check(transport.state().fabricId === 'f2', 'a late snapshot must not adopt a generation');
    transport.setActive(true);
    transport.accept({
      fabric_id: 'f3', cursor: 50, cue_cursor: 50, cues: [{ behavior: 'debugging' }],
      available: true, behavior: { id: 'debugging', label: 'Debugging' },
      rank: { index: 0 }, counters: {}
    });
    check(events[events.length - 1].restarted === true, 'a fabric replaced while unlinked must restart on relink');
    check(events[events.length - 1].cues.length === 0, 'relink must not replay a pre-unlink queue');
    check(transport.state().cursor === 50, 'relink restart must adopt the new cursor');
    check(transport.state().restarts === restartsAfterBootstrap + 3, 'relink must count as a restart');

    /* A same-id replacement is signalled by the server's reset flag. */
    transport.accept({
      fabric_id: 'f3', reset: true, cursor: 51, cue_cursor: 51,
      cues: [{ behavior: 'debugging' }], available: true,
      behavior: { id: 'debugging', label: 'Debugging' }, rank: { index: 0 }, counters: {}
    });
    check(events[events.length - 1].restarted === true, 'an explicit reset must restart');
    check(events[events.length - 1].cues.length === 0, 'an explicit reset must drop cues');
    check(transport.state().cursor === 51, 'an explicit reset must adopt the snapshot cursor');
    check(transport.state().restarts === restartsAfterBootstrap + 4, 'a reset must count as a restart');

    /* A request begun before unlink must be invalidated even if the owner
       relinks before it resolves. */
    const raceBefore = events.length;
    transport.poll();
    transport.setActive(false);
    transport.setActive(true);
    settle({
      fabric_id: 'f3', cursor: 99, cue_cursor: 99, cues: [{ behavior: 'debugging' }], available: true,
      behavior: { id: 'debugging', label: 'Debugging' }, rank: { index: 0 }, counters: {}
    });
    await flush();
    check(events.length === raceBefore, 'a pre-unlink request must not deliver after a quick relink');
    check(transport.state().cursor === 51, 'an invalidated response must not move the cursor');

    /* A shorter replacement can report a stale cue window beyond its own
       history: the state cursor must win or future appends would be skipped. */
    transport.accept({
      fabric_id: 'f4', reset: true, cursor: 3, cue_cursor: 100, cues: [],
      available: true, behavior: { id: 'idle', label: 'Idle' },
      rank: { index: 0 }, counters: {}
    });
    check(transport.state().cursor === 3, 'restart must adopt the state cursor, not a stale cue cursor');

    /* Emptying a fabric then repopulating it must establish once, not reset
       again on the first new event. */
    transport.accept({
      fabric_id: '', reset: true, cursor: 0, cue_cursor: 0, cues: [], available: true,
      behavior: { id: 'idle', label: 'Idle' }, rank: { index: 0 }, counters: {}
    });
    check(transport.state().fabricId === null, 'an emptied fabric must forget the old generation');
    transport.accept({
      fabric_id: 'f5', cursor: 1, cue_cursor: 1, cues: [{ behavior: 'system' }],
      available: true, behavior: { id: 'terminal_execution', label: 'Terminal execution' },
      rank: { index: 0 }, counters: {}
    });
    check(events[events.length - 1].restarted === false,
      'the first history after an emptied fabric must establish without a second reset');

    transport.poll();
    settle(null, { ok: false, status: 503 });
    await flush();
    check(statuses.indexOf('link refused · 503') >= 0, 'HTTP failure must surface the status: ' + JSON.stringify(statuses));

    transport.poll();
    const rejected = waits.shift();
    check(!!rejected, 'network failure needs an in-flight request');
    if (rejected) rejected.reject(new Error('offline'));
    await flush();
    check(statuses.indexOf('fabric offline') >= 0, 'network failure must surface offline');

    /* A hung request is superseded after the timeout, and only the newest
       response may apply. */
    let fakeNow = 1000;
    const timeoutEvents = [];
    const timeoutWaits = [];
    const timeout = make({
      now: function () { return fakeNow; },
      fetch: function () { return new Promise(function (resolve) { timeoutWaits.push(resolve); }); },
      onSnapshot: function (snapshot) { timeoutEvents.push(snapshot); }
    });
    timeout.setActive(true);
    check(timeout.poll() === true, 'timeout transport did not poll');
    check(timeout.poll() === false, 'a request inside the timeout must keep its slot');
    fakeNow += 15001;
    check(timeout.poll() === true, 'a hung request must eventually be superseded');
    const body = function (cursor) {
      return {
        ok: true, status: 200,
        json: function () {
          return Promise.resolve({
            fabric_id: 't', cursor: cursor, cue_cursor: cursor, cues: [], available: true,
            behavior: { id: 'idle' }, rank: { index: 0 }, counters: {}
          });
        }
      };
    };
    timeoutWaits[0](body(1));
    timeoutWaits[1](body(2));
    await flush();
    check(timeoutEvents.length === 1, 'only the newest timed-out response may apply: ' + timeoutEvents.length);
    check(timeout.state().cursor === 2, 'the superseding response did not advance the cursor');
    timeout.destroy();

    const beforeDestroy = events.length;
    transport.poll();
    transport.destroy();
    settle({
      fabric_id: 'f2', cursor: 11, cue_cursor: 11, cues: [], available: true,
      behavior: { id: 'idle', label: 'Idle' }, rank: { index: 0 }, counters: {}
    });
    await flush();
    check(events.length === beforeDestroy, 'a destroyed transport must not deliver');
    check(transport.state().disposed === true, 'destroy must mark the transport disposed');
  }

  if (failures.length) {
    console.error('PEPE HARNESS FAILED');
    for (const failure of failures) console.error(' - ' + failure);
    process.exit(1);
  }
  console.log(JSON.stringify({
    ok: true,
    behaviors: keys.length,
    behavior_ids: keys,
    behavior_labels: Object.fromEntries(keys.map((id) => [id, sprites.BEHAVIORS[id].label])),
    moods: Object.keys(sprites.MOODS),
    behaviors_checked: EXPECTED.length,
    draw_ops: totalOps,
    frames: produced,
    dpr_width: canvas.width
  }));
})().catch(function (error) {
  console.error('PEPE HARNESS CRASHED');
  console.error(error && error.stack || error);
  process.exit(1);
});
