(() => {
  'use strict';
  if (!window.IcarusWorkspace || window.IcarusWorkspace.id !== 'main') return;
  const cardId = 'icarus-verified-prop-firm-status';
  async function refresh() {
    try {
      const response = await fetch('/api/propfirm/dashboard-status', {cache: 'no-store', credentials: 'same-origin'});
      if (!response.ok) throw new Error('status unavailable');
      const snapshot = await response.json();
      const rows = Array.isArray(snapshot.verified_connections) ? snapshot.verified_connections : [];
      let card = document.getElementById(cardId);
      if (!rows.length) { card?.remove(); return; }
      if (!card) {
        card = document.createElement('section');
        card.id = cardId;
        card.setAttribute('aria-label', 'Verified prop firm connections');
        card.style.cssText = 'margin:12px 0;padding:12px 16px;border:1px solid #3c8b70;border-radius:10px;background:rgba(12,42,34,.78);color:#e8fff5';
        const heading = document.createElement('h2');
        heading.textContent = 'Verified prop firm connection';
        card.append(heading);
        const rowsNode = document.createElement('div');
        rowsNode.dataset.rows = 'true';
        card.append(rowsNode);
        const note = document.createElement('p');
        note.textContent = 'Account readback verified · compliance policy unverified · new intents blocked · no order authority';
        card.append(note);
        const link = document.createElement('a');
        link.href = '/connections';
        link.textContent = 'Manage broker / prop firm connections';
        card.append(link);
        document.body.prepend(card);
      }
      const rowsNode = card.querySelector('[data-rows]');
      rowsNode.replaceChildren();
      for (const row of rows) {
        const line = document.createElement('p');
        const program = typeof row.program === 'string' ? row.program : 'Program not assigned';
        line.textContent = row.firm + ' · ' + program + ' · ' + row.environment + ' · ' + row.status;
        rowsNode.append(line);
      }
    } catch (_) {
      document.getElementById(cardId)?.remove();
    }
  }
  refresh();
  window.setInterval(refresh, 10000);
})();
