/* PEPE ASCENSION — original procedural companion sprite.
 *
 * No bitmap atlas, no downloaded art, no borrowed character: every mark is a
 * handful of canvas paths recomputed from a few scalars. That keeps resident
 * memory flat (there is nothing to decode or retain) and lets one small
 * drawing routine cover every behaviour and rank.
 *
 * Presentation only. The sprite renders a state derived from real fabric
 * events; it never reads or implies market state.
 */
(function (global) {
  'use strict';

  var BEHAVIORS = {
    idle: { label: 'Idle', accent: '#8fd0ff' },
    deep_reasoning: { label: 'Deep reasoning', accent: '#9bb8ff' },
    terminal_execution: { label: 'Terminal execution', accent: '#7ef0a8' },
    debugging: { label: 'Debugging', accent: '#ffb45c' },
    scientific_research: { label: 'Scientific research', accent: '#8fe6e0' },
    collaboration: { label: 'Inter-agent collaboration', accent: '#d7a8ff' },
    skill_acquisition: { label: 'Skill acquisition', accent: '#ffe08a' },
    remote_computation: { label: 'Remote computation', accent: '#8fd0ff' },
    frustration: { label: 'Frustration', accent: '#ff8a7a' },
    breakthrough: { label: 'Verified breakthrough', accent: '#ffd76a' }
  };

  var MOODS = {
    calm: '#8fd0ff', focused: '#9bb8ff', social: '#d7a8ff',
    curious: '#ffe08a', frustrated: '#ff8a7a', triumphant: '#ffd76a'
  };

  var BODY = '#6dbb4c';
  var BODY_DARK = '#4f9436';
  var BELLY = '#cfe8a8';
  var EYE = '#f7fbf2';
  var PUPIL = '#10160d';
  var GOLD = '#e8c46a';

  function clamp(value, low, high) {
    return value < low ? low : value > high ? high : value;
  }

  /* One blink phase shared by every pose, so blinks never double-fire. */
  function blinkAmount(t) {
    var phase = t % 4.2;
    return phase < 0.11 ? 0.12 : 1;
  }

  function ellipse(ctx, x, y, rx, ry) {
    ctx.beginPath();
    ctx.ellipse(x, y, Math.max(0.001, rx), Math.max(0.001, ry), 0, 0, Math.PI * 2);
    ctx.fill();
  }

  function ring(ctx, x, y, radius, width) {
    ctx.beginPath();
    ctx.arc(x, y, Math.max(0.001, radius), 0, Math.PI * 2);
    ctx.lineWidth = width;
    ctx.stroke();
  }

  /* Behaviour-specific overlays. Each reads only scalars. */
  function overlay(ctx, behavior, t, intensity, accent) {
    var pulse = 0.5 + 0.5 * Math.sin(t * 2.4);
    ctx.save();
    ctx.strokeStyle = accent;
    ctx.fillStyle = accent;
    ctx.globalAlpha = 0.55 + 0.35 * intensity;

    if (behavior === 'deep_reasoning') {
      for (var i = 0; i < 3; i += 1) {
        var angle = t * (0.9 + i * 0.25) + i * 2.1;
        ctx.globalAlpha = 0.35 + 0.3 * pulse;
        ellipse(ctx, 0.5 + Math.cos(angle) * 0.36, 0.40 + Math.sin(angle) * 0.12, 0.017, 0.017);
      }
    } else if (behavior === 'terminal_execution') {
      ctx.globalAlpha = 0.75;
      ctx.fillStyle = '#0b1408';
      ctx.fillRect(0.30, 0.62, 0.40, 0.16);
      ctx.fillStyle = accent;
      for (var row = 0; row < 3; row += 1) {
        var offset = (t * 0.6 + row * 0.33) % 1;
        ctx.globalAlpha = 0.35 + 0.45 * (1 - offset);
        ctx.fillRect(0.33, 0.645 + offset * 0.09, 0.20 + 0.10 * row, 0.012);
      }
      ctx.globalAlpha = 0.9;
      ctx.fillRect(0.60, 0.645, 0.045, 0.012);
    } else if (behavior === 'debugging') {
      var sweep = 0.5 + Math.sin(t * 1.6) * 0.18;
      ctx.globalAlpha = 0.8;
      ring(ctx, sweep, 0.38, 0.078, 0.012);
      ctx.beginPath();
      ctx.moveTo(sweep + 0.06, 0.44);
      ctx.lineTo(sweep + 0.13, 0.52);
      ctx.lineWidth = 0.014;
      ctx.stroke();
    } else if (behavior === 'scientific_research') {
      ctx.globalAlpha = 0.5 + 0.25 * pulse;
      ctx.beginPath();
      ctx.arc(0.5, 0.52, 0.30, Math.PI * 1.05, Math.PI * 1.55);
      ctx.lineWidth = 0.01;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(0.5, 0.52, 0.265, Math.PI * 1.65, Math.PI * 1.95);
      ctx.stroke();
      ctx.globalAlpha = 0.8;
      for (var dot = 0; dot < 3; dot += 1) {
        ellipse(ctx, 0.26 + dot * 0.075, 0.21 + (dot % 2) * 0.04, 0.010, 0.010);
      }
      /* a small field-notes card distinguishes research from plain reasoning */
      ctx.globalAlpha = 0.30;
      ctx.fillStyle = accent;
      ctx.fillRect(0.70, 0.29, 0.14, 0.18);
      ctx.globalAlpha = 0.85;
      ctx.strokeStyle = accent;
      ctx.lineWidth = 0.006;
      ctx.strokeRect(0.70, 0.29, 0.14, 0.18);
      for (var line = 0; line < 3; line += 1) {
        ctx.beginPath();
        ctx.moveTo(0.725, 0.335 + line * 0.042);
        ctx.lineTo(0.815 - line * 0.012, 0.335 + line * 0.042);
        ctx.stroke();
      }
    } else if (behavior === 'collaboration') {
      ctx.globalAlpha = 0.75;
      ellipse(ctx, 0.84, 0.60, 0.085, 0.075);
      ellipse(ctx, 0.815, 0.565, 0.022, 0.022);
      ellipse(ctx, 0.865, 0.565, 0.022, 0.022);
      ctx.globalAlpha = 0.35 + 0.3 * pulse;
      ctx.beginPath();
      ctx.moveTo(0.62, 0.56);
      ctx.quadraticCurveTo(0.72, 0.48, 0.80, 0.55);
      ctx.lineWidth = 0.012;
      ctx.stroke();
    } else if (behavior === 'skill_acquisition') {
      var lift = 0.02 + 0.02 * pulse;
      ctx.globalAlpha = 0.9;
      ctx.beginPath();
      ctx.moveTo(0.80, 0.26 - lift);
      ctx.lineTo(0.83, 0.32 - lift);
      ctx.lineTo(0.89, 0.32 - lift);
      ctx.lineTo(0.845, 0.36 - lift);
      ctx.lineTo(0.86, 0.42 - lift);
      ctx.lineTo(0.80, 0.38 - lift);
      ctx.lineTo(0.74, 0.42 - lift);
      ctx.lineTo(0.755, 0.36 - lift);
      ctx.lineTo(0.71, 0.32 - lift);
      ctx.lineTo(0.77, 0.32 - lift);
      ctx.closePath();
      ctx.fill();
      ctx.globalAlpha = 0.30 + 0.3 * pulse;
      ring(ctx, 0.5, 0.58, 0.35 + 0.015 * pulse, 0.008);
    } else if (behavior === 'remote_computation') {
      ctx.globalAlpha = 0.75;
      ctx.beginPath();
      ctx.arc(0.23, 0.25, 0.055, Math.PI * 0.15, Math.PI * 0.95);
      ctx.lineWidth = 0.012;
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(0.23, 0.305);
      ctx.lineTo(0.23, 0.375);
      ctx.stroke();
      for (var wave = 0; wave < 3; wave += 1) {
        ctx.globalAlpha = 0.45 - wave * 0.11;
        ring(ctx, 0.23, 0.25, 0.085 + wave * 0.045 + 0.015 * pulse, 0.007);
      }
    } else if (behavior === 'frustration') {
      ctx.globalAlpha = 0.55;
      for (var puff = 0; puff < 3; puff += 1) {
        var rise = (t * 0.45 + puff * 0.33) % 1;
        ctx.globalAlpha = 0.42 * (1 - rise);
        ellipse(ctx, 0.34 + puff * 0.16, 0.30 - rise * 0.20, 0.035 + rise * 0.02, 0.028 + rise * 0.02);
      }
    } else if (behavior === 'breakthrough') {
      ctx.globalAlpha = 0.30 + 0.35 * pulse;
      for (var ray = 0; ray < 10; ray += 1) {
        var a = (ray / 10) * Math.PI * 2 + t * 0.25;
        ctx.beginPath();
        ctx.moveTo(0.5 + Math.cos(a) * 0.26, 0.5 + Math.sin(a) * 0.26);
        ctx.lineTo(0.5 + Math.cos(a) * (0.33 + 0.02 * pulse), 0.5 + Math.sin(a) * (0.33 + 0.02 * pulse));
        ctx.lineWidth = 0.010;
        ctx.stroke();
      }
      ctx.globalAlpha = 0.75;
      ring(ctx, 0.5, 0.16, 0.075, 0.012);
    }
    ctx.restore();
  }

  function accessories(ctx, rank) {
    if (rank >= 1) {
      /* Scout's pendant: rank 1 must read differently from Hatchling */
      ctx.save();
      ctx.fillStyle = GOLD;
      ctx.globalAlpha = 0.8;
      ellipse(ctx, 0.5, 0.688, 0.018, 0.018);
      ctx.restore();
    }
    if (rank >= 2) {
      /* collar under the chin: reads as rank at 160 px without crossing the face */
      ctx.save();
      ctx.globalAlpha = 0.7;
      ctx.strokeStyle = GOLD;
      ctx.beginPath();
      ctx.arc(0.5, 0.52, 0.245, Math.PI * 0.18, Math.PI * 0.82);
      ctx.lineWidth = 0.012;
      ctx.stroke();
      ctx.restore();
    }
    if (rank >= 3) {
      ctx.save();
      ctx.fillStyle = GOLD;
      ctx.globalAlpha = 0.9;
      ctx.beginPath();
      ctx.moveTo(0.38, 0.24);
      ctx.lineTo(0.44, 0.14);
      ctx.lineTo(0.50, 0.22);
      ctx.lineTo(0.56, 0.14);
      ctx.lineTo(0.62, 0.24);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    }
    if (rank >= 4) {
      /* chest bars: Architect must not look identical to Researcher */
      ctx.save();
      ctx.fillStyle = GOLD;
      ctx.globalAlpha = 0.85;
      ellipse(ctx, 0.365, 0.700, 0.032, 0.014);
      ellipse(ctx, 0.635, 0.700, 0.032, 0.014);
      ctx.restore();
    }
    if (rank >= 5) {
      ctx.save();
      ctx.globalAlpha = 0.5;
      ctx.strokeStyle = GOLD;
      ring(ctx, 0.5, 0.10, 0.10, 0.010);
      ctx.restore();
    }
    if (rank >= 6) {
      ctx.save();
      ctx.globalAlpha = 0.85;
      ctx.fillStyle = GOLD;
      ctx.font = 'bold 0.11px sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('\u03a9', 0.5, 0.095);
      ctx.restore();
    }
  }

  /**
   * Draw one frame. `state` is {behavior, mood, intensity, rank, t}.
   * Every coordinate is derived from scalars; nothing is allocated per frame
   * except transient canvas path state owned by the 2D context.
   */
  function draw(ctx, state) {
    if (!ctx) return false;
    var behavior = BEHAVIORS[state.behavior] ? state.behavior : 'idle';
    var accent = BEHAVIORS[behavior].accent;
    var t = typeof state.t === 'number' && isFinite(state.t) ? state.t : 0;
    var intensity = clamp(typeof state.intensity === 'number' ? state.intensity : 0.3, 0, 1);
    var rank = clamp(state.rank | 0, 0, 6);
    var breathe = 1 + Math.sin(t * 1.7) * 0.012;
    var eyes = blinkAmount(t);
    var squash = behavior === 'frustration' ? 1 - 0.02 * (0.5 + 0.5 * Math.sin(t * 6)) : 1;
    var lean = behavior === 'deep_reasoning' ? Math.sin(t * 0.7) * 0.015 : 0;

    ctx.save();
    ctx.clearRect(0, 0, 1, 1);
    ctx.translate(0.5 + lean, 0.5);
    ctx.scale(breathe, breathe * squash);
    ctx.translate(-0.5, -0.5);

    /* body + belly */
    ctx.fillStyle = BODY;
    ellipse(ctx, 0.5, 0.62, 0.30, 0.26);
    ctx.fillStyle = BELLY;
    ellipse(ctx, 0.5, 0.68, 0.19, 0.15);

    /* head merges into body */
    ctx.fillStyle = BODY;
    ellipse(ctx, 0.5, 0.44, 0.29, 0.25);

    /* eye domes */
    ctx.fillStyle = BODY_DARK;
    ellipse(ctx, 0.385, 0.315, 0.115, 0.105);
    ellipse(ctx, 0.615, 0.315, 0.115, 0.105);
    ctx.fillStyle = EYE;
    ellipse(ctx, 0.385, 0.315, 0.098, 0.088 * eyes);
    ellipse(ctx, 0.615, 0.315, 0.098, 0.088 * eyes);

    /* pupils track the current behaviour */
    var gazeX = behavior === 'collaboration' ? 0.022 : behavior === 'deep_reasoning' ? -0.010 : 0;
    var gazeY = behavior === 'deep_reasoning' ? -0.014 : behavior === 'terminal_execution' ? 0.012 : 0;
    ctx.fillStyle = PUPIL;
    ellipse(ctx, 0.385 + gazeX, 0.315 + gazeY, 0.040, 0.046 * eyes);
    ellipse(ctx, 0.615 + gazeX, 0.315 + gazeY, 0.040, 0.046 * eyes);
    ctx.fillStyle = 'rgba(255,255,255,0.85)';
    ellipse(ctx, 0.372 + gazeX, 0.300 + gazeY, 0.012, 0.012 * eyes);
    ellipse(ctx, 0.602 + gazeX, 0.300 + gazeY, 0.012, 0.012 * eyes);

    /* brows: the clearest read of mood at 160 px */
    ctx.strokeStyle = BODY_DARK;
    ctx.lineWidth = 0.018;
    var brow = behavior === 'frustration' || behavior === 'debugging' ? -0.022 : behavior === 'breakthrough' ? 0.020 : 0;
    ctx.beginPath();
    ctx.moveTo(0.318, 0.228 + brow);
    ctx.lineTo(0.448, 0.238 - brow * 0.6);
    ctx.moveTo(0.682, 0.228 + brow);
    ctx.lineTo(0.552, 0.238 - brow * 0.6);
    ctx.stroke();

    /* nostrils + mouth */
    ctx.fillStyle = BODY_DARK;
    ellipse(ctx, 0.480, 0.405, 0.009, 0.007);
    ellipse(ctx, 0.520, 0.405, 0.009, 0.007);
    ctx.strokeStyle = BODY_DARK;
    ctx.lineWidth = 0.016;
    ctx.beginPath();
    if (behavior === 'frustration' || behavior === 'debugging') {
      ctx.moveTo(0.435, 0.492);
      ctx.quadraticCurveTo(0.500, 0.452, 0.565, 0.492);
    } else if (behavior === 'breakthrough') {
      ctx.moveTo(0.430, 0.470);
      ctx.quadraticCurveTo(0.500, 0.545, 0.570, 0.470);
    } else {
      ctx.moveTo(0.440, 0.478);
      ctx.quadraticCurveTo(0.500, 0.512, 0.560, 0.478);
    }
    ctx.stroke();

    /* cheeks take the mood colour, so mood is a visible property rather than
       a value the sprite stores and ignores */
    var cheekColor = (state.mood && MOODS[state.mood]) ? MOODS[state.mood] : accent;
    ctx.globalAlpha = 0.35;
    ctx.fillStyle = cheekColor;
    ellipse(ctx, 0.300, 0.455, 0.045, 0.028);
    ellipse(ctx, 0.700, 0.455, 0.045, 0.028);
    ctx.globalAlpha = 1;

    accessories(ctx, rank);
    overlay(ctx, behavior, t, intensity, accent);
    ctx.restore();
    return true;
  }

  global.IcarusPepeSprites = {
    BEHAVIORS: BEHAVIORS,
    MOODS: MOODS,
    draw: draw,
    palette: { body: BODY, bodyDark: BODY_DARK, belly: BELLY, eye: EYE, pupil: PUPIL, gold: GOLD }
  };
})(typeof window !== 'undefined' ? window : globalThis);
