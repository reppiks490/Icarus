/* PEPE ASCENSION — bounded renderer + optional companion panel.
 *
 * Three layers:
 *   IcarusPepeRenderer  pure canvas loop, no DOM beyond the canvas it is given
 *                       (so a Node harness can drive it with a stub context).
 *   IcarusPepeTransport cursor/identity/backpressure, no DOM and no timers.
 *   IcarusPepe          mounts the small companion on the main dashboard.
 *
 * Budgets mirror the existing ICARUS world renderer: one requestAnimationFrame
 * loop capped at 30 fps, device pixel ratio capped at 1.5, one preallocated
 * frame-state object (no per-frame allocation), canvas work stops when the tab is hidden or the panel is off
 * screen, and reduced-motion draws a single frame per state change. The
 * companion is dormant until the owner links it, so a default dashboard makes
 * no extra network request.
 */
(function (global) {
  'use strict';

  var VERSION = '1.0.0';
  var FRAME_MS = 1000 / 30;
  var CUE_MS = 1400;

  function nowMs() {
    return (global.performance && global.performance.now) ? global.performance.now() : Date.now();
  }

  /* ── renderer ─────────────────────────────────────────────────────────── */
  function createRenderer(canvas, options) {
    var opts = options || {};
    var ctx = canvas && canvas.getContext ? canvas.getContext('2d') : null;
    if (!ctx || !global.IcarusPepeSprites) {
      return {
        ok: false,
        setState: function () {}, pulse: function () {}, frame: function () { return false; },
        start: function () {}, stop: function () {}, clear: function () {},
        setReducedMotion: function () {}, destroy: function () {},
        stats: function () { return { frames: 0, running: false, ok: false, queued: 0, cue: null }; }
      };
    }
    var sprites = global.IcarusPepeSprites;
    var size = opts.size || 160;
    var dpr = Math.min(global.devicePixelRatio || 1, 1.5);
    var reduce = !!opts.reducedMotion;
    var raf = opts.raf || global.requestAnimationFrame;
    var cancel = opts.cancel || global.cancelAnimationFrame;
    var state = { behavior: 'idle', mood: 'calm', intensity: 0.2, rank: 0, t: 0 };
    var frameState = { behavior: 'idle', mood: 'calm', intensity: 0.2, rank: 0, t: 0 };
    var queue = [];
    var cue = null;
    var wanted = false;
    var running = false;
    var handle = 0;
    var last = 0;
    var acc = 0;
    var frames = 0;

    function resize() {
      canvas.width = Math.max(1, Math.round(size * dpr));
      canvas.height = Math.max(1, Math.round(size * dpr));
      /* Height stays automatic so the mobile panel can cap the width without
         squashing the sprite: the attribute ratio keeps it square. */
      if (canvas.style) { canvas.style.width = size + 'px'; canvas.style.height = 'auto'; }
    }

    function paint(moment) {
      if (cue && moment >= cue.until) cue = null;
      if (!cue && queue.length) { cue = queue.shift(); cue.until = moment + CUE_MS; }
      var active = cue;
      frameState.behavior = active ? active.behavior : state.behavior;
      frameState.mood = state.mood;
      frameState.intensity = active ? active.intensity : state.intensity;
      frameState.rank = state.rank;
      frameState.t = moment / 1000;
      ctx.setTransform(canvas.width, 0, 0, canvas.height, 0, 0);
      sprites.draw(ctx, frameState);
      frames += 1;
    }

    function tick(moment) {
      handle = 0;
      if (!running) return;
      var delta = last ? Math.min(250, moment - last) : FRAME_MS;
      last = moment;
      acc += delta;
      if (acc >= FRAME_MS - 1) { acc = 0; paint(moment); }
      handle = raf(tick);
    }

    /* `wanted` is the owner's intent; `running` is the actual loop. A motion
       change may pause the loop without forgetting that the panel is linked,
       and an explicit stop must never be overridden by a media change. */
    function begin() {
      running = true;
      last = 0;
      acc = 0;
      handle = raf(tick);
    }

    function start() {
      wanted = true;
      if (reduce || typeof raf !== 'function') { paint(nowMs()); return; }
      if (!running) begin();
    }

    function stop() {
      wanted = false;
      running = false;
      if (handle && typeof cancel === 'function') cancel(handle);
      handle = 0;
    }

    resize();
    return {
      ok: true,
      setState: function (snapshot) {
        if (!snapshot) return;
        var behavior = snapshot.behavior;
        if (behavior && typeof behavior === 'object') {
          if (behavior.id && sprites.BEHAVIORS[behavior.id]) state.behavior = behavior.id;
          if (typeof behavior.intensity === 'number') state.intensity = behavior.intensity;
          if (behavior.mood) state.mood = behavior.mood;
        } else if (typeof behavior === 'string' && sprites.BEHAVIORS[behavior]) {
          state.behavior = behavior;
        }
        if (snapshot.rank && typeof snapshot.rank.index === 'number') state.rank = snapshot.rank.index;
        if (reduce) paint(nowMs());
      },
      /* Each cue plays for CUE_MS in arrival order: a burst can no longer
         collapse into whichever event happened to be last in the poll. */
      pulse: function (event) {
        if (!event || !sprites.BEHAVIORS[event.behavior]) return false;
        queue.push({
          behavior: event.behavior,
          intensity: typeof event.intensity === 'number' ? event.intensity : 0.8
        });
        if (reduce) {
          /* No loop runs in still mode: collapse to the newest cue and paint
             once, so the panel never freezes and polling never starves. */
          while (queue.length) cue = queue.shift();
          if (cue) cue.until = Infinity;
          paint(nowMs());
        }
        return true;
      },
      frame: function (moment) { paint(typeof moment === 'number' ? moment : nowMs()); return true; },
      start: start,
      stop: stop,
      /* Drop pending cues: used only when the fabric behind the cursor was
         replaced, so old cues are not replayed over a new history. */
      clear: function () { queue.length = 0; cue = null; if (reduce) paint(nowMs()); },
      setReducedMotion: function (flag) {
        flag = !!flag;
        if (flag === reduce) return;
        reduce = flag;
        if (reduce) {
          running = false;
          if (handle && typeof cancel === 'function') cancel(handle);
          handle = 0;
          paint(nowMs());
        } else if (wanted) {
          /* Leaving still mode must not leave a frozen Infinity cue behind. */
          if (cue && !isFinite(cue.until)) cue.until = nowMs() + CUE_MS;
          if (!running) begin();
        }
      },
      destroy: function () { stop(); ctx.setTransform(1, 0, 0, 1, 0, 0); },
      stats: function () {
        return { frames: frames, running: running, ok: true, queued: queue.length, cue: cue ? cue.behavior : null };
      }
    };
  }

  /* ── transport: cursor, fabric identity, backpressure (no DOM) ────────── */
  function createTransport(options) {
    var opts = options || {};
    var endpoint = opts.url || '/api/pepe-ascension';
    var fetchImpl = opts.fetch || null;
    var token = opts.token || function () { return null; };
    var canPoll = opts.canPoll || function () { return true; };
    var onSnapshot = opts.onSnapshot || function () {};
    var onStatus = opts.onStatus || function () {};
    var now = opts.now || function () { return Date.now(); };
    var cursor = 0;
    var fabricId = null;
    var requestId = 0;
    var inFlight = false;
    var startedAt = 0;
    var active = false;
    var disposed = false;
    var bootstrapped = false;
    var restarts = 0;
    var REQUEST_TIMEOUT_MS = 15000;

    function accept(snapshot) {
      if (!snapshot || disposed) return null;
      /* A missing or unreadable fabric says nothing about the history already
         folded: keep the cursor and the last earned state so recovery resumes
         instead of rewinding the panel to Hatchling. */
      if (snapshot.available === false) {
        if (active) onSnapshot(snapshot, [], false, true, false);
        return { restarted: false, cues: [], cursor: cursor, unavailable: true };
      }
      /* A response that lands after unlink is stale by definition. Ignoring it
         keeps a dormant panel dormant and stops it adopting a generation the
         owner is no longer watching. */
      if (!active) return { restarted: false, cues: [], cursor: cursor, deferred: true };
      var booting = !bootstrapped;
      /* A fabric that was replaced must replay from zero, even when the new
         history is longer than the old cursor. An empty id means "not yet
         established" (empty fabric), not a replacement. */
      var identity = typeof snapshot.fabric_id === 'string' && snapshot.fabric_id
        ? snapshot.fabric_id : null;
      var switched = identity !== null && fabricId !== null && identity !== fabricId;
      var restarted = !booting && (snapshot.reset === true || switched
        || (typeof snapshot.cursor === 'number' && snapshot.cursor < cursor));
      if (identity !== null) fabricId = identity;
      else if (snapshot.reset === true) fabricId = null;  /* emptied fabric */
      var cues = Array.isArray(snapshot.cues) ? snapshot.cues : [];
      if (booting) {
        /* The first link joins at the head. A long fabric must not replay its
           history at eight cues per poll, so its backlog is skipped once. */
        cursor = typeof snapshot.cursor === 'number' ? snapshot.cursor : 0;
      } else if (restarted) {
        /* Adopt the current state without replaying an abandoned history. Use
           the state cursor, not cue_cursor: a shorter replacement can leave a
           stale cue cursor ahead of the new history and silently skip every
           future append below it. */
        cursor = typeof snapshot.cursor === 'number' ? snapshot.cursor
          : (typeof snapshot.cue_cursor === 'number' ? snapshot.cue_cursor : 0);
      } else {
        /* Advance only past cues actually delivered: an over-cap poll keeps the
           remaining sequences for the next request instead of dropping them. */
        if (typeof snapshot.cue_cursor === 'number') cursor = Math.max(cursor, snapshot.cue_cursor);
        else if (typeof snapshot.cursor === 'number') cursor = Math.max(cursor, snapshot.cursor);
      }
      /* Cues from an abandoned history must never play over the new one. */
      var delivered = booting || restarted ? [] : cues;
      bootstrapped = true;
      if (restarted) restarts += 1;
      onSnapshot(snapshot, delivered, restarted, false, booting);
      return { restarted: restarted, cues: delivered, cursor: cursor, booting: booting };
    }

    function poll() {
      if (!active || disposed || !canPoll()) return false;
      /* A hung request must not lock polling forever: after the timeout a new
         ticket supersedes it, and the late response is ignored. */
      if (inFlight && (now() - startedAt) < REQUEST_TIMEOUT_MS) return false;
      var impl = fetchImpl || global.fetch;
      if (typeof impl !== 'function') return false;
      var headers = { Accept: 'application/json' };
      var value = token();
      if (value) headers.Authorization = 'Bearer ' + value;
      var url = endpoint + '?after=' + encodeURIComponent(String(cursor));
      var ticket = ++requestId;
      inFlight = true;
      startedAt = now();
      var request;
      try {
        request = impl(url, { headers: headers, credentials: 'same-origin' });
      } catch (error) {
        inFlight = false;
        onStatus('fabric offline');
        return false;
      }
      Promise.resolve(request)
        .then(function (response) {
          if (response && response.ok) return response.json();
          if (ticket === requestId && active && !disposed) {
            onStatus('link refused · ' + (response ? response.status : 'error'));
          }
          return null;
        })
        .then(function (body) {
          if (ticket === requestId && body) accept(body);
        })
        .catch(function () {
          if (ticket === requestId && active && !disposed) onStatus('fabric offline');
        })
        .then(function () {
          if (ticket === requestId) inFlight = false;
        });
      return true;
    }

    function setActive(flag) {
      flag = !!flag;
      if (flag === active) return;
      active = flag;
      /* Invalidate work started under the previous link: a response that began
         before unlink must not be delivered if the owner relinks quickly. */
      if (!active) { requestId += 1; inFlight = false; }
    }

    return {
      accept: accept,
      poll: poll,
      setActive: setActive,
      state: function () {
        return {
          cursor: cursor, fabricId: fabricId, requestId: requestId,
          inFlight: inFlight, active: active, disposed: disposed,
          bootstrapped: bootstrapped, restarts: restarts
        };
      },
      destroy: function () { disposed = true; active = false; requestId += 1; inFlight = false; }
    };
  }

  /* ── companion panel (main dashboard only) ────────────────────────────── */
  var STYLE_ID = 'icarus-pepe-style';
  var LINK_KEY = 'icarus-pepe-linked';

  function injectStyle(doc) {
    if (doc.getElementById(STYLE_ID)) return;
    var style = doc.createElement('style');
    style.id = STYLE_ID;
    style.textContent =
      '.icarus-pepe{position:fixed;right:14px;bottom:14px;width:172px;padding:8px 10px 10px;' +
      'border-radius:14px;background:rgba(8,12,16,.78);border:1px solid rgba(232,196,106,.28);' +
      'box-shadow:0 10px 30px rgba(0,0,0,.45);backdrop-filter:blur(6px);z-index:40;' +
      'font:11px/1.35 ui-sans-serif,system-ui,sans-serif;color:#dce6ee;user-select:none}' +
      '.icarus-pepe canvas{display:block;margin:0 auto;max-width:100%;image-rendering:auto}' +
      '.icarus-pepe[data-dormant="1"] canvas{opacity:.45;filter:grayscale(.55)}' +
      '.icarus-pepe .row{display:flex;align-items:center;justify-content:space-between;gap:6px;margin-top:4px}' +
      '.icarus-pepe .rank{color:#e8c46a;font-weight:600;letter-spacing:.02em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}' +
      '.icarus-pepe button{all:unset;cursor:pointer;padding:3px 7px;border-radius:8px;' +
      'border:1px solid rgba(232,196,106,.35);color:#e8c46a;font:10px/1.2 ui-sans-serif,system-ui,sans-serif}' +
      '.icarus-pepe button:focus-visible{outline:2px solid #8fd0ff;outline-offset:1px}' +
      '.icarus-pepe .status{margin-top:4px;color:#93a4b3;min-height:14px;display:block}' +
      '@media (prefers-reduced-motion:reduce){.icarus-pepe *{transition:none!important}}' +
      '@media (max-width:520px){.icarus-pepe{right:8px;bottom:8px;width:148px}}';
    (doc.head || doc.documentElement).appendChild(style);
  }

  function mount(options) {
    var opts = options || {};
    var doc = opts.document || global.document;
    if (!doc || !doc.body) return null;
    var path = (global.location && global.location.pathname) || '/';
    var forced = opts.force === true || (doc.body.dataset && doc.body.dataset.pepe === 'on');
    if (!forced && path !== '/' && path !== '/index.html') return null;

    injectStyle(doc);
    var root = doc.createElement('section');
    root.className = 'icarus-pepe';
    root.setAttribute('aria-label', 'PEPE ASCENSION companion');
    root.dataset.dormant = '1';

    var canvas = doc.createElement('canvas');
    canvas.width = 160;
    canvas.height = 160;
    canvas.setAttribute('aria-hidden', 'true');
    root.appendChild(canvas);

    var row = doc.createElement('div');
    row.className = 'row';
    var rank = doc.createElement('span');
    rank.className = 'rank';
    rank.textContent = 'Hatchling';
    var button = doc.createElement('button');
    button.type = 'button';
    button.textContent = 'link';
    button.setAttribute('aria-pressed', 'false');
    button.setAttribute('aria-label', 'Link PEPE to the intelligence fabric');
    row.appendChild(rank);
    row.appendChild(button);
    root.appendChild(row);

    var status = doc.createElement('span');
    status.className = 'status';
    status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite');
    status.textContent = 'dormant';
    root.appendChild(status);
    doc.body.appendChild(root);

    var media = global.matchMedia ? global.matchMedia('(prefers-reduced-motion: reduce)') : null;
    /* The dashboard's own "No motion" setting is authoritative too, not just
       the OS preference: experience-ui writes data-motion on <html>. */
    function motionOff() {
      var setting = null;
      try { setting = global.localStorage ? global.localStorage.getItem('icarus-motion') : null; }
      catch (error) { setting = null; }
      var html = doc.documentElement;
      var body = doc.body;
      return !!((media && media.matches) || setting === 'off'
        || (html && html.dataset && html.dataset.motion === 'off')
        || (body && body.dataset && body.dataset.motion === 'off'));
    }
    var renderer = createRenderer(canvas, {
      size: 160,
      reducedMotion: motionOff()
    });
    var timer = 0;
    var linked = false;
    var visible = !doc.hidden;
    var onScreen = true;
    var disposed = false;
    /* Backpressure, not dropping: while the queue is deep, do not ask for
       more cues. Playback drains 1.4 s per cue, so this bounds memory at
       roughly 24 cues without ever discarding an event. */
    var transport = createTransport({
      token: token,
      canPoll: function () { return renderer.stats().queued < 16; },
      onStatus: setStatus,
      onSnapshot: apply
    });

    function token() {
      try { return global.localStorage ? global.localStorage.getItem('icarus-engine-token') : null; }
      catch (error) { return null; }
    }

    function setStatus(text) {
      if (status && status.textContent !== text) status.textContent = text;
    }

    /* The transport owns cursor, identity and backpressure; paint only. */
    function apply(snapshot, cues, restarted, unavailable, booting) {
      if (!snapshot || disposed) return;
      /* Keep the last known rank and behaviour visible while the fabric is
         unreadable; only the status and dormant flag change. */
      if (unavailable) {
        setStatus('fabric unlinked');
        root.dataset.dormant = '1';
        return;
      }
      if (restarted) renderer.clear();
      renderer.setState(snapshot);
      if (snapshot.rank && snapshot.rank.label) rank.textContent = snapshot.rank.label;
      for (var i = 0; i < cues.length; i += 1) renderer.pulse(cues[i]);
      root.dataset.dormant = '0';
      var behavior = snapshot.behavior || {};
      var counters = snapshot.counters || {};
      setStatus((behavior.label || 'Idle') +
        (counters.events ? ' · ' + counters.events + ' events' : '') +
        (counters.verified ? ' · ' + counters.verified + ' verified' : ''));
      if (snapshot.pending && !booting && linked && !disposed) {
        setTimeout(poll, 900);
      }
    }

    function poll() {
      if (!visible) return;
      transport.poll();
    }

    function schedule() {
      if (timer) { clearInterval(timer); timer = 0; }
      if (!linked || disposed) return;
      timer = setInterval(poll, 4000);
    }

    function setLinked(next) {
      linked = !!next;
      button.textContent = linked ? 'unlink' : 'link';
      button.setAttribute('aria-pressed', linked ? 'true' : 'false');
      button.setAttribute('aria-label', linked ? 'Unlink PEPE from the intelligence fabric' : 'Link PEPE to the intelligence fabric');
      try { if (global.localStorage) global.localStorage.setItem(LINK_KEY, linked ? '1' : '0'); } catch (error) { /* storage blocked */ }
      transport.setActive(linked);
      if (linked) {
        setStatus('linking…');
        schedule();
        if (visible) { poll(); renderer.start(); }
      }
      else {
        renderer.stop();
        renderer.clear();
        renderer.frame();
        if (timer) { clearInterval(timer); timer = 0; }
        root.dataset.dormant = '1';
        setStatus('dormant');
      }
    }

    button.addEventListener('click', function () { setLinked(!linked); });

    /* One lifecycle decision: a panel must be both on screen and in a visible
       tab before it animates or polls. Page visibility alone cannot restart a
       panel the IntersectionObserver still reports offscreen. */
    function syncLifecycle() {
      var next = onScreen && !doc.hidden;
      if (next === visible) return;
      visible = next;
      if (visible && linked) { renderer.start(); poll(); }
      else renderer.stop();
    }
    function onVisibility() { syncLifecycle(); }
    doc.addEventListener('visibilitychange', onVisibility);

    var motionObserver = null;
    if (typeof global.MutationObserver === 'function') {
      motionObserver = new global.MutationObserver(function () {
        renderer.setReducedMotion(motionOff());
      });
      motionObserver.observe(doc.documentElement, { attributes: true, attributeFilter: ['data-motion'] });
      if (doc.body) motionObserver.observe(doc.body, { attributes: true, attributeFilter: ['data-motion'] });
    }
    function onMediaChange() { renderer.setReducedMotion(motionOff()); }
    if (media && typeof media.addEventListener === 'function') media.addEventListener('change', onMediaChange);

    var observer = null;
    if (typeof global.IntersectionObserver === 'function') {
      observer = new global.IntersectionObserver(function (entries) {
        onScreen = !!(entries && entries[0] && entries[0].isIntersecting);
        syncLifecycle();
      }, { threshold: 0.01 });
      observer.observe(root);
    }

    /* Dormant means no loop at all: one static idle frame until the owner
       links. A fresh dashboard therefore runs no canvas frames. */
    renderer.frame();

    var restored = false;
    try { restored = !!(global.localStorage && global.localStorage.getItem(LINK_KEY) === '1'); } catch (error) { restored = false; }
    if (restored) setLinked(true);

    var api = {
      root: root,
      renderer: renderer,
      transport: transport,
      diagnostics: function () { return { transport: transport.state(), renderer: renderer.stats() }; },
      ingest: function (event) { renderer.pulse(event); },
      link: setLinked,
      destroy: function () {
        disposed = true;
        transport.destroy();
        renderer.destroy();
        if (timer) clearInterval(timer);
        if (observer) observer.disconnect();
        if (motionObserver) motionObserver.disconnect();
        if (media && typeof media.removeEventListener === 'function') media.removeEventListener('change', onMediaChange);
        doc.removeEventListener('visibilitychange', onVisibility);
        if (root.parentNode) root.parentNode.removeChild(root);
      }
    };
    if (global.IcarusPepe) global.IcarusPepe.instance = api;
    return api;
  }

  global.IcarusPepeRenderer = { create: createRenderer, VERSION: VERSION };
  global.IcarusPepeTransport = { create: createTransport, VERSION: VERSION };
  global.IcarusPepe = {
    mount: mount,
    VERSION: VERSION,
    behaviors: function () { return global.IcarusPepeSprites ? Object.keys(global.IcarusPepeSprites.BEHAVIORS) : []; }
  };

  /* Mount on the main dashboard once the document exists. */
  if (typeof document !== 'undefined' && document.body) {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', function () { mount(); });
    } else {
      mount();
    }
  }
})(typeof window !== 'undefined' ? window : globalThis);
