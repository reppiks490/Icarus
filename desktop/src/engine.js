'use strict';

const http = require('node:http');
const https = require('node:https');

const MAX_RESPONSE_BYTES = 1024 * 1024;
const TIMEOUT_MS = 5000;

class EngineConnectionError extends Error {
  constructor(message, code) {
    super(message);
    this.name = 'EngineConnectionError';
    this.code = code;
  }
}

function requestJson(baseUrl, path, token) {
  return new Promise((resolve, reject) => {
    let target;
    try {
      target = new URL(path, baseUrl);
    } catch {
      reject(new EngineConnectionError('The engine URL is invalid.', 'INVALID_URL'));
      return;
    }

    const transport = target.protocol === 'https:' ? https : http;
    const headers = { Accept: 'application/json', 'Cache-Control': 'no-store', Connection: 'close' };
    if (token) headers.Authorization = 'Bearer ' + token;

    const request = transport.request(target, { method: 'GET', headers, timeout: TIMEOUT_MS, agent: false }, (response) => {
      let body = '';
      response.setEncoding('utf8');
      response.on('data', (chunk) => {
        body += chunk;
        if (body.length > MAX_RESPONSE_BYTES) {
          request.destroy(new EngineConnectionError('The engine response was too large.', 'RESPONSE_TOO_LARGE'));
        }
      });
      response.on('end', () => {
        if (request.destroyed) return;
        let parsed = null;
        if (body) {
          try {
            parsed = JSON.parse(body);
          } catch {
            reject(new EngineConnectionError('The engine returned non-JSON data. Check the URL and port.', 'INVALID_RESPONSE'));
            return;
          }
        }
        resolve({ status: response.statusCode || 0, body: parsed });
      });
    });

    request.on('timeout', () => {
      request.destroy(new EngineConnectionError('The engine did not answer within 5 seconds.', 'TIMEOUT'));
    });
    request.on('error', (error) => {
      if (error instanceof EngineConnectionError) {
        reject(error);
        return;
      }
      const code = error && error.code ? String(error.code) : 'NETWORK_ERROR';
      reject(new EngineConnectionError(describeNetworkError(code, baseUrl), code));
    });
    request.end();
  });
}

function describeNetworkError(code, baseUrl) {
  if (code === 'ECONNREFUSED') {
    return `No engine is listening at ${baseUrl}. Start ICARUS, then retry.`;
  }
  if (code === 'ENOTFOUND') {
    return `The host in ${baseUrl} could not be found.`;
  }
  if (code === 'CERT_HAS_EXPIRED' || code === 'DEPTH_ZERO_SELF_SIGNED_CERT' || code === 'UNABLE_TO_VERIFY_LEAF_SIGNATURE') {
    return 'The engine TLS certificate could not be verified. Use the local engine over http:// on loopback.';
  }
  return `ICARUS could not reach the engine at ${baseUrl} (${code}).`;
}

async function verifyEngineConnection(baseUrl, token) {
  if (!token) throw new EngineConnectionError('An owner or viewer access token is required.', 'MISSING_TOKEN');

  const health = await requestJson(baseUrl, '/healthz');
  if (health.status !== 200 || !health.body || health.body.ok !== true) {
    throw new EngineConnectionError('That address is reachable but is not an ICARUS engine.', 'NOT_ICARUS');
  }

  const access = await requestJson(baseUrl, '/api/access', token);
  if (access.status === 401 || access.status === 403) {
    throw new EngineConnectionError('The engine rejected that access token.', 'BAD_TOKEN');
  }
  if (access.status !== 200 || !access.body || typeof access.body !== 'object') {
    throw new EngineConnectionError(`The engine could not verify dashboard access (HTTP ${access.status}).`, 'ACCESS_CHECK_FAILED');
  }

  return {
    ok: true,
    warm: health.body.warm === true,
    assetCount: Array.isArray(health.body.assets) ? health.body.assets.length : 0,
    role: access.body.me && access.body.me.role ? String(access.body.me.role) : null,
  };
}

module.exports = {
  EngineConnectionError,
  MAX_RESPONSE_BYTES,
  TIMEOUT_MS,
  requestJson,
  verifyEngineConnection,
};
