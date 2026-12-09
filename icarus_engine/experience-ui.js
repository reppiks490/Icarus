/* Optional dashboard controls. No market requests or external media until requested. */
(() => {
  'use strict';
  const themes = [['dark', 'Dark'], ['light', 'Light'], ['midnight', 'Midnight'], ['ocean', 'Ocean'],
    ['divine', 'Divine Ascension'], ['void', 'Crimson Void'], ['astral', 'Astral Dreamscape'],
    ['galaxy', 'Galaxy Cartography'], ['cyberpunk', 'Cyberpunk Circuit'], ['chibi', 'Chibi Wayfinder'],
    ['forest', 'Forest'], ['ember', 'Ember'], ['sakura', 'Anime: Sakura'], ['neon', 'Anime: Neon']];
  const root = document.documentElement;
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const snapshots = new Map();
  const fillSnapshots = new Map();
  const cueTimers = new WeakMap();
  let initialized = false, currentView = '', uptime = null;
  const sessionPreferences = new Map();
  const read = (key, fallback) => { if (sessionPreferences.has(key)) return sessionPreferences.get(key); try { return localStorage.getItem(key) || fallback; } catch (_) { return fallback; } };
  const save = (key, value) => { sessionPreferences.set(key, value); try { localStorage.setItem(key, value); } catch (_) { /* Retain preferences in memory for this session. */ } };
  const allowedTheme = value => themes.some(([id]) => id === value) ? value : 'dark';

  function updateRenderStatus() {
    const panel=document.getElementById('experienceRenderStatus');if(!panel)return;
    const world=worlds[root.dataset.world]?.name||root.dataset.theme||'None';
    const view=(root.dataset.worldView||currentView||'overview').replace(/-/g,' ');
    const tier=(root.dataset.visualResolved||root.dataset.visualDetail||'adaptive').toUpperCase();
    const motionState=(root.dataset.motion||'off').toUpperCase();
    const aura=document.querySelector('.world-aura')?.dataset.state||'CPU';
    panel.querySelector('[data-render-world]').textContent='WORLD '+String(world).toUpperCase();
    panel.querySelector('[data-render-view]').textContent='VIEW '+String(view).toUpperCase();
    panel.querySelector('[data-render-tier]').textContent='RENDER '+tier;
    panel.querySelector('[data-render-motion]').textContent='MOTION '+motionState;
    panel.querySelector('[data-render-aura]').textContent='AURA '+String(aura).toUpperCase();
  }

  function motion() {
    root.dataset.motion = read('icarus-motion', 'system') === 'off' || reduced.matches ? 'off' : 'live';
    if (root.dataset.motion === 'off') document.querySelectorAll('.experience-cue, .experience-fill-cue').forEach(el => {
      clearTimeout(cueTimers.get(el));
      el.classList.remove('experience-cue', 'experience-fill-cue');
    });
    window.IcarusWorldMotion?.refresh();
    window.IcarusWorldImmersion?.sync();
    const note = document.getElementById('experienceMotionNote');
    if (note) note.textContent = reduced.matches ? 'Your system requests reduced motion; all cues are off.' :
      root.dataset.motion === 'off' ? 'All motion is off.' : 'Cinematic scenery and coordinated panel entrances. Market cues remain tied to actual state changes.';
    updateRenderStatus();
  }

  function cue(symbol, kind) {
    if (!initialized || root.dataset.motion !== 'live' || document.hidden) return;
    const card = Array.from(document.querySelectorAll('.asset[data-sym]')).find(el => el.dataset.sym === symbol);
    const target = card || (currentView === 'asset:' + symbol ? document.getElementById('assetHead') : null);
    if (!target) return;
    clearTimeout(cueTimers.get(target));
    target.classList.add(kind === 'fill' ? 'experience-fill-cue' : 'experience-cue');
    cueTimers.set(target, setTimeout(() => target.classList.remove('experience-cue', 'experience-fill-cue'), 700));
  }

  function update(data, view) {
    const changedView=currentView !== view;
    if (changedView) window.IcarusWorldCinema?.enterView();
    currentView = view;
    if (changedView) syncSceneView(view);
    if (uptime !== null && Number(data.uptime_sec) < uptime) { snapshots.clear(); fillSnapshots.clear(); }
    uptime = Number(data.uptime_sec);
    const active = new Set();
    for (const asset of data.assets || []) {
      active.add(asset.symbol);
      const state = asset.state || {};
      const next = {ready: asset.warm === true && !asset.rewarming, bar: asset.bar_index,
        signature: JSON.stringify([state.rate_uptrend, state.rate_regime_str, state.pulse_state, asset.position])};
      const previous = snapshots.get(asset.symbol);
      if (previous && previous.ready && next.ready && next.bar > previous.bar && next.signature !== previous.signature) cue(asset.symbol, 'state');
      if (!next.ready || (previous && next.bar < previous.bar)) fillSnapshots.delete(asset.symbol);
      snapshots.set(asset.symbol, next);
    }
    for (const symbol of snapshots.keys()) if (!active.has(symbol)) { snapshots.delete(symbol); fillSnapshots.delete(symbol); }
    updateRenderStatus();
  }

  function chart(data, windowSize, element) {
    window.IcarusWorldCinema?.enterChart(data.symbol, element);
    const rows = data.fills || [];
    const key = fill => JSON.stringify([fill.ts, fill.bar, fill.id, fill.side, fill.qty, fill.price, fill.kind, fill.comment, fill.profit, fill.pos]);
    const previous = fillSnapshots.get(data.symbol);
    const sameWindow = previous && previous.liveFrom === data.live_from && previous.windowSize === windowSize;
    const latest = Math.max(0, ...rows.map(fill => Number(fill.ts) || 0));
    const ready = snapshots.get(data.symbol)?.ready;
    if (ready && sameWindow && rows.some(fill =>
      fill.live === true && fill.ts >= previous.latest && !previous.keys.has(key(fill)))) cue(data.symbol, 'fill');
    // First response, a different requested history window and a new process establish a baseline.
    fillSnapshots.set(data.symbol, {liveFrom: data.live_from, windowSize, latest: sameWindow ? Math.max(latest, previous.latest) : latest,
      keys: new Set(rows.map(key))});
  }

  const worlds = {
    divine: {name: 'Divine Ascension', title: 'The one above all.', caption: 'A throne above the clouds. A horizon without limits.', mark: 'I', phase: 'CROWN / LIGHT / INFINITY'},
    void: {name: 'Crimson Void', title: 'Market Destroyer.', caption: 'From the silence. Beyond the noise.', mark: 'II', phase: 'RUPTURE / SILENCE / EMBER'},
    astral: {name: 'Astral Dreamscape', title: 'Beyond the horizon.', caption: 'An observatory at the edge of possibility.', mark: 'III', phase: 'ORBIT / AETHER / HORIZON'},
    galaxy: {name: 'Galaxy Cartography', title: 'Maps of the night.', caption: 'Original star charts and a quiet galactic horizon.', mark: 'IV', phase: 'STAR / CHART / DISTANCE', coordinate:'STAR CHART', art:'radial-gradient(ellipse at 76% 43%,#5081b0 0%,#192b68 17%,#211044 40%,#080b20 75%)'},
    cyberpunk: {name: 'Cyberpunk Circuit', title: 'Signals in the rain.', caption: 'A neon city drawn from light, glass and circuit lines.', mark: 'V', phase: 'NEON / CIRCUIT / SIGNAL', coordinate:'CIRCUIT CITY', art:'linear-gradient(145deg,#1b103a,#091027 53%,#260d2f)'},
    chibi: {name: 'Chibi Wayfinder', title: 'Small steps, wide skies.', caption: 'Meet the little navigator of this original paper universe.', mark: 'VI', phase: 'WONDER / MAP / DAYBREAK', coordinate:'WAYFINDER', art:'radial-gradient(ellipse at 78% 25%,#ffe6a5,#ffbcd9 42%,#7776c5 100%)'},
  };
  const viewInsignia = {
    overview:['◇','OVERVIEW'],asset:['◈','ASSET CHAMBER'],system:['⌬','SYSTEM'],golive:['▲','GO LIVE'],agent:['◎','FIELD AGENT'],
    inputs:['≡','INPUTS'],backtest:['∿','BACKTEST'],research:['∆','RESEARCH'],sources:['⌁','FINANCIAL / DATA'],'market-data':['⋮','MARKET DATA'],
    brain:['◉','ADAPTIVE BRAIN'],evolution:['↟','MCP EVOLUTION'],parallax:['⟁','PARALLAX / DREAMSTATE'],possibility:['Ψ','ICARUS Ψ'],
    pantheon:['✦','PANTHEON / AETHER'],sibyl:['Ω','SIBYL Ω'],apex:['⌬','APEX Ω'],ascendancy:['↑','ASCENDANCY'],
    learning:['∞','LEARNING FABRIC'],chronofold:['Ξ','ICARUS Ξ'],commissioning:['◫','COMMISSIONING'],integrity:['◆','DATA INTEGRITY'],
    'engine-control':['⌘','ENGINE CONTROL'],commands:['⌗','COMMANDS'],log:['▥','ENGINE LOG'],autopilot:['➤','TACTICAL AUTOPILOT']
  };
  const viewDomains = {
    overview:'CORE DECK',asset:'CORE DECK',system:'CORE DECK',golive:'CORE DECK',agent:'CORE DECK',inputs:'CORE DECK',backtest:'CORE DECK',
    research:'ANALYSIS',sources:'ANALYSIS','market-data':'ANALYSIS',
    brain:'INTELLIGENCE',evolution:'INTELLIGENCE',parallax:'INTELLIGENCE',possibility:'INTELLIGENCE',pantheon:'INTELLIGENCE',sibyl:'INTELLIGENCE',apex:'INTELLIGENCE',ascendancy:'INTELLIGENCE',learning:'INTELLIGENCE',chronofold:'INTELLIGENCE',
    commissioning:'ASSURANCE',integrity:'ASSURANCE','engine-control':'ASSURANCE',
    commands:'CONTROL',log:'CONTROL',autopilot:'CONTROL'
  };
  let scenery, sceneObserver;
  function syncSceneView(view=currentView||'overview') {
    if(!scenery)return;
    const key=String(view||'overview').startsWith('asset:')?'asset':String(view||'overview').replace(/^#/,'');
    const meta=viewInsignia[key]||['◇',key.replace(/-/g,' ').toUpperCase()],domain=viewDomains[key]||'DOMAIN';
    const badge=scenery.querySelector('.world-view-insignia');if(!badge)return;
    badge.querySelector('span').textContent=domain+' / ACTIVE';
    badge.querySelector('i').textContent=meta[0];badge.querySelector('b').textContent=meta[1];
    badge.dataset.view=key;badge.dataset.domain=domain.toLowerCase().replace(/[^a-z0-9]+/g,'-');
    badge.classList.remove('world-view-insignia-shift');void badge.offsetWidth;badge.classList.add('world-view-insignia-shift');
    setTimeout(()=>badge?.classList.remove('world-view-insignia-shift'),760);
  }
  const preference = (key, values, fallback) => {
    const value = read('icarus-' + key, fallback);
    return values.includes(value) ? value : fallback;
  };
  function appearance() {
    const world = worlds[root.dataset.theme];
    root.dataset.world = world ? root.dataset.theme : '';
    root.dataset.experience = preference('experience', ['cinematic', 'balanced', 'focus'], 'cinematic');
    root.dataset.density = preference('density', ['comfortable', 'compact'], 'comfortable');
    root.dataset.accent = preference('accent', ['world', 'gold', 'ice', 'amethyst'], 'world');
    root.dataset.visualDetail = preference('visual-detail', ['adaptive', 'rich', 'light'], 'adaptive');
    root.dataset.sceneSize = preference('scene-size', ['compact', 'grand', 'panorama'], 'grand');
    root.dataset.lighting = preference('lighting', ['original', 'obsidian'], 'obsidian');
    root.dataset.introLength = preference('intro-length', ['12', '20'], '20');
    if (!scenery) return;
    scenery.hidden = !world || root.dataset.experience === 'focus';
    const previousWorld = scenery.dataset.activeWorld;
    const changedWorld = scenery.dataset.activeWorld !== root.dataset.world;
    scenery.dataset.activeWorld = root.dataset.world;
    if (world) {
      document.getElementById('worldName').textContent = world.name;
      document.getElementById('worldTitle').textContent = world.title;
      document.getElementById('worldTitle').setAttribute('aria-label',world.title);
      document.getElementById('worldCaption').textContent = world.caption;
      document.getElementById('worldMark').textContent = world.mark;
      document.getElementById('worldCoordinateMode').textContent = world.coordinate || 'ECLIPSE LOOM';
      document.getElementById('worldCoordinatePhase').textContent = world.phase;
      // Exact local assets only. No market data or authenticated URLs enter this layer.
      scenery.style.setProperty('--world-art', world.art || `url("/worlds/${root.dataset.theme}.webp")`);
    }
    if (world && changedWorld) {
      const art = scenery.querySelector('.world-art');
      art.classList.remove('world-enter');
      void art.offsetWidth;
      art.classList.add('world-enter');
      window.IcarusWorldCinema?.transitionWorld(scenery,previousWorld);
    }
    for (const button of scenery.querySelectorAll('[data-world-choice]')) button.setAttribute('aria-pressed', String(button.dataset.worldChoice === root.dataset.theme));
    window.IcarusWorldMotion?.refresh();
    window.IcarusWorldImmersion?.sync();
    const focus = document.getElementById('experienceFocus');
    focus.setAttribute('aria-pressed', String(root.dataset.experience === 'focus'));
    focus.textContent = root.dataset.experience === 'focus' ? 'Restore scenery' : 'Focus';
    document.getElementById('experienceMode').value = root.dataset.experience;
    updateRenderStatus();
  }

  function init({onThemeChanged} = {}) {
    if (initialized) return;
    initialized = true;
    root.dataset.theme = allowedTheme(read('icarus-theme', 'divine'));
    const controls = document.createElement('div');
    controls.className = 'experience-controls';
    controls.innerHTML = `<details class="experience-settings"><summary aria-label="Appearance and motion settings">Style</summary><div>
      <label>Theme<select id="experienceTheme"></select></label>
      <label>Atmosphere<select id="experienceMode"><option value="balanced">Balanced · still scenery</option><option value="cinematic">Cinematic · animated scenery</option><option value="focus">Focus · essentials</option></select></label>
      <label>Accent<select id="experienceAccent"><option value="world">World signature</option><option value="gold">Sovereign gold</option><option value="ice">Glacier silver</option><option value="amethyst">Astral amethyst</option></select></label>
      <label>Visual detail<select id="experienceVisualDetail"><option value="adaptive">Adaptive</option><option value="rich">Rich · full atmosphere</option><option value="light">Light · lean geometry</option></select></label>
      <label>Scene scale<select id="experienceSceneSize"><option value="compact">Compact</option><option value="grand">Grand</option><option value="panorama">Panorama</option></select></label>
      <label>Lighting<select id="experienceLighting"><option value="obsidian">Obsidian · dark divinity</option><option value="original">Original world palette</option></select></label>
      <label>Opening<select id="experienceIntroLength"><option value="20">Epic · 20 seconds</option><option value="12">Classic · 12 seconds</option></select></label>
      <label>Density<select id="experienceDensity"><option value="comfortable">Comfortable</option><option value="compact">Trading desk</option></select></label>
      <label>Motion<select id="experienceMotion"><option value="system">Follow system</option><option value="off">No motion</option></select></label>
      <div class="experience-render-status" id="experienceRenderStatus" aria-live="polite"><span data-render-world>WORLD —</span><span data-render-view>VIEW —</span><span data-render-tier>RENDER —</span><span data-render-motion>MOTION —</span><span data-render-aura>AURA —</span></div>
      <button type="button" id="experienceSound" class="sm" aria-pressed="false">Enable celestial sound</button>
      <button type="button" id="experienceReplay" class="sm">Replay cinematic intro</button><p id="experienceMotionNote"></p><p>Original visual worlds. Scenic titles and effects are decorative, independent of market activity.</p>
      </div></details><button class="icon-btn" id="experienceFocus" aria-pressed="false">Focus</button><button class="icon-btn" id="experienceMusicToggle" aria-expanded="false" aria-controls="experienceMusic">Music</button>`;
    document.getElementById('btnTheme').insertAdjacentElement('afterend', controls);
    const settings = controls.querySelector('.experience-settings');
    const settingsSummary = settings.querySelector('summary');
    const settingsPanel = settings.querySelector(':scope > div');
    const placeSettingsPanel = () => {
      if (!settings.open) return;
      if (window.matchMedia('(max-width:760px)').matches) {
        for (const name of ['left','right','top','max-height']) settingsPanel.style.removeProperty('--settings-'+name);
        return;
      }
      const anchor = settingsSummary.getBoundingClientRect();
      const width = settingsPanel.offsetWidth;
      const below = window.innerHeight - anchor.bottom - 20;
      const above = anchor.top - 20;
      const placeAbove = below < 180 && above > below;
      const available = Math.max(0, Math.min(window.innerHeight - 24, placeAbove ? above : below));
      settingsPanel.style.setProperty('--settings-max-height', `${available}px`);
      const height = settingsPanel.offsetHeight;
      const left = Math.max(12, Math.min(anchor.right - width, window.innerWidth - width - 12));
      const top = placeAbove
        ? Math.max(12, anchor.top - height - 8)
        : Math.max(12, Math.min(anchor.bottom + 8, window.innerHeight - height - 12));
      // A filtered/transformed sticky header can contain fixed descendants.
      // Measurements above are viewport coordinates; CSS inset values are
      // relative to that containing block's padding edge instead.
      const container = settingsPanel.offsetParent;
      const origin = container?.getBoundingClientRect();
      const originLeft = origin ? origin.left + container.clientLeft - container.scrollLeft : 0;
      const originTop = origin ? origin.top + container.clientTop - container.scrollTop : 0;
      settingsPanel.style.setProperty('--settings-left', `${left - originLeft}px`);
      settingsPanel.style.setProperty('--settings-right', 'auto');
      settingsPanel.style.setProperty('--settings-top', `${top - originTop}px`);
    };
    settings.addEventListener('toggle', () => {
      if (settings.open) requestAnimationFrame(() => requestAnimationFrame(placeSettingsPanel));
    });
    let settingsPlacementFrame = 0;
    const scheduleSettingsPlacement = () => {
      if (!settings.open || settingsPlacementFrame) return;
      settingsPlacementFrame = requestAnimationFrame(() => {
        settingsPlacementFrame = 0;
        placeSettingsPanel();
      });
    };
    settings.addEventListener('change', scheduleSettingsPlacement);
    new MutationObserver(scheduleSettingsPlacement).observe(root, {attributes:true,
      attributeFilter:['data-world','data-theme','data-experience','data-visual-detail','data-visual-resolved']});
    window.addEventListener('resize', placeSettingsPanel, {passive:true});
    window.addEventListener('scroll', placeSettingsPanel, {passive:true, capture:true});
    // Wrapped status text and theme/detail changes can move the anchor without
    // a window resize. Keep the open drawer attached to the current header.
    if ('ResizeObserver' in window) {
      const settingsLayoutObserver = new ResizeObserver(placeSettingsPanel);
      settingsLayoutObserver.observe(controls.parentElement, {box: 'border-box'});
      settingsLayoutObserver.observe(controls, {box: 'border-box'});
    }
    const select = document.getElementById('experienceTheme');
    for (const [id, label] of themes) { const option = document.createElement('option'); option.value = id; option.textContent = label; select.appendChild(option); }
    select.value = root.dataset.theme;
    select.addEventListener('change', () => {
      root.dataset.theme = allowedTheme(select.value);
      save('icarus-theme', root.dataset.theme);
      appearance();
      onThemeChanged?.();
      window.IcarusWorldCinema?.enterView();
    });
    document.getElementById('btnTheme').addEventListener('click', () => { select.value = allowedTheme(root.dataset.theme); appearance(); });
    const motionSelect = document.getElementById('experienceMotion');
    motionSelect.value = read('icarus-motion', 'system') === 'off' ? 'off' : 'system';
    motionSelect.addEventListener('change', () => { save('icarus-motion', motionSelect.value); motion(); });
    reduced.addEventListener('change', motion);
    scenery = document.createElement('section');
    scenery.className = 'world-scene'; scenery.hidden = true;
    scenery.setAttribute('aria-label', 'ICARUS visual world');
    scenery.innerHTML = `<div class="world-art" aria-hidden="true"></div>
      <div class="world-illustration" aria-hidden="true"><div class="galaxy-orbit"><i></i><i></i><i></i><b></b></div><div class="cyber-city"><i></i><i></i><i></i><i></i><i></i><span>ICARUS // PAPER</span></div>
        <svg class="chibi-navigator" viewBox="0 0 320 370" xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="chibiCoat" x2=".2" y2="1"><stop stop-color="#6b86cf"/><stop offset="1" stop-color="#473b92"/></linearGradient><linearGradient id="chibiHair" x2="1" y2="1"><stop stop-color="#393b80"/><stop offset="1" stop-color="#25255c"/></linearGradient></defs>
          <ellipse cx="160" cy="343" rx="97" ry="14" fill="#493f8a" opacity=".25"/><path d="M100 273Q76 301 91 334Q112 345 138 334L144 304M214 273Q238 299 226 334Q202 345 177 334L174 303" fill="#4b3a88" stroke="#33266c" stroke-width="6"/>
          <path d="M101 219Q96 205 114 197L157 187L207 197Q228 206 218 226L228 296Q175 324 89 295Z" fill="url(#chibiCoat)" stroke="#373572" stroke-width="6"/><path d="M116 207Q161 240 205 205L194 256Q161 268 124 255Z" fill="#f9d6dc"/><path d="M132 219L160 239L187 218" fill="none" stroke="#ffefa3" stroke-width="8" stroke-linecap="round"/>
          <path d="M101 239Q67 248 72 277Q79 290 105 281L124 249M213 239Q252 245 247 271Q242 287 217 280L201 249" fill="#f5c9b6" stroke="#373572" stroke-width="6"/><path d="M85 116Q72 65 105 47Q133 23 182 35Q234 44 241 107Q253 169 218 205L111 207Q68 182 85 116Z" fill="url(#chibiHair)" stroke="#272655" stroke-width="6"/>
          <ellipse cx="160" cy="142" rx="75" ry="81" fill="#f9d8c9" stroke="#4c3976" stroke-width="6"/><path d="M83 128Q96 53 168 49Q232 52 240 129Q208 119 187 84Q163 127 88 136" fill="url(#chibiHair)"/><path d="M112 139Q123 109 151 112M170 112Q202 106 213 137" fill="none" stroke="#31306e" stroke-width="10" stroke-linecap="round"/>
          <ellipse cx="132" cy="154" rx="9" ry="13" fill="#25255e"/><ellipse cx="189" cy="154" rx="9" ry="13" fill="#25255e"/><circle cx="129" cy="149" r="3" fill="#fff"/><circle cx="186" cy="149" r="3" fill="#fff"/><ellipse cx="110" cy="176" rx="15" ry="7" fill="#ed9da9" opacity=".6"/><ellipse cx="210" cy="176" rx="15" ry="7" fill="#ed9da9" opacity=".6"/><path d="M152 178Q160 187 168 178" fill="none" stroke="#a35d71" stroke-width="3" stroke-linecap="round"/>
          <path d="M91 104Q79 34 160 20Q240 31 229 99" fill="none" stroke="#f6e9ee" stroke-width="12" stroke-linecap="round"/><path d="M87 101Q77 143 88 161M232 101Q243 142 232 161" fill="none" stroke="#fff8f4" stroke-width="12"/><circle cx="224" cy="61" r="12" fill="#ffefa3"/><path d="M224 39V50M224 72V83M201 61H212M236 61H247" stroke="#ffefa3" stroke-width="4" stroke-linecap="round"/>
          <path d="M157 268L165 265L174 268L171 280L160 283Z" fill="#ffe59e"/><path d="M65 100l3 8 8 3-8 3-3 8-3-8-8-3 8-3ZM259 175l3 7 7 3-7 3-3 7-3-7-7-3 7-3Z" fill="#fff8d1"/></svg></div>
      <div class="world-preview" aria-hidden="true"><i></i><b></b></div>
      <div class="world-orbit" aria-hidden="true"><i></i><i></i><i></i><b>◇</b></div>
      <div class="world-coordinate" aria-hidden="true"><span id="worldCoordinateMode">ECLIPSE LOOM</span> <span id="worldCoordinatePhase">CROWN / LIGHT / INFINITY</span></div>
      <div class="world-scene-threshold" aria-hidden="true"><i></i><b></b><span></span></div>
      <div class="world-view-insignia" aria-hidden="true" data-view="overview" data-domain="core-deck"><span>CORE DECK / ACTIVE</span><i>◇</i><b>OVERVIEW</b></div>
      <div class="world-copy"><div class="world-eyebrow">ICARUS <span> / </span><span id="worldName"></span></div>
      <h1 id="worldTitle"></h1><p id="worldCaption"></p>
      <div class="world-switch" role="group" aria-label="Choose visual world">
        <button type="button" data-world-choice="divine">01 <span>Divine</span></button>
        <button type="button" data-world-choice="void">02 <span>Void</span></button>
        <button type="button" data-world-choice="astral">03 <span>Astral</span></button>
        <button type="button" data-world-choice="galaxy">04 <span>Galaxy</span></button>
        <button type="button" data-world-choice="cyberpunk">05 <span>Cyberpunk</span></button>
        <button type="button" data-world-choice="chibi">06 <span>Chibi</span></button>
      </div></div><div class="world-edition" aria-hidden="true"><span id="worldMark"></span> / ICARUS WORLDS</div>`;
    document.getElementById('view').insertAdjacentElement('beforebegin', scenery);
    const preview=scenery.querySelector('.world-preview');
    const clearWorldPreview=()=>{
      if(!preview)return;preview.classList.remove('active');preview.removeAttribute('data-preview-world');preview.style.removeProperty('--preview-art');
      scenery.removeAttribute('data-preview-world');
    };
    const showWorldPreview=id=>{
      if(!preview||!worlds[id]||id===root.dataset.world)return clearWorldPreview();
      preview.dataset.previewWorld=id;preview.style.setProperty('--preview-art',worlds[id].art||`url('/worlds/${id}.webp')`);
      scenery.dataset.previewWorld=id;preview.classList.add('active');
    };
    for (const button of scenery.querySelectorAll('[data-world-choice]')) {
      button.addEventListener('pointerenter',()=>showWorldPreview(button.dataset.worldChoice),{passive:true});
      button.addEventListener('pointerleave',clearWorldPreview,{passive:true});
      button.addEventListener('focus',()=>showWorldPreview(button.dataset.worldChoice));
      button.addEventListener('blur',clearWorldPreview);
      button.addEventListener('click', () => {
        clearWorldPreview();
        select.value = button.dataset.worldChoice;
        select.dispatchEvent(new Event('change'));
      });
    }
    for (const [id, key, values, fallback] of [
      ['experienceMode', 'experience', ['cinematic', 'balanced', 'focus'], 'cinematic'],
      ['experienceAccent', 'accent', ['world', 'gold', 'ice', 'amethyst'], 'world'],
      ['experienceVisualDetail', 'visual-detail', ['adaptive', 'rich', 'light'], 'adaptive'],
      ['experienceSceneSize', 'scene-size', ['compact', 'grand', 'panorama'], 'grand'],
      ['experienceLighting', 'lighting', ['original', 'obsidian'], 'obsidian'],
      ['experienceIntroLength', 'intro-length', ['12', '20'], '20'],
      ['experienceDensity', 'density', ['comfortable', 'compact'], 'comfortable'],
    ]) {
      const input = document.getElementById(id);
      input.value = preference(key, values, fallback);
      input.addEventListener('change', () => {
        save('icarus-' + key, input.value); appearance(); onThemeChanged?.();
      });
    }
    document.getElementById('experienceFocus').addEventListener('click', () => {
      const next = root.dataset.experience === 'focus' ? preference('previous-atmosphere', ['cinematic', 'balanced'], 'balanced') : 'focus';
      if (next === 'focus') save('icarus-previous-atmosphere', root.dataset.experience);
      save('icarus-experience', next); appearance();
    });
    const pauseScenery = () => { root.dataset.scenePaused = document.hidden ? 'true' : 'false'; };
    document.addEventListener('visibilitychange', pauseScenery); pauseScenery();
    if ('IntersectionObserver' in window) {
      sceneObserver = new IntersectionObserver(entries => {
        scenery.dataset.visible = entries[0].isIntersecting ? 'true' : 'false';
      });
      sceneObserver.observe(scenery);
    }
    syncSceneView(currentView||'overview');
    window.IcarusWorldMotion?.init(scenery);
    const renderObserver=new MutationObserver(updateRenderStatus);
    renderObserver.observe(root,{attributes:true,attributeFilter:['data-world','data-world-view','data-visual-resolved','data-visual-detail','data-motion','data-experience']});
    const auraObserver=new MutationObserver(updateRenderStatus);
    const auraNode=document.querySelector('.world-aura');if(auraNode)auraObserver.observe(auraNode,{attributes:true,attributeFilter:['data-state']});
    appearance(); motion();updateRenderStatus();
    document.getElementById('experienceReplay').addEventListener('click', () => window.IcarusWorldMotion?.playIntro());
    document.getElementById('experienceSound').addEventListener('click', event => window.IcarusWorldCinema?.toggleSound(event.currentTarget));
    window.IcarusWorldMotion?.startup();

    const panel = document.createElement('section');
    panel.id = 'experienceMusic'; panel.className = 'experience-music'; panel.hidden = true;
    panel.setAttribute('aria-label', 'Dreambound music player');
    panel.innerHTML = `<header><h2>Dreambound</h2><button class="sm" id="experienceMusicClose">Close &amp; stop</button></header>
      <div class="experience-player" id="experiencePlayer"><button id="experienceMusicLoad">Load public playlist</button></div>
      <p><a href="https://www.youtube.com/@Dreambound/videos" target="_blank" rel="noopener noreferrer">Official channel and full public catalog</a>
      &middot; <a href="https://www.youtube.com/playlist?list=UUo9OXAWEwN6nnX5c3hL0OaA" target="_blank" rel="noopener noreferrer">Open uploads on YouTube</a></p>
      <p id="experienceMusicNote">Loads YouTube only when you choose the playlist. Use the player's play, pause, volume and playlist controls.</p>
      <p>Availability is controlled by YouTube and the uploaders. Private, deleted, age- or region-restricted, and embed-blocked videos may not play here. If the player is blank or unavailable, open the uploads on YouTube.</p>`;
    document.body.appendChild(panel);
    const toggle = document.getElementById('experienceMusicToggle');
    const player = document.getElementById('experiencePlayer');
    const load = document.getElementById('experienceMusicLoad');
    const close = () => {
      player.querySelector('iframe')?.remove();
      player.appendChild(load); load.hidden = false; panel.hidden = true;
      toggle.setAttribute('aria-expanded', 'false'); toggle.focus();
    };
    toggle.addEventListener('click', () => {
      if (!panel.hidden) { close(); return; }
      panel.hidden = false; toggle.setAttribute('aria-expanded', 'true');
      document.getElementById('experienceMusicClose').focus();
    });
    document.getElementById('experienceMusicClose').addEventListener('click', close);
    panel.addEventListener('keydown', event => { if (event.key === 'Escape') { event.stopPropagation(); close(); } });
    load.addEventListener('click', () => {
      const iframe = document.createElement('iframe');
      iframe.title = 'Dreambound public uploads - YouTube player';
      iframe.referrerPolicy = 'strict-origin-when-cross-origin';
      iframe.allow = 'encrypted-media; fullscreen; picture-in-picture';
      iframe.allowFullscreen = true;
      iframe.src = 'https://www.youtube-nocookie.com/embed/videoseries?list=UUo9OXAWEwN6nnX5c3hL0OaA&listType=playlist&autoplay=0&playsinline=1';
      player.replaceChildren(iframe);
    });
  }

  window.IcarusExperience = Object.freeze({init, update, chart});
})();

/* ICARUS HORIZON OBSERVATORY */
/* Presentation-only extension: existing status/chart observations, no requests or execution. */
(() => {
  'use strict';
  const previous = window.IcarusExperience;
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const MAX_SAMPLES = 4096;
  const MAX_FILL_ROWS = 2048;
  const methods = Object.freeze({
    bounds: ['TRANSCEND', 'Identification bounds', 'Inspect the range supported by observed and missing cases. Keep assumptions and exact endpoints beside the visual.'],
    regret: ['MULTIVERSE', 'Scenario regret', 'Compare actions across explicit scenarios. Preserve ties, unknown utilities and abstention.'],
    calibration: ['ENTROPY', 'Calibration through time', 'Separate forecast issuance from outcome availability. Retrospective results do not become information available earlier.'],
    families: ['NEMESIS', 'Evidence families', 'Inspect shared structural origins before treating repeated evidence as independent.']
  });

  function normalizeSeries(rows) {
    if (!Array.isArray(rows)) return [];
    const samples = new Map();
    for (const row of rows) {
      if (!row || !finite(row.ts) || row.ts < 0 || row.ts > 8.64e12 || !finite(row.equity)) continue;
      samples.set(row.ts, {ts: row.ts, equity: row.equity});
    }
    return Array.from(samples.values()).sort((a, b) => a.ts - b.ts).slice(-MAX_SAMPLES);
  }

  function delta(from, to) {
    if (!finite(from) || !finite(to)) return null;
    const amount = to - from;
    if (!finite(amount)) return null;
    const fraction = from > 0 ? amount / from : null;
    return {amount, fraction: finite(fraction) ? fraction : null};
  }

  function drawdown(samples) {
    if (!Array.isArray(samples) || samples.length < 2) return null;
    let peak = null, result = null;
    for (const sample of samples) {
      if (!sample || !finite(sample.equity) || !finite(sample.ts)) continue;
      if (sample.equity > 0 && (!peak || sample.equity > peak.equity)) peak = sample;
      if (!peak) continue;
      const change = delta(peak.equity, sample.equity);
      if (change && change.fraction !== null && (!result || change.fraction < result.fraction)) {
        result = {peak: {...peak}, trough: {...sample}, fraction: change.fraction};
      }
    }
    return result;
  }

  const state = {
    workspace: null, epoch: null, revision: null, uptime: null, view: '', samples: [],
    selectedTs: null, followingLatest: true, reference: null, interval: null,
    pane: 'observation', method: 'bounds', notice: '', element: null, fills: new Map(),
    initialized: false, resize: null, observer: null, rawSeries: null, fillNotice: ''
  };
  const workspaceId = () => {
    const id = window.IcarusClient?.context?.id;
    return typeof id === 'string' && /^(main|cc[1-4])$/.test(id) ? id : 'unknown';
  };
  const epochId = value => (typeof value === 'string' && value.length && value.length <= 256) || finite(value) ? String(value) : null;
  const selected = () => state.samples.find(row => row.ts === state.selectedTs) || null;
  const money = value => finite(value) ? value.toLocaleString(undefined, {style: 'currency', currency: 'USD', maximumFractionDigits: 2}) : 'Unavailable';
  const percent = value => finite(value) ? (value < 0 ? '−' : value > 0 ? '+' : '') + Math.abs(value * 100).toFixed(2) + '%' : 'Unavailable';
  const time = (ts, full = false) => {
    if (!finite(ts)) return 'Time unavailable';
    const date = new Date(ts * 1000);
    if (!finite(date.getTime())) return 'Time unavailable';
    return full ? date.toISOString().replace('T', ' ').replace('.000Z', ' UTC') : date.toISOString().slice(11, 19) + ' UTC';
  };
  const el = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (className) node.className = className;
    return node;
  };
  const query = selector => state.element?.querySelector(selector);
  const put = (selector, value) => { const node = query(selector), text = String(value); if (node && node.textContent !== text) node.textContent = text; };
  const hostChart = () => document.getElementById(state.view.startsWith('asset:') ? 'dChart' : 'eqChart');
  const hostAnchor = () => {
    if (state.view !== 'overview' && !state.view.startsWith('asset:')) return null;
    const host = hostChart();
    return host?.closest('.card') || host?.parentElement || null;
  };

  function getState() {
    return {workspace: state.workspace, epoch: state.epoch, revision: state.revision,
      selectedTs: state.selectedTs, sampleCount: state.samples.length,
      followingLatest: state.followingLatest, reference: state.reference ? {...state.reference} : null,
      interval: state.interval ? {...state.interval} : null, pane: state.pane, view: state.view,
      cachedAssets: Array.from(state.fills.keys()), notice: state.notice, fillNotice: state.fillNotice};
  }

  function reset(reason = '') {
    state.resize?.disconnect();
    state.element?.remove();
    state.element = null;
    state.workspace = null; state.epoch = null; state.revision = null; state.uptime = null;
    state.samples = []; state.rawSeries = null; state.selectedTs = null;
    state.followingLatest = true; state.reference = null; state.interval = null;
    state.fills.clear(); state.fillNotice = ''; state.notice = reason;
  }

  function notifySelection() {
    const sample = selected();
    if (!sample || typeof window.CustomEvent !== 'function') return;
    document.dispatchEvent(new CustomEvent('icarus:horizon-selection', {detail: {
      workspace_id: state.workspace, equity_epoch: state.epoch, config_revision: state.revision,
      selected_ts: sample.ts, equity: sample.equity, source: 'status.equity_series',
      reference_ts: state.reference?.ts ?? null, evidence_linkage: 'unlinked'
    }}));
  }

  function syncNativeSelection() {
    if (state.view !== 'overview') return;
    const native = document.getElementById('eqChart')?._equityView;
    if (!native || typeof native.select !== 'function' || !Array.isArray(state.rawSeries)) return;
    // Native internals are optional. Only use an exact, unchanged index mapping.
    if (native.count !== state.rawSeries.length || state.rawSeries.length !== state.samples.length ||
        !state.rawSeries.every((row, i) => row?.ts === state.samples[i].ts && row?.equity === state.samples[i].equity)) return;
    native.select(state.followingLatest ? null : state.samples.findIndex(row => row.ts === state.selectedTs));
  }

  function selectTimestamp(ts, followLatest = false) {
    if (!finite(ts) || !state.samples.some(row => row.ts === ts)) return false;
    state.selectedTs = ts; state.followingLatest = followLatest; state.interval = null; state.notice = '';
    syncNativeSelection(); render(); notifySelection();
    return true;
  }

  function pinReference() {
    const sample = selected();
    if (!sample || state.epoch === null || state.workspace === 'unknown') return false;
    state.reference = Object.freeze({ts: sample.ts, equity: sample.equity,
      workspace: state.workspace, epoch: state.epoch, revision: state.revision});
    state.notice = 'Reference pinned. Moving the review cursor keeps this moment fixed.';
    render(); notifySelection(); return true;
  }

  function clearReference() {
    state.reference = null; state.notice = 'Pinned reference cleared.'; render(); notifySelection();
  }

  function setPane(pane) {
    if (!['observation', 'fills', 'horizon'].includes(pane)) return false;
    state.pane = pane; render(); return true;
  }

  function mount() {
    const anchor = hostAnchor(), host = document.getElementById('view');
    const portfolio = document.getElementById('heroCard'), engine = document.getElementById('engineCard');
    const pairedSummaries = state.view === 'overview' && anchor?.parentElement === host &&
      portfolio?.parentElement === host && engine?.parentElement === host;
    for (const card of [portfolio, engine]) card?.classList.toggle('hz-overview-summary', !!pairedSummaries);
    if (!anchor || !host?.contains(anchor)) return false;
    if (state.view === 'overview') anchor.classList.add('hz-equity-surface');
    if (pairedSummaries && portfolio.nextElementSibling !== engine) portfolio.insertAdjacentElement('afterend', engine);
    if (state.element?.isConnected && state.element.previousElementSibling === anchor) return true;
    state.resize?.disconnect();
    state.element?.remove();
    const section = el('section', null, 'horizon-deck'); section.id = 'horizonDeck';
    section.setAttribute('aria-labelledby', 'hzTitle');
    section.innerHTML = `
      <header class="hz-head">
        <div class="hz-heading"><div class="hz-eyebrow">ICARUS / HORIZON</div><h2 id="hzTitle">Every move, in context.</h2><p class="hz-subtitle">Trace the observation. Keep the evidence in view.</p></div>
        <div class="hz-emblem" aria-hidden="true"></div><span class="hz-source" data-hz-source>Recorded paper samples</span>
      </header>
      <div class="hz-moment-row">
        <div class="hz-moment"><span class="hz-kicker">Selected paper equity</span><strong class="hz-equity" data-hz-equity>Unavailable</strong><span class="hz-time" data-hz-time>Waiting for observations</span></div>
        <div class="hz-change"><span class="hz-kicker">From previous sample</span><strong data-hz-change>Unavailable</strong><span class="hz-note" data-hz-sample-note></span></div>
      </div>
      <div class="hz-controls">
        <button class="hz-button" type="button" data-hz-action="previous" aria-label="Previous observed equity sample">←</button>
        <div class="hz-range-field"><label for="hzReviewCursor">Review time <output id="hzCursorLabel" for="hzReviewCursor"></output></label><input class="hz-range" id="hzReviewCursor" type="range" min="0" max="0" value="0" step="1" aria-describedby="hzCursorNote"></div>
        <button class="hz-button" type="button" data-hz-action="next" aria-label="Next observed equity sample">→</button>
        <button class="hz-button" type="button" data-hz-action="latest">Follow latest</button>
        <button class="hz-button" type="button" data-hz-action="drawdown">Inspect drawdown</button>
      </div>
      <p class="hz-note" id="hzCursorNote" data-hz-cursor-note>Observed samples only; gaps are retained.</p>
      <div class="hz-body">
        <section class="hz-inspector" aria-label="Selected observation and research context">
          <div class="hz-tabs" role="group" aria-label="Inspector view">
            <button type="button" data-hz-action="pane" data-hz-pane="observation" aria-pressed="true" aria-controls="hzObservationPanel">Observation</button>
            <button type="button" data-hz-action="pane" data-hz-pane="fills" aria-pressed="false" aria-controls="hzFillsPanel">Recorded fills</button>
            <button type="button" data-hz-action="pane" data-hz-pane="horizon" aria-pressed="false" aria-controls="hzMethodsPanel">Horizon</button>
          </div>
          <div class="hz-panel" id="hzObservationPanel" data-hz-panel="observation">
            <dl class="hz-facts">
              <div><dt>Workspace</dt><dd data-hz-workspace>Unavailable</dd></div>
              <div><dt>Equity epoch</dt><dd data-hz-epoch>Unqualified</dd></div>
              <div><dt>Sample interval</dt><dd data-hz-gap>Unavailable</dd></div>
              <div><dt>Largest sampled drawdown</dt><dd data-hz-drawdown>Unavailable</dd></div>
            </dl>
            <div class="hz-empty"><strong>No linked decision evidence</strong><p>This status snapshot supplies equity observations. It does not supply the historical decision, signal inputs or a verified research join for this moment.</p></div>
          </div>
          <div class="hz-panel" id="hzFillsPanel" data-hz-panel="fills" hidden>
            <p class="hz-note" data-hz-fill-window></p><ul class="hz-fill-list" data-hz-fills></ul>
            <p class="hz-empty" data-hz-fill-empty>Open an asset chart to make its recorded fills available for inspection.</p>
            <p class="hz-note">Time association alone does not establish a decision link or prove when a record became available.</p>
          </div>
          <div class="hz-panel" id="hzMethodsPanel" data-hz-panel="horizon" hidden>
            <div class="hz-method-grid" role="group" aria-label="Explore Horizon methods">
              <button type="button" class="hz-method" data-hz-action="method" data-hz-method="bounds" aria-pressed="true"><b>TRANSCEND</b><small>Identification bounds</small></button>
              <button type="button" class="hz-method" data-hz-action="method" data-hz-method="regret" aria-pressed="false"><b>MULTIVERSE</b><small>Scenario regret</small></button>
              <button type="button" class="hz-method" data-hz-action="method" data-hz-method="calibration" aria-pressed="false"><b>ENTROPY</b><small>Calibration through time</small></button>
              <button type="button" class="hz-method" data-hz-action="method" data-hz-method="families" aria-pressed="false"><b>NEMESIS</b><small>Evidence families</small></button>
            </div>
            <h3 data-hz-method-title>Identification bounds</h3><p data-hz-method-detail></p>
            <p class="hz-note">The existing laboratory reads qualified frozen research fixtures. These methods are not linked to this portfolio observation.</p>
            <a class="hz-button" href="/blackbox#horizon">Open Horizon laboratory ↗</a>
          </div>
        </section>
        <aside class="hz-reference" aria-labelledby="hzReferenceTitle">
          <span class="hz-kicker">A fixed point of comparison</span><h3 id="hzReferenceTitle">Pin this moment.</h3>
          <p class="hz-reference-state" data-hz-reference-state>Review other samples while your reference stays here.</p>
          <strong class="hz-reference-value" data-hz-reference-value>—</strong>
          <p class="hz-reference-delta" data-hz-reference-delta>Compare two observed equity values.</p>
          <div class="hz-reference-actions"><button type="button" class="hz-button hz-primary" data-hz-action="pin">Pin selected sample</button><button type="button" class="hz-button" data-hz-action="clear" hidden>Clear reference</button></div>
          <p class="hz-note" data-hz-reference-note>Observed comparison only. Strategy replay requires its own recorded inputs and configuration.</p>
          <a href="#chronofold">Explore replay research →</a>
        </aside>
      </div>
      <footer class="hz-footer"><span data-hz-status role="status" aria-live="polite"></span><span>Equity → observation → evidence</span></footer>`;
    anchor.insertAdjacentElement('afterend', section); state.element = section;
    return true;
  }

  function renderFills(sample, index) {
    const list = query('[data-hz-fills]'); if (!list) return;
    list.replaceChildren();
    const from = state.interval?.start ?? state.samples[Math.max(0, index - 1)]?.ts ?? sample?.ts;
    const to = state.interval?.end ?? sample?.ts;
    put('[data-hz-fill-window]', sample ? time(from) + ' — ' + time(to) + ' · recorded associations' : 'No selected observation');
    const rows = [];
    for (const [symbol, snapshot] of state.fills) {
      if (snapshot.workspace !== state.workspace || snapshot.epoch !== state.epoch || snapshot.revision !== state.revision) continue;
      for (const fill of snapshot.rows) if (fill.ts >= from && fill.ts <= to) rows.push({symbol, ...fill});
    }
    rows.sort((a, b) => b.ts - a.ts);
    for (const fill of rows.slice(0, 12)) {
      const row = el('li'), title = el('strong', fill.symbol + ' · ' + fill.side, 'hz-fill-symbol');
      const origin = fill.live === true ? 'paper fill' : fill.live === false ? 'warmup fill' : 'origin unqualified';
      row.append(title, el('span', time(fill.ts) + ' · ' + origin, 'hz-fill-meta'),
        el('span', (finite(fill.qty) ? String(fill.qty) : 'Unreported quantity') + ' @ ' + money(fill.price), 'hz-fill-meta'));
      list.append(row);
    }
    const empty = query('[data-hz-fill-empty]');
    if (empty) {
      empty.hidden = rows.length > 0;
      empty.textContent = state.fillNotice || (state.fills.size ? 'No cached recorded fills in this selected interval.' : 'Open an asset chart to make its recorded fills available for inspection.');
    }
  }

  function render() {
    if (!state.element?.isConnected) return;
    const sample = selected(), index = state.samples.findIndex(row => row.ts === state.selectedTs);
    const change = index > 0 ? delta(state.samples[index - 1].equity, sample.equity) : null;
    const worst = drawdown(state.samples), reference = state.reference;
    put('[data-hz-source]', (state.workspace === 'main' ? 'Main' : state.workspace?.toUpperCase() || 'Unknown') + ' · recorded paper samples');
    put('[data-hz-equity]', money(sample?.equity));
    put('[data-hz-time]', sample ? time(sample.ts, true) : 'Waiting for equity observations');
    put('[data-hz-change]', change ? money(change.amount) + ' · ' + percent(change.fraction) : sample && index === 0 ? 'First observed sample' : 'Unavailable');
    put('[data-hz-sample-note]', sample ? 'Sample ' + (index + 1) + ' of ' + state.samples.length : 'No observed samples');
    put('[data-hz-workspace]', state.workspace === 'main' ? 'Main paper workspace' : state.workspace?.toUpperCase() || 'Unknown');
    put('[data-hz-epoch]', state.epoch ?? 'Unqualified — reference unavailable');
    put('[data-hz-gap]', index > 0 ? (sample.ts - state.samples[index - 1].ts).toLocaleString() + ' seconds since previous sample' : 'No earlier sample in this snapshot');
    put('[data-hz-drawdown]', worst ? percent(worst.fraction) + (worst.fraction < 0 ? ' · ' + time(worst.peak.ts) + ' → ' + time(worst.trough.ts) : ' · no sampled decline') : 'Unavailable');
    const slider = query('#hzReviewCursor');
    if (slider) {
      slider.max = String(Math.max(0, state.samples.length - 1)); slider.value = String(Math.max(0, index));
      slider.disabled = state.samples.length < 2;
      slider.setAttribute('aria-valuetext', sample ? time(sample.ts, true) + ', ' + money(sample.equity) : 'No observations');
    }
    put('#hzCursorLabel', sample ? time(sample.ts) : 'Unavailable');
    put('[data-hz-cursor-note]', state.interval ? 'Inspecting the largest sampled percentage drawdown: ' + time(state.interval.start) + ' — ' + time(state.interval.end) :
      state.followingLatest ? 'Following the latest observed sample. Gaps are retained.' : 'Review time is pinned. New observations keep this selection.');
    const actionDisabled = {previous: index <= 0, next: index < 0 || index >= state.samples.length - 1,
      latest: !sample, drawdown: !worst || worst.fraction >= 0, pin: !sample || state.epoch === null || state.workspace === 'unknown'};
    for (const [action, disabled] of Object.entries(actionDisabled)) { const button = query('[data-hz-action="' + action + '"]'); if (button) button.disabled = disabled; }
    for (const button of state.element.querySelectorAll('[data-hz-pane]')) button.setAttribute('aria-pressed', String(button.dataset.hzPane === state.pane));
    for (const panel of state.element.querySelectorAll('[data-hz-panel]')) panel.hidden = panel.dataset.hzPanel !== state.pane;
    for (const button of state.element.querySelectorAll('[data-hz-method]')) button.setAttribute('aria-pressed', String(button.dataset.hzMethod === state.method));
    put('[data-hz-method-title]', methods[state.method][1]); put('[data-hz-method-detail]', methods[state.method][2]);
    const comparison = sample && reference ? delta(reference.equity, sample.equity) : null;
    put('[data-hz-reference-state]', reference ? 'Pinned at ' + time(reference.ts, true) : 'Review other samples while your reference stays here.');
    put('[data-hz-reference-value]', reference ? money(reference.equity) : '—');
    put('[data-hz-reference-delta]', comparison ? money(comparison.amount) + ' · ' + percent(comparison.fraction) + ' to the review sample' : 'Compare two observed equity values.');
    put('[data-hz-reference-note]', reference && sample && sample.ts < reference.ts ? 'The review sample precedes the reference. This is an observed difference, not a forward return.' :
      'Observed comparison only. Strategy replay requires its own recorded inputs and configuration.');
    const clear = query('[data-hz-action="clear"]'); if (clear) clear.hidden = !reference;
    const pin = query('[data-hz-action="pin"]'); if (pin) pin.textContent = reference ? 'Replace reference' : 'Pin selected sample';
    put('[data-hz-status]', state.notice || (state.samples.length ? 'Same workspace. Same equity epoch. Explicit evidence.' : 'No samples supplied by the current status snapshot.'));
    if (state.pane === 'fills') renderFills(sample, index);
  }

  function update(data, view) {
    if (!data || typeof data !== 'object') { reset('Status unavailable.'); return; }
    const workspace = workspaceId(), epoch = epochId(data.equity_epoch), revision = epochId(data.config_revision);
    const rollback = finite(state.uptime) && finite(data.uptime_sec) && data.uptime_sec < state.uptime;
    const changed = state.workspace !== workspace || state.epoch !== epoch || state.revision !== revision || rollback || epoch === null;
    if (changed) {
      state.reference = null; state.selectedTs = null; state.followingLatest = true; state.interval = null; state.fills.clear(); state.fillNotice = '';
      state.notice = state.workspace === null ? '' : 'Workspace or observation identity changed; selection and reference were cleared.';
    }
    state.workspace = workspace; state.epoch = epoch; state.revision = revision;
    state.uptime = finite(data.uptime_sec) ? data.uptime_sec : null;
    state.view = typeof view === 'string' ? view : '';
    state.rawSeries = data.equity_series;
    state.samples = normalizeSeries(data.equity_series);
    const latest = state.samples[state.samples.length - 1] || null;
    if (state.followingLatest || !state.samples.some(row => row.ts === state.selectedTs)) {
      if (!state.followingLatest && state.selectedTs !== null) state.notice = 'The selected sample left the available window; following the latest sample.';
      state.selectedTs = latest?.ts ?? null; state.followingLatest = true; state.interval = null;
    }
    if (state.interval) {
      const interval = state.interval;
      const endpointsUnchanged = state.samples.some(row => row.ts === interval.start && row.equity === interval.peakEquity) &&
        state.samples.some(row => row.ts === interval.end && row.equity === interval.troughEquity);
      const worst = drawdown(state.samples);
      if (!endpointsUnchanged || !worst || worst.peak.ts !== interval.start || worst.trough.ts !== interval.end) {
        state.interval = null;
        state.notice = endpointsUnchanged ?
          'The largest sampled percentage drawdown changed; interval cleared. Review selection retained.' :
          'The inspected drawdown endpoints are no longer present unchanged in this snapshot; interval cleared. Review selection retained.';
      }
    }
    if (state.reference && !state.samples.some(row => row.ts === state.reference.ts && row.equity === state.reference.equity)) {
      state.reference = null; state.notice = 'The pinned reference is no longer present unchanged in this snapshot; reference cleared.';
    }
    if (!state.samples.length) { state.reference = null; state.fills.clear(); }
    if (mount()) render();
    else { state.element?.remove(); state.element = null; }
  }

  function chart(data) {
    if (!data || typeof data.symbol !== 'string' || state.view !== 'asset:' + data.symbol ||
        state.workspace !== workspaceId() || state.epoch === null || data.symbol.length > 96) return;
    // A current UI context cannot qualify an older or unscoped response. The
    // native Main chart may lack this envelope; its fills remain native-only.
    if (data.workspace_id !== state.workspace || state.revision === null ||
        epochId(data.config_revision) !== state.revision ||
        (Object.hasOwn(data, 'equity_epoch') && epochId(data.equity_epoch) !== state.epoch)) {
      state.fills.delete(data.symbol);
      state.fillNotice = 'This chart response has no matching workspace and configuration identity. Fill associations are unavailable here.';
      if (state.pane === 'fills') render();
      return;
    }
    state.fillNotice = '';
    const rows = Array.isArray(data.fills) ? data.fills.filter(fill => fill && finite(fill.ts) && fill.ts >= 0 && fill.ts <= 8.64e12)
      .slice(-MAX_FILL_ROWS).map(fill => ({ts: fill.ts, side: typeof fill.side === 'string' ? fill.side.slice(0, 32) : 'Side unreported',
        qty: finite(fill.qty) ? fill.qty : null, price: finite(fill.price) ? fill.price : null, live: fill.live === true ? true : fill.live === false ? false : null})) : [];
    state.fills.set(data.symbol, {workspace: state.workspace, epoch: state.epoch, revision: state.revision, rows});
    while (state.fills.size > 24) state.fills.delete(state.fills.keys().next().value);
    if (state.pane === 'fills') render();
  }

  function init() {
    if (state.initialized) return;
    state.initialized = true;
    document.addEventListener('click', event => {
      const button = event.target?.closest?.('[data-hz-action]');
      if (!button || !state.element?.contains(button) || button.disabled) return;
      const action = button.dataset.hzAction, index = state.samples.findIndex(row => row.ts === state.selectedTs);
      if (action === 'previous' && index > 0) selectTimestamp(state.samples[index - 1].ts);
      else if (action === 'next' && index + 1 < state.samples.length) selectTimestamp(state.samples[index + 1].ts);
      else if (action === 'latest' && state.samples.length) selectTimestamp(state.samples[state.samples.length - 1].ts, true);
      else if (action === 'drawdown') {
        const worst = drawdown(state.samples);
        if (worst && worst.fraction < 0) {
          selectTimestamp(worst.trough.ts);
          state.interval = {start: worst.peak.ts, end: worst.trough.ts, peakEquity: worst.peak.equity, troughEquity: worst.trough.equity};
          render();
        }
      } else if (action === 'pin') pinReference();
      else if (action === 'clear') clearReference();
      else if (action === 'pane') setPane(button.dataset.hzPane);
      else if (action === 'method' && Object.hasOwn(methods, button.dataset.hzMethod)) { state.method = button.dataset.hzMethod; render(); }
    });
    document.addEventListener('input', event => {
      if (event.target?.id !== 'hzReviewCursor' || !state.element?.contains(event.target)) return;
      const index = Number(event.target.value);
      if (Number.isInteger(index) && index >= 0 && index < state.samples.length) selectTimestamp(state.samples[index].ts);
    });
    const readNative = event => {
      if (state.view !== 'overview' || !event.target?.closest?.('#eqChart')) return;
      queueMicrotask(() => {
        const native = document.getElementById('eqChart')?._equityView;
        if (!native || !state.samples.length) return;
        if (native.pinned && finite(native.pinned.ts) && state.samples.some(row => row.ts === native.pinned.ts)) {
          state.selectedTs = native.pinned.ts; state.followingLatest = false; state.interval = null; render(); notifySelection();
        } else if (native.pinned === null) {
          state.selectedTs = state.samples[state.samples.length - 1].ts; state.followingLatest = true; state.interval = null; render();
        }
      });
    };
    document.addEventListener('click', readNative); document.addEventListener('keydown', readNative);
    window.addEventListener('pagehide', () => reset('Page hidden; observations cleared.'));
    const view = document.getElementById('view');
    if (view && typeof MutationObserver === 'function') {
      state.observer = new MutationObserver(() => {
        if ((state.view === 'overview' || state.view.startsWith('asset:')) && state.element && !state.element.isConnected && !hostAnchor()) reset('Native observations expired or cleared.');
      });
      state.observer.observe(view, {childList: true});
    }
  }

  const safe = fn => (...args) => {
    try { return fn(...args); }
    catch (_) { state.element?.remove(); state.element = null; return undefined; }
  };
  const api = Object.freeze({normalizeSeries, drawdown, delta, init, update, chart, reset, getState,
    selectTimestamp, pinReference, clearReference, setPane});
  window.IcarusHorizon = api;
  if (previous && typeof previous.init === 'function' && typeof previous.update === 'function' && typeof previous.chart === 'function') {
    const invokeInit = safe(init), invokeUpdate = safe(update), invokeChart = safe(chart);
    window.IcarusExperience = Object.freeze({
      init(...args) { const result = previous.init.apply(this, args); invokeInit(...args); return result; },
      update(...args) { const result = previous.update.apply(this, args); invokeUpdate(...args); return result; },
      chart(...args) { const result = previous.chart.apply(this, args); invokeChart(...args); return result; }
    });
  }
})();

