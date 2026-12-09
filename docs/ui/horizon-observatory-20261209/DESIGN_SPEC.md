# Icarus Horizon — visual design and interaction contract

Date: 2026-12-09.

## Purpose and placement

The owner requested a substantially more beautiful Icarus interface and integration into the existing dashboard. The design keeps the native paper-equity chart as the principal surface, then adds a contextual Horizon deck immediately after its card. Portfolio selection and recorded data remain the foundation of the experience.

This document defines the visual layer and its component contract. Runtime behavior, evidence joins, and validation receipts belong to the implementation and handoff documents in this directory. Styling does not give research output live decision authority.

## Visual direction

The design uses the application's existing worlds, with a restrained observatory identity: a large chart, confident numerical typography, an editorial Horizon heading, a small static horizon emblem, and thin lines that connect the visual hierarchy. The important change is stronger composition and continuity between chart inspection and evidence.

The native Portfolio and Engine cards are direct siblings in a shared two-column summary row, placed before the chart in both DOM and visual order. Each spans six grid columns on desktop and a full row at 760px and below. The native chart receives a full-width grid span, more breathing room, and a quiet accent rim. The additional deck has three visual levels: the application surface, a contextual inspector, and a raised reference panel. The selected equity value is prominent; timestamps, source state, and explanatory text remain readable but secondary.

The atmosphere comes from a low-opacity corner gradient and a static CSS emblem. Neither represents data, activity, scientific confidence, or system health. There are no new external images, font requests, or continuously animated decorations in this component.

## Theme contract

`#horizonDeck.horizon-deck` inherits the current `--surface`, `--surface-2`, `--ink`, `--ink-2`, `--ring`, `--s1`, and `--warn` variables. No root theme is forced or rewritten. All existing world selections remain in control of the page palette.

For the neutral dark and light themes, the deck retains the established portfolio color identities:

| Semantic role | Light | Dark |
| --- | --- | --- |
| Portfolio selection and primary controls | `#106c84` | `#79e6ef` |
| Drawdown and attention | `#925015` | `#ffc681` |
| Essential text | Existing `--ink` | Existing `--ink` |
| Supporting text | Existing `--ink-2` | Existing `--ink-2` |

World themes use their existing accent and attention colors. The light Chibi world's optional gold, ice, and amethyst accents receive scoped deeper equivalents on the deck and native equity card so pale accent choices remain readable. Root palette variables remain untouched. Source status is written explicitly; the default source label is neutral rather than a green health indicator.

Calculated contrast for the neutral base combinations is 7.73:1 for light secondary text, 9.72:1 for dark secondary text, 5.69:1 for the light primary button, and 13.31:1 for the dark primary button. These calculations cover those token pairs, not every rendered state or world. Browser and accessibility checks must still inspect actual composition, opacity, focus, and hover behavior.

## Composition and typography

- Desktop deck padding: 20–34px, dependent on available viewport width.
- Main regions: 22–28px gaps, with a larger separation between the selection summary and evidence.
- Horizon heading: 29–42px Georgia/serif, paired with the application's normal system sans text.
- Selected equity: 32–52px with tabular numerals and restrained letter spacing.
- Ordinary component text: 12–14px. Supporting prose uses comfortable line height; essential values are not reduced to fit.
- Surfaces: 22px outer radius on larger screens, 16px on smaller screens; controls and method links use smaller radii.
- Inspector/reference layout: approximately 1.45:1 on wide screens, stacking at 760px.

The chart's SVG aspect ratio, bitmap dimensions, and drawing algorithms are unchanged by these styles. Any future renderer change must preserve precise value-to-pixel mapping and native chart inspection behavior.

## DOM contract

