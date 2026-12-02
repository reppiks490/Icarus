'use strict';

const assert = require('node:assert/strict');
const http = require('node:http');
const { test } = require('node:test');
const { verifyEngineConnection } = require('../src/engine');

async function withServer(handler, run) {
  const server = http.createServer(handler);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  try {
    return await run(`http://127.0.0.1:${port}`);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
}

function reply(response, status, body, contentType = 'application/json') {
  response.writeHead(status, { 'Content-Type': contentType });
  response.end(typeof body === 'string' ? body : JSON.stringify(body));
}

test('verifies an ICARUS health response and token', async () => {
  await withServer((request, response) => {
    if (request.url === '/healthz') {
      reply(response, 200, { ok: true, warm: true, assets: ['NQ', 'GC'] });
      return;
    }
    if (request.url === '/api/access') {
      if (request.headers.authorization !== 'Bearer owner-token') {
        reply(response, 401, { detail: 'bad admin token' });
        return;
      }
      reply(response, 200, { me: { role: 'owner' }, users: [] });
      return;
    }
    reply(response, 404, { detail: 'not found' });
  }, async (baseUrl) => {
    const result = await verifyEngineConnection(baseUrl, 'owner-token');
    assert.deepEqual(result, { ok: true, warm: true, assetCount: 2, role: 'owner' });
  });
});

test('rejects a bad token without treating it as a connection success', async () => {
  await withServer((request, response) => {
    if (request.url === '/healthz') {
      reply(response, 200, { ok: true, warm: false, assets: [] });
      return;
    }
    reply(response, 401, { detail: 'bad admin token' });
  }, async (baseUrl) => {
    await assert.rejects(
      () => verifyEngineConnection(baseUrl, 'wrong'),
      (error) => error.code === 'BAD_TOKEN' && /rejected/.test(error.message),
    );
  });
});

test('requires an ICARUS health contract, not just any JSON server', async () => {
  await withServer((_request, response) => {
    reply(response, 200, { ok: false, assets: [] });
  }, async (baseUrl) => {
    await assert.rejects(
      () => verifyEngineConnection(baseUrl, 'token'),
      (error) => error.code === 'NOT_ICARUS',
    );
  });
});

test('reports non-JSON responses and refused connections clearly', async () => {
  await withServer((_request, response) => {
    reply(response, 200, '<html>not the engine</html>', 'text/html');
  }, async (baseUrl) => {
    await assert.rejects(
      () => verifyEngineConnection(baseUrl, 'token'),
      (error) => error.code === 'INVALID_RESPONSE',
    );
  });

  const server = http.createServer();
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  await new Promise((resolve) => server.close(resolve));

  await assert.rejects(
    () => verifyEngineConnection(`http://127.0.0.1:${port}`, 'token'),
    (error) => error.code === 'ECONNREFUSED' && /No engine is listening/.test(error.message),
  );
});
