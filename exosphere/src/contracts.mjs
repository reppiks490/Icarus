// Browser-companion contracts; intentionally independent of broker, engine, and DOM code.
const MAX_ORIGIN_CHARS = 2048;

export function validateOrigin(input) {
  if (typeof input !== 'string' || !input.trim() || input.length > MAX_ORIGIN_CHARS) {
    throw new TypeError('Provide a gateway origin URL.');
  }
  const candidate = input.trim();
  // Check protocol syntax before URL() can turn a relative or protocol-relative input into a URL.
  if (!/^https?:\/\//i.test(candidate)) throw new TypeError('Gateway URL must start with https:// or local http://.');
  let u;
  try { u = new URL(candidate); } catch { throw new TypeError('Invalid gateway URL.'); }
  if (u.username || u.password || u.search || u.hash || u.pathname !== '/') {
    throw new TypeError('Use only a gateway origin, without path, credentials, query or fragment.');
  }
  if (u.port === '0' || u.hostname === '' || !['http:', 'https:'].includes(u.protocol)) {
    throw new TypeError('Invalid gateway origin.');
  }
  if (u.protocol === 'http:' && !['127.0.0.1','localhost'].includes(u.hostname)) {
    throw new TypeError('Remote gateways require HTTPS.');
  }
  return u.origin;
}

export function permissionPattern(origin) {
  const validated = validateOrigin(origin);
  const url = new URL(validated);
  // Browser host-permission patterns deliberately omit ports; fetch remains pinned to origin.
  return `${url.protocol}//${url.hostname}/*`;
}

export function validateHealth(data) {
  return Boolean(data && typeof data === 'object' && !Array.isArray(data) &&
    data.ok === true && data.gateway === 'icarus-mobile' && data.api_version === 1 &&
    data.execution_mutations === false && Array.isArray(data.capabilities) &&
    ['pairing','rotating_sessions'].every(item=>data.capabilities.includes(item)));
}

export function normalizeSession(data, nowSeconds = Date.now()/1000, {allowExpired=false} = {}) {
  if (!data || typeof data !== 'object' || Array.isArray(data)) throw new TypeError('Invalid gateway session.');
  for (const key of ['device_id','refresh_token','session_token']) {
    if (typeof data[key] !== 'string' || data[key].length < 1 || data[key].length > 4096) {
      throw new TypeError('Invalid gateway session.');
    }
  }
  if (data.device_id.length > 128 || !Number.isSafeInteger(data.session_expires_at) ||
      (allowExpired ? data.session_expires_at <= 0 : data.session_expires_at <= nowSeconds) || data.session_expires_at > nowSeconds + 3630) {
    throw new TypeError('Invalid gateway session expiry.');
  }
  return {
    device_id:data.device_id,
    refresh_token:data.refresh_token,
    session_token:data.session_token,
    session_expires_at:data.session_expires_at
  };
}