| Component | Required classes and intent |
| --- | --- |
| Root | `section#horizonDeck.horizon-deck`, placed inside `#view` after the native equity card |
| Native summaries | `#heroCard.hz-overview-summary` followed by `#engineCard.hz-overview-summary`, before equity; preserve native contents and pair only direct siblings under `#view` |
| Native equity card | Add `hz-equity-surface`; preserve its existing classes and contents |
| Header | `.hz-head`, containing `.hz-heading`, `.hz-eyebrow`, `h2`, `.hz-subtitle`, `.hz-emblem`, and `.hz-source` |
| Selected moment | `.hz-moment-row`, `.hz-moment`, `.hz-kicker`, `.hz-equity`, `.hz-time`, `.hz-change`, `.hz-note` |
| Controls | `.hz-controls`, native `.hz-button` buttons/links, optional `.hz-primary`, `.hz-range-field` with label and `.hz-range` native input |
| Evidence | `.hz-body`, `.hz-inspector`, `.hz-tabs` with native buttons and `aria-pressed`, `.hz-panel`, `.hz-facts` definition list |
| Missing evidence | `.hz-empty` with specific explanatory text |
| Fills | `.hz-fill-list`, `.hz-fill-symbol`, `.hz-fill-meta` |
| Research methods | `.hz-method-grid` containing native buttons or links with `.hz-method`, a `b` label and `small` description |
| Reference | `.hz-reference`, `h3`, `.hz-reference-state`, `.hz-reference-value`, `.hz-reference-delta`, `.hz-reference-actions` |
| Footer | `.hz-footer` with source labels and real navigation links |

The emblem must be `aria-hidden="true"`. Inactive panels must use `hidden`, which the component explicitly honors. Keep status and result text available without hover. Long IDs and timestamps may wrap rather than being silently clipped.

## Interaction principles

1. A selected chart observation is shared context. Changing an inspection tab should preserve the portfolio, selected moment, and source identity.
2. Evidence records must identify their timing and source. A nearby fill or signal is an association until a verified join supports a stronger claim.
3. Missing data should be described in the relevant panel. A missing evidence join must not be replaced with a generated causal explanation.
4. Reference snapshots and future hypothetical branches must retain their own timestamp. The review cursor should not silently redefine a saved reference or branch.
5. Horizon methods remain visibly qualified by their evidence contracts. Bounds, regret, calibration, and structural families should eventually have coordinated visual views, but their current research status must remain explicit.

## Responsive and accessibility requirements

At 760px and below, the source label moves beneath the heading, selection metrics stack, the range input receives a full row, and the evidence/reference columns become one column. At 380px and below, padding and emblem size reduce further. The main page must remain usable at 320px without horizontal overflow.

Buttons, reference actions, footer links, and the native equity inspection controls use a minimum 44px action height. The product goal is generous touch operation; it is separate from WCAG's 24×24 CSS px minimum criterion and its exceptions.

Native controls and keyboard focus are retained. Active inspection tabs use both text and selected styling. Source and data states must not depend on color alone. `data-motion="off"` and `prefers-reduced-motion: reduce` suppress optional transitions. Forced-colors mode removes decorative backgrounds and retains visible component boundaries and selected controls.

The new styles only transition control background, border, and text color. They do not animate charts on refresh, pulse status indicators, or imply activity through decorative motion.

## Verification and acceptance

The CSS change is appended to `icarus_engine/experience-ui.css`; its preexisting 357,512-byte prefix was preserved with SHA-256 `6a2ada51341e676b4256665c360590a0e0978d48d53c74863b7b1dbc2c4e7376`. `git diff --check` passed for this file. These are source checks, not visual-browser verification.

Before shipping, verify the integrated component at 320, 390, 768, 1024, and 1440px; neutral light/dark plus representative existing worlds; keyboard-only operation; reduced motion; and forced colors. Confirm that controls update both the displayed values and the underlying selection, and that no element hides the native equity inspector or changes its plot geometry.

Browser evidence should record the actual integrated dashboard state. A standalone concept, DOM simulation, or image mockup must not be reported as verification of the running application.

## Primary references

- [W3C — Target Size (Minimum)](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html): minimum target dimensions and exceptions; distinction from the 44×44 enhanced criterion.
- [W3C — Contrast (Minimum)](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html): 4.5:1 ordinary text and 3:1 large text requirements, with documented exceptions.
- [W3C — CSS reduced-motion technique](https://www.w3.org/WAI/WCAG22/Techniques/css/C39): suppressing optional interaction motion through the user's motion preference.
- [MDN — ResizeObserver](https://developer.mozilla.org/en-US/docs/Web/API/ResizeObserver): responding to component size changes, including those caused by opening an inspector rather than resizing the viewport.
- [Lightweight Charts — synchronized crosshairs](https://tradingview.github.io/lightweight-charts/examples/crosshair/sync-crosshairs): a reference implementation for future chart coordination. Its logical-range example assumes matching sample times; differently sampled Icarus series require timestamp-aware alignment.

The references support accessibility and implementation decisions. Visual proportions, type sizes, spacing, and material treatment are design choices for Icarus.
