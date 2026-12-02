'use strict';

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1']);

function normalizeEngineUrl(input) {
  const value = String(input == null ? '' : input).trim();
  if (!value) throw new Error('Engine URL is required.');

  let url;
  try {
    url = new URL(value);
  } catch {
    throw new Error('Enter a valid engine URL, for example http://127.0.0.1:8791.');
  }

  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    throw new Error('The engine URL must use http:// or https://.');
  }
  if (url.username || url.password) {
    throw new Error('Do not put credentials in the engine URL.');
  }
  if (url.search || url.hash) {
    throw new Error('The engine URL must not include a query or fragment.');
  }
  if (url.pathname !== '/' && url.pathname !== '') {
    throw new Error('Use the engine origin only, without a path.');
  }

  const hostname = url.hostname.replace(/^\[|\]$/g, '').toLowerCase();
  if (!LOOPBACK_HOSTS.has(hostname)) {
    throw new Error('ICARUS Desktop connects only to a loopback engine (127.0.0.1, localhost or ::1).');
  }

  return url.origin;
}

function isAllowedNavigation(rawUrl, baseUrl) {
  if (!baseUrl) return false;
  try {
    const target = new URL(rawUrl);
    const base = new URL(baseUrl);
    return target.protocol === base.protocol && target.origin === base.origin;
  } catch {
    return false;
  }
}

function isExternalWebUrl(rawUrl) {
  try {
    const url = new URL(rawUrl);
    return url.protocol === 'http:' || url.protocol === 'https:';
  } catch {
    return false;
  }
}

module.exports = {
  LOOPBACK_HOSTS,
  normalizeEngineUrl,
  isAllowedNavigation,
  isExternalWebUrl,
};
