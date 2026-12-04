/* Read-only firm connectivity indicator for the primary ICARUS dashboard. */
(() => {
  'use strict';
  const header = document.querySelector('.top .state');
  if (!header) return;
  const status = document.createElement('span');
  status.className = 'badge';
  status.id = 'propfirmStatus';
  status.setAttribute('role', 'status');
  status.setAttribute('aria-live', 'polite');
  status.textContent = 'Firm · not connected';
  const refresh = document.createElement('button');
  refresh.className = 'icon-btn';
  refresh.type = 'button';
  refresh.id = 'propfirmStatusRefresh';
  refresh.textContent = 'Firm status';
  refresh.setAttribute('aria-label', 'Refresh prop firm connection status');
  const anchor = document.getElementById('btnPal');
  if (anchor) {
    header.insertBefore(status, anchor);
    header.insertBefore(refresh, anchor);
  } else {
    header.append(status, refresh);
  }

  let busy = false;
  async function update() {
    if (busy) return;
    const token = localStorage.getItem('icarus-engine-token') || '';
    if (!token) {
      status.textContent = 'Firm · token required';
      return;
    }
    busy = true;
    refresh.disabled = true;
    status.textContent = 'Firm · checking';
    try {
      const headers = {Authorization: 'Bearer ' + token};
      const [accountResponse, bridgeResponse] = await Promise.all([
        fetch('/api/account-connections', {headers, credentials: 'same-origin', cache: 'no-store'}),
        fetch('/api/mffu-bridge', {headers, credentials: 'same-origin', cache: 'no-store'}),
      ]);
      const accounts = accountResponse.ok ? await accountResponse.json() : null;
      const bridge = bridgeResponse.ok ? await bridgeResponse.json() : null;
      const connected = bridge?.connection_status === 'CONNECTED_SIMULATED'
        ? 'My Funded Futures · ' + (bridge.profile?.program || 'plan unverified') +
          ' · NinjaTrader Simulation connected · owner-attested · firm identity unverified · orders blocked'
        : '';
      const limits = bridge?.public_rule_preview?.limits;
      const preview = connected && limits
        ? ' · inactive rule preview: ' + limits.max_minis + ' minis / ' + limits.max_micros +
          ' micros; max loss $' + limits.max_loss_usd +
          (limits.daily_loss_usd == null ? '; no daily loss limit' : '; daily loss  +
          '; Tier 1 news ' + (limits.tier1_news_allowed ? 'allowed by plan preview' : 'blocked by plan preview')
        : '';
      const other = Array.isArray(accounts?.dashboard_status)
        ? accounts.dashboard_status.map(row =>
            row.firm + ' · ' + row.program + ' · ' + row.status +
            ' · read-only · firm affiliation unverified · orders disarmed')
        : [];
      if (connected) other.push(connected + preview);
      status.textContent = other.length ? other.join(' | ') : 'Firm · no fresh account connection';
    } catch {
      status.textContent = 'Firm · connection status unavailable';
    } finally {
      busy = false;
      refresh.disabled = false;
    }
  }
  refresh.addEventListener('click', update);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && localStorage.getItem('icarus-engine-token')) update();
  });
  window.setInterval(() => {
    if (!document.hidden && localStorage.getItem('icarus-engine-token')) update();
  }, 15000);
})(); + limits.daily_loss_usd) +
          '; Tier 1 news ' + (limits.tier1_news_allowed ? 'allowed by plan preview' : 'blocked by plan preview')
        : '';
      const other = Array.isArray(accounts?.dashboard_status)
        ? accounts.dashboard_status.map(row =>
            row.firm + ' · ' + row.program + ' · ' + row.status +
            ' · read-only · firm affiliation unverified · orders disarmed')
        : [];
      if (connected) other.push(connected + preview);
      status.textContent = other.length ? other.join(' | ') : 'Firm · no fresh account connection';
    } catch {
      status.textContent = 'Firm · connection status unavailable';
    } finally {
      busy = false;
      refresh.disabled = false;
    }
  }
  refresh.addEventListener('click', update);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && localStorage.getItem('icarus-engine-token')) update();
  });
  window.setInterval(() => {
    if (!document.hidden && localStorage.getItem('icarus-engine-token')) update();
  }, 15000);
})();