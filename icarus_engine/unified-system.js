'use strict';

(() => {
  const $ = id => document.getElementById('system-' + id);
  const tokenKey = 'icarus-engine-token';
  const labels = {
    CONTRIBUTING: 'Contributing', RECEIPT: 'Receipt available', REPORTED: 'Journal report',
    NO_RECEIPT: 'No receipt', REGISTRY_ONLY: 'Catalog entry', REFERENCED: 'Implementation referenced',
    RESEARCH_COMPONENT: 'Research component', UNVERIFIED: 'Unverified',
  };
  const stateText = value => labels[value] ?? String(value).toLowerCase().replaceAll('_', ' ');
  const score = value => Number.isFinite(value) ? value.toFixed(3) : 'Unavailable';
  let current = null;
  let activeId = null;
  let controller;
  let generation = 0;
  let cutoff = null;
  let timelineMode = 'all';

  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
  }

  function link(text, href) {
    const anchor = node('a', text, 'evidence-link');
    anchor.href = href;
    return anchor;
  }

  function metadata(rows) {
    const list = node('dl', undefined, 'metadata');
    for (const [label, value] of rows) list.append(node('dt', label), node('dd', String(value ?? 'Unavailable')));
    return list;
  }

  function token() {
    try {
      return localStorage.getItem(tokenKey);
    } catch {
      return null;
    }
  }

  function erase(status) {
    current = null;
    for (const id of ['count', 'contributors', 'finding-count']) $(id).textContent = '—';
    for (const id of ['search', 'filter', 'load-cutoff', 'cutoff']) $(id).disabled = true;
    $('status').textContent = status;
    $('matches').textContent = 'Awaiting inventory';
    $('members').replaceChildren(node('p', 'Inventory unavailable.', 'empty'));
    $('detail').replaceChildren(node('p', 'Select a subsystem to inspect its evidence.', 'empty'));
    $('findings').replaceChildren(node('p', 'Awaiting evidence.', 'empty'));
    $('replay').replaceChildren(node('p', 'Awaiting replay receipt.', 'empty'));
  }

  function showMember(member) {
    activeId = member.id;
    for (const item of $('members').querySelectorAll('button')) {
      item.setAttribute('aria-pressed', String(item.dataset.id === activeId));
    }
    const detail = $('detail');
    detail.replaceChildren(node('p', stateText(member.status), 'overline'), node('h3', member.title),
      node('p', member.job, 'role-description'), metadata([
        ['Owner', member.owner], ['Implementation', stateText(member.realization)],
        ['Registry', member.provenance], ['Comparable claims', member.contribution_count],
        ['Latest journal report', member.recorded_at],
      ]));
    if (member.detail) detail.append(node('p', member.detail, 'detail-line'));
    if ((member.link?.startsWith('/') && !member.link.startsWith('//')) || member.link === '#replay') {
      detail.append(link('Open subsystem view', member.link));
    }
    for (const receipt of member.receipts) {
      const card = node('details');
      card.append(node('summary', receipt.scope + ' · ' + stateText(receipt.status)),
        node('p', receipt.summary));
      if (receipt.reference) card.append(node('code', receipt.reference));
      detail.append(card);
    }
  }

  function showMembers() {
    if (!current) return;
    const query = $('search').value.trim().toLowerCase();
    const filter = $('filter').value;
    const rows = current.members.filter(member =>
      [member.id, member.title, member.owner, member.job].join(' ').toLowerCase().includes(query) &&
      (!filter || member.status === filter || member.realization === filter));
    $('matches').textContent = rows.length + ' of ' + current.members.length + ' subsystems';
    const buttons = rows.map(member => {
      const button = node('button');
      button.type = 'button';
      button.dataset.id = member.id;
      button.append(node('strong', member.title), node('small', stateText(member.status)));
      button.addEventListener('click', () => showMember(member));
      return button;
    });
    $('members').replaceChildren(...buttons);
    if (rows.length) {
      showMember(rows.find(item => item.id === activeId) ?? rows[0]);
    } else {
      $('members').append(node('p', 'No matching subsystems.', 'empty'));
      $('detail').replaceChildren(node('p', 'Change the filters to inspect another subsystem.', 'empty'));
    }
  }

  function showFindings(rows) {
    const target = $('findings');
    target.replaceChildren(node('p', 'Claims combine when they share a question, context and horizon. Sources with overlapping evidence count once.', 'note'));
    if (!rows.length) {
      target.append(node('p', 'No comparable journal claims in this window. Subsystem receipts are available in the directory.', 'empty'));
      return;
    }
    const list = node('ul', undefined, 'finding-list');
    for (const finding of rows) {
      const card = node('li', undefined, 'finding');
      const conflict = finding.directional_conflict;
      card.append(node('h3', finding.question), node('p', finding.context + ' · ' + finding.horizon_seconds + 's horizon'),
        node('p', stateText(finding.status) + ' · ' + finding.source_count + ' sources · ' +
          finding.family_count + ' evidence groups', conflict ? 'warning' : 'subtle'));
      if (finding.consensus_stance !== null) {
        card.append(node('p', 'Research stance ' + score(finding.consensus_stance) +
          ' · disagreement ' + score(finding.weighted_disagreement)));
      }
      const observed = node('details');
      observed.append(node('summary', 'Inspect contributors'));
      for (const entry of finding.contributors) {
        observed.append(metadata([['Source', entry.source], ['Stance', score(entry.stance)],
          ['Reported confidence', score(entry.confidence)], ['Observed', entry.observed_at],
          ['Recorded', entry.recorded_at], ['Evidence', entry.evidence.join(', ')]]));
      }
      card.append(observed);
      list.append(card);
    }
    target.append(list);
  }

  function timeline(record, section) {
    section.replaceChildren();
    const rows = record.timeline.filter(item => timelineMode === 'all' ||
      (timelineMode === 'missing' && (item.feature_available_at == null || !item.label_available_at_cutoff)) ||
      (timelineMode === 'late' && item.timely_control_rival_correct != null && item.rival_correct == null));
    const grid = node('div', undefined, 'replay-grid');
    const detail = node('div', undefined, 'replay-detail');
    function inspect(row) {
      for (const cell of grid.querySelectorAll('button')) {
        cell.setAttribute('aria-pressed', String(cell.dataset.id === row.id));
      }
      detail.replaceChildren(node('h3', 'Fold ' + row.fold + ' · bar ' + row.bar),
        metadata([['State', stateText(row.state)], ['Policy', row.selected],
          ['Adaptive policy correct', row.candidate_correct], ['Original-timing rival correct', row.rival_correct],
          ['Timely-input rival correct', row.timely_control_rival_correct],
          ['Feedback delay', row.feedback_delay_seconds == null ? null : row.feedback_delay_seconds + 's'],
          ['Outcome available at cutoff', row.label_available_at_cutoff ? 'Yes' : 'Pending']]));
      if (row.feature_event_hash) detail.append(node('code', row.feature_event_hash));
    }
    for (const row of rows) {
      const cell = node('button', String(row.bar));
      const missing = row.feature_available_at == null;
      const pending = !row.label_available_at_cutoff;
      cell.dataset.id = row.id;
      cell.dataset.grade = missing ? 'missing' : pending ? 'pending' : 'observed';
      cell.setAttribute('aria-label', 'Fold ' + row.fold + ', bar ' + row.bar + ', ' +
        (missing ? 'feature unavailable' : pending ? 'outcome pending' : stateText(row.state)));
      cell.addEventListener('click', () => inspect(row));
      grid.append(cell);
    }
    section.append(node('p', rows.length + ' of ' + record.timeline.length + ' frozen opportunities', 'subtle'), grid, detail);
    if (rows.length) inspect(rows[0]);
    else detail.append(node('p', 'No opportunities match this filter.', 'empty'));
  }

  function advantageChart(latent, operational) {
    const fraction = value => {
      const [top, bottom = '1'] = value.split('/');
      return Number(top) / Number(bottom);
    };
    const chart = node('figure', undefined, 'advantage-chart');
    chart.append(node('figcaption', 'Candidate minus rival correctness'));
    const axes = node('div', undefined, 'chart-axis');
    for (const name of ['Rival ahead', 'Tie', 'Candidate ahead']) axes.append(node('span', name));
    chart.append(axes);
    for (const [name, bounds] of [['Unknown outcomes', latent], ['Abstentions count as misses', operational]]) {
      if (!bounds) continue;
      const row = node('div', undefined, 'advantage-row');
      row.append(node('span', name), node('strong', bounds.lower + ' to ' + bounds.upper));
      const track = node('div', undefined, 'advantage-track');
      track.setAttribute('aria-hidden', 'true');
      const range = node('span', undefined, 'advantage-range');
      const left = (1 + fraction(bounds.lower)) * 50;
      const right = (1 + fraction(bounds.upper)) * 50;
      range.style.left = left + '%';
      range.style.width = (right - left) + '%';
      track.append(range);
      row.append(track);
      chart.append(row);
    }
    return chart;
  }

  function sensitivity(receipt) {
    const section = node('section', undefined, 'sensitivity');
    section.append(node('h3', 'Policy sensitivity'), node('p',
      'Each cell uses the same 48 opportunities and feedback cutoff. The score threshold controls when the adaptive policy abstains.', 'note'));
    const box = node('div', undefined, 'matrix-scroll');
    box.setAttribute('tabindex', '0');
    box.setAttribute('role', 'region');
    box.setAttribute('aria-label', 'Availability and abstention threshold results');
    const table = node('table');
    const heading = node('tr');
    for (const name of ['Input timing', 'Threshold 0.00', 'Threshold 0.20', 'Threshold 0.40']) {
      const cell = node('th', name);
      cell.scope = 'col';
      heading.append(cell);
    }
    const head = node('thead');
    head.append(heading);
    const body = node('tbody');
    for (const [id, title] of [['timely', 'Timely'], ['original', 'Original delay'], ['stress', 'Stress delay']]) {
      const cells = receipt.sensitivity.filter(item => item.schedule === id);
      const row = node('tr');
      const name = node('th');
      name.scope = 'row';
      name.append(node('strong', title), node('small', cells[0].features_missing + ' feature gaps'));
      row.append(name);
      for (const item of cells) {
        const cell = node('td');
        cell.dataset.status = item.operational.status;
        cell.append(node('strong', item.selected + ' selections'), node('small',
          item.operational.lower + ' to ' + item.operational.upper));
        row.append(cell);
      }
      body.append(row);
    }
    table.append(head, body);
    box.append(table);
    section.append(box, node('p', 'Ranges show candidate minus rival correctness with abstentions counted as misses.', 'note'));
    return section;
  }

  function timingDecomposition(receipt) {
    const section = node('section', undefined, 'sensitivity');
    section.append(node('h3', 'When did timing matter?'),
      node('p', 'The four cells hold the threshold at 0.20 and switch input delivery during development, holdout, or both.', 'note'));
    const grid = node('ul', undefined, 'stage-list timing-cells');
    for (const cell of receipt.timing_decomposition) {
      const item = node('li', undefined, 'stage');
      const title = stateText(cell.development) + ' development · ' + stateText(cell.holdout) + ' holdout';
      item.append(node('h4', title), node('p', cell.selected + ' of ' + cell.operational.population + ' selected'),
        node('small', cell.development_labels + ' development labels · ' + cell.features_missing + ' holdout feature gaps'));
      grid.append(item);
    }
    section.append(grid);
    return section;
  }

  function showReplay(wrapper) {
    const target = $('replay');
    const receipt = wrapper?.receipt;
    if (wrapper?.status !== 'AVAILABLE' || receipt?.evidence_grade !== 'SYNTHETIC_REPLAY' ||
        receipt.execution_authorized !== false || receipt.production_decision_authorized !== false) {
      target.replaceChildren(node('p', wrapper?.status === 'CURRENT_ONLY'
        ? 'Return to the latest view to inspect the replay.' : 'Verified replay receipt unavailable.', 'empty'));
      return;
    }
    const stats = receipt.counts;
    const limits = receipt.horizon;
    const operational = receipt.horizon_operational;
    target.replaceChildren(node('p', 'Synthetic replay · public source revisions and a frozen opportunity set', 'overline'),
      metadata([['Frozen opportunities', stats.opportunities], ['Comparable outcomes', limits.paired],
        ['Adaptive selections', stats.selected], ['Adaptive abstentions', stats.abstained],
        ['Feature unavailable at decision', stats.feature_unavailable], ['Outcome still pending', stats.pending_labels],
        ['Feature gaps with timely delivery', receipt.timely_control?.feature_unavailable],
        ['Extra fixed-rival cases with timely delivery', stats.timely_control_extra_scored]]),
      advantageChart(limits, operational));
    const stages = node('ol', undefined, 'stage-list');
    for (const stage of receipt.stages) {
      const item = node('li', undefined, 'stage');
      item.append(node('h3', stage.title), node('p', stage.detail));
      stages.append(item);
    }
    const toolbar = node('label', 'Inspect opportunities');
    const select = node('select');
    select.append(new Option('All opportunities', 'all'), new Option('Missing feature or outcome', 'missing'),
      new Option('Extra cases scored with timely inputs', 'late'));
    select.value = timelineMode;
    toolbar.append(select);
    const board = node('div', undefined, 'replay-board');
    select.addEventListener('change', () => {
      timelineMode = select.value;
      timeline(receipt, board);
    });
    const provenance = node('details');
    provenance.append(node('summary', 'Source revisions and receipt'), node('code', receipt.receipt_id));
    const sourceList = node('ul');
    for (const [repo, commit] of Object.entries(receipt.sources)) {
      if (!/^reppiks490\/[A-Za-z0-9_-]+$/.test(repo) || !/^[a-f0-9]{40}$/.test(commit)) continue;
      const item = node('li');
      item.append(link(repo + ' · ' + commit.slice(0, 8), 'https://github.com/' + repo + '/commit/' + commit));
      sourceList.append(item);
    }
    provenance.append(sourceList);
    const questions = node('details');
    questions.append(node('summary', 'Follow-up experiments'),
      node('p', 'Repeat the same availability intervention on a fresh, frozen cohort. Keep the policy and feedback cutoff fixed while varying the input delay.'),
      node('p', 'Investigate which development examples change when timely input expands the training set. Validate the finding on new windows with thresholds fixed before outcomes arrive.'));
    target.append(stages, sensitivity(receipt), timingDecomposition(receipt), toolbar, board, provenance, questions);
    timeline(receipt, board);
  }

  function render(data) {
    if (data.schema_version !== 'icarus-unified-system-v1' || data.scope !== 'MAIN_ENGINE_RESEARCH' ||
        data.execution_authorized !== false || data.production_decision_authorized !== false) {
      throw new Error('Invalid unified system snapshot');
    }
    current = data;
    $('count').textContent = data.coverage.members;
    $('contributors').textContent = data.coverage.with_contributions;
    $('finding-count').textContent = data.findings.length;
    $('status').textContent = (data.mode === 'AS_OF' ? 'Journal as of ' : 'Latest view · ') +
      data.as_of + ' · ' + stateText(data.journal.status) + ' journal · ' + data.journal.records + ' records';
    if (data.journal.window_limited) $('status').textContent += ' · bounded window';
    if (data.journal.rejected) $('status').textContent += ' · ' + data.journal.rejected + ' rejected records';
    $('latest').hidden = data.mode !== 'AS_OF';
    if ($('filter').options.length === 1) {
      for (const value of ['CONTRIBUTING', 'RECEIPT', 'REPORTED', 'NO_RECEIPT', 'REGISTRY_ONLY']) {
        $('filter').add(new Option(stateText(value), value));
      }
    }
    for (const id of ['search', 'filter', 'load-cutoff', 'cutoff']) $(id).disabled = false;
    showMembers();
    showFindings(data.findings);
    showReplay(data.replay);
  }

  async function refresh() {
    const request = ++generation;
    controller?.abort();
    const pending = controller = new AbortController();
    const auth = token();
    erase(auth ? 'Loading snapshot…' : 'Owner access required. Sign in from the main dashboard.');
    if (!auth) return;
    const path = '/api/unified-system' + (cutoff === null ? '' : '?as_of=' + encodeURIComponent(cutoff));
    const timeout = setTimeout(() => pending.abort(), 8000);
    try {
      const result = await fetch(path, {headers: {Authorization: 'Bearer ' + auth},
        cache: 'no-store', signal: pending.signal});
      if (!result.ok) throw new Error(result.status === 400 ? 'Choose a valid UTC cutoff at or before the current time.'
        : 'Unified research snapshot unavailable. Owner access is required.');
      const data = await result.json();
      if (request !== generation) return;
      if (auth !== token()) {
        refresh();
        return;
      }
      render(data);
    } catch (error) {
      if (request === generation) {
        const message = error.message?.startsWith('Choose') ? error.message : 'Unified research snapshot unavailable.';
        erase(message);
        // Keep the cutoff editable after a failed historical read.
        if (cutoff !== null && auth === token()) {
          $('latest').hidden = false;
          $('cutoff').disabled = $('load-cutoff').disabled = false;
        }
      }
    } finally {
      clearTimeout(timeout);
    }
  }

  function clearSession() {
    ++generation;
    controller?.abort();
    cutoff = null;
    activeId = null;
    timelineMode = 'all';
    $('search').value = $('filter').value = $('cutoff').value = '';
    $('latest').hidden = true;
    erase('Owner evidence has been cleared.');
  }

  $('search').addEventListener('input', showMembers);
  $('filter').addEventListener('change', showMembers);
  $('refresh').addEventListener('click', refresh);
  $('latest').addEventListener('click', () => {
    cutoff = null;
    $('latest').hidden = true;
    refresh();
  });
  $('time-form').addEventListener('submit', event => {
    event.preventDefault();
    const date = new Date($('cutoff').value + 'Z');
    if (!Number.isFinite(date.getTime())) return;
    cutoff = date.toISOString();
    $('latest').hidden = false;
    refresh();
  });
  window.addEventListener('storage', event => {
    if (event.key === null || event.key === tokenKey) {
      clearSession();
      refresh();
    }
  });
  window.addEventListener('pagehide', clearSession);
  window.addEventListener('pageshow', event => { if (event.persisted) refresh(); });
  try {
    const prior = sessionStorage.getItem('icarus-atlas-workspace');
    if (/^cc[1-4]$/.test(prior)) {
      $('return').href = '/dashboards/' + prior;
      $('return').textContent = prior.toUpperCase() + ' dashboard';
    }
  } catch (error) {
    if (!(error instanceof DOMException)) throw error;
  }
  refresh();
})();