/* ICARUS Horizon: read-only, source-qualified frozen research receipt observer.
 * The owner-authenticated server already verifies byte-pinned Blackbox releases.
 * This display checks server-qualified release ids and original ancestry.
 * A research fixture is never a verified link to paper portfolio observations.
 */
(function (root) {
  'use strict';
  const EMPTY = Object.freeze({status:'UNLINKED_OBSERVATION',linkage:'UNLINKED_OBSERVATION',
    execution_authorized:false,production_decision_authorized:false});
  const INVALID = Object.freeze({status:'UNAVAILABLE',linkage:'UNLINKED_OBSERVATION',
    execution_authorized:false,production_decision_authorized:false});
  // These exact receipt ids come from the reviewed, byte-pinned native releases.
  // The backend, not the browser, verifies the Python-canonical source bytes.
  const RELEASE_BUNDLE_SHA256 = '08c21b704788ea816f1f6523f7cc5bb5a12fd24bde55e6402ff9ba965ba92255';
  const HEX64 = /^[0-9a-f]{64}$/;
  const OBJECT = value => value !== null && typeof value === 'object' && !Array.isArray(value);

  function canonical(value, state={nodes:0}) {
    if (++state.nodes > 4096) throw new RangeError('research payload too complex');
    if (Array.isArray(value)) return value.map(entry => canonical(entry,state));
    if (OBJECT(value)) {
      const out = {};
      for (const key of Object.keys(value).sort()) {
        if (['__proto__','prototype','constructor'].includes(key)) throw new TypeError('unsafe key');
        out[key] = canonical(value[key],state);
      }
      return out;
    }
    if (value === null || typeof value === 'string' || typeof value === 'boolean' ||
        (typeof value === 'number' && Number.isFinite(value))) return value;
    throw new TypeError('invalid research JSON');
  }

  async function sha256Json(input, host) {
    if (typeof host?.TextEncoder !== 'function' || !host?.crypto?.subtle?.digest) throw new TypeError('WebCrypto required');
    const encoded = new host.TextEncoder().encode(JSON.stringify(canonical(input)));
    if (encoded.length > 65536) throw new RangeError('research payload too large');
    const digest = await host.crypto.subtle.digest('SHA-256',encoded);
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2,'0')).join('');
  }

  async function validateResearchSnapshot(snapshot, host=root) {
    try {
      if (!OBJECT(snapshot) || snapshot.status !== 'AVAILABLE' ||
          snapshot.authority !== 'READ_ONLY_RESEARCH_OBSERVABILITY' ||
          snapshot.research_active !== false || snapshot.execution_authorized !== false ||
          snapshot.production_decision_authorized !== false ||
          !OBJECT(snapshot.experiment) || !OBJECT(snapshot.horizon) ||
          snapshot.horizon.status !== 'AVAILABLE' ||
          snapshot.horizon.execution_authorized !== false ||
          snapshot.horizon.production_decision_authorized !== false) return {...INVALID};
      const experiment = snapshot.experiment, horizon = snapshot.horizon.receipt;
      if (!OBJECT(horizon) || experiment.schema !== 'icarus-blackbox-transfer-v1' ||
          horizon.schema !== 'icarus-blackbox-horizon-v1' ||
          experiment.evidence_grade !== 'SYNTHETIC_FIXTURE' ||
          horizon.evidence_grade !== 'SYNTHETIC_FIXTURE' ||
          experiment.execution_authorized !== false ||
          experiment.production_decision_authorized !== false ||
          horizon.research_active !== false || horizon.execution_authorized !== false ||
          horizon.production_decision_authorized !== false ||
          horizon.source_transfer?.parent_receipt_id !== experiment.receipt_id ||
          !Number.isSafeInteger(horizon.source_transfer.families) ||
          horizon.source_transfer.families < 1 || horizon.source_transfer.families > 128 ||
          !OBJECT(horizon.paired) || horizon.paired.status !== 'AMBIGUOUS' ||
          horizon.paired.lower !== '-1/4' || horizon.paired.upper !== '1/4' ||
          horizon.source_transfer.families !== 5 || horizon.source_transfer.nominal_cases !== 12 ||
          experiment.threshold !== 3 || experiment.score_decimal_places !== 12 ||
          horizon.application_status !== 'CANDIDATE_CALLABLES_NOT_NATIVE_CONSUMERS' ||
          !HEX64.test(experiment.receipt_id || '') || !HEX64.test(horizon.receipt_id || '')) return {...INVALID};
      // JSON.parse loses Python's float-vs-int distinction (e.g., 3.0 -> 3).
      // Do not attempt a browser hash of the parsed whole receipt. The authenticated
      // backend has already checked the original raw release SHA and receipt ids.
      // This fixed pair pin is an additional presentation gate, not a signer.
      const size = receipt => new host.TextEncoder().encode(JSON.stringify(canonical(receipt))).length;
      if (size(experiment) > 65536 || size(horizon) > 65536 ||
          await sha256Json({experiment:experiment.receipt_id,horizon:horizon.receipt_id},host) !==
            RELEASE_BUNDLE_SHA256) return {...INVALID};
      return {status:'FROZEN_RECEIPT_VERIFIED',linkage:'UNLINKED_OBSERVATION',
        evidence_grade:'SYNTHETIC_FIXTURE',horizon_receipt_id:horizon.receipt_id,
        parent_receipt_id:experiment.receipt_id,paired_status:horizon.paired.status,
        lower:String(horizon.paired.lower || ''),upper:String(horizon.paired.upper || ''),
        families:horizon.source_transfer.families,
        execution_authorized:false,production_decision_authorized:false};
    } catch (_) { return {...INVALID}; }
  }

  function makeController({load,cryptoHost=root,onChange=()=>{}}={}) {
    if (typeof load !== 'function' || typeof onChange !== 'function') throw new TypeError('source loader required');
    let generation=0,closed=false,result={...EMPTY};
    function publish(value) { result=value; if (!closed) onChange({...result}); return {...result}; }
    const revoke=()=>{++generation;return publish({...EMPTY});};
    return Object.freeze({
      async verify(selection) {
        if (closed) return {...INVALID};
        const mine=++generation;
        publish({...EMPTY});
        if (!OBJECT(selection) || !/^(main|cc[1-4])$/.test(selection.workspace || '') ||
          typeof selection.epoch !== 'string' || !selection.epoch ||
          typeof selection.revision !== 'string' || !selection.revision ||
          !Number.isSafeInteger(selection.cursor) || selection.cursor < 0) return {...EMPTY};
        let receipt;
        try { receipt=await load('/api/blackbox-research'); }
        catch (_) { if (closed || mine !== generation) return {status:'STALE_REQUEST'};return publish({...INVALID}); }
        if (closed || mine !== generation) return {status:'STALE_REQUEST'};
        const checked=await validateResearchSnapshot(receipt,cryptoHost);
        if (closed || mine !== generation) return {status:'STALE_REQUEST'};
        return publish(checked);
      },
      invalidate:revoke,
      reset:revoke,
      close() { if (!closed) { revoke(); closed=true; } },
      state:()=>({...result}),
    });
  }

  function install(host=root) {
    const previous=host?.IcarusExperience, horizon=host?.IcarusHorizon, doc=host?.document;
    if (!previous || !horizon || typeof horizon.getState !== 'function' || !doc?.createElement ||
        typeof previous.update !== 'function') return false;
    if (host.IcarusHorizonEvidenceOriginInstalled) return true;
    let element=null, status=null, detail=null, button=null, identity=null;
    const add=(parent, tag, text, className) => {
      const item=doc.createElement(tag); if (className) item.className=className;
      item.textContent=text; parent.append(item); return item;
    };
    const controller=makeController({
      load: async path => {
        if (!host.IcarusClient || typeof host.IcarusClient.shared !== 'function') throw new TypeError('authenticated workspace client unavailable');
        return host.IcarusClient.shared(path);
      },
      cryptoHost:host,
      onChange:result=>render(result),
    });
    function render(result) {
      if (!element || !status || !detail) return;
      status.setAttribute('data-status',result.status);
      if (result.status==='FROZEN_RECEIPT_VERIFIED') {
        status.textContent='Verified frozen research receipt · Synthetic fixture';
        detail.textContent='Horizon '+result.horizon_receipt_id.slice(0,12)+' · source '+
          result.parent_receipt_id.slice(0,12)+' · '+result.families+' structural families · '+
          result.paired_status+' ['+result.lower+', '+result.upper+']. Unlinked to observation.';
      } else if (result.status==='UNAVAILABLE') {
        status.textContent='Research source unavailable or unverified';
        detail.textContent='No historical decision evidence is attached to this observation. An authenticated owner and a qualified frozen receipt are required.';
      } else {
        status.textContent='Unlinked to observation';
        detail.textContent='Check the frozen Blackbox research receipt without inventing a portfolio-to-decision link.';
      }
    }
    function ensure() {
      const parent=doc.querySelector('#hzObservationPanel');
      if (!parent) { element=null; return false; }
      if (element?.parentElement===parent) return true;
      element=doc.createElement('section'); element.className='hz-origin';
      element.setAttribute('aria-label','Horizon research evidence origin');
      add(element,'span','RESEARCH / PROVENANCE','hz-origin-eyebrow');
      add(element,'h3','Verify the origin.','hz-origin-title');
      status=add(element,'p','Unlinked to observation','hz-origin-status');
      status.setAttribute('role','status'); status.setAttribute('aria-live','polite');
      detail=add(element,'p','Check the frozen Blackbox research receipt without inventing a portfolio-to-decision link.','hz-origin-detail');
      button=add(element,'button','Verify frozen source','hz-origin-button');
      button.type='button';
      button.addEventListener('click',()=>{
        const selected=horizon.getState();
        const context=normalizeIdentity(selected);
        if (!context) {controller.invalidate();return;}
        button.disabled=true;
        return controller.verify(context).finally(()=>{ if (button?.isConnected !== false) button.disabled=false; });
      });
      parent.appendChild(element);
      render(controller.state());
      return true;
    }
    function normalizeIdentity(selected) {
      if (!selected || !/^(main|cc[1-4])$/.test(selected.workspace||'') ||
          typeof selected.epoch !== 'string' || !selected.epoch ||
          !Number.isSafeInteger(selected.selectedTs) || selected.selectedTs < 0 ||
          selected.revision === null || selected.revision === undefined) return null;
      return {workspace:selected.workspace,epoch:selected.epoch,revision:String(selected.revision),cursor:selected.selectedTs};
    }
    function refresh() {
      const selected=normalizeIdentity(horizon.getState());
      const next=JSON.stringify(selected);
      if (next !== identity) {identity=next;controller.invalidate();}
      ensure();
    }
    const wrapper={...previous,
      update(...args) { const result=previous.update.apply(this,args); refresh();return result; },
    };
    if (typeof previous.init==='function') wrapper.init=function(...args){const result=previous.init.apply(this,args);refresh();return result;};
    if (typeof previous.chart==='function') wrapper.chart=function(...args){const result=previous.chart.apply(this,args);refresh();return result;};
    host.IcarusExperience=Object.freeze(wrapper);
    if (typeof doc.addEventListener==='function') {
      doc.addEventListener('icarus:horizon-selection',()=>refresh());
      // The native dashboard changes credentials through #saveTok without a reload.
      doc.addEventListener('click',event=>{ if (event.target?.closest?.('#saveTok')) controller.invalidate(); });
    }
    if (typeof host.addEventListener==='function') host.addEventListener('storage',event=>{
      if (!event || event.key === 'icarus-engine-token' || event.key === null) controller.invalidate();
    });
    if (typeof host.addEventListener==='function') host.addEventListener('pagehide',()=>controller.invalidate());
    host.IcarusHorizonEvidenceOriginInstalled=true;
    return true;
  }

  const api=Object.freeze({validateResearchSnapshot,makeController,install});
  root.IcarusHorizonEvidenceOrigin=api;
  if (typeof module!=='undefined' && module.exports) module.exports=api;
  if (typeof window!=='undefined' && window===root) install(root);
})(typeof window !== 'undefined' ? window : globalThis);
