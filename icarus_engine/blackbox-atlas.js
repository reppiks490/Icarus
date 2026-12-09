/* Read-only views derived from the same owner-authenticated research snapshot. */
window.IcarusBlackboxAtlas = (() => {
  'use strict';

  const byId = id => document.getElementById(id);
  // The server suppresses referrers. Retain only a known workspace name in this tab.
  let lastWorkspace;
  try { lastWorkspace = sessionStorage.getItem('icarus-atlas-workspace'); } catch {}
  if (/^cc[1-4]$/.test(lastWorkspace)) {
    const workspace = byId('atlas-workspace');
    workspace.href = '/dashboards/' + lastWorkspace;
    workspace.textContent = lastWorkspace.toUpperCase() + ' dashboard';
    const brand = document.querySelector('.brand');
    brand.href = workspace.href;
    brand.setAttribute('aria-label', 'ICARUS · Return to ' + workspace.textContent);
  }
  const domain = byId('atlas-domain');
  const filter = byId('atlas-filter');
  const side = byId('atlas-side');
  const weight = byId('atlas-weight');
  const caseList = byId('atlas-list');
  const detail = byId('atlas-detail');
  let cases = [];
  let selectedId = null;
  let benchmark = null;
  let applications = [];
  const subsystem = byId('atlas-subsystem');

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function reset() {
    cases = [];
    selectedId = null;
    benchmark = null;
    applications = [];
    subsystem.disabled = true;
    subsystem.replaceChildren(new Option('Unavailable', ''));
    byId('atlas-methods').textContent = 'Qualified Horizon receipt unavailable.';
    domain.replaceChildren(new Option('All domains', 'all'));
    filter.value = 'all';
    side.value = 'combined';
    weight.value = 'case';
    weight.disabled = true;
    byId('atlas-balance').textContent = 'Awaiting receipt';
    domain.disabled = filter.disabled = side.disabled = true;
    caseList.replaceChildren();
    detail.replaceChildren(element('h3', 'Case detail'), element('p', 'Awaiting a qualified transfer receipt.'));
    byId('atlas-bars').replaceChildren();
    byId('atlas-bench-source').textContent = 'Unavailable';
    byId('atlas-bench-status').textContent = 'Benchmark receipt unavailable';
    byId('atlas-matches').textContent = 'Awaiting receipt';
    for (const id of ['atlas-case-count','atlas-family-count','atlas-bench-count','atlas-oracle-count']) {
      byId(id).textContent = '—';
    }
  }

  function matches(item) {
    if (domain.value !== 'all' && item.domain !== domain.value) return false;
    if (filter.value === 'all') return true;
    if (filter.value === 'disagree') return item.candidate.predicted !== item.rival.predicted;
    return [item.candidate.outcome, item.rival.outcome].includes(filter.value);
  }

  function label(value) {
    return value === null ? 'Abstain' : value ? 'Positive' : 'Negative';
  }

  function methodCard(name, result) {
    const card = element('div', undefined, 'method');
    card.dataset.outcome = result.outcome;
    card.append(element('small', name), element('strong', result.outcome),
      element('span', label(result.predicted) + ' · score ' + (result.score ?? 'unavailable')));
    return card;
  }

  function selectCase(item) {
    selectedId = item.id;
    for (const button of caseList.children) {
      button.setAttribute('aria-pressed', String(button.dataset.caseId === selectedId));
    }
    const pair = element('div', undefined, 'method-pair');
    pair.append(methodCard('Candidate', item.candidate), methodCard('Rival', item.rival));
    detail.replaceChildren(element('p', 'Selected case', 'kicker'), element('h3', item.id),
      element('p', 'Expected label · ' + label(item.candidate.expected)), pair);
    const permalink = element('a', 'Permalink to this case', 'case-permalink');
    permalink.href = '#case=' + encodeURIComponent(item.id);
    detail.append(permalink);
    if (!item.family) {
      detail.append(element('p', 'Structural family unavailable for this case.', 'family-note'));
      return;
    }
    const others = item.family.members.filter(id => id !== item.id);
    detail.append(element('h4', 'Structural family'),
      element('p', others.length ? 'Other cases in this family' : 'This case is the only member.', 'family-note'));
    const links = element('div', undefined, 'family-links');
    for (const id of others) {
      const sibling = element('button', id);
      sibling.type = 'button';
      sibling.onclick = () => {
        domain.value = 'all';
        filter.value = 'all';
        renderCases(id);
        caseList.querySelector('[aria-pressed="true"]')?.focus();
      };
      links.append(sibling);
    }
    detail.append(links);
  }

  function drawBalance(visible) {
    const chart = byId('atlas-balance');
    chart.replaceChildren();
    if (!visible.length) {
      chart.textContent = 'No cases match the current filters.';
      return;
    }
    const byFamily = weight.value === 'family';
    if (byFamily && visible.some(item => !item.family)) {
      chart.textContent = 'Family membership unavailable for this selection.';
      return;
    }
    const groups = new Map();
    for (const item of visible) {
      const key = byFamily ? item.family.family : item.id;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(item);
    }
    chart.append(element('p', byFamily ? groups.size + ' structural families represented by ' +
      visible.length + ' visible cases' : groups.size + ' visible cases', 'balance-population'));
    for (const method of ['candidate', 'rival']) {
      const counts = {correct: 0, incorrect: 0, abstained: 0, mixed: 0};
      for (const members of groups.values()) {
        const outcomes = new Set(members.map(item => item[method].outcome));
        counts[outcomes.size === 1 ? outcomes.values().next().value : 'mixed']++;
      }
      const strip = element('div', undefined, 'outcome-strip');
      strip.setAttribute('aria-hidden', 'true');
      for (const [outcome, count] of Object.entries(counts)) {
        if (!count) continue;
        const segment = element('span');
        segment.dataset.outcome = outcome;
        segment.style.flexGrow = String(count);
        strip.append(segment);
      }
      const line = element('div', undefined, 'balance-row');
      line.append(element('b', method), strip,
        element('small', Object.entries(counts).map(([name, n]) => n + ' ' + name).join(' · ')));
      chart.append(line);
    }
  }

  function renderCases(preferred = selectedId) {
    const visible = cases.filter(matches);
    drawBalance(visible);
    byId('atlas-matches').textContent = visible.length + ' of ' + cases.length + ' cases';
    caseList.replaceChildren();
    for (const item of visible) {
      const button = element('button', item.id);
      button.type = 'button';
      button.dataset.caseId = item.id;
      button.append(element('small', item.candidate.predicted === item.rival.predicted ? 'Agree' : 'Differ'));
      button.onclick = () => selectCase(item);
      caseList.append(button);
    }
    if (visible.length) {
      selectCase(visible.find(item => item.id === preferred) ?? visible[0]);
    } else {
      selectedId = null;
      detail.replaceChildren(element('h3', 'No matching cases'), element('p', 'Choose another domain or outcome.'));
    }
  }

  function openCaseFromHash() {
    const hash = new URLSearchParams(location.hash.slice(1));
    const caseId = hash.get('case');
    if (!caseId || !cases.some(item => item.id === caseId)) return false;
    domain.value = 'all';
    filter.value = 'all';
    renderCases(caseId);
    byId('transfer').scrollIntoView();
    return true;
  }

  function loadCases(experiment, horizon) {
    const families = new Map();
    if (horizon) {
      for (const group of horizon.source_transfer.groups) {
        for (const member of group.members) families.set(member, group);
      }
      byId('atlas-family-count').textContent = horizon.source_transfer.families;
    }
    for (const group of experiment.domains) {
      domain.add(new Option(group.domain.replaceAll('_', ' '), group.domain));
      const rivals = new Map(group.rival.results.map(result => [result.case_id, result]));
      for (const candidate of group.candidate.results) {
        const id = candidate.case_id;
        const rival = rivals.get(id);
        if (!rival || rival.expected !== candidate.expected) throw new Error('Mismatched transfer cases');
        cases.push({id, domain: group.domain, candidate, rival, family: families.get(id)});
      }
    }
    byId('atlas-case-count').textContent = cases.length;
    domain.disabled = filter.disabled = weight.disabled = false;
    weight.querySelector('[value=family]').disabled = !horizon;
    if (!openCaseFromHash()) renderCases();
  }

  function drawPolicies() {
    const container = byId('atlas-bars');
    container.replaceChildren();
    if (!benchmark) return;
    const policies = Object.entries(benchmark.policies);
    const max = Math.max(0, ...policies.map(([, results]) => results[side.value].mae ?? 0));
    for (const [policy, results] of policies) {
      const stat = results[side.value];
      const row = element('div', undefined, 'policy-row');
      const track = element('div', undefined, 'policy-track');
      track.setAttribute('aria-hidden', 'true');
      const fill = element('span', undefined, 'policy-fill');
      fill.style.width = (max && stat.mae !== null ? 100 * stat.mae / max : 0) + '%';
      track.append(fill);
      const value = element('span', stat.mae === null ? 'MAE unavailable' : stat.mae + ' pts', 'policy-value');
      value.append(element('small', stat.within_4_points + ' / ' + stat.n + ' within 4 pts', 'policy-meta'));
      row.append(element('b', policy.replaceAll('_', ' ')), track, value);
      container.append(row);
    }
  }

  function renderOracle(payload) {
    const record = payload?.receipt;
    if (payload?.status !== 'AVAILABLE' || record?.schema !== 'oracle-phase22-dashboard-v1' ||
        record.evidence_grade !== 'retrospective_aggregate_falsification' ||
        record.execution_authorized !== false || record.forecast_issue_time_authenticated !== false ||
        !/^[0-9a-f]{40}$/.test(payload.source_commit)) return;
    benchmark = record;
    side.disabled = false;
    const coverage = record.scored_dates.length + ' / ' + record.target_dates.length;
    byId('atlas-bench-count').textContent = coverage;
    byId('atlas-bench-status').textContent = coverage + ' registered dates scored · ' +
      record.missing_dates.length + ' missing · retrospective aggregates';
    const source = element('a', 'Pinned Oracle exporter and historical inputs');
    source.href = 'https://github.com/reppiks490/icarus-oracle-blackbox/tree/' + payload.source_commit;
    byId('atlas-bench-source').replaceChildren(element('p', 'Scored · ' + (record.scored_dates.join(', ') || 'None')),
      element('p', 'Missing · ' + (record.missing_dates.join(', ') || 'None')), source,
      element('code', payload.sha256));
    drawPolicies();
  }

  const diagnostics = {
    paired_bounds: ['Paired outcome bounds', '#method-paired'],
    minimax_regret: ['Scenario regret', '#method-regret'],
    prequential: ['Delayed-outcome calibration', '#method-calibration'],
  };
  const destinations = {
    'Blackbox': ['Transfer case explorer', '#transfer'],
    'APEX': ['APEX on the main dashboard', '/#apex'],
    'Adaptive Brain': ['Adaptive Brain on the main dashboard', '/#brain'],
    'DREAMSTATE': ['Parallax / Dreamstate on the main dashboard', '/#parallax'],
    'PARALLAX': ['Parallax / Dreamstate on the main dashboard', '/#parallax'],
    'RIOS': ['RIOS research handoff', '#rios'],
    'Data Federation': ['Shared evidence on the main dashboard', '/#evidence'],
  };

  function drawMethods() {
    const list = element('ul', undefined, 'diagnostic-links');
    for (const {method, subsystems} of applications) {
      if (!subsystems.includes(subsystem.value)) continue;
      const diagnostic = diagnostics[method];
      const item = element('li');
      if (diagnostic) {
        const link = element('a', diagnostic[0]);
        link.href = diagnostic[1];
        item.append(link);
      } else {
        item.textContent = method;
      }
      list.append(item);
    }
    const area = byId('atlas-methods');
    area.replaceChildren(list);
    const destination = destinations[subsystem.value];
    if (destination) {
      const link = element('a', destination[0], 'destination');
      link.href = destination[1];
      area.append(link);
    }
  }

  function loadApplications(horizon) {
    if (!horizon) return;
    applications = horizon.applications;
    const names = [...new Set(applications.flatMap(app => app.subsystems))].sort();
    subsystem.replaceChildren(...names.map(name => new Option(name, name)));
    if (names.length) {
      subsystem.disabled = false;
      drawMethods();
    }
  }

  function render(data, qualifiedHorizon) {
    loadCases(data.experiment, qualifiedHorizon);
    loadApplications(qualifiedHorizon);
    byId('atlas-oracle-count').textContent = data.oracle.windows_scored + ' / ' + data.oracle.windows_frozen;
    renderOracle(data.oracle_benchmark);
  }

  subsystem.addEventListener('change', drawMethods);
  window.addEventListener('hashchange', openCaseFromHash);
  domain.addEventListener('change', () => renderCases());
  filter.addEventListener('change', () => renderCases());
  side.addEventListener('change', drawPolicies);
  weight.addEventListener('change', () => drawBalance(cases.filter(matches)));
  return Object.freeze({reset, render});
})();
