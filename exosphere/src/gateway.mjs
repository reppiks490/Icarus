import { validateOrigin, validateHealth, normalizeSession } from './contracts.mjs';

const MAX_JSON = 4 * 1024 * 1024;
const ALLOWED = new Map([
  ['/healthz','GET'], ['/v1/observe/pair','POST'], ['/v1/session','POST'],
  ['/v1/snapshot','GET'], ['/v1/revoke','POST']
]);

function safeToken(token) {
  if (typeof token !== 'string' || !token || token.length > 4096 || /[\r\n]/.test(token)) {
    throw new TypeError('Valid session token required.');
  }
  return token;
}

export class GatewayClient {
  constructor({origin,fetchImpl = globalThis.fetch,clock = () => Date.now() / 1000,timeoutMs=8000}) {
    this.origin=validateOrigin(origin);
    if (typeof fetchImpl !== 'function') throw new TypeError('Fetch not available.');
    this.fetchImpl=fetchImpl;
    this.clock=clock;
    this.timeoutMs=Math.min(30000,Math.max(1000,Number(timeoutMs)||8000));
  }

  async _request(path,{method='GET',body,token}={}) {
    if (ALLOWED.get(path)!==method) throw new Error('Gateway path not permitted.');
    const headers={Accept:'application/json'};
    if (body !== undefined) headers['Content-Type']='application/json';
    if (token !== undefined) headers.Authorization=`Bearer ${safeToken(token)}`;
    const controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),this.timeoutMs);
    try {
      let response;
      // Invoke native browser fetch as a standalone function.
      const fetchImpl=this.fetchImpl;
      try {
        response=await fetchImpl(this.origin+path,{
          method,headers,body:body===undefined?undefined:JSON.stringify(body),
          credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer',
          signal:controller.signal
        });
      } catch { throw new Error('Gateway network unavailable.'); }
      if (!response || typeof response.status !== 'number' || !response.ok) {
        const status=Number.isInteger(response?.status)?response.status:0;
        throw new Error(`Gateway request failed (HTTP ${status}).`);
      }
      if (!String(response.headers?.get('content-type')||'').toLowerCase().includes('application/json')) {
        throw new Error('Gateway response is not JSON.');
      }
      const claimedBytes=Number(response.headers.get('content-length')||0);
      if (!Number.isFinite(claimedBytes) || claimedBytes>MAX_JSON) throw new Error('Gateway response too large.');
      let text;
      try { text=await response.text(); } catch { throw new Error('Gateway response unreadable.'); }
      if (text.length>MAX_JSON) throw new Error('Gateway response too large.');
      try { return JSON.parse(text); } catch { throw new Error('Malformed gateway JSON.'); }
    } finally { clearTimeout(timeout); }
  }

  async health() {
    const data=await this._request('/healthz');
    if (!validateHealth(data)) throw new Error('Endpoint is not a verified read-only gateway.');
    return data;
  }

  async pair(pairingSecret) {
    if (typeof pairingSecret!=='string' || pairingSecret.length<16 || pairingSecret.length>1024) {
      throw new TypeError('A valid pairing secret is required.');
    }
    const result=await this._request('/v1/observe/pair',{
      method:'POST',body:{pairing_secret:pairingSecret,device_name:'ICARUS EXOSPHERE Observer'}
    });
    return normalizeSession(result,this.clock());
  }

  async snapshot(token) { return this._request('/v1/snapshot',{token}); }

  async refresh(device_id,refresh_token) {
    if (typeof device_id!=='string' || !device_id || device_id.length>128 ||
        typeof refresh_token!=='string' || !refresh_token || refresh_token.length>4096) {
      throw new TypeError('Invalid refresh credentials.');
    }
    const data=await this._request('/v1/session',{method:'POST',body:{device_id,refresh_token}});
    const session=normalizeSession(data,this.clock());
    if (session.device_id!==device_id) throw new Error('Gateway session device mismatch.');
    return session;
  }

  async revoke(token) {
    const data=await this._request('/v1/revoke',{method:'POST',body:{},token});
    if (data?.ok!==true || data?.revoked!==true) throw new Error('Revocation not confirmed by gateway.');
    return true;
  }
}

// Only Chrome's in-memory session store is accepted. No fallback to local/sync storage.
export class SessionMemoryStore {
  constructor(storageSession,clock=()=>Date.now()/1000) {
    if (!storageSession || typeof storageSession.get!=='function' ||
        typeof storageSession.set!=='function' || typeof storageSession.remove!=='function') {
      throw new TypeError('Browser session storage is required.');
    }
    this.area=storageSession;
    this.clock=clock;
  }

  async load() {
    const {exosphereSession}=await this.area.get('exosphereSession');
    if (!exosphereSession) return null;
    try {
      const origin=validateOrigin(exosphereSession.origin);
      const session=normalizeSession(exosphereSession,this.clock(),{allowExpired:true});
      return {origin,...session};
    } catch {
      await this.clear();
      return null;
    }
  }

  async save(value) {
    const origin=validateOrigin(value?.origin);
    const session=normalizeSession(value,this.clock());
    await this.area.set({exosphereSession:{origin,...session}});
  }

  async clear() { await this.area.remove('exosphereSession'); }
}
