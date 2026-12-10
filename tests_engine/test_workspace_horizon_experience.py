"""Offline contracts for the integrated Horizon inspection experience.

These tests execute the shipped JavaScript in Node.  They validate its data
semantics and integration boundary; they do not claim graphical browser coverage.
The module is compatible with both unittest and pytest collection.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "icarus_engine" / "experience-ui.js"
NODE = shutil.which("node")
MARKER = "/* ICARUS HORIZON OBSERVATORY */"


def node_result(expression: str):
    source = SOURCE.read_text(encoding="utf-8")
    if MARKER not in source:
        raise AssertionError("The shipped experience script has no Horizon integration")
    horizon = MARKER + source.split(MARKER, 1)[1]
    driver = r"""
const vm = require('node:vm');
const calls = {init: [], update: [], chart: [], network: []};
const preferences = new Map();
const host = {
  console,
  URL, URLSearchParams, AbortController,
  document: {
    documentElement: {dataset: {}, classList: {add(){}, remove(){}, toggle(){}}},
    body: {appendChild(){}, append(){}},
    hidden: false,
    getElementById(){ return null; },
    querySelector(){ return null; },
    querySelectorAll(){ return []; },
    addEventListener(){}, removeEventListener(){}
  },
  location: {origin: 'http://icarus.invalid', pathname: '/', hash: '', href: 'http://icarus.invalid/'},
  localStorage: {
    getItem(key){ return preferences.get(key) ?? null; },
    setItem(key,value){ preferences.set(key,String(value)); },
    removeItem(key){ preferences.delete(key); }
  },
  IcarusClient: {context: {id: 'main'}, href(){ return '/'; }},
  IcarusExperience: Object.freeze({
    init(...args){ calls.init.push(args); },
    update(...args){ calls.update.push(args); },
    chart(...args){ calls.chart.push(args); }
  }),
  matchMedia(){ return {matches: false, addEventListener(){}, removeEventListener(){}}; },
  addEventListener(){}, removeEventListener(){},
  setTimeout(){ return 1; }, clearTimeout(){},
  setInterval(){ return 1; }, clearInterval(){},
  requestAnimationFrame(){ return 1; }, cancelAnimationFrame(){},
  queueMicrotask(callback){ callback(); },
  MutationObserver: class {observe(){} disconnect(){}},
  ResizeObserver: class {observe(){} disconnect(){}},
  fetch(...args){ calls.network.push(args); throw new Error('Unexpected network access'); },
  __calls: calls
};
host.window = host;
const context = vm.createContext(host);
"""
    driver += "\nvm.runInContext(" + json.dumps(horizon) + ", context);\n"
    driver += "const result = vm.runInContext(" + json.dumps(expression) + ", context);\n"
    driver += "process.stdout.write(JSON.stringify(result));\n"
    completed = subprocess.run(
        [NODE, "-"], input=driver, text=True, capture_output=True,
        encoding="utf-8", timeout=15, check=False,
    )
    if completed.returncode:
        raise AssertionError(completed.stderr or completed.stdout)
    return json.loads(completed.stdout)


@unittest.skipUnless(NODE, "Node is required for shipped JavaScript contracts")
class HorizonMathContracts(unittest.TestCase):
    def test_normalization_rejects_coerced_and_nonfinite_observations(self):
        result = node_result("""IcarusHorizon.normalizeSeries([
          null, {}, {ts: '1', equity: 100}, {ts: 1, equity: '100'},
          {ts: true, equity: 100}, {ts: 1, equity: null},
          {ts: -1, equity: 100}, {ts: NaN, equity: 100},
          {ts: Infinity, equity: 100}, {ts: 8.64e12 + 1, equity: 100},
          {ts: 1, equity: Infinity},
          {ts: 1, equity: NaN}, {ts: 0, equity: 0},
          {ts: 3, equity: -5}, {ts: 2, equity: 103}
        ])""")
        self.assertEqual(result, [
            {"ts": 0, "equity": 0},
            {"ts": 2, "equity": 103},
            {"ts": 3, "equity": -5},
        ])

    def test_normalization_sorts_last_duplicate_and_preserves_input(self):
        result = node_result("""(() => {
          const rows = [{ts: 3, equity: 30}, {ts: 1, equity: 10},
                        {ts: 2, equity: 20}, {ts: 1, equity: 15}];
          const before = JSON.stringify(rows);
          const value = IcarusHorizon.normalizeSeries(rows);
          return {value, unchanged: before === JSON.stringify(rows)};
        })()""")
        self.assertTrue(result["unchanged"])
        self.assertEqual(result["value"], [
            {"ts": 1, "equity": 15},
            {"ts": 2, "equity": 20},
            {"ts": 3, "equity": 30},
        ])

    def test_normalization_keeps_latest_bounded_unique_samples(self):
        result = node_result("""(() => {
          const rows = Array.from({length: 5000}, (_, i) => ({ts: 4999-i, equity: i}));
          rows.push({ts: 4999, equity: 777});
          const samples = IcarusHorizon.normalizeSeries(rows);
          return {count: samples.length, first: samples[0], last: samples.at(-1),
                  unique: new Set(samples.map(row => row.ts)).size};
        })()""")
        self.assertEqual(result["count"], 4096)
        self.assertEqual(result["unique"], 4096)
        self.assertEqual(result["first"], {"ts": 904, "equity": 4095})
        self.assertEqual(result["last"], {"ts": 4999, "equity": 777})

    def test_nonarray_input_is_an_empty_series(self):
        result = node_result("""[null, undefined, {}, 'samples', 5].map(
          input => IcarusHorizon.normalizeSeries(input))""")
        self.assertEqual(result, [[], [], [], [], []])

    def test_drawdown_selects_largest_percentage_not_largest_cash_loss(self):
        result = node_result("""IcarusHorizon.drawdown([
          {ts: 1, equity: 100}, {ts: 2, equity: 80},
          {ts: 3, equity: 1000}, {ts: 4, equity: 850}
        ])""")
        self.assertEqual(result["peak"], {"ts": 1, "equity": 100})
        self.assertEqual(result["trough"], {"ts": 2, "equity": 80})
        self.assertAlmostEqual(result["fraction"], -0.2)

    def test_drawdown_returns_actual_ordered_peak_and_trough(self):
        result = node_result("""IcarusHorizon.drawdown([
          {ts: 0, equity: 100000}, {ts: 1, equity: 102300},
          {ts: 2, equity: 99300}, {ts: 3, equity: 103340}
        ])""")
        self.assertEqual(result["peak"]["ts"], 1)
        self.assertEqual(result["trough"]["ts"], 2)
        self.assertAlmostEqual(result["fraction"], -3000 / 102300)

    def test_no_positive_peak_is_unavailable_rather_than_zero_risk(self):
        result = node_result("""[
          IcarusHorizon.drawdown([]),
          IcarusHorizon.drawdown([{ts: 1, equity: 100}]),
          IcarusHorizon.drawdown([{ts: 1, equity: 0}, {ts: 2, equity: -1}])
        ]""")
        self.assertEqual(result, [None, None, None])

    def test_rising_positive_series_has_zero_decline(self):
        result = node_result("""IcarusHorizon.drawdown([
          {ts: 1, equity: 100}, {ts: 2, equity: 110}, {ts: 3, equity: 120}
        ])""")
        self.assertEqual(result["fraction"], 0)
        self.assertLessEqual(result["peak"]["ts"], result["trough"]["ts"])

    def test_delta_preserves_direction_and_zero_denominator_is_unqualified(self):
        result = node_result("""[
          IcarusHorizon.delta(100, 125), IcarusHorizon.delta(100, 80),
          IcarusHorizon.delta(0, 15), IcarusHorizon.delta(-10, 5)
        ]""")
        self.assertEqual(result[0], {"amount": 25, "fraction": 0.25})
        self.assertEqual(result[1], {"amount": -20, "fraction": -0.2})
        self.assertEqual(result[2], {"amount": 15, "fraction": None})
        self.assertEqual(result[3], {"amount": 15, "fraction": None})

    def test_delta_rejects_unavailable_and_nonfinite_inputs(self):
        result = node_result("""[
          IcarusHorizon.delta(null, 100), IcarusHorizon.delta(100, null),
          IcarusHorizon.delta('100', 101), IcarusHorizon.delta(100, '101'),
          IcarusHorizon.delta(NaN, 1), IcarusHorizon.delta(1, Infinity),
          IcarusHorizon.delta(-1e308, 1e308)
        ]""")
        self.assertEqual(result, [None] * 7)

    def test_existing_presentation_hooks_are_preserved_without_network(self):
        result = node_result("""(() => {
          IcarusExperience.init({onThemeChanged(){}});
          IcarusExperience.update({assets: [], equity_series: [], equity_epoch: 'test'}, 'overview');
          IcarusExperience.chart({symbol: 'NQ', bars: [], fills: []}, 80, null);
          return {init: __calls.init.length, update: __calls.update.length,
                  chart: __calls.chart.length, network: __calls.network.length,
                  frozen: Object.isFrozen(IcarusHorizon)};
        })()""")
        self.assertEqual(result, {"init": 1, "update": 1, "chart": 1, "network": 0, "frozen": True})


@unittest.skipUnless(NODE, "Node is required for shipped JavaScript contracts")
class HorizonSelectionContracts(unittest.TestCase):
    def state_result(self, scenario: str):
        return node_result("""(() => {
          const api = IcarusHorizon;
          const rows = [{ts: 10, equity: 100}, {ts: 20, equity: 120}, {ts: 30, equity: 90}];
          const observation = changes => ({assets: [{symbol: 'NQ'}], equity_series: rows,
            equity_epoch: 'epoch-a', config_revision: 7, uptime_sec: 100, ...changes});
          const fill = {symbol: 'NQ', workspace_id: 'main', config_revision: 7,
            fills: [{ts: 20, side: 'buy', qty: 1, price: 120, live: true}]};
        """ + scenario + "\n})()")

    def drawdown_result(self, scenario: str):
        # Mount the shipped module in a minimal host and invoke its real click
        # handler. This covers interval state created by the UI, not an exposed
        # test-only setter or a reconstruction of the drawdown implementation.
        return self.state_result("""
          const listeners = new Map();
          document.addEventListener = (kind, callback) => {
            if (!listeners.has(kind)) listeners.set(kind, []);
            listeners.get(kind).push(callback);
          };
          const anchor = {classList: {add(){}},
            insertAdjacentElement(_, section) {
              section.isConnected = true; section.previousElementSibling = this;
            }};
          const chart = {closest(){ return anchor; }};
          const view = {contains(){ return true; }};
          document.getElementById = id => id === 'view' ? view : id === 'eqChart' ? chart : null;
          document.createElement = () => ({setAttribute(){},
            remove(){ this.isConnected = false; }, querySelector(){ return null; },
            querySelectorAll(){ return []; }, contains(){ return true; }});
          api.init();
          const drawdownRows = [{ts: 10, equity: 100}, {ts: 20, equity: 120},
                                {ts: 30, equity: 80}, {ts: 40, equity: 110}];
          api.update(observation({equity_series: drawdownRows}), 'overview');
          api.pinReference();
          const button = {disabled: false, dataset: {hzAction: 'drawdown'}};
          listeners.get('click')[0]({target: {closest(){ return button; }}});
          const before = api.getState();
        """ + scenario)

    def test_drawdown_interval_clears_when_peak_leaves_without_moving_cursor(self):
        result = self.drawdown_result("""
          api.update(observation({equity_series: [drawdownRows[2], drawdownRows[3],
            {ts: 50, equity: 100}]}), 'overview');
          return {before, after: api.getState()};
        """)
        self.assertEqual(result["before"]["interval"], {
            "start": 20, "end": 30, "peakEquity": 120, "troughEquity": 80,
        })
        self.assertIsNone(result["after"]["interval"])
        self.assertEqual(result["after"]["selectedTs"], 30)
        self.assertFalse(result["after"]["followingLatest"])
        self.assertEqual(result["after"]["reference"], result["before"]["reference"])
        self.assertIn("endpoints are no longer present unchanged", result["after"]["notice"])

    def test_drawdown_interval_clears_corrected_endpoints_and_preserves_reference(self):
        for timestamp, corrected_equity in ((20, 125), (30, 85)):
            with self.subTest(timestamp=timestamp):
                result = self.drawdown_result("""
                  const corrected = drawdownRows.map(row => row.ts === """ + str(timestamp) + """ ?
                    {...row, equity: """ + str(corrected_equity) + """} : row);
                  api.update(observation({equity_series: corrected}), 'overview');
                  return {before, after: api.getState()};
                """)
                self.assertIsNone(result["after"]["interval"])
                self.assertEqual(result["after"]["selectedTs"], 30)
                self.assertFalse(result["after"]["followingLatest"])
                self.assertEqual(result["after"]["reference"], result["before"]["reference"])
                self.assertIn("endpoints are no longer present unchanged", result["after"]["notice"])

    def test_new_larger_drawdown_clears_interval_without_reselecting_its_trough(self):
        result = self.drawdown_result("""
          api.update(observation({equity_series: [...drawdownRows,
            {ts: 50, equity: 150}, {ts: 60, equity: 80}]}), 'overview');
          return {before, after: api.getState()};
        """)
        self.assertIsNone(result["after"]["interval"])
        self.assertEqual(result["after"]["selectedTs"], 30)
        self.assertFalse(result["after"]["followingLatest"])
        self.assertEqual(result["after"]["reference"], result["before"]["reference"])
        self.assertIn("largest sampled percentage drawdown changed", result["after"]["notice"])

    def test_unchanged_maximum_retains_drawdown_interval_when_samples_arrive(self):
        result = self.drawdown_result("""
          api.update(observation({equity_series: [...drawdownRows,
            {ts: 50, equity: 130}]}), 'overview');
          return {before, after: api.getState()};
        """)
        self.assertEqual(result["after"]["interval"], result["before"]["interval"])
        self.assertEqual(result["after"]["selectedTs"], 30)
        self.assertEqual(result["after"]["reference"], result["before"]["reference"])

    def test_clearing_reference_emits_updated_selection_with_null_reference(self):
        result = self.state_result("""
          const events = [];
          window.CustomEvent = class {
            constructor(type, options) { this.type = type; this.detail = options.detail; }
          };
          document.dispatchEvent = event => { events.push(event); return true; };
          api.update(observation(), 'overview');
          api.selectTimestamp(20); api.pinReference();
          const pinned = events.at(-1), count = events.length;
          api.clearReference();
          return {pinned, cleared: events.at(-1), addedEvents: events.length - count,
                  state: api.getState()};
        """)
        self.assertEqual(result["addedEvents"], 1)
        self.assertEqual(result["pinned"]["detail"]["reference_ts"], 20)
        self.assertEqual(result["cleared"]["type"], "icarus:horizon-selection")
        self.assertIsNone(result["cleared"]["detail"]["reference_ts"])
        self.assertEqual(result["cleared"]["detail"]["selected_ts"], 20)
        self.assertEqual(result["cleared"]["detail"]["workspace_id"], "main")
        self.assertEqual(result["state"]["selectedTs"], 20)
        self.assertIsNone(result["state"]["reference"])

    def test_review_cursor_moves_without_redefining_pinned_reference(self):
        result = self.state_result("""
          api.update(observation(), 'overview');
          const initially = api.getState();
          const selected = api.selectTimestamp(20), pinned = api.pinReference();
          api.selectTimestamp(30);
          api.update(observation({equity_series: [...rows, {ts: 40, equity: 125}], uptime_sec: 101}), 'overview');
          return {initially, selected, pinned, after: api.getState()};
        """)
        self.assertEqual(result["initially"]["selectedTs"], 30)
        self.assertTrue(result["initially"]["followingLatest"])
        self.assertTrue(result["selected"])
        self.assertTrue(result["pinned"])
        self.assertEqual(result["after"]["selectedTs"], 30)
        self.assertFalse(result["after"]["followingLatest"])
        self.assertEqual(result["after"]["reference"]["ts"], 20)
        self.assertEqual(result["after"]["reference"]["equity"], 120)
        self.assertEqual(result["after"]["sampleCount"], 4)

    def test_follow_latest_advances_without_moving_reference(self):
        result = self.state_result("""
          api.update(observation(), 'overview');
          api.selectTimestamp(20); api.pinReference();
          api.selectTimestamp(30, true);
          api.update(observation({equity_series: [...rows, {ts: 40, equity: 125}]}), 'overview');
          return api.getState();
        """)
        self.assertEqual(result["selectedTs"], 40)
        self.assertTrue(result["followingLatest"])
        self.assertEqual(result["reference"]["ts"], 20)

    def test_workspace_epoch_revision_and_restart_each_clear_old_identity(self):
        for change in ("workspace", "epoch", "revision", "uptime"):
            with self.subTest(change=change):
                result = self.state_result("""
                  api.update(observation(), 'asset:NQ');
                  api.chart(fill); api.selectTimestamp(20); api.pinReference();
                  const before = api.getState();
                  const mode = """ + json.dumps(change) + """;
                  if (mode === 'workspace') IcarusClient.context.id = 'cc2';
                  const changes = mode === 'epoch' ? {equity_epoch: 'epoch-b'} :
                    mode === 'revision' ? {config_revision: 8} :
                    mode === 'uptime' ? {uptime_sec: 1} : {};
                  api.update(observation(changes), 'overview');
                  return {before, after: api.getState()};
                """)
                self.assertEqual(result["before"]["cachedAssets"], ["NQ"])
                self.assertIsNotNone(result["before"]["reference"])
                self.assertIsNone(result["after"]["reference"])
                self.assertEqual(result["after"]["cachedAssets"], [])
                self.assertEqual(result["after"]["selectedTs"], 30)
                self.assertTrue(result["after"]["followingLatest"])

    def test_unqualified_epoch_or_workspace_cannot_pin_a_reference(self):
        result = self.state_result("""
          api.update(observation({equity_epoch: null}), 'overview');
          const noEpoch = api.pinReference();
          IcarusClient.context.id = 'foreign';
          api.update(observation(), 'overview');
          return {noEpoch, noWorkspace: api.pinReference(), state: api.getState()};
        """)
        self.assertFalse(result["noEpoch"])
        self.assertFalse(result["noWorkspace"])
        self.assertEqual(result["state"]["workspace"], "unknown")
        self.assertIsNone(result["state"]["reference"])

    def test_window_loss_clears_reference_and_recovers_review_cursor(self):
        result = self.state_result("""
          api.update(observation(), 'overview');
          api.selectTimestamp(20); api.pinReference();
          api.update(observation({equity_series: [{ts: 30, equity: 90}, {ts: 40, equity: 125}]}), 'overview');
          return api.getState();
        """)
        self.assertIsNone(result["reference"])
        self.assertEqual(result["selectedTs"], 40)
        self.assertTrue(result["followingLatest"])

    def test_changed_reference_value_is_not_silently_rewritten(self):
        result = self.state_result("""
          api.update(observation(), 'overview');
          api.selectTimestamp(20); api.pinReference();
          api.update(observation({equity_series: rows.map(row => row.ts === 20 ? {...row, equity: 115} : row)}), 'overview');
          return api.getState();
        """)
        self.assertEqual(result["selectedTs"], 20)
        self.assertIsNone(result["reference"])
        self.assertIn("unchanged", result["notice"])

    def test_snapshot_accessor_does_not_expose_mutable_reference(self):
        result = self.state_result("""
          api.update(observation(), 'overview');
          api.selectTimestamp(20); api.pinReference();
          const exposed = api.getState();
          exposed.reference.ts = 999; exposed.reference.equity = 999;
          exposed.cachedAssets.push('INJECTED');
          return api.getState();
        """)
        self.assertEqual(result["reference"]["ts"], 20)
        self.assertEqual(result["reference"]["equity"], 120)
        self.assertEqual(result["cachedAssets"], [])

    def test_invalid_selection_and_pane_do_not_change_state(self):
        result = self.state_result("""
          api.update(observation(), 'overview');
          const before = api.getState();
          const attempts = [api.selectTimestamp(999), api.selectTimestamp('20'),
            api.selectTimestamp(NaN), api.setPane('untrusted')];
          return {before, after: api.getState(), attempts};
        """)
        self.assertEqual(result["attempts"], [False] * 4)
        self.assertEqual(result["before"], result["after"])

    def test_no_observations_and_explicit_reset_remove_cached_evidence(self):
        result = self.state_result("""
          api.update(observation(), 'asset:NQ'); api.chart(fill);
          api.selectTimestamp(20); api.pinReference();
          api.update(observation({equity_series: []}), 'asset:NQ');
          const empty = api.getState();
          api.update(observation(), 'asset:NQ'); api.chart(fill);
          api.reset('Native observations expired');
          return {empty, reset: api.getState()};
        """)
        for state in result.values():
            self.assertEqual(state["sampleCount"], 0)
            self.assertIsNone(state["selectedTs"])
            self.assertIsNone(state["reference"])
            self.assertEqual(state["cachedAssets"], [])
        self.assertIsNone(result["reset"]["workspace"])
        self.assertEqual(result["reset"]["notice"], "Native observations expired")

    def test_fill_cache_requires_current_asset_view_and_known_epoch(self):
        result = self.state_result("""
          api.update(observation(), 'overview'); api.chart(fill);
          const overview = api.getState().cachedAssets;
          api.update(observation(), 'asset:ES'); api.chart(fill);
          const otherAsset = api.getState().cachedAssets;
          api.update(observation({equity_epoch: null}), 'asset:NQ'); api.chart(fill);
          const unknownEpoch = api.getState().cachedAssets;
          api.update(observation(), 'asset:NQ'); api.chart(fill);
          return {overview, otherAsset, unknownEpoch, admitted: api.getState().cachedAssets};
        """)
        self.assertEqual(result, {"overview": [], "otherAsset": [], "unknownEpoch": [], "admitted": ["NQ"]})

    def test_fill_response_cannot_be_relabelled_as_the_current_identity(self):
        for changes in (
            "{workspace_id: 'cc3'}",
            "{workspace_id: undefined}",
            "{config_revision: 6}",
            "{config_revision: undefined}",
            "{equity_epoch: 'epoch-before-restart'}",
            "{equity_epoch: null}",
        ):
            with self.subTest(changes=changes):
                result = self.state_result("""
                  api.update(observation(), 'asset:NQ');
                  api.chart({...fill, ...""" + changes + """});
                  return api.getState().cachedAssets;
                """)
                self.assertEqual(result, [])

    def test_rejected_chart_identity_revokes_an_existing_cached_asset(self):
        result = self.state_result("""
          api.update(observation(), 'asset:NQ'); api.chart(fill);
          const before = api.getState().cachedAssets;
          api.chart({...fill, config_revision: 6});
          return {before, after: api.getState().cachedAssets};
        """)
        self.assertEqual(result, {"before": ["NQ"], "after": []})

    def test_unqualified_fill_source_is_labeled_until_qualified_or_reset(self):
        result = self.state_result("""
          api.update(observation(), 'asset:NQ');
          api.chart({symbol: 'NQ', fills: fill.fills});
          const rejected = api.getState();
          api.chart(fill);
          const qualified = api.getState();
          api.chart({...fill, config_revision: 6});
          api.reset('Observations expired');
          return {rejected, qualified, reset: api.getState()};
        """)
        self.assertEqual(result["rejected"]["cachedAssets"], [])
        self.assertIn("workspace and configuration identity", result["rejected"]["fillNotice"])
        self.assertIn("unavailable", result["rejected"]["fillNotice"])
        self.assertEqual(result["qualified"]["cachedAssets"], ["NQ"])
        self.assertEqual(result["qualified"]["fillNotice"], "")
        self.assertEqual(result["reset"]["fillNotice"], "")

    def test_unversioned_main_chart_stays_in_the_native_surface(self):
        result = self.state_result("""
          api.update(observation({config_revision: null}), 'asset:NQ');
          api.chart({symbol: 'NQ', fills: fill.fills});
          return api.getState().cachedAssets;
        """)
        self.assertEqual(result, [])

    def test_qualified_command_centre_chart_is_available_in_its_own_workspace(self):
        result = self.state_result("""
          IcarusClient.context.id = 'cc1';
          api.update(observation(), 'asset:NQ');
          api.chart({...fill, workspace_id: 'cc1', equity_epoch: 'epoch-a'});
          return api.getState().cachedAssets;
        """)
        self.assertEqual(result, ["NQ"])


if __name__ == "__main__":
    unittest.main()
